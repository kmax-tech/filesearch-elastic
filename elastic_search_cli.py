import argparse
import settings as s
import json
import os
import sys
from datetime import datetime
from elastic_sync_search_files import dynamic_elastic_search


PATH_MAP = {
    "cvs": "/Users/max/cvsrepo/",
    "work": "/Users/max/work/",
}

ARGS_LOG = "/Users/max/projects/filesearch-elastic/elastic_args.log"
ERR_LOG  = "/Users/max/projects/filesearch-elastic/elastic_error.log"


def log_line(path, text):
    try:
        with open(path, "a") as f:
            f.write(f"[{datetime.now().isoformat()}] {text}\n")
    except Exception:
        # If logging fails, we silently ignore to avoid breaking Alfred JSON output
        pass


def alfred_error_item(title, subtitle=None):
    """Return a minimal Alfred JSON with a single error item."""
    item = {
        "uid": "error",
        "title": f"⚠️ {title}",
        "subtitle": subtitle or "Check your Elasticsearch service / network / credentials.",
        "valid": False,
        "autocomplete": title,
    }
    return {"items": [item]}


def alfred_info_item(title, subtitle=None):
    """For 'no results' or informational messages."""
    item = {
        "uid": "info",
        "title": title,
        "subtitle": subtitle or "",
        "valid": False,
        "autocomplete": title,
    }
    return {"items": [item]}


def parse_args():
    raw_args = sys.argv[1:]

    # Alfred sometimes sends all args as a single string
    if len(raw_args) == 1 and " " in raw_args[0]:
        args_list = raw_args[0].split()
    else:
        args_list = raw_args

    parser = argparse.ArgumentParser(description="Search Elasticsearch documents via CLI")
    parser.add_argument("-f", "--field", action="append", help="Field(s) to search")
    parser.add_argument("-e", "--ext", "--file-extension", dest="file_extension", help="File extension filter")
    parser.add_argument("-p", "--path", action="append", help="Path filter (e.g. /docs/*)")
    parser.add_argument("-w", "--path-wildcard", help="Wildcard path filter (e.g. /docs/*)")
    parser.add_argument("-i", "--index", default=s.INDEX_NAME, help="Elasticsearch index name")
    parser.add_argument("-s", "--sort", help="Sort by this field")
    parser.add_argument("-d", "--desc", action="store_true", help="Sort in descending order")
    parser.add_argument("-n", "--nbr", type=int, default=20, help="Limit number of results")
    parser.add_argument("-j", "--json", action="store_true", help="Print results as raw JSON")
    parser.add_argument("--is-dir", action="store_true", help="Only return results that are directories")
    parser.add_argument("query", nargs="*", help="Search term(s)")
    args = parser.parse_args(args_list)

    # Expand PATH_MAP keys to absolute paths
    if args.path:
        new_paths = []
        for p in args.path:
            for key, base_path in PATH_MAP.items():
                if p.startswith(key + "/") or p == key:
                    p = p.replace(key, base_path, 1)
                    break
            new_paths.append(p)
        args.path = new_paths

    if args.file_extension:
        if args.file_extension.startswith("dir"):
            args.file_extension = None
            args.is_dir = True

    return args


def main():
    args = parse_args()
    # Log the raw args for debugging
    log_line(ARGS_LOG, "ARGS: " + " ".join(sys.argv[1:]))

    # Build filters
    filters = {}
    if args.file_extension:
        filters["file_extension"] = args.file_extension
    if args.path_wildcard:
        filters["path_wildcard"] = args.path_wildcard
    if args.path:
        filters["path"] = args.path
    if args.is_dir:
        filters["is_dir"] = True

    # Execute the search, but catch ES connectivity errors and any unexpected exceptions
    try:
        results = dynamic_elastic_search(
            search_term=args.query,
            index=args.index,
            fields=args.field,
            filters=filters,
            sort=args.sort,
            descending=args.desc,
            limit=args.nbr,
        )

    except Exception as e:
        # Any other runtime/search error
        msg = f"Search failed: {e}"
        log_line(ERR_LOG, msg)
        print(json.dumps(alfred_error_item("Search failed", str(e))))
        return

    if not results:
        print(json.dumps(alfred_info_item("No results", "Try different keywords or filters.")))
        return

    # Build Alfred items
    alfred_items = []
    for res in results:
        file_path = res.get("path", "")
        if not file_path or not os.path.exists(file_path):
            # Skip missing/invalid filesystem paths
            continue

        alfred_items.append({
            "uid": res.get("id") or file_path,
            "title": os.path.basename(file_path),
            "subtitle": file_path,
            "arg": file_path,
            "quicklookurl": file_path,
            "autocomplete": os.path.basename(file_path),
            "type": "file",
            "valid": True,
            "icon": {
                "type": "fileicon",
                "path": file_path,
            },
        })

    # If all results were filtered out by os.path.exists
    if not alfred_items:
        print(json.dumps(alfred_info_item("No local files found", "The matched paths do not exist on disk.")))
        return

    output = {"items": alfred_items}
    if args.json:
        # In case you want the raw JSON of search results, not Alfred items
        print(json.dumps({"results": results}))
    else:
        print(json.dumps(output))


if __name__ == "__main__":
    main()
