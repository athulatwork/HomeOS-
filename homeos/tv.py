import re


class TVRemote:
    """Basic remote controls for an Android TV."""

    _PLAYBACK_STATES = {
        0: "none",
        1: "stopped",
        2: "paused",
        3: "playing",
        4: "fast_forwarding",
        5: "rewinding",
        6: "buffering",
        7: "error",
    }
    _PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

    def __init__(self, adb):
        self.adb = adb

    @staticmethod
    def _parse_volume_fields(lines):
        parsed = {}
        for raw_line in lines:
            line = raw_line.strip()
            if line.startswith("Muted:"):
                parsed["muted"] = line.split(":", 1)[1].strip().lower() == "true"
            elif line.startswith("Min:"):
                parsed["minimum"] = int(line.split(":", 1)[1].strip())
            elif line.startswith("Max:"):
                parsed["maximum"] = int(line.split(":", 1)[1].strip())
            elif line.startswith("streamVolume:"):
                parsed["current"] = int(line.split(":", 1)[1].strip())
        return parsed

    def get_volume(self):
        output = self.adb.shell("dumpsys", "audio")
        lines = output.splitlines()

        # Prefer STREAM_MUSIC (stream 3) when dumpsys audio lists multiple streams.
        music_lines = []
        in_music_stream = False
        for raw_line in lines:
            stripped = raw_line.strip()
            if stripped.startswith("- STREAM_"):
                if in_music_stream:
                    break
                in_music_stream = "STREAM_MUSIC" in stripped
                continue
            if in_music_stream:
                music_lines.append(raw_line)

        required_keys = ("current", "minimum", "maximum", "muted")
        parsed = self._parse_volume_fields(music_lines) if music_lines else {}
        if not all(key in parsed for key in required_keys):
            parsed = self._parse_volume_fields(lines)

        missing = [key for key in required_keys if key not in parsed]
        if missing:
            raise RuntimeError(
                f"Could not parse TV volume fields from dumpsys audio: {', '.join(missing)}"
            )

        return {
            "current": parsed["current"],
            "minimum": parsed["minimum"],
            "maximum": parsed["maximum"],
            "muted": parsed["muted"],
        }

    def press(self, key):
        self.adb.shell("input", "keyevent", key)

    def set_volume(self, level):
        if isinstance(level, bool):
            raise ValueError("Volume must be an integer between 0 and 100")

        level = int(level)

        if not 0 <= level <= 100:
            raise ValueError("Volume must be between 0 and 100")

        self.adb.shell(
            "cmd", "media_session",
            "volume", "--stream", "3",
            "--set", str(level),
        )

        return f"Volume set to {level}%"
    def up(self):
        self.press("KEYCODE_DPAD_UP")

    def down(self):
        self.press("KEYCODE_DPAD_DOWN")

    def left(self):
        self.press("KEYCODE_DPAD_LEFT")

    def right(self):
        self.press("KEYCODE_DPAD_RIGHT")

    def select(self):
        self.press("KEYCODE_DPAD_CENTER")

    def back(self):
        self.press("KEYCODE_BACK")

    def home(self):
        self.press("KEYCODE_HOME")

    def volume_up(self):
        self.press("KEYCODE_VOLUME_UP")

    def volume_down(self):
        self.press("KEYCODE_VOLUME_DOWN")

    def mute(self):
        self.press("KEYCODE_VOLUME_MUTE")

    def play_pause(self):
        self.press("KEYCODE_MEDIA_PLAY_PAUSE")

    def get_foreground_app(self):
        """Return the foreground activity/package name on the TV if available."""
        output = self.adb.shell("dumpsys", "activity", "activities")
        for line in output.splitlines():
            if "mResumedActivity" in line:
                match = re.search(r"([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)+)/\S+", line)
                if match:
                    return match.group(1)
                return line.strip()
        return None

    def get_now_playing(self):
        """Return active media session state, title, and foreground app."""
        session_output = self.adb.shell("dumpsys", "media_session")
        foreground_app = self.get_foreground_app()

        sessions = []
        current = None
        in_stack = False
        for raw_line in session_output.splitlines():
            stripped = raw_line.strip()
            if stripped.startswith("Sessions Stack"):
                in_stack = True
                continue
            if not in_stack:
                continue

            indent = len(raw_line) - len(raw_line.lstrip(" "))
            if indent <= 2 and stripped:
                break
            if indent == 4 and stripped and not stripped.startswith(("package=", "active=", "state=", "metadata:")):
                if current:
                    sessions.append(current)
                current = {"active": False, "package": None, "state": "unknown", "title": None, "position_ms": None}
                continue
            if current is None:
                continue

            if stripped.startswith("package="):
                current["package"] = stripped.split("=", 1)[1].strip()
            elif stripped.startswith("active="):
                current["active"] = stripped.split("=", 1)[1].strip().lower() == "true"
            elif stripped.startswith("state=PlaybackState"):
                state_match = re.search(r"state=(\d+)", stripped)
                pos_match = re.search(r"position=(-?\d+)", stripped)
                if state_match:
                    code = int(state_match.group(1))
                    current["state"] = self._PLAYBACK_STATES.get(code, f"unknown({code})")
                if pos_match:
                    pos = int(pos_match.group(1))
                    current["position_ms"] = pos if pos >= 0 else None
            elif stripped.startswith("metadata:") and "description=" in stripped:
                desc = stripped.split("description=", 1)[1].strip()
                if desc and not all(part.strip() == "null" for part in desc.split(",")):
                    current["title"] = desc

        if current:
            sessions.append(current)

        selected = next((s for s in sessions if s["active"]), None)
        if selected is None:
            selected = next((s for s in sessions if s["state"] in ("playing", "paused", "buffering")), None)
        if selected is None and sessions:
            selected = sessions[0]

        if selected is None:
            return {
                "active": False,
                "package": None,
                "state": "none",
                "title": None,
                "position_ms": None,
                "foreground_app": foreground_app,
            }

        selected["foreground_app"] = foreground_app
        return selected

    def screenshot(self):
        """Capture the current TV screen as PNG bytes."""
        from homeos.adb import ADBClient

        raw = self.adb.run_bytes("exec-out", "screencap", "-p")
        return ADBClient.extract_png_bytes(raw)
