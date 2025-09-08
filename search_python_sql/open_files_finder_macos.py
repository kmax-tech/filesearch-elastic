
import os
import subprocess
from datetime import datetime

def create_aliases(files):
    """
    Given a list of file paths, creates aliases in a timestamped temp folder on Desktop,
    then opens that folder in Finder.
    """
    # Create temp folder
    dest = os.path.expanduser(f"~/Desktop/TempFileView_{int(datetime.now().timestamp())}")
    os.makedirs(dest, exist_ok=True)

    def create_alias(target_path, alias_folder):
        if os.path.exists(target_path):
            script = f'''
            tell application "Finder"
                make alias file to POSIX file "{target_path}" at POSIX file "{alias_folder}"
            end tell
            '''
            subprocess.run(["osascript", "-e", script], check=True)
        else:
            print(f"File not found: {target_path}")

    # Create aliases
    for file_path in files:
        create_alias(file_path, dest)

    # Open folder in Finder
    subprocess.run(["open", dest])

    return dest  # Return the path to the folder created, in case you want to use it


# Example usage (if run as a script):
if __name__ == "__main__":
    test_files = [
        "/Users/max/Downloads/TOUCHE-21-master/touche21-code/organization/email-composer.ipynb",
        "/Users/max/Downloads/sqlpad.k8s.yml",
        "/Users/max/cvsrepo/reviews-in-progress/ArgMining-ACL-25-review/09.pdf",
    ]
    folder = create_aliases(test_files)
    print(f"Aliases created in: {folder}")
