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


class RestartScriptException(Exception):
    """Custom exception to signal a script restart."""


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
        "amixer": "alsa-utils",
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


def _parse_cec_address(line):
    """Parse a physical address change from a CEC event line."""
    if "physical address changed" in line and " to " in line:
        try:
            addr = line.split(" to ")[-1].split(" ")[0]
            _update_cec_state("our_physical_addr", addr)
        except IndexError:
            pass
        return True
    return False


def _parse_cec_power(line):
    """Parse a power status change from a CEC event line."""
    if "power status changed" in line:
        if "to 'standby'" in line:
            _update_cec_state("tv_power_status", "standby")
        elif "to 'on'" in line:
            _update_cec_state("tv_power_status", "on")
        return True
    return False


def _parse_cec_source(line):
    """Parse a source change from a CEC event line."""
    is_active = ("source activated" in line and "playback" in line) or (
        CEC_STATE["our_physical_addr"]
        and f"sets stream path to physical address {CEC_STATE['our_physical_addr']}"
        in line
    )
    is_inactive = ("source deactivated" in line and "playback" in line) or (
        "making tv" in line and "the active source" in line
    )

    if is_active:
        _update_cec_state("is_active_source", True)
        return True
    if is_inactive:
        _update_cec_state("is_active_source", False)
        return True
    return False


def cec_listener(cec_stdout):
    """Listens for CEC events from cec-client and updates the global state."""
    last_button = None
    for line in iter(cec_stdout.readline, ""):
        line = line.strip().lower()
        if not line:
            continue
        logging.info("CEC event: %s", line)

        if "key pressed:" in line:
            try:
                button = line.split("key pressed: ")[1].split(" (")[0].strip()
                if button != last_button:
                    CEC_EVENTS.put(button)
                    last_button = button
            except IndexError:
                pass
        elif "key released:" in line:
            last_button = None
        elif _parse_cec_address(line):
            pass
        elif _parse_cec_power(line):
            pass
        elif _parse_cec_source(line):
            pass


def vlc_listener(vlc_stdout):
    """Listens for VLC events and logs them."""
    for line in iter(vlc_stdout.readline, ""):
        line = line.strip()
        if line:
            logging.info("VLC: %s", line)


def show_vlc_osd():
    """Briefly shows the VLC OSD by moving the mouse to a random position."""
    logging.info("Showing VLC OSD by moving mouse.")
    try:
        # Move mouse to a random position in a 100x100 box near the top-left
        rand_x = random.randint(50, 150)
        rand_y = random.randint(50, 150)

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


def _keep_osd_alive_worker():
    """Waits and moves the mouse to keep the OSD visible."""
    for i in range(3):
        show_vlc_osd()
        if i < 2:  # Don't sleep after the last move
            time.sleep(0.9)


def handle_button_press(button, vlc_proc, playlist):
    """Sends a command to VLC based on the button pressed."""
    logging.info("Handling button press: %s", button)
    command = None
    if button in ("right", "fast forward"):
        threading.Thread(target=_keep_osd_alive_worker, daemon=True).start()
        command = "seek +10\n"
    elif button in ("left", "rewind"):
        threading.Thread(target=_keep_osd_alive_worker, daemon=True).start()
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
        threading.Thread(target=_keep_osd_alive_worker, daemon=True).start()
        if VLC_STATE["playback"] == "playing":
            VLC_STATE["playback"] = "user_paused"
            command = "pause\n"
        elif VLC_STATE["playback"] == "user_paused":
            VLC_STATE["playback"] = "playing"
            command = "play\n"
    elif button == "exit":
        raise RestartScriptException()

    if command:
        logging.info("Sending VLC command: %s", command.strip())
        vlc_proc.stdin.write(command)
        vlc_proc.stdin.flush()


