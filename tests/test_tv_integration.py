import os
import tempfile
import unittest
from pathlib import Path

from homeos.adb import ADBClient
from homeos.observation import AdDetector, AdSkipper, ScreenReader, ScreenshotCapture
from homeos.tv import TVRemote


@unittest.skipUnless(
    os.getenv("HOMEOS_LIVE_TV_TEST") == "1",
    "Set HOMEOS_LIVE_TV_TEST=1 to run live TCL Android TV integration tests.",
)
class TestLiveTVObservation(unittest.TestCase):
    def test_live_screenshot_and_observation_pipeline(self):
        adb = ADBClient(device_id=os.getenv("HOMEOS_TV_DEVICE"))
        tv = TVRemote(adb)
        capture = ScreenshotCapture(adb)
        reader = ScreenReader()
        detector = AdDetector()

        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "live_tv.png"
            meta = capture.capture(out_path)
            self.assertTrue(meta["success"])
            self.assertEqual(meta["format"], "PNG")
            self.assertGreater(meta["width"], 0)
            self.assertGreater(meta["height"], 0)

            ocr = reader.read(out_path)
            now_playing = tv.get_now_playing()
            det = detector.detect(ocr, now_playing=now_playing)
            self.assertIn("is_ad", det)
            self.assertIn("confidence", det)

            # Only invoke skipper in read-only safe scenarios or normal skip check.
            skipper = AdSkipper(capture, reader, detector, tv)
            self.assertIsNotNone(skipper)


if __name__ == "__main__":
    unittest.main()
