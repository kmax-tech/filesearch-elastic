import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from python_index import search  # Update with your actual module name


@pytest.mark.asyncio
async def test_search_sends_matches_incrementally():
    # Mock WebSocket with send_text collector
    class MockWebSocket:
        def __init__(self):
            self.sent_texts = []

        async def send_text(self, text):
            self.sent_texts.append(text)

    mock_websocket = MockWebSocket()

    # Mocks for the dependencies
    mock_dirs = ["dir1", "dir2"]
    mock_files = {
        "dir1": ["file_a.txt", "file_b.txt"],
        "dir2": ["file_c.txt", "file_d.txt"]
    }
    mock_matches = {
        "dir1": ["file_a.txt"],
        "dir2": ["file_d.txt"]
    }

    with patch("your_module.get_all_subdirs_sorted_by_depth", return_value=mock_dirs), \
         patch("your_module.get_files_in_dir", side_effect=lambda d: asyncio.Future()), \
         patch("your_module.fuzzy_match", side_effect=lambda term, files: asyncio.Future()), \
         patch("your_module.Session") as MockSession:

        # Setup mock futures for async returns
        get_files_in_dir_futures = [asyncio.Future(), asyncio.Future()]
        get_files_in_dir_futures[0].set_result(mock_files["dir1"])
        get_files_in_dir_futures[1].set_result(mock_files["dir2"])

        fuzzy_match_futures = [asyncio.Future(), asyncio.Future()]
        fuzzy_match_futures[0].set_result(mock_matches["dir1"])
        fuzzy_match_futures[1].set_result(mock_matches["dir2"])

        # Replace side_effects to return the pre-made futures
        patch("your_module.get_files_in_dir").start().side_effect = get_files_in_dir_futures
        patch("your_module.fuzzy_match").start().side_effect = fuzzy_match_futures

        # Run the async search
        await search("file", "/start", mock_websocket)

    # Assertions
    assert mock_websocket.sent_texts[0].startswith("🔍 Searching")
    assert "- file_a.txt" in mock_websocket.sent_texts
    assert "- file_d.txt" in mock_websocket.sent_texts
    assert "✅ Search complete." in mock_websocket.sent_texts[-1]