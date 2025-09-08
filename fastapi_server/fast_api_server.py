from elasticsearch import Elasticsearch, AsyncElasticsearch
from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, Body
from fastapi.middleware.cors import CORSMiddleware
import open_files_finder_macos as off
import fastapi_server.fast_api_file_operations as ffo
import settings as s
from typing import Optional, List, Dict, Any
import elastic_async_search_files as esasf
import elastic_sync_search_files as esssf

# Sync client
es_sync = Elasticsearch(s.ES_HOST, api_key=s.ELASTIC_API_KEY)

# Async client
es_async = AsyncElasticsearch(s.ES_HOST, api_key=s.ELASTIC_API_KEY)

# FastAPI App
app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# app.include_router(ffo, prefix="/finder")


@app.get("/search/async")
async def search_endpoint_async(
    search_term: str = Query(..., description="Term to search"),
    index: str = "files",
    fields: Optional[List[str]] = Query(None, description="Fields to search on"),
    file_extension: Optional[str] = Query(None, description="Filter by file extension"),
):
    filters: Dict[str, Any] = {}
    if file_extension:
        filters["file_extensionho"] = file_extension

    try:
        results = await esasf.dynamic_elastic_search(
            search_term=search_term,
            index=index,
            fields=fields,
            filters=filters if filters else None
        )
        return {"results": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/search/sync")
def search_endpoint_sync(
    search_term: str = Query(..., description="Term to search"),
    index: str = s.INDEX_NAME,
    fields: Optional[List[str]] = Query(None, description="Fields to search on"),
    file_extension: Optional[str] = Query(None, description="Filter by file extension"),
):
    filters: Dict[str, Any] = {}
    if file_extension:
        filters["file_extension"] = file_extension

    print(search_term)

    try:
        results = esssf.dynamic_elastic_search(
            search_term=search_term,
            index=index,
            fields=fields,
            filters=filters if filters else None
        )
        return {"results": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.websocket("/ws/search")
async def websocket_search(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_json()
            search_term = data.get("search_term")
            start_dir = data.get("start_dir")

            if not search_term or not start_dir:
                await websocket.send_text("❌ Missing search_term or start_dir")
                continue

            # Perform fuzzy search with optional path filter
            try:
                results = await esasf.dynamic_elastic_search(
                    search_term=search_term,
                    filters={"path": start_dir}
                )

                if not results:
                    await websocket.send_text("No matches found.")
                else:
                    # Option 1: send all at once
                    await websocket.send_json({"results": results})

                    # Option 2: stream one by one (uncomment to use)
                    # for item in results:
                    #     await websocket.send_json(item)

            except Exception as e:
                await websocket.send_text(f"❌ Search error: {str(e)}")

    except WebSocketDisconnect:
        print("Client disconnected")

    except Exception as e:
        try:
            await websocket.send_text(f"⚠️ Server error: {e}")
        except:
            pass

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
