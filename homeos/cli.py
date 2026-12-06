class HomeOSCLI:
    """Simple text interface. It accepts commands and calls the right class."""

    def __init__(self, adb, tv, youtube):
        self.adb = adb
        self.tv = tv
        self.youtube = youtube

    def show_help(self):
        print("""
HomeOS commands:
  remote                 Start TV remote controls
  youtube                Start YouTube controls
  devices                Show ADB-connected devices
  current-app            Show the foreground TV app
  help                   Show this help
  exit                   Quit HomeOS
""")

    def current_app(self):
        output = self.adb.shell("dumpsys", "activity", "activities")
        for line in output.splitlines():
            if "mResumedActivity" in line:
                print(line.strip())
                return
        print("Could not identify the current app.")

    def remote_menu(self):
        actions = {
            "up": self.tv.up,
            "down": self.tv.down,
            "left": self.tv.left,
            "right": self.tv.right,
            "select": self.tv.select,
            "back": self.tv.back,
            "home": self.tv.home,
            "volume_up": self.tv.volume_up,
            "volume_down": self.tv.volume_down,
            "mute": self.tv.mute,
            "play": self.tv.play_pause,
            #"current_volume":self.tv.volume_level,
            
        }
          
        print("TV remote started. Type 'help' or 'exit'.")
        while True:
            
            command = input("TV> ").strip().lower()
            if command.startswith("volume "):
             level = int(command.split()[1])
             self.tv.set_volume(level)
             print(f"Volume set to {level}")
             continue
            if command == "volume":
              self.tv.get_volume()
              continue
            if command == "exit":
                break
            if command == "help":
                print(", ".join(actions.keys()))
            elif command in actions:
                try:
                    actions[command]()
                    print("OK")
                except (RuntimeError, OSError) as error:
                    print(f"Error: {error}")
            else:
                print("Unknown command. Type 'help'.")

    def youtube_menu(self):
        actions = {
            "open": self.youtube.open,
            "play": self.youtube.play_pause,
            "next": self.youtube.next_video,
            "previous": self.youtube.previous_video,
            "forward": self.youtube.forward_10_seconds,
            "rewind": self.youtube.rewind_10_seconds,
        }
        print("YouTube controls started. Type 'help' or 'exit'.")
        while True:
            command = input("YouTube> ").strip()
            lowered = command.lower()

            if lowered == "exit":
                break
            if lowered == "help":
                print("Commands: open, search <words>, play, next, previous, forward, rewind, exit")
            elif lowered.startswith("search "):
                try:
                    self.youtube.search(command[7:].strip())
                    print("Search opened.")
                except (RuntimeError, ValueError, OSError) as error:
                    print(f"Error: {error}")
            elif lowered in actions:
                try:
                    actions[lowered]()
                    print("OK")
                except (RuntimeError, OSError) as error:
                    print(f"Error: {error}")
            else:
                print("Unknown command. Type 'help'.")

    def run(self):
        self.show_help()
        while True:
            command = input("HomeOS> ").strip().lower()

            if command == "exit":
                print("HomeOS stopped.")
                break
            elif command == "help":
                self.show_help()
            elif command == "remote":
                self.remote_menu()
            elif command == "youtube":
                self.youtube_menu()
            elif command == "devices":
                try:
                    print(self.adb.get_devices())
                except (RuntimeError, OSError) as error:
                    print(f"Error: {error}")
            elif command == "current-app":
                try:
                    self.current_app()
                except (RuntimeError, OSError) as error:
                    print(f"Error: {error}")
            elif command:
                print("Unknown command. Type 'help'.")
