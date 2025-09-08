import pytest
from elastic_sync_search_files import dynamic_elastic_search  # Adjust import path if needed

def test_dynamic_elastic_search_integration_sync():
    # Arrange
    search_term = "argm"
    filters = {"file_extension": "pdf"}

    # Act
    results = dynamic_elastic_search(
        search_term=search_term,
        filters=filters
    )

    # Assert
    assert isinstance(results, list), "Result should be a list"
    assert len(results) > 0, "No search results returned"

    first = results[0]
    expected_keys = [
        "content", "file_extension", "hidden", "is_dir", "modified_time",
        "name", "path"
    ]

    for key in expected_keys:
        assert key in first, f"Missing key in result: {key}"

    assert first["file_extension"] == "pdf"
