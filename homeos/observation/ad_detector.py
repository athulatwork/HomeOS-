import logging
import re

logger = logging.getLogger(__name__)


class AdDetector:
    """Detect YouTube ads, countdowns, and Skip Ads controls from OCR + TV state."""

    _AD_INDICATOR_PATTERNS = (
        ("sponsored", re.compile(r"\bsponsored\b", re.IGNORECASE)),
        ("visit_advertiser", re.compile(r"\bvisit advertiser\b", re.IGNORECASE)),
        ("why_this_ad", re.compile(r"\bwhy this ad\b", re.IGNORECASE)),
        ("my_ad_center", re.compile(r"\bmy ad center\b", re.IGNORECASE)),
        ("send_to_phone", re.compile(r"\bsend to phone\b", re.IGNORECASE)),
        ("ad_sequence", re.compile(r"\bad\s*\d+\s*of\s*\d+\b", re.IGNORECASE)),
        ("video_after_ad", re.compile(r"\bvideo will play after ad\b", re.IGNORECASE)),
        ("ad_will_end", re.compile(r"\bad(?:s)?\s+will\s+end\b", re.IGNORECASE)),
    )
    _COUNTDOWN_PATTERNS = (
        re.compile(r"\bskip\s+in\s+\d+\s*s?\b", re.IGNORECASE),
        re.compile(r"\bad(?:s)?\s+will\s+end\s+in\s+\d+\s*s?\b", re.IGNORECASE),
        re.compile(r"\bad\s*\d+\s*of\s*\d+\b", re.IGNORECASE),
    )
    _SKIP_BUTTON_RE = re.compile(r"\bskip(?:\s+ads?)?\b", re.IGNORECASE)
    _NON_SKIP_RE = re.compile(
        r"\b(?:video will play after ad|skip\s+in\s+\d+|ad(?:s)?\s+will\s+end\s+in\s+\d+)\b",
        re.IGNORECASE,
    )

    def __init__(self, youtube_package="com.google.android.youtube.tv"):
        self.youtube_package = youtube_package

    @staticmethod
    def _in_lower_half(item, width, height):
        if width <= 0 or height <= 0:
            return False
        return item["center_y"] >= height * 0.55

    @staticmethod
    def _in_bottom_right(item, width, height):
        if width <= 0 or height <= 0:
            return False
        return item["center_x"] >= width * 0.55 and item["center_y"] >= height * 0.55

    @staticmethod
    def _in_bottom_corner(item, width, height):
        if width <= 0 or height <= 0:
            return False
        return item["center_x"] >= width * 0.72 and item["center_y"] >= height * 0.72

    def detect(self, ocr_result, now_playing=None):
        """Analyze OCR screen data and media session context for YouTube ads."""
        now_playing = now_playing or {}
        foreground_app = now_playing.get("foreground_app")
        media_package = now_playing.get("package")

        if not ocr_result.get("ocr_available", False):
            return {
                "is_ad": False,
                "is_skippable": False,
                "skip_button_detected": False,
                "button_position": None,
                "confidence": 0.0,
                "uncertain": True,
                "ocr_available": False,
                "countdown_text": None,
                "indicators": [],
                "reason": ocr_result.get("error") or "OCR is unavailable.",
            }

        if foreground_app and foreground_app != self.youtube_package:
            return {
                "is_ad": False,
                "is_skippable": False,
                "skip_button_detected": False,
                "button_position": None,
                "confidence": 0.9,
                "uncertain": False,
                "ocr_available": True,
                "countdown_text": None,
                "indicators": [],
                "reason": f"Foreground app is '{foreground_app}', not YouTube TV.",
            }

        width = int(ocr_result.get("width") or 0)
        height = int(ocr_result.get("height") or 0)
        lines = ocr_result.get("lines") or []
        words = ocr_result.get("words") or []

        indicators = []
        indicator_confs = []
        for line in lines:
            text = line["text"]
            for name, pattern in self._AD_INDICATOR_PATTERNS:
                if pattern.search(text) and self._in_lower_half(line, width, height):
                    if name not in indicators:
                        indicators.append(name)
                        indicator_confs.append(line.get("confidence", 0.5))

        countdown_text = None
        for line in lines:
            if not self._in_lower_half(line, width, height):
                continue
            for pattern in self._COUNTDOWN_PATTERNS:
                match = pattern.search(line["text"])
                if match:
                    countdown_text = match.group(0)
                    break
            if countdown_text:
                break

        # Detect standalone countdown seconds in the bottom-right corner ring (e.g. "19").
        if countdown_text is None and indicators:
            for word in words:
                if (
                    self._in_bottom_corner(word, width, height)
                    and re.fullmatch(r"\d{1,2}s?", word["text"])
                    and word.get("confidence", 0.0) >= 0.4
                ):
                    countdown_text = word["text"]
                    break

        # Locate Skip / Skip Ad / Skip Ads only in the lower-right player zone.
        skip_candidates = []
        for line in lines:
            if not self._in_bottom_right(line, width, height):
                continue
            line_text = line["text"].strip()
            if self._NON_SKIP_RE.search(line_text):
                continue
            if self._SKIP_BUTTON_RE.search(line_text):
                skip_candidates.append(line)

        best_skip = max(skip_candidates, key=lambda item: item.get("confidence", 0.0)) if skip_candidates else None

        # Check media session cue (on YouTube TV, playing with null title often accompanies ads).
        playing_youtube = (
            media_package == self.youtube_package
            and now_playing.get("state") in ("playing", "buffering")
        )
        null_ad_metadata = playing_youtube and now_playing.get("title") is None

        # Decide whether an ad is present using corroborated evidence.
        has_ad_evidence = bool(indicators) or bool(countdown_text)
        skip_button_detected = False
        button_position = None
        if best_skip is not None and (has_ad_evidence or null_ad_metadata):
            # Require either ad context or high-OCR-confidence explicit "Skip Ad(s)" label.
            explicit_skip_ad = bool(re.search(r"\bskip\s+ads?\b", best_skip["text"], re.IGNORECASE))
            if has_ad_evidence or (explicit_skip_ad and best_skip.get("confidence", 0.0) >= 0.6):
                skip_button_detected = True
                button_position = {
                    "x": int(best_skip["center_x"]),
                    "y": int(best_skip["center_y"]),
                }
                has_ad_evidence = True

        if not has_ad_evidence:
            normal_conf = 0.85 if (playing_youtube and now_playing.get("title")) else 0.75
            return {
                "is_ad": False,
                "is_skippable": False,
                "skip_button_detected": False,
                "button_position": None,
                "confidence": normal_conf,
                "uncertain": False,
                "ocr_available": True,
                "countdown_text": None,
                "indicators": [],
                "reason": "No YouTube advertisement indicators detected; normal playback or menu.",
            }

        is_skippable = skip_button_detected and not bool(
            countdown_text and re.search(r"\bskip\s+in\s+\d+", countdown_text, re.IGNORECASE)
        )

        # Compute evidence-based confidence from actual OCR and session signals.
        score = 0.0
        if indicators:
            avg_ind_conf = sum(indicator_confs) / len(indicator_confs)
            score += min(0.45, 0.2 * len(indicators) + 0.15 * avg_ind_conf)
        if countdown_text:
            score += 0.25
        if skip_button_detected and best_skip is not None:
            score += 0.25 + 0.15 * best_skip.get("confidence", 0.0)
        if null_ad_metadata:
            score += 0.1
        confidence = round(min(0.99, score), 2)
        uncertain = confidence < 0.55

        if skip_button_detected and is_skippable:
            reason = "Skippable YouTube advertisement detected with visible Skip button."
        elif countdown_text:
            reason = f"YouTube advertisement detected (countdown/status: {countdown_text}); skip not yet available."
        else:
            reason = "YouTube advertisement detected without a visible Skip button."

        logger.info(
            "Ad detection result: is_ad=%s skippable=%s skip_btn=%s conf=%.2f indicators=%s",
            True,
            is_skippable,
            skip_button_detected,
            confidence,
            indicators,
        )
        return {
            "is_ad": True,
            "is_skippable": is_skippable,
            "skip_button_detected": skip_button_detected,
            "button_position": button_position,
            "confidence": confidence,
            "uncertain": uncertain,
            "ocr_available": True,
            "countdown_text": countdown_text,
            "indicators": indicators,
            "reason": reason,
        }
