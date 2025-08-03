#!/usr/bin/env python3

"Oldschool random TV show playback."

import argparse
import hashlib
import logging
import os
import queue
import random
import shutil
import sys
import time
from pathlib import Path
import subprocess
import threading

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(message)s",
    stream=sys.stdout,
)


def kill_existing_processes():
    """Kills any existing vlc or cec-client processes."""
    logging.info("Killing existing vlc and cec-client processes...")
    for p_name in ["vlc", "cec-client"]:
        try:
            subprocess.run(["pkill", "-f", p_name], check=False)
        except FileNotFoundError:
            logging.warning("pkill not found, skipping process cleanup.")
            return


def check_dependencies():
    """Checks for required system dependencies."""
    dependencies = {
        "vlc": "vlc",
        "cec-client": "cec-utils",
        "xdotool": "xdotool",
        "xdpyinfo": "x11-utils",
    }
    missing_packages = []

    for cmd, package in dependencies.items():
        if not shutil.which(cmd):
            missing_packages.append(package)

    # remove duplicates
    missing_packages = sorted(list(set(missing_packages)))

    if missing_packages:
        logging.error("Error: Missing required system dependencies.")
        logging.error("Please install them using your package manager.")
        logging.error("e.g., sudo apt install %s", ' '.join(missing_packages))
        sys.exit(1)


VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov"}


def get_media_files(media_dirs):
    """Recursively finds all video files in the given directories."""
    media_files = []
    for media_dir in media_dirs:
        if not media_dir.is_dir():
            logging.warning("Media directory not found: %s", media_dir)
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

    logging.info("Successfully installed. Autostart file created at: %s", desktop_file_path)
    logging.info("The script will now run automatically the next time you log in.")


CEC_STATE = {
    "our_physical_addr": None,
    "is_active_source": None,
    "tv_power_status": "on",  # Assume TV is on initially
}
VLC_STATE = {
    "playback": "stopped",
    "playlist_index": 0,
}  # stopped, playing, user_paused, system_paused
CEC_EVENTS = queue.Queue()


def _update_cec_state(key, value):
    """Updates CEC state and prints a message if it changed."""
    if CEC_STATE.get(key) != value:
        logging.info("CEC state change: %s = %s", key, value)
        CEC_STATE[key] = value


def cec_listener(cec_stdout):
    """Listens for CEC events from cec-client and updates the global state."""
    last_button = None
    for line in iter(cec_stdout.readline, ""):
        line = line.strip().lower()
        if not line:
            continue
        logging.info("CEC event: %s", line)

        if "physical address changed" in line and " to " in line:
            try:
                addr = line.split(" to ")[-1].split(" ")[0]
                _update_cec_state("our_physical_addr", addr)
            except IndexError:
                pass  # Ignore malformed lines

        elif "key pressed:" in line:
            try:
                button = line.split("key pressed: ")[1].split(" (")[0].strip()
                if button != last_button:
                    CEC_EVENTS.put(button)
                    last_button = button
            except IndexError:
                pass  # Ignore malformed lines

        elif "key released:" in line:
            last_button = None

        elif "source activated" in line and "playback" in line:
            _update_cec_state("is_active_source", True)
        elif "source deactivated" in line and "playback" in line:
            _update_cec_state("is_active_source", False)
        elif "making tv" in line and "the active source" in line:
            _update_cec_state("is_active_source", False)
        elif "power status changed" in line and "to 'standby'" in line:
            _update_cec_state("tv_power_status", "standby")
        elif "power status changed" in line and "to 'on'" in line:
            _update_cec_state("tv_power_status", "on")

        # This is a bit more specific and reliable
        if CEC_STATE["our_physical_addr"]:
            path_str = (
                "sets stream path to physical address "
                f"{CEC_STATE['our_physical_addr']}"
            )
            if path_str in line:
                _update_cec_state("is_active_source", True)


def vlc_listener(vlc_stdout):
    """Listens for VLC events and logs them."""
    for line in iter(vlc_stdout.readline, ""):
        line = line.strip()
        if line:
            logging.info("VLC: %s", line)


def get_screen_resolution():
    """Gets screen resolution using xdpyinfo."""
    try:
        env = os.environ.copy()
        env["DISPLAY"] = ":0"
        result = subprocess.run(
            ["xdpyinfo"], env=env, check=True, capture_output=True, text=True
        )
        for line in result.stdout.splitlines():
            if "dimensions:" in line.strip():
                return line.strip().split()[1]  # e.g., 1920x1080
    except (subprocess.CalledProcessError, FileNotFoundError, IndexError):
        logging.warning("Could not get screen resolution. Falling back to 1920x1080.")
    return "1920x1080"


def show_vlc_osd():
    """Briefly shows the VLC OSD by moving the mouse to the center of the screen."""
    logging.info("Showing VLC OSD by moving mouse.")
    try:
        resolution = get_screen_resolution()
        width, height = map(int, resolution.split("x"))
        center_x, center_y = width // 2, height // 2
        rand_x = center_x + random.randint(-50, 50)
        rand_y = center_y + random.randint(-50, 50)

        env = os.environ.copy()
        env["DISPLAY"] = ":0"
        subprocess.run(
            ["xdotool", "mousemove", str(rand_x), str(rand_y)],
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, ValueError) as e:
        logging.warning("Could not show VLC OSD using xdotool: %s", e)


