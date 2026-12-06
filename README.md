# HomeOS Starter

A beginner-friendly starting point for HomeOS: a Python personal assistant that currently controls an Android TV using ADB.

## Project structure

```text
homeos_starter/
├── main.py
├── homeos/
│   ├── __init__.py
│   ├── adb.py
│   ├── tv.py
│   ├── youtube.py
│   └── cli.py
└── README.md
```

## 1. Requirements

- Python 3.10+
- Android Debug Bridge (`adb`)
- Android TV with ADB debugging enabled
- Laptop and TV on the same network

## 2. Connect your TV

```bash
adb connect 10.21.130.184:5555
adb devices
```

The TV should appear with the status `device`.

If you have more than one ADB device, set its ID before starting HomeOS:

```bash
export HOMEOS_TV_DEVICE=10.21.130.184:5555
```

## 3. Run HomeOS

From this folder:

```bash
python3 main.py
```

Main commands:

- `remote` — enter TV remote mode
- `youtube` — enter YouTube control mode
- `devices` — list ADB devices
- `current-app` — inspect the foreground app
- `help` — show commands
- `exit` — quit

Inside remote mode, try `up`, `down`, `left`, `right`, `select`, `home`, `back`, `volume_up`, `volume_down`, `mute`, and `play`.

Inside YouTube mode, try `open`, `search Malayalam songs`, `play`, `forward`, `rewind`, `next`, and `previous`.

## Learning notes

- `ADBClient` wraps the repeated subprocess/ADB work.
- `TVRemote` and `YouTubeController` receive an `ADBClient` object. This is composition.
- `HomeOSCLI` handles keyboard input; controllers do not run input loops.
- We are deliberately keeping this version small. We can introduce more SOLID abstractions when the project needs them.
