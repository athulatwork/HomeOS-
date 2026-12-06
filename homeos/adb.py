import io
import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class ADBClient:
    """Small reusable wrapper around the Android Debug Bridge."""

    def __init__(self, device_id=None, timeout=10):
        self.device_id = device_id
        self.timeout = timeout

    def _base_command(self):
        command = ["adb"]
        if self.device_id:
            command.extend(["-s", self.device_id])
        return command

    def _execute(self, command, *, text):
        try:
            result = subprocess.run(
                self._base_command() + list(command),
                capture_output=True,
                text=text,
                timeout=self.timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"ADB command timed out after {self.timeout}s: {' '.join(command)}"
            ) from exc
        except FileNotFoundError as exc:
            raise RuntimeError(
                "ADB executable ('adb') was not found on PATH."
            ) from exc
        except OSError as exc:
            raise RuntimeError(f"Failed to execute ADB command: {exc}") from exc

        if result.returncode != 0:
            stderr = result.stderr if text else result.stderr.decode("utf-8", errors="replace")
            stdout = result.stdout if text else result.stdout.decode("utf-8", errors="replace")
            message = stderr.strip() or stdout.strip()
            raise RuntimeError(f"ADB command failed: {message}")

        return result.stdout

    def run(self, *command):
        """Run an ADB command that is not automatically prefixed with 'shell'."""
        return self._execute(command, text=True).strip()

    def run_bytes(self, *command):
        """Run an ADB command and return raw binary stdout."""
        return self._execute(command, text=False)

    @classmethod
    def extract_png_bytes(cls, raw_bytes):
        """Strip any leading device noise before the PNG signature and validate PNG bytes."""
        png_offset = raw_bytes.find(_PNG_SIGNATURE)
        if png_offset == -1:
            raise RuntimeError("ADB screencap did not return valid PNG data.")
        png_bytes = raw_bytes[png_offset:]
        cls._validate_png_bytes(png_bytes)
        return png_bytes

    def screenshot(self, output_path="screenshots/tv_screen.png"):
        """Capture the TV screen via 'exec-out screencap -p', validate PNG, and save locally."""
        if not output_path or not str(output_path).strip():
            raise ValueError("Screenshot output_path cannot be empty.")

        dest = Path(output_path)
        raw = self.run_bytes("exec-out", "screencap", "-p")
        png_bytes = self.extract_png_bytes(raw)
        width, height, fmt = self._validate_png_bytes(png_bytes)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(png_bytes)

        logger.info("Saved TV screenshot (%dx%d %s) to %s", width, height, fmt, dest)
        return {
            "success": True,
            "path": str(dest),
            "width": width,
            "height": height,
            "format": fmt,
        }

    @staticmethod
    def _validate_png_bytes(png_bytes):
        """Verify PNG integrity and return (width, height, format) without assuming resolution."""
        if not png_bytes.startswith(_PNG_SIGNATURE) or len(png_bytes) < 24:
            raise RuntimeError("Captured screenshot is not a valid PNG image.")

        try:
            from PIL import Image
        except ImportError:
            # Fallback to PNG IHDR chunk dimensions if Pillow is unavailable.
            if png_bytes[12:16] != b"IHDR":
                raise RuntimeError("Captured PNG is missing IHDR header.")
            width = int.from_bytes(png_bytes[16:20], "big")
            height = int.from_bytes(png_bytes[20:24], "big")
            if width <= 0 or height <= 0:
                raise RuntimeError("Captured PNG has invalid dimensions.")
            return width, height, "PNG"

        try:
            with Image.open(io.BytesIO(png_bytes)) as img:
                img.verify()
            with Image.open(io.BytesIO(png_bytes)) as img:
                width, height = img.size
                fmt = img.format or "PNG"
        except Exception as exc:
            raise RuntimeError(f"Captured screenshot failed PNG validation: {exc}") from exc

        if fmt.upper() != "PNG" or width <= 0 or height <= 0:
            raise RuntimeError(f"Invalid PNG screenshot metadata: format={fmt}, size=({width}, {height})")
        return width, height, "PNG"

    def shell(self, *command):
        """Run a command inside Android."""
        return self.run("shell", *command)

    def get_devices(self):
        """Return the output of 'adb devices'."""
        return self.run("devices")
