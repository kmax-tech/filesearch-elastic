import pytest
from unittest.mock import Mock, patch, AsyncMock
from elasticsearch import Elasticsearch, AsyncElasticsearch, exceptions as es_exceptions
from typing import List, Optional, Dict, Any
import asyncio


# Import your settings (you might need to adjust this path)
# import settings as s


class TestElasticsearchSearch :
    """Test suite for Elasticsearch search functions"""

    @pytest.fixture
    def mock_es_response(self) :
        """Mock Elasticsearch response"""
        return {
            "hits" : {
                "hits" : [
                    {
                        "_source" : {
                            "name" : "argmining25-means-end-signed.pdf",
                            "path" : "/Users/max/work_test/areas/weimar-administration/licences/argmining25-means-end-signed.pdf",
                            "file_extension" : ".pdf",
                            "hidden" : False,
                            "is_dir" : False
                        }
                    }
                ]
            }
        }

    @pytest.fixture
    def empty_es_response(self) :
        """Mock empty Elasticsearch response"""
        return {
            "hits" : {
                "hits" : []
            }
        }

    def dynamic_elastic_search(
            self,
            search_term: str,
            index: str = "files",
            fields: Optional[List[str]] = None,
            filters: Optional[Dict[str, Any]] = None,
            es_client=None
    ) -> List[dict] :
        """Sync version for testing"""
        if fields is None :
            fields = ["name", "path"]

        multi_match_query = {
            "multi_match" : {
                "query" : search_term,
                "fields" : fields,
                "fuzziness" : "AUTO",
                "operator" : "or",
                "prefix_length" : 1,
            }
        }

        query_body = {
            "query" : {
                "bool" : {
                    "must" : multi_match_query,
                    "filter" : [{"term" : {k : v}} for k, v in filters.items()] if filters else []
                }
            }
        }

        try :
            response = es_client.search(index=index, body=query_body)
            hits = response["hits"]["hits"]
            return [hit["_source"] for hit in hits]
        except es_exceptions.ConnectionError as e :
            print(f"❌ ConnectionError: {e}")
        except es_exceptions.TransportError as e :
            print(f"❌ TransportError: {e}")
        except Exception as e :
            print(f"❌ Unexpected error: {e}")
        return []

    async def async_dynamic_elastic_search(
            self,
            search_term: str,
            index: str = "files",
            fields: Optional[List[str]] = None,
            filters: Optional[Dict[str, Any]] = None,
            es_client=None
    ) -> List[dict] :
        """Async version for testing"""
        if fields is None :
            fields = ["name", "path"]

        multi_match_query = {
            "multi_match" : {
                "query" : search_term,
                "fields" : fields,
                "fuzziness" : "AUTO",
                "operator" : "or",
                "prefix_length" : 1,
            }
        }

        query_body = {
            "query" : {
                "bool" : {
                    "must" : multi_match_query,
                    "filter" : [{"term" : {k : v}} for k, v in filters.items()] if filters else []
                }
            }
        }

        try :
            response = await es_client.search(index=index, body=query_body)
            hits = response["hits"]["hits"]
            return [hit["_source"] for hit in hits]
        except es_exceptions.ConnectionError as e :
            print(f"❌ ConnectionError: {e}")
        except es_exceptions.TransportError as e :
            print(f"❌ TransportError: {e}")
        except Exception as e :
            print(f"❌ Unexpected error: {e}")
        return []

    # SYNCHRONOUS TESTS

    @patch('elasticsearch.Elasticsearch')
    def test_sync_search_success(self, mock_es_class, mock_es_response) :
        """Test successful synchronous search"""
        # Setup mock
        mock_es = Mock()
        mock_es.search.return_value = mock_es_response
        mock_es_class.return_value = mock_es

        # Execute search
        results = self.dynamic_elastic_search(
            search_term="argmining25-means-end-signed",
            index="elastic-files",
            fields=["path", "name"],
            filters={"file_extension.keyword" : ".pdf"},
            es_client=mock_es
        )

        # Assertions
        assert len(results) == 1
        assert results[0]["name"] == "argmining25-means-end-signed.pdf"
        assert results[0]["file_extension"] == ".pdf"

        # Verify the search was called with correct parameters
        mock_es.search.assert_called_once()
        call_args = mock_es.search.call_args
        assert call_args[1]["index"] == "elastic-files"

        # Check query structure
        query = call_args[1]["body"]["query"]
        assert "bool" in query
        assert "must" in query["bool"]
        assert "filter" in query["bool"]

    @patch('elasticsearch.Elasticsearch')
    def test_sync_search_no_results(self, mock_es_class, empty_es_response) :
        """Test search with no results"""
        mock_es = Mock()
        mock_es.search.return_value = empty_es_response
        mock_es_class.return_value = mock_es

        results = self.dynamic_elastic_search(
            search_term="nonexistent-file",
            index="elastic-files",
            es_client=mock_es
        )

        assert results == []

    @patch('elasticsearch.Elasticsearch')
    def test_sync_search_with_filters(self, mock_es_class, mock_es_response) :
        """Test search with multiple filters"""
        mock_es = Mock()
        mock_es.search.return_value = mock_es_response
        mock_es_class.return_value = mock_es

        results = self.dynamic_elastic_search(
            search_term="test",
            index="elastic-files",
            filters={
                "file_extension.keyword" : ".pdf",
                "hidden" : False
            },
            es_client=mock_es
        )

        # Check that filters are properly applied
        call_args = mock_es.search.call_args
        filters = call_args[1]["body"]["query"]["bool"]["filter"]
        assert len(filters) == 2

    @patch('elasticsearch.Elasticsearch')
    def test_sync_search_connection_error(self, mock_es_class, capsys) :
        """Test handling of connection errors"""
        mock_es = Mock()
        mock_es.search.side_effect = es_exceptions.ConnectionError("Connection failed")
        mock_es_class.return_value = mock_es

        results = self.dynamic_elastic_search(
            search_term="test",
            es_client=mock_es
        )

        assert results == []
        captured = capsys.readouterr()
        assert "ConnectionError" in captured.out

    @patch('elasticsearch.Elasticsearch')
    def test_sync_search_transport_error(self, mock_es_class, capsys) :
        """Test handling of transport errors"""
        mock_es = Mock()
        mock_es.search.side_effect = es_exceptions.TransportError("Transport failed")
        mock_es_class.return_value = mock_es

        results = self.dynamic_elastic_search(
            search_term="test",
            es_client=mock_es
        )

        assert results == []
        captured = capsys.readouterr()
        assert "TransportError" in captured.out

    # ASYNC TESTS

    @pytest.mark.asyncio
    async def test_async_search_success(self, mock_es_response) :
        """Test successful async search"""
        mock_es = AsyncMock()
        mock_es.search.return_value = mock_es_response

        results = await self.async_dynamic_elastic_search(
            search_term="argmining25-means-end-signed",
            index="elastic-files",
            fields=["path", "name"],
            filters={"file_extension.keyword" : ".pdf"},
            es_client=mock_es
        )

        assert len(results) == 1
        assert results[0]["name"] == "argmining25-means-end-signed.pdf"
        mock_es.search.assert_called_once()

    @pytest.mark.asyncio
    async def test_async_search_no_results(self, empty_es_response) :
        """Test async search with no results"""
        mock_es = AsyncMock()
        mock_es.search.return_value = empty_es_response

        results = await self.async_dynamic_elastic_search(
            search_term="nonexistent-file",
            index="elastic-files",
            es_client=mock_es
        )

        assert results == []

    @pytest.mark.asyncio
    async def test_async_search_connection_error(self, capsys) :
        """Test async handling of connection errors"""
        mock_es = AsyncMock()
        mock_es.search.side_effect = es_exceptions.ConnectionError("Async connection failed")

        results = await self.async_dynamic_elastic_search(
            search_term="test",
            es_client=mock_es
        )

        assert results == []
        captured = capsys.readouterr()
        assert "ConnectionError" in captured.out

    # INTEGRATION-STYLE TESTS (with query validation)

    def test_query_structure_basic(self) :
        """Test that the query structure is built correctly"""
        with patch('elasticsearch.Elasticsearch') as mock_es_class :
            mock_es = Mock()
            mock_es.search.return_value = {"hits" : {"hits" : []}}
            mock_es_class.return_value = mock_es

            self.dynamic_elastic_search(
                search_term="test query",
                index="test-index",
                fields=["field1", "field2"],
                es_client=mock_es
            )

            # Get the query that was passed
            call_args = mock_es.search.call_args
            query_body = call_args[1]["body"]

            # Validate query structure
            assert "query" in query_body
            assert "bool" in query_body["query"]
            assert "must" in query_body["query"]["bool"]

            multi_match = query_body["query"]["bool"]["must"]
            assert "multi_match" in multi_match
            assert multi_match["multi_match"]["query"] == "test query"
            assert multi_match["multi_match"]["fields"] == ["field1", "field2"]
            assert multi_match["multi_match"]["fuzziness"] == "AUTO"

    def test_query_structure_with_filters(self) :
        """Test query structure with filters"""
        with patch('elasticsearch.Elasticsearch') as mock_es_class :
            mock_es = Mock()
            mock_es.search.return_value = {"hits" : {"hits" : []}}
            mock_es_class.return_value = mock_es

            self.dynamic_elastic_search(
                search_term="test",
                filters={"type" : "pdf", "status" : "active"},
                es_client=mock_es
            )

            call_args = mock_es.search.call_args
            query_body = call_args[1]["body"]

            # Check filters
            filters = query_body["query"]["bool"]["filter"]
            assert len(filters) == 2

            # Extract filter terms
            filter_terms = {list(f["term"].keys())[0] : list(f["term"].values())[0] for f in filters}
            assert filter_terms["type"] == "pdf"
            assert filter_terms["status"] == "active"


