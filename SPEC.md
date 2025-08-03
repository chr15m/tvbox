We're building a raspberry pi machine to play old TV shows using local files.

We're currently in the r&d phase.

# Demo code

Here's some demo code that is correctly detecting when the pi is being displayed.

```
$ our_physical_addr=""

cec-client -o "tvbox" -t p | while read line; do
    # Capture our physical address when it's announced
    if [[ "$line" == *"physical address changed"* ]] && [[ "$line" == *"to"* ]]; then
        our_physical_addr=$(echo "$line" | grep -o 'to [0-9a-f][0-9a-f][0-9a-f][0-9a-f]' | cut -d' ' -f2)
        echo "$(date): Our physical address is $our_physical_addr"
    fi
    
    case "$line" in
        *"key pressed:"*)
            button=$(echo "$line" | sed 's/.*key pressed: \([^(]*\).*/\1/' | xargs)
            echo "$(date): Button pressed: $button"
            ;;
        *"key released:"*)
            button=$(echo "$line" | sed 's/.*key released: \([^(]*\).*/\1/' | xargs)
            echo "$(date): Button released: $button"
            ;;
        *"source activated:"*"Playback"*)
            echo "$(date): Device is now the active input"
            ;;
        *"source deactivated:"*"Playback"*)
            echo "$(date): Device is no longer the active input"
            ;;
        *"sets stream path to physical address $our_physical_addr"*)
            echo "$(date): TV switching to our input"
            ;;
        *"making TV"*"the active source"*)
            echo "$(date): TV switched to internal input (user no longer viewing our content)"
            ;;
        *"power status changed"*"to 'standby'"*)
            echo "$(date): TV entered standby mode (turned off)"
            ;;
        *"power status changed"*"to 'off'"*)
            echo "$(date): TV turned off"
            ;;
        *"STANDBY"*)
            echo "$(date): Standby command received (TV or device going to sleep)"
            ;;
        *">> 01:36"*|*">> 0f:36"*)
            echo "$(date): Standby command detected in traffic"
            ;;
        *"device status changed into 'not present'"*)
            echo "$(date): Device disconnected or TV turned off"
            ;;
doneesac    ;;ho "$(date): CEC connection lost")

Sun  3 Aug 13:26:55 AWST 2025: Our physical address is 3000
Sun  3 Aug 13:26:56 AWST 2025: TV switched to internal input (user no longer viewing our content)
Sun  3 Aug 13:27:00 AWST 2025: Standby command detected in traffic
Sun  3 Aug 13:27:00 AWST 2025: TV entered standby mode (turned off)
Sun  3 Aug 13:27:12 AWST 2025: Button pressed: power on
Sun  3 Aug 13:27:12 AWST 2025: Button pressed: power on
Sun  3 Aug 13:27:12 AWST 2025: Device is now the active input
Sun  3 Aug 13:27:14 AWST 2025: TV switching to our input
Sun  3 Aug 13:27:14 AWST 2025: Device is now the active input
Sun  3 Aug 13:27:14 AWST 2025: Device is now the active input
Sun  3 Aug 13:27:17 AWST 2025: TV switched to internal input (user no longer viewing our content)
Sun  3 Aug 13:27:17 AWST 2025: Device is no longer the active input
Sun  3 Aug 13:27:24 AWST 2025: TV switching to our input
Sun  3 Aug 13:27:24 AWST 2025: Device is now the active input
Sun  3 Aug 13:27:24 AWST 2025: Device is now the active input
Sun  3 Aug 13:27:28 AWST 2025: Standby command detected in traffic
Sun  3 Aug 13:27:28 AWST 2025: TV entered standby mode (turned off)
Sun  3 Aug 13:27:33 AWST 2025: Button pressed: power on
Sun  3 Aug 13:27:33 AWST 2025: Button pressed: power on
Sun  3 Aug 13:27:33 AWST 2025: Device is now the active input
Sun  3 Aug 13:27:34 AWST 2025: Button released: power on
Sun  3 Aug 13:27:39 AWST 2025: TV switched to internal input (user no longer viewing our content)
Sun  3 Aug 13:27:39 AWST 2025: Device is no longer the active input
```

# Specification

What we ultimately want:

- [x] A small shell or Python script.
- [x] Configured to run at boot as the `pi` user when X is started or @reboot in cron.
- [x] Check dependencies and warn user if not installed.
- [x] Reads pre-configured media dirs and gets a list of all media (mp4, mkv, etc.) files recursively.
- [x] Listens for CEC events to detect TV power and input source changes.
- [x] The script should use VLC for fullscreen playback of shows.
- [x] When the pi gets focus from the TV then it should pick a random show and play it.
- [x] If the pi loses focus it should pause the playback.
- [x] If the user clicks 'forward' or 'backward' on the remote it should instruct vlc to jump 10s in the right direction.
- [x] If they press up/down it should jump to the next/previous random show.
- [x] If they press 'ok'/select it should pause.
- [ ] Update the playlist if the folders are modified with a new listing.
- [ ] Store and load the playback position (file hash) in ~/.tvbox.json between runs.
- [ ] If either of the subprocesses die, exit the script.
- [ ] Ensure desktop autostart will restart the script after a delay of 10s.
- [ ] At startup check if we have focus already and start playing.
- [ ] If there is a tvbox instance already running when we do --serve, kill it.
- [ ] Make the 'exit' button shut the script down and restart itself.
