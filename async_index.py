# async_sync_index.py
import os
import asyncio
import logging
import time
from itertools import islice
from typing import Iterator, List, Dict, Any

from urllib.parse import quote

import settings as s
import helper_file_index as hfi
import elastic_create_index as eci

# ES clients (async + sync for index creation helper)
from elasticsearch import AsyncElasticsearch
from elasticsearch import Elasticsearch as SyncElasticsearch

# helpers (async bulk fallback handling)
try:
    # ES 8.x usually has this:
    from elasticsearch.helpers import async_bulk
except ImportError:
    async_bulk = None
from elasticsearch.helpers import BulkIndexError  # re-raising consistent with your code

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# -----------------------------
# Filesystem walking (fast)
# -----------------------------
def walk_filesystem_fast(root_dir: str) -> Iterator[s.FileDocument]:
    for dirpath, dirnames, filenames in os.walk(root_dir, topdown=True, followlinks=False):
        # prune excluded dirs
        dirnames[:] = [d for d in dirnames if not hfi.is_excluded_path(dirpath, d)]

        for name in filenames + dirnames:
            full_path = os.path.join(dirpath, name)
            try:
                # Cheaper than exists+later stat; skip if raced away
                os.stat(full_path, follow_symlinks=False)
            except FileNotFoundError:
                continue

            if hfi.is_excluded_file(full_path):
                continue

            yield s.FileDocument(
                _id=quote(full_path, safe=''),
                path=full_path
            )

# -----------------------------
# Async utilities
# -----------------------------
def batch_iterator(iterable, size):
    it = iter(iterable)
    while True:
        batch = list(islice(it, size))
        if not batch:
            break
        yield batch

def combine_ops(index_ops: List[dict], update_ops: List[dict]) -> List[dict]:
    # fewer HTTP requests if we send all ops together
    return index_ops + update_ops

async def run_in_pool(fn, *args, executor=None):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(executor, fn, *args)

# -----------------------------
# Elasticsearch helpers (async)
# -----------------------------
async def ensure_index_async(es: AsyncElasticsearch):
    # If you need your custom settings/mappings from eci, we call it via a sync client in a thread
    exists = await es.indices.exists(index=s.INDEX_NAME)
    if exists:
        return
    def _create_index_sync():
        ses = SyncElasticsearch(hosts=[s.ES_HOST], api_key=s.ELASTIC_API_KEY, request_timeout=120)
        try:
            eci.create_index_with_custom_settings(ses, s.INDEX_NAME)
        finally:
            ses.close()
    await run_in_pool(_create_index_sync)

