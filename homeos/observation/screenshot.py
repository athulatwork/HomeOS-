import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class ScreenshotCapture:
    """Reusable TV screenshot capture built on top of ADBClient."""

    def __init__(self, adb, default_path="screenshots/tv_screen.png"):
        self.adb = adb
        self.default_path = default_path

    def capture(self, output_path=None):
        """Capture and validate a TV screenshot as PNG, returning path and metadata."""
        target_path = str(output_path or self.default_path)
        result = self.adb.screenshot(target_path)
        logger.debug("Captured TV screenshot: %s", result)
        return result

    @staticmethod
    def load_image(path):
        """Open and validate an existing PNG screenshot using Pillow."""
        try:
            from PIL import Image
        except ImportError as exc:
            raise RuntimeError("Pillow is required to load screenshot images.") from exc

        image_path = Path(path)
        if not image_path.is_file():
            raise FileNotFoundError(f"Screenshot file does not exist: {image_path}")

        with Image.open(image_path) as img:
            img.load()
            return img.copy()
