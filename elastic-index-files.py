import os
from elasticsearch import Elasticsearch, helpers
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
import settings as s
import helper_file_index as hfi
from typing import Iterator, Set
from urllib.parse import quote
from elasticsearch.helpers import BulkIndexError
import elastic_create_index as eci
import logging
import time

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Connect to Elasticsearch
es = Elasticsearch(
    hosts=[s.ES_HOST],
    api_key=s.ELASTIC_API_KEY
)

# Test the connection
try:
    info = es.info()
    print("Connected to:", info['cluster_name'])
except Exception as e:
    print("Connection failed:", e)

# Walk through file system
def walk_filesystem_fast(root_dir: str) -> Iterator[s.FileDocument]:
    for dirpath, dirnames, filenames in os.walk(root_dir, topdown=True):

        dirnames[:] = [d for d in dirnames if not hfi.is_excluded_path(dirpath, d)]

        for name in filenames + dirnames:
            full_path = os.path.join(dirpath, name)

            if not os.path.exists(full_path):
                continue  # Skip if path no longer exists

            doc_id = quote(full_path, safe='')

            if hfi.is_excluded_file(full_path):
                continue

            # modified_time_seconds = os.path.getmtime(full_path)
            # modified_time_millis = int(modified_time_seconds * 1000)

            doc = s.FileDocument(
                _id=doc_id,
                path=full_path
            )
            yield doc


def get_file_details(full_path: str) -> s.FileDocument:
    doc_id = quote(full_path, safe='')
    name = os.path.basename(full_path)
    is_hidden = name.startswith('.')
    is_dir = os.path.isdir(full_path)
    content = ""
    # if hfi.indexable_file_content(full_path):
    #     content = hfi.extract_content(full_path)

    modified_time_seconds = os.path.getmtime(full_path)
    modified_time_millis = int(modified_time_seconds * 1000)

    doc = s.FileDocument(
        _id=doc_id,
        path=full_path,
        modified_time=modified_time_millis,
        name=name,
        is_dir=is_dir,
        content=content,
        hidden=is_hidden,
        file_extension=os.path.splitext(name)[1].lower().lstrip('.')

    )

    return doc


def index_chunk(chunk):
    chunk_ids = [doc.id for doc in chunk]
    indexed_files_dict = get_indexed_entries(chunk_ids)

    actions_main = []           # For full (re)indexing
    actions_update_flag = []   # For updating in_helper=True only

    for doc_info in chunk:
        doc_id = doc_info.id
        doc_path = doc_info.path

        # do now retrieval of modified time so it happens within the threads
        modified_time_seconds = os.path.getmtime(doc_path)
        modified_time_millis = int(modified_time_seconds * 1000)
        doc_info.modified_time = modified_time_millis
        doc_modified_time = doc_info.modified_time

        # Determine whether to reindex or just set in_helper flag
        if (
            doc_id not in indexed_files_dict or
            doc_modified_time > indexed_files_dict[doc_id]['modified_time']
        ):
            # Full reindex
            doc = get_file_details(doc_path)
            actions_main.append({
                "_op_type": "index",
                "_index": s.INDEX_NAME,
                "_id": doc_id,
                "_source": doc.model_dump(exclude={"id"}, by_alias=True)
            })
        else:
            # Only update in_helper flag, the file was already analyzed
            actions_update_flag.append({
                "_op_type": "update",
                "_index": s.INDEX_NAME,
                "_id": doc_id,
                "doc": {
                    "in_helper": True
                }
            })

    if actions_main:
        try:
            helpers.bulk(es, actions_main)
            logger.info(f"🔄 Reindexed {len(actions_main)} documents in main index.")
        except BulkIndexError as bulk_error:
            logger.error(f"Bulk index error: {bulk_error}")
            for error in bulk_error.errors:
                logger.error(error)  # prints detailed info on each failed doc

    if actions_update_flag:
        try:
            helpers.bulk(es, actions_update_flag)
            logger.info(f"✅ Updated in_helper flag on {len(actions_update_flag)} documents.")
        except BulkIndexError as bulk_error:
            logger.error(f"Bulk index error: {bulk_error}")
            for error in bulk_error.errors:
                logger.error(error)  # prints detailed info on each failed doc


def get_indexed_entries(full_ids):
    query = {
        "query" : {
            "ids" : {
                "values" : full_ids  # list of document IDs to search for
            }
        }
    }

    try :
        result = helpers.scan(
            es,
            index=s.INDEX_NAME,
            query=query,
            _source=["path", "modified_time"]
        )
        return {
            doc["_id"] : {
                "path" : doc["_source"]["path"],
                "modified_time" : doc["_source"]["modified_time"]
            }
            for doc in result
        }
    except Exception as e :
        logger.warning(f"⚠️ Failed to scan existing entries: {e}")
        return {}


# get entries, which have not been checked yet, here the in_helper key is false
def get_entries_with_in_helper_false():
    logger.info("🔍 Fetching entries where in_helper == false...")

    query = {
        "query": {
            "term": {
                "in_helper": False
            }
        }
    }

    try:
        scan = helpers.scan(
            es,
            index=s.INDEX_NAME,
            query=query,
            _source=["path"]
        )

        result = [
            {"id": doc["_id"], "path": doc["_source"]["path"]}
            for doc in scan
        ]

        logger.info(f"✅ Found {len(result)} entries with in_helper == false.")
        return result

    except Exception as e:
        logger.warning(f"⚠️ Failed to fetch entries with in_helper == false: {e}")
        return []