def handle_button_press(button, vlc_proc, playlist):
    """Sends a command to VLC based on the button pressed."""
    logging.info("Handling button press: %s", button)
    command = None
    if button in ("right", "fast forward"):
        show_vlc_osd()
        command = "seek +10\n"
    elif button in ("left", "rewind"):
        show_vlc_osd()
        command = "seek -10\n"
    elif button in ("down", "channel down"):
        command = "next\nplay\n"
        VLC_STATE["playback"] = "playing"
        VLC_STATE["playlist_index"] = (VLC_STATE["playlist_index"] + 1) % len(playlist)
        logging.info(
            "Playing next media: %s", playlist[VLC_STATE["playlist_index"]].name
        )
    elif button in ("up", "channel up"):
        command = "prev\nplay\n"
        VLC_STATE["playback"] = "playing"
        VLC_STATE["playlist_index"] = (
            VLC_STATE["playlist_index"] - 1 + len(playlist)
        ) % len(playlist)
        logging.info(
            "Playing previous media: %s",
            playlist[VLC_STATE["playlist_index"]].name,
        )
    elif button in ("select", "ok"):
        if VLC_STATE["playback"] == "playing":
            VLC_STATE["playback"] = "user_paused"
            command = "pause\n"
        elif VLC_STATE["playback"] == "user_paused":
            VLC_STATE["playback"] = "playing"
            command = "play\n"

    if command:
        logging.info("Sending VLC command: %s", command.strip())
        vlc_proc.stdin.write(command)
        vlc_proc.stdin.flush()


def serve():
    """Runs the main service loop."""
    kill_existing_processes()
    media_dirs = [Path.home() / "Videos"]
    logging.info("Scanning for media files in: %s", [str(d) for d in media_dirs])

    media_files = get_media_files(media_dirs)
    if not media_files:
        logging.info("No media files found. Exiting.")
        return

    playlist = sort_files_randomly(media_files)

    logging.info("Found media files (randomly sorted):")
    for f in playlist:
        logging.info("  - %s", f)

    logging.info("Starting TV player service. Press Ctrl+C to stop.")

    cec_proc = None
    vlc_proc = None
    try:
        cec_proc = subprocess.Popen(  # pylint: disable=consider-using-with
            ["cec-client", "-o", "tvbox", "-t", "p"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,  # Line buffered
        )
        cec_thread = threading.Thread(
            target=cec_listener, args=(cec_proc.stdout,), daemon=True
        )
        cec_thread.start()
        vlc_command = [
            "vlc",
            # "--verbose=1",
            "--fullscreen",
            "--no-video-title-show",
            "--loop",
            "--extraintf",
            "rc",
            "--autoscale",
            "--osd",
        ] + [str(p) for p in playlist]

        vlc_env = os.environ.copy()
        vlc_env["DISPLAY"] = ":0"
        logging.info("Starting VLC with command: %s", " ".join(vlc_command))
        vlc_proc = subprocess.Popen(  # pylint: disable=consider-using-with
            vlc_command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=vlc_env,
        )
        vlc_thread = threading.Thread(
            target=vlc_listener, args=(vlc_proc.stdout,), daemon=True
        )
        vlc_thread.start()

        VLC_STATE["playback"] = "playing"
        VLC_STATE["playlist_index"] = 0
        was_active = True
        while True:
            if CEC_STATE["is_active_source"] is None:
                time.sleep(0.2)
                continue

            is_active = (
                CEC_STATE["is_active_source"]
                and CEC_STATE["tv_power_status"] == "on"
            )

            if is_active and not was_active:
                if VLC_STATE["playback"] == "system_paused":
                    logging.info("TV became active, resuming playback.")
                    vlc_proc.stdin.write("pause\n")
                    vlc_proc.stdin.flush()
                    VLC_STATE["playback"] = "playing"
            elif not is_active and was_active:
                if VLC_STATE["playback"] == "playing":
                    logging.info("TV became inactive, pausing playback.")
                    vlc_proc.stdin.write("pause\n")
                    vlc_proc.stdin.flush()
                    VLC_STATE["playback"] = "system_paused"

            was_active = is_active

            while not CEC_EVENTS.empty():
                button = CEC_EVENTS.get()
                if is_active:
                    handle_button_press(button, vlc_proc, playlist)

            time.sleep(0.2)

    except KeyboardInterrupt:
        logging.info("TV player service stopped by user.")
    finally:
        if vlc_proc:
            logging.info("Terminating VLC process.")
            vlc_proc.terminate()
            vlc_proc.wait()
            logging.info("VLC process terminated.")
        if cec_proc:
            logging.info("Terminating cec-client process.")
            cec_proc.terminate()
            cec_proc.wait()
            logging.info("cec-client process terminated.")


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

    if args.install:
        install()
    elif args.serve:
        serve()
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
