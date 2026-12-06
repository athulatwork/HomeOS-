import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image, ImageDraw

from homeos.adb import ADBClient
from homeos.mcp_server import create_server
from homeos.observation import AdDetector, AdSkipper, ScreenReader, ScreenshotCapture
from homeos.tv import TVRemote
from homeos.youtube import YouTubeController


def _make_sample_png_bytes(width=1280, height=720, color=(12, 12, 12)):
    img = Image.new("RGB", (width, height), color)
    draw = ImageDraw.Draw(img)
    draw.rectangle((40, 620, 260, 670), fill=(40, 40, 40))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TestScreenshotCaptureAndValidation(unittest.TestCase):
    def test_adb_screenshot_saves_valid_png_and_metadata(self):
        png_bytes = _make_sample_png_bytes(1920, 1080)
        adb = ADBClient(device_id="10.115.107.184:5555")
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "nested" / "tv_screen.png"
            with patch.object(adb, "run_bytes", return_value=b"Init noise\n" + png_bytes):
                meta = adb.screenshot(out_path)
            self.assertEqual(
                meta,
                {
                    "success": True,
                    "path": str(out_path),
                    "width": 1920,
                    "height": 1080,
                    "format": "PNG",
                },
            )
            self.assertTrue(out_path.is_file())
            loaded = ScreenshotCapture.load_image(out_path)
            self.assertEqual(loaded.size, (1920, 1080))

    def test_invalid_png_and_screenshot_failure(self):
        adb = ADBClient()
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "bad.png"
            with patch.object(adb, "run_bytes", return_value=b"not an image"):
                with self.assertRaises(RuntimeError):
                    adb.screenshot(out_path)
            with patch.object(adb, "run_bytes", return_value=b"\x89PNG\r\n\x1a\ncorrupt"):
                with self.assertRaises(RuntimeError):
                    adb.screenshot(out_path)
            with self.assertRaises(ValueError):
                adb.screenshot("   ")

    def test_tv_disconnection_propagates_as_runtime_error(self):
        adb = ADBClient(device_id="10.115.107.184:5555")
        capture = ScreenshotCapture(adb)
        with patch.object(adb, "run_bytes", side_effect=RuntimeError("ADB command failed: device offline")):
            with self.assertRaises(RuntimeError) as ctx:
                capture.capture("screenshots/test.png")
        self.assertIn("device offline", str(ctx.exception))


