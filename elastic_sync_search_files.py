from elasticsearch import Elasticsearch, exceptions as es_exceptions
from typing import List, Optional, Dict, Any
import settings as s

es = Elasticsearch(
    hosts=[s.ES_HOST],
    api_key=s.ELASTIC_API_KEY
)
def dynamic_elastic_search(
        search_term: str,
        index: str = s.INDEX_NAME,
        fields: Optional[List[str]] = None,
        filters: Optional[Dict[str, Any]] = None,
        sort: Optional[str] = None,
        descending: bool = False,
        limit: int = 20,
) -> List[dict]:
    if fields is None:
        fields = ["name"]

    # search term can be a list, therefore we combine it as string
    search_term_str = " ".join(search_term)

    multi_match_query = {
        "multi_match": {
            "query": search_term_str,
            "fields": fields,
            "fuzziness": "AUTO",
            "operator": "or",
            "prefix_length": 1,
        }
    }

    filter_clauses = []
    if filters:
        filters = filters.copy()
        path_wildcard = filters.pop("path_wildcard", None)
        if path_wildcard:
            filter_clauses.append({"wildcard": {"path.keyword": path_wildcard}})


        for k, v in filters.items():
            if k == "path":
                filter_clauses.append({
                    "bool" : {
                        "must" : [{"match" : {"path" : x}} for x in v ]
                    }
                })
            else:
                filter_clauses.append({"term": {k: v}})

    query_body: Dict[str, Any] = {
        "size": limit,
        "query": {
            "bool": {
                "must": multi_match_query,
                "filter": filter_clauses
            }
        }
    }

    if sort:
        query_body["sort"] = [
            {sort: {"order": "desc" if descending else "asc"}}
        ]

    try:
        response = es.search(index=index, body=query_body)
        hits = response["hits"]["hits"]
        return [{"id" : hit["_id"], **hit["_source"]} for hit in hits]

    except Exception as e:
        raise

    return []


def get_all_pdfs(index: str = "elastic-files") -> List[dict]:
    query_body = {
        "size": 10000,  # Adjust size as needed
        "query": {
            "term": {
                "file_extension": "pdf"
            }
        }
    }

    try:
        response = es.search(index=index, body=query_body)  # adjust size as needed
        hits = response["hits"]["hits"]
        return [{"id" : hit["_id"], **hit["_source"]} for hit in hits]

    except es_exceptions.ConnectionError as e:
        print(f"❌ ConnectionError: {e}")
    except es_exceptions.TransportError as e:
        print(f"❌ TransportError: {e}")
    except Exception as e:
        print(f"❌ Unexpected error: {e}")

    return []

if __name__ == "__main__":

    x = get_all_pdfs()

    results = dynamic_elastic_search(
        search_term="argm",
        index=s.INDEX_NAME,
        fields=["path"],  # you can add "name" or other fields here
        filters={"file_extension" : "pdf"}
    )
    print(results)