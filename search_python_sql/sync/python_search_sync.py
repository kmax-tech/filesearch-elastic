import os
import uuid
from typing import List, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from rapidfuzz import fuzz, process
from sqlalchemy import Integer, column, literal, union_all
from sqlalchemy.orm import aliased
from sqlmodel import Field, Session, SQLModel, create_engine, select

DIR_START = "/Users/max/Downloads"

# Notation which files shall be excluded


class File(SQLModel, table=True):
    id: str = Field(default=None, primary_key=True)
    name: str
    path: str = Field(index=True, unique=True)
    is_dir: bool
    parent_path: Optional[str] = None  # full path of the parent directory

    def __repr__(self):
        return f"<File name={self.name} path={self.path} dir={self.is_dir}>"

# Create the SQLite database
engine = create_engine("sqlite:///file_index.db")

def create_db_and_tables():
    SQLModel.metadata.create_all(engine)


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


def is_indexed(path: str, session: Session) -> bool:
    """Check if a file or directory is already in the database by path."""
    statement = select(File).where(File.path == path)
    return session.exec(statement).first() is not None


def index_directory_control(path : str) -> None:
    if check_existence(path=path):
        index_directory(dir_path=path)


def index_directory(dir_path: str, session : Session, *, include_hidden: bool = False):
    # Index the root directory itself
    existing_root = session.query(File).filter_by(path=dir_path, parent_path=os.path.dirname(dir_path)).first()
    if existing_root:
        # Update existing root record if needed (example: name might have changed)
        existing_root.name = os.path.basename(dir_path) or dir_path
    else:
        session.add(File(
            id=str(uuid.uuid4()),
            name=os.path.basename(dir_path) or dir_path,
            path=dir_path,
            is_dir=True,
            parent_path=os.path.dirname(dir_path),
        ))

    # Count total files and directories for progress tracking
    total_items = 1  # root dir included
    for root, dirs, files in os.walk(dir_path):
        if not include_hidden:
            dirs[:] = [d for d in dirs if not is_hidden(os.path.join(root, d))]
            files = [f for f in files if not is_hidden(os.path.join(root, f))]
        total_items += len(dirs) + len(files)

    processed = 1  # root dir processed

    for root, dirs, files in os.walk(dir_path):
        if not include_hidden:
            dirs[:] = [d for d in dirs if not is_hidden(os.path.join(root, d))]
            files = [f for f in files if not is_hidden(os.path.join(root, f))]

        # Index directories
        for d in dirs:
            dir_full_path = os.path.join(root, d)
            existing_dir = session.query(File).filter_by(path=dir_full_path, parent_path=root).first()
            if existing_dir:
                # Update record if needed
                existing_dir.name = d
                existing_dir.is_dir = True
            else:
                session.add(File(
                    id=str(uuid.uuid4()),
                    name=d,
                    path=dir_full_path,
                    is_dir=True,
                    parent_path=root,
                ))
            processed += 1
            print(f"Progress: {processed}/{total_items} ({processed/total_items:.1%})")

        # Index files
        for f in files:
            file_full_path = os.path.join(root, f)
            existing_file = session.query(File).filter_by(path=file_full_path, parent_path=root).first()
            if existing_file:
                # Update record if needed
                existing_file.name = f
                existing_file.is_dir = False
            else:
                session.add(File(
                    id=str(uuid.uuid4()),
                    name=f,
                    path=file_full_path,
                    is_dir=False,
                    parent_path=root,
                ))
            processed += 1
            print(f"Progress: {processed}/{total_items} ({processed/total_items:.1%})")

    session.commit()


def cleanup_nonexistent_paths() -> None:
    with Session(engine) as session:
        # Select all File entries
        files = session.exec(select(File)).all()
        removed_count = 0

        for file in files:
            if not os.path.exists(file.path):
                print(f"Removing: {file.path} (no longer exists)")
                session.delete(file)
                removed_count += 1

        session.commit()
        print(f"Cleanup complete. Removed {removed_count} missing entries.")


def get_dirs_in_dir(dir_path: str,session:Session) -> List[File]:
    statement = select(File).where(File.parent_path == dir_path, File.is_dir)
    results = session.exec(statement)
    return results.all()
    

# get all dirs where search should 
def get_all_subdirs_sorted_by_depth(session: Session, root_path: str) -> List[str]:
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

    results = session.exec(query).all()
    return results





app = FastAPI()



def search_sync(search_term: str, start_dir: str, websocket: WebSocket):
    websocket.send_text(f"🔍 Searching for '{search_term}' in '{start_dir}'...")

    try:
        with Session(engine) as session:
            related_dirs = get_all_subdirs_sorted_by_depth(session, start_dir)

            found_any = False

            for dir_path in related_dirs:
                files_in_dir = get_files_in_dir_sync(dir_path, session)
                matched_files = fuzzy_match_sync(search_term, files_in_dir)

                for match_name in matched_files:
                    found_any = True
                    websocket.send_text(f"- {match_name}")

            if found_any:
                websocket.send_text("✅ Search complete.")
            else:
                websocket.send_text("❌ No matches found.")

    except Exception as e:
        websocket.send_text(f"⚠️ An error occurred during search: {str(e)}")


def get_files_in_dir_sync(dir_path: str, session: Session) -> List[File]:
    statement = select(File).where(File.parent_path == dir_path)
    results = session.exec(statement)
    return results.all()


def fuzzy_match_sync(search_term: str, choices: List[File]) -> List[str]:
    filenames = [x.name for x in choices]
    results = process.extract(search_term, filenames, scorer=fuzz.WRatio, limit=None, score_cutoff=70)
    return [choices[x] for _, _, x in results]


@app.websocket("/ws/search")
def websocket_search_sync(websocket: WebSocket):
    websocket.accept()
    try:
        while True:
            data = websocket.receive_json()
            search_term = data.get("search_term")
            start_dir = data.get("start_dir")

            if not search_term or not start_dir:
                websocket.send_text("❌ Missing search_term or start_dir")
                continue

            search_sync(search_term, start_dir, websocket)

    except WebSocketDisconnect:
        print("Client disconnected")
    except Exception as e:
        try:
            websocket.send_text(f"⚠️ Server error: {e}")
        except Exception:
            pass
