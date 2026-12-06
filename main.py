import os

from homeos.adb import ADBClient
from homeos.tv import TVRemote
from homeos.youtube import YouTubeController
from homeos.cli import HomeOSCLI


def main():
    # Set HOMEOS_TV_DEVICE if you have more than one Android device.
    device_id = os.getenv("HOMEOS_TV_DEVICE")
    adb = ADBClient(device_id=device_id)

    tv = TVRemote(adb)
    youtube = YouTubeController(adb)

    app = HomeOSCLI(adb, tv, youtube)
    app.run()


if __name__ == "__main__":
    main()
