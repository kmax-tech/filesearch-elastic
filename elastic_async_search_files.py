import asyncio
from elasticsearch import AsyncElasticsearch, exceptions as es_exceptions
from typing import List, Optional, Dict, Any
import settings as s

es = AsyncElasticsearch(
    hosts=[s.ES_HOST],
    api_key=s.ELASTIC_API_KEY
)

async def dynamic_elastic_search(
        search_term: str,
        index: str = "files",
        fields: Optional[List[str]] = None,
        filters: Optional[Dict[str, Any]] = None,
) -> List[dict]:
    """
    Dynamic Elasticsearch fuzzy search.

    :param search_term: The term to search for.
    :param index: Elasticsearch index name.
    :param fields: Fields to search on (default: ['name', 'path']).
    :param filters: Optional dict of filters (e.g., {"file_extension": "pdf", "path_wildcard": "/some/folder/*"}).
    :return: List of matched documents.
    """
    if fields is None:
        fields = ["name", "path"]

    multi_match_query = {
        "multi_match": {
            "query": search_term,
            "fields": fields,
            "fuzziness": "AUTO",
            "operator": "or",
            "prefix_length": 1,
        }
    }

    filter_clauses = []

    if filters:
        filters = filters.copy()  # avoid mutating the original dict
        path_wildcard = filters.pop("path_wildcard", None)
        if path_wildcard:
            filter_clauses.append({
                "wildcard": {
                    "path.keyword": path_wildcard
                }
            })

        for k, v in filters.items():
            filter_clauses.append({"term": {k: v}})

    query_body = {
        "query": {
            "bool": {
                "must": multi_match_query,
                "filter": filter_clauses
            }
        }
    }

    try:
        response = await es.search(index=index, body=query_body)
        hits = response["hits"]["hits"]
        return [hit["_source"] for hit in hits]

    except es_exceptions.ConnectionError as e:
        print(f"❌ ConnectionError: {e}")
    except es_exceptions.TransportError as e:
        print(f"❌ TransportError: {e}")
    except Exception as e:
        print(f"❌ Unexpected error: {e}")

    return []


async def main() :
    """Example usage of the async search function"""
    try :
        # Query 1: Search for your specific file with PDF filter
        results = await dynamic_elastic_search(
            search_term="argmining25-means-end-signed",
            index="elastic-files",
            fields=["path", "name"],
            filters={"file_extension" : "pdf"}  # Use .keyword for exact match
        )
        print(f"Results for PDF search: {len(results)} hits")
        for result in results :
            print(f"  - {result.get('name', 'N/A')}")

        # Query 2: Broader search without filters
        results2 = await dynamic_elastic_search(
            search_term="argmining25",
            index="elastic-files",
            fields=["name"]
        )
        print(f"\nResults for broader search: {len(results2)} hits")
        for result in results2 :
            print(f"  - {result.get('name', 'N/A')}")

        # Query 3: Search in content field (if you have content)
        results3 = await dynamic_elastic_search(
            search_term="means end",
            index="elastic-files",
            fields=["content", "name", "path"],
            filters={"file_extension.keyword" : ".pdf"}
        )
        print(f"\nResults for content search: {len(results3)} hits")
        for result in results3 :
            print(f"  - {result.get('name', 'N/A')}")

    except Exception as e :
        print(f"Error in main: {e}")
    finally :
        # Important: Close the connection
        await es.close()


# Run the async function
if __name__ == "__main__" :
    asyncio.run(main())