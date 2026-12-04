import subprocess

def adb(command):
    return subprocess.run(
        ["adb", "shell"] + command,
        capture_output=True,
        text=True
    )