def delete_stale_entries(dry_run: bool = True):
    logger.info("🔍 Checking for stale entries in main index...")

    if not es.indices.exists(index=s.INDEX_NAME):
        logger.warning(f"⚠️ Main index '{s.INDEX_NAME}' does not exist. Skipping deletion.")
        return

    stale_entries = get_entries_with_in_helper_false()

    to_delete = []
    for entry in stale_entries:
        path = entry["path"]
        if not os.path.exists(path):
            to_delete.append(entry["id"])

    if not to_delete:
        logger.info("✅ No stale documents to delete (all paths still exist).")
    else:
        logger.info(f"🧹 Found {len(to_delete)} stale documents to delete.")

        for doc_id in to_delete:
            logger.info(f"🗑️  Would delete doc with id: {doc_id}")

        if not dry_run:
            actions = [{
                "_op_type": "delete",
                "_index": s.INDEX_NAME,
                "_id": doc_id
            } for doc_id in to_delete]

            try:
                helpers.bulk(es, actions)
                logger.info(f"✅ Deleted {len(to_delete)} documents from main index.")
            except Exception as e:
                logger.warning(f"⚠️ Failed to delete documents: {e}")
        else:
            logger.info("🧪 Dry run enabled — no documents were actually deleted.")


def reset_all_in_helper_flags(batch_size=500):
    logger.info("🔄 Resetting all in_helper flags to False with batching...")

    query = {
        "query": {
            "match_all": {}
        }
    }

    try:
        scan = helpers.scan(
            es,
            index=s.INDEX_NAME,
            query=query,
            _source=False,
            size=batch_size
        )

        actions = []
        count = 0

        for doc in scan:
            actions.append({
                "_op_type": "update",
                "_index": s.INDEX_NAME,
                "_id": doc["_id"],
                "doc": {"in_helper": False}
            })

            if len(actions) >= batch_size:
                helpers.bulk(es, actions)
                count += len(actions)
                logger.info(f"✅ Reset in_helper on {count} documents so far...")
                actions = []

        # Handle any remaining actions
        if actions:
            helpers.bulk(es, actions)
            count += len(actions)
            logger.info(f"✅ Reset in_helper on total {count} documents.")

        if count == 0:
            logger.info("ℹ️ No documents found to reset.")

    except Exception as e:
        logger.warning(f"⚠️ Failed to reset in_helper flags: {e}")

def reset_all_in_helper_flags_v2(timeout=600):
    """
    Sets ctx._source.in_helper = false for every document in `index_name`.
    - Parallelized (slices='auto')
    - Continues past version conflicts
    - Returns detailed stats (updated, version_conflicts, failures)
    """
    body = {
        "script": {"source": "ctx._source.in_helper = false", "lang": "painless"},
        "query": {"match_all": {}},
    }
    resp = es.update_by_query(
        index=s.INDEX_NAME,
        body=body,
        conflicts="proceed",
        refresh=True,
        slices="auto",
        wait_for_completion=True,
        request_timeout=timeout,
    )

    updated = resp.get("updated", 0)
    total   = resp.get("total", 0)
    conflicts = resp.get("version_conflicts", 0)
    failures  = resp.get("failures", [])

    if failures:
        # Log the first few failures with _id + reason for quick triage
        sample = [
            {
                "id": f.get("id"),
                "index": f.get("index"),
                "status": f.get("status"),
                "reason": (f.get("cause") or {}).get("reason"),
                "type": (f.get("cause") or {}).get("type"),
            }
            for f in failures[:10]
        ]
        logger.warning(f"⚠️ update_by_query had {len(failures)} failures (showing 10): {sample}")

    logger.info(f"✅ in_helper reset: updated={updated}/{total}, version_conflicts={conflicts}, failures={len(failures)}")
    return resp


#### CONTROL

# Chunk helpers
def batch_iterator(iterable, size):
    iterator = iter(iterable)
    while True:
        batch = list(islice(iterator, size))
        if not batch:
            break
        yield batch


def chunk_list(lst, n):
    k, m = divmod(len(lst), n)
    return [lst[i*k + min(i, m):(i+1)*k + min(i+1, m)] for i in range(n)]


def sync_index():

    # check if index exists if not create it
    if not es.indices.exists(index=s.INDEX_NAME):
        eci.create_index_with_custom_settings(es, s.INDEX_NAME)

    logger.info("🔍 Fetching current index paths...")
    for root in s.START_PATHS:
        file_generator = walk_filesystem_fast(root)

        logger.info(f"🚀 Starting batch sync ({'multi-threaded' if s.USE_THREADS else 'single-threaded'})...")
        for batch in batch_iterator(file_generator, s.BATCH_SIZE):
            chunks = chunk_list(batch, s.THREADS if s.USE_THREADS else 1)

            if s.USE_THREADS:
                with ThreadPoolExecutor(max_workers=s.THREADS) as executor:
                    futures = [executor.submit(index_chunk, chunk) for chunk in chunks]
                    for f in futures:
                        f.result()
            else:
                for chunk in chunks:
                    index_chunk(chunk)

            logger.info(f"✅ Processed batch of {len(batch)} items.")

    delete_stale_entries(dry_run=s.DRY_RUN)
    reset_all_in_helper_flags_v2()

    logger.info("✅ Sync complete.")


if __name__ == "__main__":
    start_time = time.time()
    try:
        sync_index()
    finally:
        es.close()
    end_time = time.time()
    print(f"Execution time: {end_time - start_time:.2f} seconds")