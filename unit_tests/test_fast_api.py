import pytest
from unittest.mock import patch, AsyncMock
from httpx import AsyncClient, ASGITransport
from fastapi import WebSocketDisconnect
from fastapi_server.fast_api_server import app
from fastapi_server.fast_api_server import websocket_search  # Import the actual function
import settings as s

@pytest.mark.asyncio
@patch("elastic_async_search_files.dynamic_elastic_search", new_callable=AsyncMock)
async def test_search_endpoint_async_success(mock_search):
    mock_search.return_value = [{"file": "file1.txt"}]

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/search/async", params={"search_term": "test"})

    assert response.status_code == 200
    assert response.json() == {"results": [{"file": "file1.txt"}]}


@pytest.mark.asyncio
@patch("elastic_async_search_files.dynamic_elastic_search", new_callable=AsyncMock)
async def test_search_endpoint_async_exception(mock_search):
    mock_search.side_effect = Exception("Search failed")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/search/async", params={"search_term": "test"})

    assert response.status_code == 500
    assert "Search failed" in response.json()["detail"]


@pytest.mark.asyncio
@patch("elastic_sync_search_files.dynamic_elastic_search")
async def test_search_endpoint_sync_success(mock_search):
    mock_search.return_value = [{"file": "file2.txt"}]

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/search/sync", params={"search_term": "test"})

    assert response.status_code == 200
    assert response.json() == {"results": [{"file": "file2.txt"}]}


@pytest.mark.asyncio
@patch("elastic_sync_search_files.dynamic_elastic_search")
async def test_search_endpoint_sync_exception(mock_search):
    mock_search.side_effect = Exception("Sync search failed")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/search/sync", params={"search_term": "test"})

    assert response.status_code == 500
    assert "Sync search failed" in response.json()["detail"]


@pytest.mark.asyncio
@patch("elastic_async_search_files.dynamic_elastic_search", new_callable=AsyncMock)
async def test_websocket_search_success(mock_search):
    mock_search.return_value = [{"file": "file_ws.txt"}]

    class FakeWebSocket:
        def __init__(self):
            self.sent = []
            self._messages = [
                {"search_term": "hello", "start_dir": "/home"},
                WebSocketDisconnect(),  # simulate disconnect to exit loop
            ]
            self._recv_calls = 0

        async def accept(self):
            pass

        async def receive_json(self):
            self._recv_calls += 1
            if self._recv_calls == 1:
                return self._messages[0]
            else:
                raise WebSocketDisconnect()

        async def send_text(self, text):
            self.sent.append(("text", text))

        async def send_json(self, data):
            self.sent.append(("json", data))

    websocket = FakeWebSocket()
    await websocket_search(websocket)

    sent_json = [msg for typ, msg in websocket.sent if typ == "json"]
    assert sent_json
    assert sent_json[0] == {"results": [{"file": "file_ws.txt"}]}


@pytest.mark.asyncio
@patch("elastic_async_search_files.dynamic_elastic_search", new_callable=AsyncMock)
async def test_websocket_search_missing_params(mock_search):
    mock_search.return_value = []

    class FakeWebSocket:
        def __init__(self):
            self.sent = []
            self._messages = [
                {},  # missing search_term and start_dir
                WebSocketDisconnect(),
            ]
            self._recv_calls = 0

        async def accept(self):
            pass

        async def receive_json(self):
            self._recv_calls += 1
            if self._recv_calls == 1:
                return self._messages[0]
            else:
                raise WebSocketDisconnect()

        async def send_text(self, text):
            self.sent.append(text)

        async def send_json(self, data):
            self.sent.append(data)

    websocket = FakeWebSocket()
    await websocket_search(websocket)

    assert any("Missing search_term or start_dir" in msg for msg in websocket.sent)
