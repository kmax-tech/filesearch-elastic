
import os
import sys
import subprocess
from fastapi import APIRouter, Request, HTTPException, Body
from fastapi.responses import JSONResponse, PlainTextResponse, FileResponse
from pathlib import Path
from urllib.parse import unquote
router = APIRouter()


# Constants
DIR_START = "/Users/max/"  # Replace with actual start directory
BASE_DIR = Path(DIR_START).resolve()

# macOS Finder integration
def open_in_finder(path: str) -> None:
    if sys.platform != "darwin":
        raise RuntimeError("This feature is only supported on macOS.")

    if os.path.exists(path):
        subprocess.run(["open", "-R", path if os.path.isfile(path) else path])
    else:
        raise FileNotFoundError(f"Path does not exist: {path}")


@router.post("/show-in-finder")
async def open_file_in_finder(request: Request):
    data = await request.json()
    path = data.get("path")

    if not path:
        return JSONResponse(content={"error": "Missing path"}, status_code=400)

    if not os.path.exists(path):
        return JSONResponse(content={"error": "Path does not exist"}, status_code=404)

    try:
        open_in_finder(path)
        return JSONResponse(content={"status": "success", "path": path})
    except Exception as e:
        return JSONResponse(content={"error": str(e)}, status_code=500)


@router.post("/show-all-files-in-finder")
async def show_all_files_finder(request: Request):
    data = await request.json()
    paths = data.get("paths")

    if not paths or not isinstance(paths, list):
        return JSONResponse(content={"error": "Missing or invalid 'paths' field"}, status_code=400)

    valid_paths = [x for x in paths if os.path.exists(x)]

    if not valid_paths:
        return JSONResponse(content={"error": "No valid paths found"}, status_code=404)

    try:
        off.create_aliases(valid_paths)
        return JSONResponse(content={"status": "success", "paths": valid_paths})
    except Exception as e:
        return JSONResponse(content={"error": str(e)}, status_code=500)


# Preview endpoint
@router.get("/preview/{file_path:path}")
async def preview_file(file_path: str):
    decoded_path = Path(unquote(file_path)).resolve()

    if not decoded_path.exists() or not decoded_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    if BASE_DIR not in decoded_path.parents:
        raise HTTPException(status_code=403, detail="Access denied")

    async with AsyncSession(engine) as async_session:
        if not await is_indexed(str(decoded_path), async_session):
            raise HTTPException(status_code=403, detail="File not indexed")

    if decoded_path.suffix == '.txt':
        try:
            content = decoded_path.read_text(encoding='utf-8')
            return PlainTextResponse(content)
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    elif decoded_path.suffix == '.pdf':
        return FileResponse(
            path=str(decoded_path),
            media_type='application/pdf',
            filename=decoded_path.name
        )

    raise HTTPException(status_code=415, detail="Unsupported file type")


# Markdown read/write API
@router.get("/api/docs/{filename:path}", response_class=PlainTextResponse)
async def read_markdown(filename: str):
    filepath = Path(unquote(filename)).resolve()

    if BASE_DIR not in filepath.parents or not filepath.exists():
        raise HTTPException(status_code=403, detail="Access denied")

    try:
        return filepath.read_text(encoding="utf-8")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/docs/{filename:path}")
async def save_markdown(filename: str, body: str = Body(..., media_type="text/plain")):
    filepath = Path(unquote(filename)).resolve()

    if BASE_DIR not in filepath.parents:
        raise HTTPException(status_code=403, detail="Access denied")

    try:
        filepath.write_text(body, encoding="utf-8")
        return {"status": "ok"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
