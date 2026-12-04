
import subprocess
import re
from controller import current_app

def set_volume(level):
    try:
        level = max(0, min(100, int(level)))

        result = subprocess.run(
            [
                "adb", "shell", "cmd", "media_session",
                "volume", "--stream", "3", "--set", str(level)
            ],
            capture_output=True,
            text=True
        )

        if result.returncode == 0:
            print(f"Volume set to {level}%")
        else:
            print("Unable to set volume:", result.stderr)

    except ValueError:
        print("Enter a valid number between 0 and 100")


def volume_level():
    result = subprocess.run(
        ["adb", "shell", "dumpsys", "audio"],
        capture_output=True,
        text=True
    )

    match = re.search(r"streamVolume:(\d+)", result.stdout)

    if match:
        print(f"Current TV volume: {match.group(1)}%")
    else:
        print("Unable to read volume")


def volume_up():
    press("KEYCODE_VOLUME_UP")


def volume_down():
    press("KEYCODE_VOLUME_DOWN")


def mute():
    press("KEYCODE_VOLUME_MUTE")




def press(key):
    subprocess.run([
        "adb", "shell", "input", "keyevent", key
    ])


def up():
    press("KEYCODE_DPAD_UP")


def down():
    press("KEYCODE_DPAD_DOWN")


def left():
    press("KEYCODE_DPAD_LEFT")


def right():
    press("KEYCODE_DPAD_RIGHT")


def enter():
    press("KEYCODE_DPAD_CENTER")


def back():
    press("KEYCODE_BACK")


def home():
    press("KEYCODE_HOME")


def play_pause():
    press("KEYCODE_MEDIA_PLAY_PAUSE")



actions = {
    "up": up,
    "down": down,
    "left": left,
    "right": right,
    "enter": enter,
    "ok": enter,
    "back": back,
    "play": play_pause,
    "home": home,
    "volume_up": volume_up,
    "volume_down": volume_down,
    "mute": mute,
    "volume_level": volume_level,
    "current_app": current_app
}


while True:

    command = input(
        "\nTV Remote (up/down/left/right/ok/back/play/home/"
        "volume_up/volume_down/mute/volume_level/set 30/exit): "
    )

    command = command.lower().strip()

    if command == "exit":
        print("TV Remote stopped.")
        break

    elif command.startswith("set "):
        parts = command.split()

        if len(parts) == 2:
            set_volume(parts[1])
        else:
            print("Usage: set 30")

    else:
        action = actions.get(command)

        if action:
            action()
        else:
            print("Unknown command")

