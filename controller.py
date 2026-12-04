import re
import subprocess
def current_app():
    result = subprocess.run(
        ["adb", "shell", "dumpsys", "activity", "activities"],
        capture_output=True,
        text=True
    )



    match = re.search(r"mResumedActivity:.*?\s([a-zA-Z0-9._]+)/", result.stdout)

    if match:
        print("Current TV app:", match.group(1))
    else:
        print("Unable to identify foreground app")
