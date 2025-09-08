import pytest
from fastapi import WebSocket
from python_search_sync import search_sync
from sqlmodel import Session, SQLModel, create_engine

# Create an in-memory SQLite database for testing
test_engine = create_engine("sqlite:///file_index.db")

@pytest.fixture(name="session")
def session_fixture():
    # Create tables
    with Session(test_engine) as session:
        yield session


class DummyWebSocket:
    def __init__(self):
        self.messages = []
    def send_text(self, text: str):
        self.messages.append(text)

def test_search_sync_with_real_db(session):

    # Patch or adjust your search_sync function to accept session (if not already)
    # If search_sync uses a global `engine` or similar, you can patch it or
    # alternatively you can inject session in your function for easier testing.

    ws = DummyWebSocket()

    # Correcting the call to search_sync: add a comma between the arguments
    search_sync("email", "/Users/max/Downloads/TOUCHE-21-master", ws)

    print(ws.messages)
    
    # Assertions on websocket messages
    assert any("🔍 Searching for 'file1'" in msg for msg in ws.messages)
    assert any("- file1.txt" in msg for msg in ws.messages)
    assert any("✅ Search complete." in msg for msg in ws.messages)
