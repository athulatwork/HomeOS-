import adb 
import subprocess

PACKAGE = "com.google.android.youtube.tv"




# Check TV connection
def check_connection():
    result = subprocess.run(
        ["adb", "devices"],
        capture_output=True,
        text=True
    )

    devices = [
        line for line in result.stdout.splitlines()
        if "\tdevice" in line
    ]

    return devices


# Get currently running application
def get_current_app():
    result = adb.adb([
        "dumpsys", "activity", "activities"
    ])

    for line in result.stdout.splitlines():
        if "mResumedActivity" in line:
            return line.strip()

    return "Unable to identify current application"


# List installed applications
def list_apps():
    result = adb.adb([
        "pm", "list", "packages", "-3"
    ])

    apps = []

    for line in result.stdout.splitlines():
        if line.startswith("package:"):
            apps.append(line.replace("package:", "").strip())

    return apps


# Launch an application
def launch_app(package):
    print(f"Launching {package}...")

    result = adb.adb([
        "monkey", "-p", package, "1"
    ])

    print(result.stdout)


# Main inspector
def inspect_tv():

    print("\n========== HOMEOS TV INSPECTOR ==========")

    devices = check_connection()

    if not devices:
        print("TV Status: DISCONNECTED")
        return

    print("TV Status: CONNECTED")

    print("\nConnected Devices:")

    for device in devices:
        print(device)

    print("\nCurrently Running Application:")
    print(get_current_app())

    print("\nInstalled Third-party Applications:")

    apps = list_apps()

    for index, app in enumerate(apps, 1):
        print(f"{index}. {app}")

    print("\n=========================================")


if __name__ == "__main__":
    inspect_tv()