def _start_cec_client():
    """Starts the cec-client process and its listener thread."""
    logging.info("Starting cec-client...")
    proc = subprocess.Popen(  # pylint: disable=consider-using-with
        ["cec-client", "-o", "tvbox", "-t", "p"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    thread = threading.Thread(target=cec_listener, args=(proc.stdout,), daemon=True)
    thread.start()
    return proc


def _start_vlc(playlist):
    """Starts the VLC process and its listener thread."""
    logging.info("Starting VLC...")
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
    proc = subprocess.Popen(  # pylint: disable=consider-using-with
        vlc_command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=vlc_env,
    )
    thread = threading.Thread(target=vlc_listener, args=(proc.stdout,), daemon=True)
    thread.start()
    VLC_STATE["playback"] = "playing"
    VLC_STATE["playlist_index"] = 0
    return proc


def _handle_source_change(vlc_proc, is_active, was_active):
    """Handle TV source changing between active and inactive."""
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
    return is_active


def _handle_cec_queue(vlc_proc, playlist, is_active):
    """Process all pending CEC events from the queue."""
    while not CEC_EVENTS.empty():
        button = CEC_EVENTS.get()
        if is_active:
            handle_button_press(button, vlc_proc, playlist)


def _service_loop(vlc_proc, playlist):
    """The main service loop that monitors for events."""
    was_active = True
    while True:
        if CEC_STATE["is_active_source"] is None:
            time.sleep(0.2)
            continue

        is_active = (
            CEC_STATE["is_active_source"]
            and CEC_STATE["tv_power_status"] == "on"
        )

        was_active = _handle_source_change(vlc_proc, is_active, was_active)
        _handle_cec_queue(vlc_proc, playlist, is_active)

        time.sleep(0.2)


def get_hdmi_card_number():
    """Finds the sound card number for an HDMI device."""
    try:
        with open("/proc/asound/cards", "r", encoding="utf-8") as f:
            for line in f:
                if "hdmi" in line.lower():
                    card_num = line.strip().split()[0]
                    logging.info("Found HDMI audio on card %s.", card_num)
                    return card_num
    except FileNotFoundError:
        logging.warning("/proc/asound/cards not found. Cannot find HDMI card.")
    except IndexError:
        logging.warning("Could not parse /proc/asound/cards. Cannot find HDMI card.")
    return None


def set_hdmi_audio():
    """Sets the audio output to HDMI."""
    logging.info("Setting audio output to HDMI.")
    card = get_hdmi_card_number()
    if not card:
        logging.warning("No HDMI card found. Skipping audio setup.")
        return

    try:
        subprocess.run(
            ["amixer", "-c", card, "cset", "numid=3", "2"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        logging.info("Successfully set audio to HDMI on card %s.", card)
    except (subprocess.CalledProcessError, FileNotFoundError):
        logging.warning("Could not set audio output to HDMI using amixer.")


def serve():
    """Runs the main service loop."""
    kill_existing_processes()
    set_hdmi_audio()
    media_dirs = [Path.home() / "Videos"]
    logging.info("Scanning for media files in: %s", [str(d) for d in media_dirs])

    playlist = get_media_files(media_dirs)
    if not playlist:
        logging.info("No media files found. Exiting.")
        return

    playlist = sort_files_randomly(playlist)

    logging.info("Found media files (randomly sorted):")
    for f in playlist:
        logging.info("  - %s", f)

    logging.info("Starting TV player service. Press Ctrl+C to stop.")

    cec_proc = None
    vlc_proc = None
    should_restart = False
    try:
        cec_proc = _start_cec_client()
        vlc_proc = _start_vlc(playlist)
        _service_loop(vlc_proc, playlist)
    except KeyboardInterrupt:
        logging.info("TV player service stopped by user.")
    except RestartScriptException:
        logging.info("Restarting script on user request (exit button).")
        should_restart = True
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

    if should_restart:
        time.sleep(1)  # A small delay before restarting
        os.execv(sys.executable, [sys.executable] + sys.argv)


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
