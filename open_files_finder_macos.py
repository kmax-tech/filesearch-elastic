import os
import subprocess
import sys
from datetime import datetime


def create_aliases(files):
    """
    Create macOS Finder aliases to the given files in a temp folder on Desktop.

    :param files: List of file paths (must exist)
    :return: Path to the alias folder
    :raises: RuntimeError on unsupported platforms or AppleScript errors
    """
    if sys.platform != "darwin":
        raise RuntimeError("Alias creation is only supported on macOS.")

    # Validate input
    files = [f for f in files if os.path.exists(f)]
    if not files:
        raise ValueError("No valid file paths provided.")

    # Create temp folder on Desktop
    dest = os.path.expanduser(f"~/Desktop/TempFileView_{int(datetime.now().timestamp())}")
    os.makedirs(dest, exist_ok=True)

    def create_alias(target_path, alias_folder):
        script = f'''
        tell application "Finder"
            make alias file to POSIX file "{target_path}" at POSIX file "{alias_folder}"
        end tell
        '''
        try:
            subprocess.run(["osascript", "-e", script], check=True)
        except subprocess.CalledProcessError as e:
            raise RuntimeError(f"Failed to create alias for {target_path}: {e}")

    # Create aliases
    for file_path in files:
        create_alias(file_path, dest)

    # Open the alias folder in Finder
    try:
        subprocess.run(["open", dest], check=True)
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"Failed to open folder in Finder: {e}")

    return dest


# Example usage
if __name__ == "__main__":
    test_files = [
        "/Users/max/Downloads/TOUCHE-21-master/touche21-code/organization/email-composer.ipynb",
        "/Users/max/Downloads/sqlpad.k8s.yml",
        "/Users/max/cvsrepo/reviews-in-progress/ArgMining-ACL-25-review/09.pdf",
    ]
    try:
        folder = create_aliases(test_files)
        print(f"✅ Aliases created in: {folder}")
    except Exception as e:
        print(f"❌ Error: {e}")
