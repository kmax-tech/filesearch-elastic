import subprocess
from rapidfuzz import process
import os

def spotlight_files():
    result = subprocess.run(["mdfind", "kMDItemContentType != ''"], capture_output=True, text=True)
    return result.stdout.strip().split("\n")

def fuzzy_spotlight_search(query, limit=10):
    files = spotlight_files()
    return process.extract(query, files, limit=limit)

def open_in_finder(path):
    subprocess.run(["open", "-R", path])  # "-R" reveals the file in Finder

if __name__ == "__main__":
    query = input("Search for file: ")
    matches = fuzzy_spotlight_search(query)

    if not matches:
        print("No matches found.")
        exit()

    print("\nTop Matches:")
    for i, (match, score, _) in enumerate(matches):
        print(f"[{i}] {match} (score: {score:.1f})")

    try:
        index = int(input("\nEnter number of file to open in Finder: "))
        if 0 <= index < len(matches):
            open_in_finder(matches[index][0])
        else:
            print("Invalid selection.")
    except ValueError:
        print("Invalid input.")
