import logging
import time

logger = logging.getLogger(__name__)


class AdSkipper:
    """Controlled observe-navigate-verify workflow for skipping YouTube ads."""

    def __init__(
        self,
        screenshot_capture,
        screen_reader,
        ad_detector,
        tv_remote,
        *,
        min_confidence=0.6,
        repeat_cooldown_seconds=3.0,
        post_select_delay=1.5,
        nav_delay=0.4,
    ):
        self.screenshot_capture = screenshot_capture
        self.screen_reader = screen_reader
        self.ad_detector = ad_detector
        self.tv_remote = tv_remote
        self.min_confidence = min_confidence
        self.repeat_cooldown_seconds = repeat_cooldown_seconds
        self.post_select_delay = post_select_delay
        self.nav_delay = nav_delay
        self._last_attempt = None

    def _observe(self, output_path):
        """Capture screenshot, read OCR text, read TV media state, and run ad detection."""
        screenshot_meta = self.screenshot_capture.capture(output_path)
        ocr_result = self.screen_reader.read(screenshot_meta["path"])
        try:
            now_playing = self.tv_remote.get_now_playing()
        except Exception as exc:
            logger.debug("Unable to read media_session state: %s", exc)
            now_playing = {}
        detection = self.ad_detector.detect(ocr_result, now_playing=now_playing)
        return screenshot_meta, ocr_result, now_playing, detection

    @staticmethod
    def _signature(detection):
        pos = detection.get("button_position") or {}
        return (
            tuple(sorted(detection.get("indicators") or ())),
            pos.get("x"),
            pos.get("y"),
        )

    def _can_attempt_skip(self, detection):
        if self._last_attempt is None:
            return True
        last_time, last_sig = self._last_attempt
        if time.monotonic() - last_time < self.repeat_cooldown_seconds and last_sig == self._signature(detection):
            return False
        return True

    def skip_ad(self, output_path="screenshots/tv_screen.png"):
        """Observe the TV screen, safely select Skip Ads if verified, and verify outcome."""
        try:
            before_meta, _, before_now_playing, before = self._observe(output_path)
        except (RuntimeError, OSError, ValueError) as exc:
            message = str(exc)
            status = "tv_disconnected" if "device" in message.lower() or "timed out" in message.lower() else "screenshot_failed"
            return {
                "status": status,
                "ad_detected": False,
                "skipped": False,
                "verified": False,
                "before": None,
                "after": None,
                "screenshot": None,
                "message": f"Failed to observe TV screen: {message}",
            }

        if not before.get("ocr_available", False):
            return {
                "status": "ocr_unavailable",
                "ad_detected": False,
                "skipped": False,
                "verified": False,
                "before": before,
                "after": None,
                "screenshot": before_meta,
                "message": before.get("reason") or "OCR dependencies are unavailable.",
            }

        if not before["is_ad"]:
            return {
                "status": "no_ad",
                "ad_detected": False,
                "skipped": False,
                "verified": True,
                "before": before,
                "after": None,
                "screenshot": before_meta,
                "message": "No YouTube advertisement is playing; left playback untouched.",
            }

        if before.get("uncertain"):
            return {
                "status": "uncertain",
                "ad_detected": True,
                "skipped": False,
                "verified": False,
                "before": before,
                "after": None,
                "screenshot": before_meta,
                "message": "Advertisement state is uncertain; refused to click blindly.",
            }

        if not before["is_skippable"]:
            status = "countdown_running" if before.get("countdown_text") else "skip_unavailable"
            return {
                "status": status,
                "ad_detected": True,
                "skipped": False,
                "verified": True,
                "before": before,
                "after": None,
                "screenshot": before_meta,
                "message": before["reason"],
            }

        if not before["skip_button_detected"] or not before.get("button_position"):
            return {
                "status": "button_not_detected",
                "ad_detected": True,
                "skipped": False,
                "verified": False,
                "before": before,
                "after": None,
                "screenshot": before_meta,
                "message": "Advertisement detected, but Skip button position could not be confirmed.",
            }

        if before["confidence"] < self.min_confidence:
            return {
                "status": "navigation_uncertain",
                "ad_detected": True,
                "skipped": False,
                "verified": False,
                "before": before,
                "after": None,
                "screenshot": before_meta,
                "message": (
                    f"Skip button detected with low confidence ({before['confidence']:.2f}); "
                    "cannot safely determine D-pad selection."
                ),
            }

        fg = before_now_playing.get("foreground_app")
        if fg and fg != self.ad_detector.youtube_package:
            return {
                "status": "navigation_uncertain",
                "ad_detected": True,
                "skipped": False,
                "verified": False,
                "before": before,
                "after": None,
                "screenshot": before_meta,
                "message": f"Foreground app is '{fg}', not YouTube TV; refused to send D-pad input.",
            }

        if not self._can_attempt_skip(before):
            return {
                "status": "cooldown_active",
                "ad_detected": True,
                "skipped": False,
                "verified": False,
                "before": before,
                "after": None,
                "screenshot": before_meta,
                "message": "Skip button was just attempted for the same overlay; avoiding repeated clicks.",
            }

        # Safe D-pad navigation strategy:
        # Step 1: Reveal/focus the bottom-right ad action pill without pausing playback.
        self._last_attempt = (time.monotonic(), self._signature(before))
        try:
            self.tv_remote.right()
            time.sleep(self.nav_delay)
            # Re-verify before pressing select in case the ad ended naturally during focus.
            mid_meta, _, _, mid = self._observe(output_path)
            if mid.get("ocr_available") and not mid["is_ad"]:
                return {
                    "status": "ad_ended_naturally",
                    "ad_detected": True,
                    "skipped": False,
                    "verified": True,
                    "before": before,
                    "after": mid,
                    "screenshot": mid_meta,
                    "message": "Advertisement ended naturally before selection.",
                }
            if not mid.get("skip_button_detected"):
                return {
                    "status": "navigation_uncertain",
                    "ad_detected": True,
                    "skipped": False,
                    "verified": False,
                    "before": before,
                    "after": mid,
                    "screenshot": mid_meta,
                    "message": "Skip button was detected initially, but could not be confirmed before selection.",
                }

            self.tv_remote.select()
        except (RuntimeError, OSError) as exc:
            return {
                "status": "navigation_failed",
                "ad_detected": True,
                "skipped": False,
                "verified": False,
                "before": before,
                "after": None,
                "screenshot": before_meta,
                "message": f"TV D-pad navigation failed: {exc}",
            }

        time.sleep(self.post_select_delay)
        try:
            after_meta, _, _, after = self._observe(output_path)
        except (RuntimeError, OSError, ValueError) as exc:
            return {
                "status": "verification_failed",
                "ad_detected": True,
                "skipped": False,
                "verified": False,
                "before": before,
                "after": None,
                "screenshot": None,
                "message": f"Selected Skip button, but post-skip verification screenshot failed: {exc}",
            }

        if not after.get("ocr_available", False):
            return {
                "status": "verification_failed",
                "ad_detected": True,
                "skipped": False,
                "verified": False,
                "before": before,
                "after": after,
                "screenshot": after_meta,
                "message": "Selected Skip button, but OCR was unavailable for post-skip verification.",
            }

        if not after["is_ad"]:
            return {
                "status": "skipped",
                "ad_detected": True,
                "skipped": True,
                "verified": True,
                "before": before,
                "after": after,
                "screenshot": after_meta,
                "message": "YouTube advertisement was skipped and normal playback verified.",
            }

        return {
            "status": "skip_not_confirmed",
            "ad_detected": True,
            "skipped": False,
            "verified": True,
            "before": before,
            "after": after,
            "screenshot": after_meta,
            "message": (
                "Pressed select on the Skip Ads control, but an advertisement is still visible "
                f"({after['reason']})."
            ),
        }