async def get_indexed_entries_mget(es: AsyncElasticsearch, full_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    if not full_ids:
        return {}
    # One round-trip for the whole chunk
    resp = await es.mget(index=s.INDEX_NAME, ids=full_ids, _source=["path", "modified_time"])
    out: Dict[str, Dict[str, Any]] = {}
    for doc in resp["docs"]:
        if doc.get("found"):
            src = doc["_source"]
            out[doc["_id"]] = {"path": src.get("path"), "modified_time": src.get("modified_time", 0)}
    return out

async def reset_all_in_helper_flags_v2_async(es: AsyncElasticsearch, timeout=600):
    body = {
        "script": {"source": "ctx._source.in_helper = false", "lang": "painless"},
        "query": {"match_all": {}},
    }
    resp = await es.update_by_query(
        index=s.INDEX_NAME,
        body=body,
        conflicts="proceed",
        refresh=True,
        slices="auto",
        wait_for_completion=True,
        request_timeout=timeout,
    )
    updated = resp.get("updated", 0)
    total = resp.get("total", 0)
    conflicts = resp.get("version_conflicts", 0)
    failures = resp.get("failures", [])
    if failures:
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

async def get_entries_with_in_helper_false_async(es: AsyncElasticsearch, page_size=1000):
    logger.info("🔍 Fetching entries where in_helper == false...")
    query = {"query": {"term": {"in_helper": False}}}
    results = []
    # use scroll to safely traverse large result sets
    first = await es.search(
        index=s.INDEX_NAME,
        body=query,
        size=page_size,
        _source=["path"],
        scroll="2m",
        request_timeout=120,
    )
    scroll_id = first.get("_scroll_id")
    hits = first["hits"]["hits"]
    results.extend([{"id": h["_id"], "path": h["_source"]["path"]} for h in hits])

    while hits:
        nxt = await es.scroll(scroll_id=scroll_id, scroll="2m", request_timeout=120)
        scroll_id = nxt.get("_scroll_id")
        hits = nxt["hits"]["hits"]
        results.extend([{"id": h["_id"], "path": h["_source"]["path"]} for h in hits])

    # clear scroll (best-effort)
    if scroll_id:
        try:
            await es.clear_scroll(scroll_id=scroll_id)
        except Exception:
            pass

    logger.info(f"✅ Found {len(results)} entries with in_helper == false.")
    return results

async def delete_stale_entries_async(es: AsyncElasticsearch, executor, dry_run: bool = True):
    logger.info("🔍 Checking for stale entries in main index...")

    if not await es.indices.exists(index=s.INDEX_NAME):
        logger.warning(f"⚠️ Main index '{s.INDEX_NAME}' does not exist. Skipping deletion.")
        return

    stale_entries = await get_entries_with_in_helper_false_async(es)

    paths = [e["path"] for e in stale_entries]
    # Check existence concurrently on the thread pool
    exists_list = await asyncio.gather(*[run_in_pool(os.path.exists, p, executor=executor) for p in paths])

    to_delete_ids = [entry["id"] for entry, exists in zip(stale_entries, exists_list) if not exists]

    if not to_delete_ids:
        logger.info("✅ No stale documents to delete (all paths still exist).")
        return

    logger.info(f"🧹 Found {len(to_delete_ids)} stale documents to delete.")
    for doc_id in to_delete_ids:
        logger.info(f"🗑️  Would delete doc with id: {doc_id}")

    if dry_run:
        logger.info("🧪 Dry run enabled — no documents were actually deleted.")
        return

    actions = [{"_op_type": "delete", "_index": s.INDEX_NAME, "_id": did} for did in to_delete_ids]
    if async_bulk is None:
        # Fallback: run sync bulk in thread pool if async helper missing
        from elasticsearch.helpers import bulk as sync_bulk
        def _do_bulk():
            ses = SyncElasticsearch(hosts=[s.ES_HOST], api_key=s.ELASTIC_API_KEY, request_timeout=120)
            try:
                sync_bulk(ses, actions, raise_on_error=False, request_timeout=120)
            finally:
                ses.close()
        await run_in_pool(_do_bulk)
    else:
        await async_bulk(es, actions, raise_on_error=False, request_timeout=120)
    logger.info(f"✅ Deleted {len(to_delete_ids)} documents from main index.")

# -----------------------------
# Doc building
# -----------------------------
async def build_doc_async(full_path: str, executor) -> s.FileDocument:
    loop = asyncio.get_running_loop()
    doc_id = quote(full_path, safe='')
    name = os.path.basename(full_path)
    is_hidden = name.startswith('.')
    is_dir = await loop.run_in_executor(executor, os.path.isdir, full_path)
    mt = await loop.run_in_executor(executor, os.path.getmtime, full_path)
    content = ""  # if you enable extraction, do it here via run_in_executor
    return s.FileDocument(
        _id=doc_id,
        path=full_path,
        modified_time=int(mt * 1000),
        name=name,
        is_dir=is_dir,
        content=content,
        hidden=is_hidden,
        file_extension=os.path.splitext(name)[1].lower().lstrip('.'),
    )

# -----------------------------
# Batch processing
# -----------------------------
async def process_batch(es: AsyncElasticsearch, batch: List[s.FileDocument], executor, max_concurrency: int):
    # 1) preload mtimes concurrently
    loop = asyncio.get_running_loop()
    paths = [d.path for d in batch]
    mtimes = await asyncio.gather(*[
        loop.run_in_executor(executor, os.path.getmtime, p) for p in paths
    ])
    for d, mt in zip(batch, mtimes):
        d.modified_time = int(mt * 1000)

    # 2) mget existing docs once
    existing = await get_indexed_entries_mget(es, [d.id for d in batch])

    # 3) decide actions
    index_ops, update_ops = [], []
    # We might need to build full docs for those to reindex; do those concurrently (bounded)
    sem = asyncio.Semaphore(max_concurrency)
    async def build_one(doc_info: s.FileDocument):
        async with sem:
            return await build_doc_async(doc_info.path, executor)

    to_reindex = []
    for info in batch:
        curr = existing.get(info.id)
        if curr is None or info.modified_time > curr["modified_time"]:
            to_reindex.append(info)
        else:
            update_ops.append({
                "_op_type": "update",
                "_index": s.INDEX_NAME,
                "_id": info.id,
                "doc": {"in_helper": True},
            })

    built_docs = []
    if to_reindex:
        built_docs = await asyncio.gather(*[build_one(i) for i in to_reindex])

    for doc in built_docs:
        index_ops.append({
            "_op_type": "index",
            "_index": s.INDEX_NAME,
            "_id": doc.id,
            "_source": doc.model_dump(exclude={"id"}, by_alias=True),
        })

    # 4) bulk once per batch
    ops = combine_ops(index_ops, update_ops)
    if not ops:
        return

    try:
        if async_bulk is None:
            # Fallback to sync bulk in a thread if async helper is missing
            from elasticsearch.helpers import bulk as sync_bulk
            def _do_bulk():
                ses = SyncElasticsearch(hosts=[s.ES_HOST], api_key=s.ELASTIC_API_KEY, request_timeout=120)
                try:
                    sync_bulk(ses, ops, raise_on_error=False, request_timeout=120)
                finally:
                    ses.close()
            await run_in_pool(_do_bulk)
        else:
            await async_bulk(es, ops, raise_on_error=False, request_timeout=180)
        logger.info(f"✅ Processed batch of {len(batch)} items "
                    f"(reindexed: {len(index_ops)}, updated: {len(update_ops)}).")
    except BulkIndexError as e:
        logger.error(f"Bulk index error: {e}")
        for error in getattr(e, "errors", [])[:10]:
            logger.error(error)

# -----------------------------
# Main entry
# -----------------------------
async def async_sync_index():
    # http_compress saves bandwidth for larger docs
    es = AsyncElasticsearch(
        hosts=[s.ES_HOST],
        api_key=s.ELASTIC_API_KEY,
        request_timeout=120,
        http_compress=True,
    )

    # Test connection
    try:
        info = await es.info()
        print("Connected to:", info.get('cluster_name'))
    except Exception as e:
        print("Connection failed:", e)
        await es.close()
        return

    # Ensure index exists (using your custom creator)
    await ensure_index_async(es)

    # bounded thread pool for filesystem calls/content extraction
    threads = getattr(s, "THREADS", 16) or 16
    max_conc = getattr(s, "MAX_CONCURRENCY", threads) or threads
    executor = asyncio.get_running_loop()._default_executor
    # Ensure bounded pool (optional: create our own)
    from concurrent.futures import ThreadPoolExecutor
    if executor is None or not isinstance(executor, ThreadPoolExecutor) or executor._max_workers != threads:
        executor = ThreadPoolExecutor(max_workers=threads)

    try:
        for root in s.START_PATHS:
            file_gen = walk_filesystem_fast(root)
            for batch in batch_iterator(file_gen, s.BATCH_SIZE):
                await process_batch(es, batch, executor, max_conc)

        await delete_stale_entries_async(es, executor, dry_run=s.DRY_RUN)
        await reset_all_in_helper_flags_v2_async(es)

        logger.info("✅ Sync complete.")
    finally:
        await es.close()
        # if we created our own executor, shut it down
        try:
            executor.shutdown(wait=True)
        except Exception:
            pass

def main():
    start_time = time.time()
    try:
        asyncio.run(async_sync_index())
    finally:
        end_time = time.time()
        print(f"Execution time: {end_time - start_time:.2f} seconds")

if __name__ == "__main__":
    main()
