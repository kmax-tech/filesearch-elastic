import asyncio
import json
import os
import subprocess
import uuid
from pathlib import Path
from typing import List, Optional
from urllib.parse import unquote

import open_files_finder_macos as off
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from rapidfuzz import fuzz, process
from sqlalchemy import literal
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import aliased
from sqlmodel import Field, Session, SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

DIR_START = "/Users/max/Downloads"

# specify how files shall be stored in local sqlite database
# unified reading of files

class File(SQLModel, table=True):
    id: str = Field(default=None, primary_key=True)
    name: str
    path: str = Field(index=True, unique=True)
    is_dir: bool
    parent_path: Optional[str] = Field(default=None, index=True)  # Full path of the parent directory

    def __repr__(self):
        return f"<File name={self.name} path={self.path} dir={self.is_dir}>"
    
    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "path": self.path,
            "is_dir": self.is_dir,
            "parent_path": self.parent_path,
        }

# Create the SQLite database
engine = create_async_engine(
    "sqlite+aiosqlite:////Users/max/projects/rag_bot/file_index.db",
    echo=True,
)

async def create_db_and_tables_async():
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)

def is_hidden(path: str) -> bool:
    """Return True if *path* should be treated as hidden."""
    name = os.path.basename(path)
    if name.startswith("."):
        return True                        # UNIX‑style dot‑files / dot‑dirs

    # if sys.platform == "win32":
    #     # FILE_ATTRIBUTE_HIDDEN == 0x02
    #     attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
    #     if attrs != -1 and attrs & 0x02:
    #         return True
    return False

def check_existence(path:str)-> bool:
    if os.path.isabs(path):
        return True
    return False


async def is_indexed(path: str, async_session: AsyncSession) -> bool:
    """Check if a file or directory is already in the database by path."""
    statement = select(File).where(File.path == path)
    result = await async_session.exec(statement)
    return result.first() is not None


async def index_directory_control(path: str, async_session: AsyncSession) -> None:
    if check_existence(path):
        await index_directory(dir_path=path, async_session=async_session)


async def index_directory(dir_path: str, async_session: AsyncSession, *, include_hidden: bool = False):
    # Index the root directory itself
    result = await async_session.exec(
        select(File).where(File.path == dir_path, File.parent_path == os.path.dirname(dir_path))
    )
    existing_root = result.first()

    if existing_root:
        existing_root.name = os.path.basename(dir_path) or dir_path
    else:
        async_session.add(File(
            id=str(uuid.uuid4()),
            name=os.path.basename(dir_path) or dir_path,
            path=dir_path,
            is_dir=True,
            parent_path=os.path.dirname(dir_path),
        ))

    total_items = 1  # root dir
    for root, dirs, files in os.walk(dir_path):
        if not include_hidden:
            dirs[:] = [d for d in dirs if not is_hidden(os.path.join(root, d))]
            files = [f for f in files if not is_hidden(os.path.join(root, f))]
        total_items += len(dirs) + len(files)

    processed = 1  # already added root

    for root, dirs, files in os.walk(dir_path):
        if not include_hidden:
            dirs[:] = [d for d in dirs if not is_hidden(os.path.join(root, d))]
            files = [f for f in files if not is_hidden(os.path.join(root, f))]

        for d in dirs:
            dir_full_path = os.path.join(root, d)
            result = await async_session.exec(
                select(File).where(File.path == dir_full_path, File.parent_path == root)
            )
            existing_dir = result.first()

            if existing_dir:
                existing_dir.name = d
                existing_dir.is_dir = True
            else:
                async_session.add(File(
                    id=str(uuid.uuid4()),
                    name=d,
                    path=dir_full_path,
                    is_dir=True,
                    parent_path=root,
                ))
            processed += 1
            print(f"Progress: {processed}/{total_items} ({processed / total_items:.1%})")

        for f in files:
            file_full_path = os.path.join(root, f)
            result = await async_session.exec(
                select(File).where(File.path == file_full_path, File.parent_path == root)
            )
            existing_file = result.first()

            if existing_file:
                existing_file.name = f
                existing_file.is_dir = False
            else:
                async_session.add(File(
                    id=str(uuid.uuid4()),
                    name=f,
                    path=file_full_path,
                    is_dir=False,
                    parent_path=root,
                ))
            processed += 1
            print(f"Progress: {processed}/{total_items} ({processed / total_items:.1%})")

    await async_session.commit()



def cleanup_nonexistent_paths() -> None:
    with Session(engine) as async_session:
        # Select all File entries
        files = async_session.exec(select(File)).all()
        removed_count = 0

        for file in files:
            if not os.path.exists(file.path):
                print(f"Removing: {file.path} (no longer exists)")
                async_session.delete(file)
                removed_count += 1

        async_session.commit()
        print(f"Cleanup complete. Removed {removed_count} missing entries.")



async def get_files_in_dir(dir_path: str, async_session: AsyncSession) -> List[File]:
    statement = select(File).where(File.parent_path == dir_path)
    results = await async_session.exec(statement)
    return results.all()

    

