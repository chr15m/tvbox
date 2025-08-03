#!/usr/bin/env python3

import argparse
import os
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

    with open(desktop_file_path, "w") as f:
        f.write(desktop_file_content)

    print(f"Successfully installed. Autostart file created at: {desktop_file_path}")
    print("The script will now run automatically the next time you log in.")


def serve():
    """Runs the main service loop."""
    print("TV player service started. This is a placeholder.")
    try:
        while True:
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
        '--init',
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
