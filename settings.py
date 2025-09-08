from pathlib import Path
import os
from pydantic import BaseModel, Field, ConfigDict
from typing import Optional
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).parent

FILE_EXTENSIONS_INDEX = ['.txt', '.md', '.py', '.js', '.html', '.css', '.json', '.xml',
            '.pdf', '.docx', '.doc', '.rtf', '.csv', '.log']
FILE_EXTENSIONS_EXCLUDE = ['.zip', '.tar', '.gz', '.rar', '.7z', '.exe', '.dll', '.so']

START_PATHS = ["~"]
START_PATHS = [os.path.abspath(os.path.expanduser(path)) for path in START_PATHS]

PATHS_EXCLUDE = ["~/AppData", "~/Library",  "~/Applications"]
PATHS_EXCLUDE = [os.path.abspath(os.path.expanduser(path)) for path in PATHS_EXCLUDE]

FILE_FULL_DOCUMENT = ["~/work_test"]
FILE_FULL_DOCUMENT = [os.path.abspath(os.path.expanduser(path)) for path in FILE_FULL_DOCUMENT]

# print(FILE_FULL_DOCUMENT)

# Load .env file
dotenv_loaded = load_dotenv()
# print("Dotenv loaded:", dotenv_loaded)

# ==== CONFIG ELASTIC ====
ES_HOST = os.getenv("ES_HOST")
ELASTIC_API_KEY = os.getenv("ELASTIC_API_KEY")
INDEX_NAME = "elastic-files"
BATCH_SIZE = 10000
USE_THREADS = True  # <--- Set to False to debug in single-threaded mode
THREADS = 4
DRY_RUN = False
# =================



class FileDocument(BaseModel):
    id: str = Field(..., alias="_id")
    path: str
    name: str = ""
    is_dir: bool = False
    in_helper: bool = False
    modified_time:  Optional[int] = None  # Unix timestamp
    filesize: Optional[int] = None  # in bytes
    content: Optional[str] = None
    hidden: Optional[bool] = None
    file_extension: Optional[str] = None

    class Config:
        model_config = ConfigDict(populate_by_name=True)
