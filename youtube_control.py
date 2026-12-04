import subprocess
import urllib.parse
import time

PACKAGE = "com.google.android.youtube.tv"


def adb(command):
    return subprocess.run(
        ["adb", "shell"] + command,
        capture_output=True,
        text=True
    )


# Open YouTube
def open_youtube():
    print("Opening YouTube...")

    result = adb([
        "monkey", "-p", PACKAGE, "1"
    ])

    print(result.stdout)


# Search YouTube
def search_youtube(query):
    if not query.strip():
        print("Enter a search query.")
        return

    encoded_query = urllib.parse.quote_plus(query)

    url = (
        "https://www.youtube.com/results?search_query="
        + encoded_query
    )

    print(f"Searching YouTube: {query}")

    result = adb([
        "am", "start",
        "-a", "android.intent.action.VIEW",
        "-d", url,
        "-p", PACKAGE
    ])

    print(result.stdout)

    time.sleep(3)


# Navigation
def press(key):
    adb(["input", "keyevent", key])

# Smart Seeking

def seek(direction, presses=2):
    keys = {
        "forward": "KEYCODE_MEDIA_FAST_FORWARD",
        "backward": "KEYCODE_MEDIA_REWIND"
    }

    if direction not in keys:
        raise ValueError("Invalid seek direction")

    print(f"Seeking {direction}...")

    for i in range(presses):
        press(keys[direction])
        time.sleep(0.3)

    # Confirm seek and resume playback
    press("KEYCODE_ENTER")

    print("Seek completed.")


def forward_10():
    seek("forward", presses=2)


def rewind_10():
    seek("backward", presses=2)
def up():
    press("KEYCODE_DPAD_UP")
  

def down():
    press("KEYCODE_DPAD_DOWN")


def left():
    press("KEYCODE_DPAD_LEFT")


def right():
    press("KEYCODE_DPAD_RIGHT")


def select():
    press("KEYCODE_DPAD_CENTER")


def back():
    press("KEYCODE_BACK")


# Playback
def play_pause():
    press("KEYCODE_MEDIA_PLAY_PAUSE")


def next_video():
    press("KEYCODE_MEDIA_NEXT")

"""#def forward_10():
    press("KEYCODE_MEDIA_FAST_FORWARD")
    press("KEYCODE_MEDIA_FAST_FORWARD")
    time.sleep(0.3)
    press("KEYCODE_ENTER")
   """ 

"""
#def rewind_10():
    press("KEYCODE_MEDIA_REWIND")
    press("KEYCODE_MEDIA_REWIND")
    time.sleep(0.3)
    press("KEYCODE_ENTER")
"""
def previous_video():
    press("KEYCODE_MEDIA_PREVIOUS")

# Main Controller
actions = {
    "open": open_youtube,
    "up": up,
    "down": down,
    "left": left,
    "right": right,
    "select": select,
    "enter": select,
    "back": back,
    "play": play_pause,
    "pause": play_pause,
    "next": next_video,
    "previous": previous_video,
    "forward": forward_10,
    "rewind": rewind_10,
}


while True:

    command = input(
        "\nYouTube (open/search <query>/up/down/left/right/"
        "select/play/next/previous/back/exit): "
    ).strip()

    if command.lower() == "exit":
        print("YouTube controller stopped.")
        break

    elif command.lower().startswith("search "):
        query = command[7:].strip()
        search_youtube(query)

    else:
        action = actions.get(command.lower())

        if action:
            action()
        else:
            print("Unknown command.")