class TestScreenReaderOCR(unittest.TestCase):
    def test_missing_tesseract_handled_gracefully(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            img_path = Path(tmpdir) / "sample.png"
            img_path.write_bytes(_make_sample_png_bytes(1280, 720))
            reader = ScreenReader(tesseract_cmd="nonexistent_tesseract_binary_xyz")
            result = reader.read(img_path)
            self.assertFalse(result["ocr_available"])
            self.assertIn("tesseract", result["error"].lower())
            self.assertEqual(result["width"], 1280)
            self.assertEqual(result["height"], 720)
            self.assertEqual(result["words"], [])

    def test_ocr_extraction_bounding_boxes_and_crop(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            img_path = Path(tmpdir) / "sample.png"
            img_path.write_bytes(_make_sample_png_bytes(1280, 720))

            fake_data = {
                "text": ["", "Sponsored", "Skip", "ad"],
                "conf": ["-1", "92", "96", "94"],
                "left": [0, 20, 100, 145],
                "top": [0, 60, 40, 40],
                "width": [0, 90, 40, 25],
                "height": [0, 20, 24, 24],
                "block_num": [0, 1, 2, 2],
                "par_num": [0, 1, 1, 1],
                "line_num": [0, 1, 1, 1],
            }
            reader = ScreenReader()
            with (
                patch.object(reader, "check_dependencies", return_value=(True, None)),
                patch("pytesseract.image_to_data", return_value=fake_data),
            ):
                result = reader.read(img_path, crop_box=(900, 560, 1280, 720), preprocess=True)

            self.assertTrue(result["ocr_available"])
            self.assertEqual(result["width"], 1280)
            self.assertEqual(result["height"], 720)
            self.assertIn("Skip ad", result["text"])
            skip_line = [line for line in result["lines"] if "Skip ad" in line["text"]][0]
            # Verify crop offset (900, 560) is added back into full-screen coordinates.
            self.assertEqual(skip_line["x"], 1000)
            self.assertEqual(skip_line["y"], 600)
            self.assertGreater(skip_line["center_x"], 1000)
            self.assertGreater(skip_line["center_y"], 600)


class TestAdDetector(unittest.TestCase):
    def setUp(self):
        self.detector = AdDetector()

    def test_detects_skippable_ad_with_button_coordinates(self):
        ocr = {
            "ocr_available": True,
            "width": 1280,
            "height": 720,
            "lines": [
                {"text": "Sponsored • Visit advertiser", "x": 80, "y": 640, "width": 260, "height": 24, "center_x": 210, "center_y": 652, "confidence": 0.92},
                {"text": "Skip ad", "x": 1060, "y": 625, "width": 120, "height": 44, "center_x": 1120, "center_y": 647, "confidence": 0.95},
            ],
            "words": [],
        }
        res = self.detector.detect(
            ocr,
            now_playing={
                "package": "com.google.android.youtube.tv",
                "foreground_app": "com.google.android.youtube.tv",
                "state": "playing",
                "title": None,
            },
        )
        self.assertTrue(res["is_ad"])
        self.assertTrue(res["is_skippable"])
        self.assertTrue(res["skip_button_detected"])
        self.assertEqual(res["button_position"], {"x": 1120, "y": 647})
        self.assertGreaterEqual(res["confidence"], 0.8)

    def test_detects_non_skippable_ad_with_countdown(self):
        ocr = {
            "ocr_available": True,
            "width": 1280,
            "height": 720,
            "lines": [
                {"text": "Sponsored • Visit advertiser", "x": 80, "y": 640, "width": 260, "height": 24, "center_x": 210, "center_y": 652, "confidence": 0.9},
                {"text": "Send to phone", "x": 980, "y": 640, "width": 140, "height": 28, "center_x": 1050, "center_y": 654, "confidence": 0.9},
            ],
            "words": [
                {"text": "19", "x": 1180, "y": 640, "width": 30, "height": 28, "center_x": 1195, "center_y": 654, "confidence": 0.91},
            ],
        }
        res = self.detector.detect(ocr)
        self.assertTrue(res["is_ad"])
        self.assertFalse(res["is_skippable"])
        self.assertFalse(res["skip_button_detected"])
        self.assertEqual(res["countdown_text"], "19")

    def test_ignores_unrelated_skip_text_in_normal_playback(self):
        ocr = {
            "ocr_available": True,
            "width": 1280,
            "height": 720,
            "lines": [
                {"text": "How to Skip Rope Fast", "x": 100, "y": 140, "width": 300, "height": 30, "center_x": 250, "center_y": 155, "confidence": 0.95},
            ],
            "words": [],
        }
        res = self.detector.detect(
            ocr,
            now_playing={
                "package": "com.google.android.youtube.tv",
                "foreground_app": "com.google.android.youtube.tv",
                "state": "playing",
                "title": "How to Skip Rope Fast",
            },
        )
        self.assertFalse(res["is_ad"])
        self.assertFalse(res["skip_button_detected"])

    def test_non_youtube_app_not_flagged_as_ad(self):
        ocr = {
            "ocr_available": True,
            "width": 1280,
            "height": 720,
            "lines": [
                {"text": "Skip ad", "x": 1050, "y": 640, "width": 100, "height": 30, "center_x": 1100, "center_y": 655, "confidence": 0.95},
            ],
            "words": [],
        }
        res = self.detector.detect(ocr, now_playing={"foreground_app": "com.android.tv.settings"})
        self.assertFalse(res["is_ad"])


class TestAdSkipper(unittest.TestCase):
    def _build_skipper(self, capture_side_effect, ocr_side_effect, now_playing=None):
        capture = MagicMock(spec=ScreenshotCapture)
        capture.capture.side_effect = capture_side_effect
        reader = MagicMock(spec=ScreenReader)
        reader.read.side_effect = ocr_side_effect
        tv = MagicMock(spec=TVRemote)
        tv.get_now_playing.return_value = now_playing or {
            "package": "com.google.android.youtube.tv",
            "foreground_app": "com.google.android.youtube.tv",
            "state": "playing",
            "title": None,
        }
        detector = AdDetector()
        skipper = AdSkipper(
            capture,
            reader,
            detector,
            tv,
            post_select_delay=0.0,
            nav_delay=0.0,
            repeat_cooldown_seconds=5.0,
        )
        return skipper, tv

    def test_skip_ad_succeeds_and_verifies_ad_ended(self):
        ad_ocr = {
            "ocr_available": True,
            "width": 1280,
            "height": 720,
            "lines": [
                {"text": "Sponsored", "x": 80, "y": 640, "width": 140, "height": 24, "center_x": 150, "center_y": 652, "confidence": 0.9},
                {"text": "Skip ad", "x": 1080, "y": 630, "width": 100, "height": 40, "center_x": 1130, "center_y": 650, "confidence": 0.95},
            ],
            "words": [],
        }
        normal_ocr = {
            "ocr_available": True,
            "width": 1280,
            "height": 720,
            "lines": [{"text": "Village Food Channel", "x": 80, "y": 600, "width": 240, "height": 24, "center_x": 200, "center_y": 612, "confidence": 0.9}],
            "words": [],
        }
        meta = {"success": True, "path": "screenshots/tv_screen.png", "width": 1280, "height": 720, "format": "PNG"}
        skipper, tv = self._build_skipper([meta, meta, meta], [ad_ocr, ad_ocr, normal_ocr])

        res = skipper.skip_ad()
        self.assertEqual(res["status"], "skipped")
        self.assertTrue(res["skipped"])
        self.assertTrue(res["verified"])
        tv.right.assert_called_once()
        tv.select.assert_called_once()

    def test_non_skippable_countdown_does_not_press_remote(self):
        countdown_ocr = {
            "ocr_available": True,
            "width": 1280,
            "height": 720,
            "lines": [
                {"text": "Sponsored", "x": 80, "y": 640, "width": 140, "height": 24, "center_x": 150, "center_y": 652, "confidence": 0.9},
                {"text": "Skip in 4", "x": 1080, "y": 630, "width": 100, "height": 40, "center_x": 1130, "center_y": 650, "confidence": 0.9},
            ],
            "words": [],
        }
        meta = {"success": True, "path": "screenshots/tv_screen.png", "width": 1280, "height": 720, "format": "PNG"}
        skipper, tv = self._build_skipper([meta], [countdown_ocr])
        res = skipper.skip_ad()
        self.assertEqual(res["status"], "countdown_running")
        self.assertFalse(res["skipped"])
        tv.right.assert_not_called()
        tv.select.assert_not_called()

    def test_ad_ended_naturally_before_select(self):
        ad_ocr = {
            "ocr_available": True,
            "width": 1280,
            "height": 720,
            "lines": [
                {"text": "Sponsored", "x": 80, "y": 640, "width": 140, "height": 24, "center_x": 150, "center_y": 652, "confidence": 0.9},
                {"text": "Skip ad", "x": 1080, "y": 630, "width": 100, "height": 40, "center_x": 1130, "center_y": 650, "confidence": 0.95},
            ],
            "words": [],
        }
        normal_ocr = {"ocr_available": True, "width": 1280, "height": 720, "lines": [], "words": []}
        meta = {"success": True, "path": "screenshots/tv_screen.png", "width": 1280, "height": 720, "format": "PNG"}
        skipper, tv = self._build_skipper([meta, meta], [ad_ocr, normal_ocr])
        res = skipper.skip_ad()
        self.assertEqual(res["status"], "ad_ended_naturally")
        self.assertFalse(res["skipped"])
        self.assertTrue(res["verified"])
        tv.select.assert_not_called()

    def test_tv_disconnected_reported_cleanly(self):
        skipper, _ = self._build_skipper(
            RuntimeError("ADB command timed out after 10s: exec-out screencap -p"), []
        )
        res = skipper.skip_ad()
        self.assertEqual(res["status"], "tv_disconnected")
        self.assertFalse(res["skipped"])
        self.assertFalse(res["verified"])


class TestObservationMCPTools(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_observation_tools(self):
        adb = MagicMock(spec=ADBClient)
        adb.device_id = "10.115.107.184:5555"
        tv = MagicMock(spec=TVRemote)
        tv.get_now_playing.return_value = {
            "active": True,
            "package": "com.google.android.youtube.tv",
            "state": "playing",
            "title": None,
            "position_ms": 1200,
            "foreground_app": "com.google.android.youtube.tv",
        }
        youtube = MagicMock(spec=YouTubeController)
        youtube.PACKAGE = YouTubeController.PACKAGE

        capture = MagicMock(spec=ScreenshotCapture)
        capture.capture.return_value = {
            "success": True,
            "path": "screenshots/tv_screen.png",
            "width": 1280,
            "height": 720,
            "format": "PNG",
        }
        reader = MagicMock(spec=ScreenReader)
        reader.read.return_value = {
            "ocr_available": True,
            "error": None,
            "path": "screenshots/tv_screen.png",
            "width": 1280,
            "height": 720,
            "text": "Sponsored\nSkip ad",
            "words": [],
            "lines": [
                {"text": "Sponsored", "x": 80, "y": 640, "width": 140, "height": 24, "center_x": 150, "center_y": 652, "confidence": 0.9},
                {"text": "Skip ad", "x": 1080, "y": 630, "width": 100, "height": 40, "center_x": 1130, "center_y": 650, "confidence": 0.95},
            ],
        }

        server = create_server(
            adb=adb,
            tv=tv,
            youtube=youtube,
            screenshot_capture=capture,
            screen_reader=reader,
        )

        shot = await server.call_tool("tv_take_screenshot", {})
        self.assertEqual(shot.structured_content["width"], 1280)

        read = await server.call_tool("tv_read_screen", {})
        self.assertTrue(read.structured_content["ocr_available"])
        self.assertIn("Skip ad", read.structured_content["text"])

        detect = await server.call_tool("youtube_detect_ad", {})
        self.assertTrue(detect.structured_content["is_ad"])
        self.assertTrue(detect.structured_content["is_skippable"])


if __name__ == "__main__":
    unittest.main()
