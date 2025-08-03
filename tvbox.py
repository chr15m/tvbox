#!/usr/bin/env python3

"Oldschool random TV show playback."

import argparse
import hashlib
import shutil
import sys
import time
from pathlib import Path


def check_dependencies():
    """Checks for required system dependencies."""
    dependencies = {"vlc": "vlc", "cec-client": "cec-utils"}
    missing_packages = []

    for cmd, package in dependencies.items():
        if not shutil.which(cmd):
            missing_packages.append(package)

    # remove duplicates
    missing_packages = sorted(list(set(missing_packages)))

    if missing_packages:
        print("Error: Missing required system dependencies.", file=sys.stderr)
        print("Please install them using your package manager.", file=sys.stderr)
        print(f"e.g., sudo apt install {' '.join(missing_packages)}", file=sys.stderr)
        sys.exit(1)


VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov"}


def get_media_files(media_dirs):
    """Recursively finds all video files in the given directories."""
    media_files = []
    for media_dir in media_dirs:
        if not media_dir.is_dir():
            print(f"Warning: Media directory not found: {media_dir}", file=sys.stderr)
            continue
        for path in media_dir.rglob("*"):
            if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS:
                media_files.append(path)
    return media_files


def sort_files_randomly(files):
    """Sorts files based on the hash of their path for a stable 'random' order."""
    return sorted(files, key=lambda p: hashlib.sha256(str(p).encode()).hexdigest())


def install():
    """Installs the script to run on desktop startup."""
    autostart_dir = Path.home() / ".config" / "autostart"
    autostart_dir.mkdir(parents=True, exist_ok=True)

    script_path = Path(__file__).resolve()
    desktop_file_path = autostart_dir / "tv-player.desktop"

    desktop_file_content = f"""[Desktop Entry]
Type=Application
Name=TV Player
Exec={sys.executable} {script_path} --serve
Comment=Autostart TV show player for Raspberry Pi
"""

    with open(desktop_file_path, "w", encoding="utf-8") as f:
        f.write(desktop_file_content)

    print(f"Successfully installed. Autostart file created at: {desktop_file_path}")
    print("The script will now run automatically the next time you log in.")


def serve():
    """Runs the main service loop."""
    media_dirs = [Path.home() / "Videos"]
    print(f"Scanning for media files in: {[str(d) for d in media_dirs]}")

    media_files = get_media_files(media_dirs)
    if not media_files:
        print("No media files found. Exiting.")
        return

    playlist = sort_files_randomly(media_files)

    print("Found media files (randomly sorted):")
    for f in playlist:
        print(f"  - {f}")

    print("\nStarting TV player service. Press Ctrl+C to stop.")
    try:
        while True:
            # Main loop will go here
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\nTV player service stopped.")


def main():
    """Parses arguments and runs the correct function."""
    check_dependencies()
    parser = argparse.ArgumentParser(
        description="A script to play TV shows on a Raspberry Pi."
    )
    parser.add_argument(
        '--install',
        action='store_true',
        help='Install the script to run at desktop startup.'
    )
    parser.add_argument(
        '--serve',
        action='store_true',
        help='Run the media server (intended for autostart).'
    )

    args = parser.parse_args()

    if args.init:
        install()
    elif args.serve:
        serve()
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