async def fuzzy_match(search_term: str, choices : List[File]) -> List[File]:
    filenames = [x.name for x in choices]
    results = process.extract(search_term, filenames, scorer=fuzz.WRatio, limit=None, score_cutoff=70)
    return [choices[x] for _, _, x in results]


# get all dirs where search should happen
async def get_all_subdirs_sorted_by_depth(root_path: str,async_session:Session):
    file_alias = aliased(File, name="f")

    # Base: start from root_path (depth 0)
    base = select(
        File.path,
        literal(0).label("depth")
    ).where(File.parent_path == root_path, File.is_dir)

    subdirs = base.cte(name="subdirs", recursive=True)

    # Recursive: join child directories
    recursive = select(
        file_alias.path,
        (subdirs.c.depth + 1).label("depth")
    ).join(subdirs, file_alias.parent_path == subdirs.c.path)\
     .where(file_alias.is_dir)

    subdirs = subdirs.union_all(recursive)

    # Final query to get all subdirectory paths sorted by depth
    query = select(subdirs.c.path).order_by(subdirs.c.depth)

    result = await async_session.exec(query)
    results = result.all()
    return results
    

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200"],  # Angular dev server
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


async def search(search_term: str, start_dir: str, websocket: WebSocket):
    await websocket.send_text(f"🔍 Searching for '{search_term}' in '{start_dir}'...")

    try:
        async with AsyncSession(engine) as async_session:  # if using async SQLModel session
            related_dirs = await get_all_subdirs_sorted_by_depth(start_dir, async_session)

            found_any = False

            for dir_path in related_dirs:
                files_in_dir = await get_files_in_dir(dir_path, async_session)
                matched_files = await fuzzy_match(search_term, files_in_dir)

                # Send each matched file back to client
                for match_file in matched_files:
                    found_any = True
                    file_json = json.dumps(match_file.to_dict())
                    await websocket.send_text(file_json)

            if found_any:
                await websocket.send_text("✅ Search complete.")
            else:
                await websocket.send_text("❌ No matches found.")

    except Exception as e:
        await websocket.send_text(f"⚠️ An error occurred during search: {str(e)}")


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

            await search(search_term, start_dir, websocket)

    except WebSocketDisconnect:
        print("Client disconnected")
    except Exception as e:
        try:
            await websocket.send_text(f"⚠️ Server error: {e}")
        except Exception:
            pass

async def startup():
    async with AsyncSession(engine) as async_session:
        await create_db_and_tables_async()
        await index_directory_control(DIR_START, async_session)



def open_in_finder(path: str) -> None:
    """Open a file or directory in Finder on macOS."""
    if os.path.exists(path):
        subprocess.run(["open", "-R", path if os.path.isfile(path) else path])
    else:
        print(f"Path does not exist: {path}")

@app.post("/show-in-finder")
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


@app.post("/show-all-files-in-finder")
async def show_all_files_finder(request: Request):
    data = await request.json()
    paths = data.get("paths")
    paths = [x for x in paths if os.path.exists(x)]

    if not paths or not isinstance(paths, list):
        return JSONResponse(content={"error": "Missing or invalid 'path' field"}, status_code=400)

    missing_paths = [p for p in paths if not os.path.exists(p)]
    if missing_paths:
        return JSONResponse(content={"error": f"Paths not found: {missing_paths}"}, status_code=404)

    try:
        # Assuming off.create_aliases can accept a list of paths
        off.create_aliases(paths)
        return JSONResponse(content={"status": "success", "paths": paths})
    except Exception as e:
        return JSONResponse(content={"error": str(e)}, status_code=500)


@app.get("/preview/{file_path:path}")
async def preview_file(filepath: str):

    # Decode URL-encoded characters
    filepath = unquote(filepath)

    # Resolve full absolute path safely and convert to Path
    filepath =  Path(filepath).resolve()

    # Check if the file exists and is a file
    if not filepath.exists() or not filepath.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    
    # Ensure the requested file is in the index
    async with AsyncSession(engine) as async_session:
        if not await is_indexed(str(filepath), async_session):
            raise HTTPException(status_code=403, detail="Access denied")


    # Serve the file based on extension
    if filepath.suffix == '.txt':
        try:
            content = filepath.read_text(encoding='utf-8')
            return PlainTextResponse(content)
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    elif filepath.suffix == '.pdf':
        print(str(filepath), "is a pdf")

        return FileResponse(
            path=str(filepath),
            media_type='application/pdf',
            filename=filepath.name
        )

    else:
        raise HTTPException(status_code=400, detail="Unsupported file type")



@app.get("/api/docs/{filename:path}", response_class=PlainTextResponse)
async def read_markdown(filename: str):
    filepath = unquote(filename)
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


@app.post("/api/docs/{filename:path}")
async def save_markdown(filename: str, body: str = Body(..., media_type="text/plain")):
    filepath = unquote(filename)
    try:
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(body)
        return {"status": "ok"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    asyncio.run(startup())

#     index_directory_control(DIR_START,session)
#     get_all_subdirs_sorted_by_depth(session=session,root_path=DIR_START+ "/TOUCHE-21-master")

    # uvicorn python_index:app --port 8080 --reload