# PARAMETRIZED TESTS for different scenarios

class TestSearchScenarios :
    """Test different search scenarios"""

    @pytest.mark.parametrize("search_term,expected_fields", [
        ("argmining25-means-end-signed", ["name", "path"]),
        ("pdf document", ["content", "name"]),
        ("research paper", ["name", "path", "content"]),
    ])
    def test_different_search_terms(self, search_term, expected_fields) :
        """Test various search terms and field combinations"""
        with patch('elasticsearch.Elasticsearch') as mock_es_class :
            mock_es = Mock()
            mock_es.search.return_value = {"hits" : {"hits" : []}}
            mock_es_class.return_value = mock_es

            test_instance = TestElasticsearchSearch()
            test_instance.dynamic_elastic_search(
                search_term=search_term,
                fields=expected_fields,
                es_client=mock_es
            )

            call_args = mock_es.search.call_args
            query = call_args[1]["body"]["query"]["bool"]["must"]["multi_match"]

            assert query["query"] == search_term
            assert query["fields"] == expected_fields

    @pytest.mark.parametrize("filters,expected_filter_count", [
        (None, 0),
        ({"file_extension.keyword" : ".pdf"}, 1),
        ({"file_extension.keyword" : ".pdf", "hidden" : False}, 2),
        ({"type" : "doc", "status" : "active", "size" : "large"}, 3),
    ])
    def test_different_filter_combinations(self, filters, expected_filter_count) :
        """Test various filter combinations"""
        with patch('elasticsearch.Elasticsearch') as mock_es_class :
            mock_es = Mock()
            mock_es.search.return_value = {"hits" : {"hits" : []}}
            mock_es_class.return_value = mock_es

            test_instance = TestElasticsearchSearch()
            test_instance.dynamic_elastic_search(
                search_term="test",
                filters=filters,
                es_client=mock_es
            )

            call_args = mock_es.search.call_args
            query_filters = call_args[1]["body"]["query"]["bool"]["filter"]

            assert len(query_filters) == expected_filter_count


# RUN TESTS
if __name__ == "__main__" :
    # Run with: python -m pytest test_elasticsearch.py -v
    pytest.main([__file__, "-v"])