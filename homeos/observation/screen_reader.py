import logging
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)


class ScreenReader:
    """Extract positioned text from TV screenshots using Pillow and Tesseract OCR."""

    def __init__(self, tesseract_cmd=None, lang="eng"):
        self.tesseract_cmd = tesseract_cmd
        self.lang = lang

    def check_dependencies(self):
        """Return (available: bool, reason: str | None) for Pillow and Tesseract OCR."""
        try:
            from PIL import Image  # noqa: F401
        except ImportError:
            return False, "Pillow is not installed in the Python environment."

        try:
            import pytesseract  # noqa: F401
        except ImportError:
            return False, "pytesseract is not installed in the Python environment."

        cmd = self.tesseract_cmd or getattr(pytesseract.pytesseract, "tesseract_cmd", "tesseract")
        if shutil.which(cmd) is None and not Path(cmd).is_file():
            return (
                False,
                "Tesseract OCR binary ('tesseract') was not found on PATH. "
                "Install it on Ubuntu with: sudo apt install tesseract-ocr",
            )

        return True, None

    @staticmethod
    def _preprocess_image(image, scale=2):
        """Convert dark TV UI overlays into high-contrast dark-on-light images for Tesseract."""
        from PIL import Image, ImageOps

        gray = image.convert("L")
        hist = gray.histogram()
        total = sum(hist) or 1
        mean_luma = sum(idx * count for idx, count in enumerate(hist)) / total
        if mean_luma < 128:
            gray = ImageOps.invert(gray)
        enhanced = ImageOps.autocontrast(gray, cutoff=1)
        if scale > 1:
            enhanced = enhanced.resize(
                (enhanced.width * scale, enhanced.height * scale),
                Image.Resampling.LANCZOS,
            )
        return enhanced, scale

    @staticmethod
    def _validate_crop_box(crop_box, width, height):
        if len(crop_box) != 4:
            raise ValueError("crop_box must be a 4-tuple: (left, top, right, bottom).")
        left, top, right, bottom = (int(v) for v in crop_box)
        if left < 0 or top < 0 or right > width or bottom > height or left >= right or top >= bottom:
            raise ValueError(
                f"Invalid crop_box {crop_box} for image dimensions ({width}x{height})."
            )
        return (left, top, right, bottom)

    def read(self, image_path, *, crop_box=None, preprocess=True):
        """Run OCR on a screenshot and return text, bounding boxes, and image size."""
        available, reason = self.check_dependencies()
        path = Path(image_path)
        if not path.is_file():
            raise FileNotFoundError(f"Screenshot file not found: {path}")

        if not available:
            logger.warning("OCR unavailable: %s", reason)
            width = height = 0
            try:
                from PIL import Image

                with Image.open(path) as img:
                    width, height = img.size
            except Exception:
                pass
            return {
                "ocr_available": False,
                "error": reason,
                "path": str(path),
                "width": width,
                "height": height,
                "text": "",
                "words": [],
                "lines": [],
            }

        import pytesseract
        from PIL import Image

        if self.tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = self.tesseract_cmd

        with Image.open(path) as source_img:
            full_width, full_height = source_img.size
            offset_x = 0
            offset_y = 0
            working = source_img.copy()

        if crop_box is not None:
            left, top, right, bottom = self._validate_crop_box(crop_box, full_width, full_height)
            working = working.crop((left, top, right, bottom))
            offset_x = left
            offset_y = top

        scale = 1
        if preprocess:
            working, scale = self._preprocess_image(working, scale=2)

        try:
            data = pytesseract.image_to_data(
                working,
                lang=self.lang,
                config="--psm 11",
                output_type=pytesseract.Output.DICT,
            )
        except pytesseract.TesseractNotFoundError:
            msg = (
                "Tesseract OCR binary ('tesseract') was not found on PATH. "
                "Install it on Ubuntu with: sudo apt install tesseract-ocr"
            )
            logger.warning(msg)
            return {
                "ocr_available": False,
                "error": msg,
                "path": str(path),
                "width": full_width,
                "height": full_height,
                "text": "",
                "words": [],
                "lines": [],
            }
        except pytesseract.TesseractError as exc:
            raise RuntimeError(f"Tesseract OCR failed: {exc}") from exc

        words = []
        line_buckets = {}
        count = len(data.get("text", []))
        for idx in range(count):
            raw_text = (data["text"][idx] or "").strip()
            if not raw_text:
                continue
            try:
                conf = float(data["conf"][idx])
            except (TypeError, ValueError):
                conf = -1.0
            if conf < 0:
                continue

            x = int(data["left"][idx] / scale) + offset_x
            y = int(data["top"][idx] / scale) + offset_y
            w = max(1, int(data["width"][idx] / scale))
            h = max(1, int(data["height"][idx] / scale))
            entry = {
                "text": raw_text,
                "x": x,
                "y": y,
                "width": w,
                "height": h,
                "center_x": x + w // 2,
                "center_y": y + h // 2,
                "confidence": round(conf / 100.0, 3),
            }
            words.append(entry)

            line_key = (
                data.get("block_num", [0])[idx],
                data.get("par_num", [0])[idx],
                data.get("line_num", [0])[idx],
            )
            line_buckets.setdefault(line_key, []).append(entry)

        lines = []
        for bucket in line_buckets.values():
            min_x = min(item["x"] for item in bucket)
            min_y = min(item["y"] for item in bucket)
            max_x = max(item["x"] + item["width"] for item in bucket)
            max_y = max(item["y"] + item["height"] for item in bucket)
            avg_conf = sum(item["confidence"] for item in bucket) / len(bucket)
            lines.append(
                {
                    "text": " ".join(item["text"] for item in bucket),
                    "x": min_x,
                    "y": min_y,
                    "width": max_x - min_x,
                    "height": max_y - min_y,
                    "center_x": (min_x + max_x) // 2,
                    "center_y": (min_y + max_y) // 2,
                    "confidence": round(avg_conf, 3),
                }
            )

        full_text = "\n".join(line["text"] for line in lines)
        return {
            "ocr_available": True,
            "error": None,
            "path": str(path),
            "width": full_width,
            "height": full_height,
            "text": full_text,
            "words": words,
            "lines": lines,
        }
