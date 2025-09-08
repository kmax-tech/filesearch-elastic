import settings as s
import os
from os import PathLike
from typing import Union, LiteralString
from pypdf import PdfReader

### helpers for indexing corresponding files in Elasticsearch


PathStr = Union[str, PathLike[str]]  # Accepts str and Path, but not bytes

def is_binary(file_path: PathStr) -> bool:
    try:
        with open(file_path, 'rb') as f:
            chunk = f.read(1024)
            if b'\0' in chunk:
                return True
            chunk.decode('utf-8')
    except UnicodeDecodeError:
        return True
    return False



def is_excluded_path(dir_path:PathStr,name: PathStr) -> bool:
    if name.startswith("."):
        return True
    full_path = os.path.join(dir_path, name)
    return any(str(full_path).startswith(exclude) for exclude in s.PATHS_EXCLUDE)

def is_excluded_file(file_path: PathStr) -> bool:
    return file_path.startswith(".")

def indexable_file_content(filename: PathStr) -> bool:
    return (
        os.path.isfile(filename) and
        not is_binary(filename) and
        os.path.splitext(filename)[1].lower() in s.FILE_EXTENSIONS_INDEX and
        os.path.splitext(filename)[1].lower() not in s.FILE_EXTENSIONS_EXCLUDE
    )


def extract_text_from_pdf(path):
    with open(path, 'rb') as f:
        reader = PdfReader(f)
        text = ""
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"
    return text



def extract_content(file_path) :
    """Extract content from different file types"""
    try :
        file_ext = os.path.splitext(file_path)[1].lower()

        if file_ext in s.FILE_EXTENSIONS_INDEX :
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f :
                return f.read()

        elif file_ext == '.pdf' :
            content = extract_text_from_pdf(file_path)

        elif file_ext == '.docx' :
            try :
                from docx import Document
                doc = Document(file_path)
                return '\n'.join([paragraph.text for paragraph in doc.paragraphs])
            except ImportError :
                print("python-docx not installed, skipping DOCX files")
                return None

        # dot it for x and xlsx files

        return None

    except Exception as e :
        print(f"Error extracting content from {file_path}: {e}")
        return None

if __name__ == '__main__':

    path = s.PROJECT_ROOT/ "test_files" / "screen1.png"
    # path = s.PROJECT_ROOT/ "test_files" / "5740-t.tex"
    print(is_binary(path))