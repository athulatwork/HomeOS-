
import re
import subprocess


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