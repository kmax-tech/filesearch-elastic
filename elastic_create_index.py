import os
from elasticsearch import Elasticsearch, helpers
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
import settings as s
import helper_file_index as hfi
from typing import Iterator, Set
from urllib.parse import quote

import logging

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


def create_index_with_custom_settings(es_client, index_name):
    settings = {
        "settings": {
            "analysis": {
                "tokenizer": {
                    "edge_ngram_tokenizer": {
                        "type": "edge_ngram",
                        "min_gram": 2,
                        "max_gram": 20,
                        "token_chars": ["letter", "digit", "punctuation"]
                    }
                },
                "analyzer": {
                    "autocomplete_analyzer": {
                        "type": "custom",
                        "tokenizer": "edge_ngram_tokenizer",
                        "filter": ["lowercase"]
                    },
                    "path_analyzer": {
                        "tokenizer": "path_hierarchy",
                        "filter": ["lowercase"]
                    }
                }
            }
        },
        "mappings": {
            "properties": {
                "name": {
                    "type": "text",
                    "fields": {
                        "autocomplete": {
                            "type": "text",
                            "analyzer": "autocomplete_analyzer",
                            "search_analyzer": "standard"
                        },
                        "keyword": {
                            "type": "keyword"
                        }
                    }
                },
                "path": {
                    "type": "text",
                    "fields": {
                        "hierarchy": {
                            "type": "text",
                            "analyzer": "path_analyzer"
                        },
                        "keyword": {
                            "type": "keyword"
                        }
                    }
                },
                # Keep other fields as needed, e.g.:
                "modified_time": {"type": "date"},
                "content": {"type": "text"},
                "is_dir": {"type": "boolean"},
                "in_helper" : {"type" : "boolean"},
                "hidden": {"type": "boolean"},
                "file_extension": {"type": "keyword"},
            }
        }
    }

    if es_client.indices.exists(index=index_name):
        logger.info(f"Index '{index_name}' already exists.")
    else:
        es_client.indices.create(index=index_name, body=settings)
        logger.info(f"Created index '{index_name}' with custom analyzers.")


if __name__ == "__main__":
    create_index_with_custom_settings(es, s.INDEX_NAME)