# Android TV ADB Remote

A lightweight collection of Python CLI scripts for controlling an Android TV / Google TV device over Android Debug Bridge (`adb`). Uses only the Python standard library.

## Prerequisites

- **Python 3.12+** (only standard library modules are used: `subprocess`, `re`, `urllib.parse`, `time`)
- **ADB (`adb`)** installed and available on your `PATH`
- **Android TV / Google TV** with **Developer Options → USB/Network Debugging** enabled

Connect to your TV over the network before running the scripts:

```bash
adb connect <TV_IP_ADDRESS>:5555
adb devices
```

## Project Structure

- [`controller.py`](controller.py) — Helper module containing `current_app()` to inspect the currently focused foreground TV app via `adb shell dumpsys activity activities`.
- [`tv_remote.py`](tv_remote.py) — Interactive CLI remote for D-pad navigation, media playback, volume control, and checking the foreground app.
- [`youtube_control.py`](youtube_control.py) — Interactive CLI controller specifically for the Android TV YouTube app (`com.google.android.youtube.tv`), supporting launching, searching, navigation, and playback controls.

## Usage

### General TV Remote (`tv_remote.py`)

```bash
python3 tv_remote.py
```

Available interactive commands:

| Command | Action |
| --- | --- |
| `up`, `down`, `left`, `right` | D-pad directional navigation |
| `ok`, `enter` | Select / D-pad center (`KEYCODE_DPAD_CENTER`) |
| `back` | Back (`KEYCODE_BACK`) |
| `home` | Home screen (`KEYCODE_HOME`) |
| `play` | Play / Pause (`KEYCODE_MEDIA_PLAY_PAUSE`) |
| `volume_up`, `volume_down`, `mute` | Volume step up/down and mute toggle |
| `volume_level` | Read current `streamVolume` via `dumpsys audio` |
| `set <0-100>` | Set media stream (`--stream 3`) volume (e.g. `set 30`) |
| `current_app` | Print the foreground app package name |
| `exit` | Quit the remote |

### YouTube TV Controller (`youtube_control.py`)

```bash
python3 youtube_control.py
```

Available interactive commands:

| Command | Action |
| --- | --- |
| `open` | Launch YouTube TV (`com.google.android.youtube.tv`) |
| `search <query>` | Open YouTube search results for `<query>` |
| `up`, `down`, `left`, `right` | D-pad directional navigation |
| `select`, `enter` | Select / D-pad center |
| `back` | Back |
| `play`, `pause` | Play / Pause |
| `next`, `previous` | Next / Previous video |
| `forward`, `rewind` | Fast forward / Rewind |
| `exit` | Quit the controller |
