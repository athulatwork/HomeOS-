# HomeOS Implementation Summary

This document summarizes the MCP server, YouTube discovery/playback enhancements, screenshot observation pipeline, and YouTube ad detection/skipping features implemented in HomeOS.

## 1. Architecture Overview

The existing controller architecture (`ADBClient`, `TVRemote`, `YouTubeController`, `HomeOSCLI`) was preserved and extended with the `homeos/observation/` package and `homeos/mcp_server.py`:

```text
                    HomeOS MCP Server (STDIO, MCP SDK 2.3.0)
                                      |
          +---------------------------+---------------------------+
          |                           |                           |
     TVRemote               YouTubeController          homeos/observation/
          |                           |                  (ScreenshotCapture,
          |                           |                   ScreenReader,
          |                           |                   AdDetector,
          |                           |                   AdSkipper)
          +---------------------------+---------------------------+
                                      |
                                  ADBClient
                                      |
                             TCL Android TV (ADB)
```

## 2. Implemented Files & Changes

### Core Controllers
- **`homeos/adb.py` (`ADBClient`)**
  - Unified subprocess execution (`_execute`) with timeout (`subprocess.TimeoutExpired`), missing binary (`FileNotFoundError`), and non-zero exit code handling converted into `RuntimeError`.
  - Added `run_bytes(*command)` for binary ADB commands.
  - Added `extract_png_bytes(raw_bytes)` and `_validate_png_bytes(png_bytes)` to strip leading device stdout noise before `\x89PNG\r\n\x1a\n` and verify PNG integrity and actual dimensions via Pillow (without assuming a fixed resolution).
  - Added `screenshot(output_path="screenshots/tv_screen.png")` using `exec-out screencap -p` (no temp files on the TV or host) and returning `{"success": True, "path": ..., "width": ..., "height": ..., "format": "PNG"}`.

- **`homeos/tv.py` (`TVRemote`)**
  - Fixed indentation and unreachable duplicate returns in `get_volume` / `set_volume`, prioritized `STREAM_MUSIC` in `dumpsys audio` parsing, and rejected boolean volume inputs.
  - Added `get_foreground_app()` (`dumpsys activity activities`) and `get_now_playing()` (`dumpsys media_session`) returning playback state, title, position, package, and foreground app.
  - Added `screenshot()` reusing `ADBClient.extract_png_bytes` for raw PNG image return.

- **`homeos/youtube.py` (`YouTubeController`)**
  - Added `_wake_tv()` (`KEYCODE_WAKEUP`) before `open()`, `search()`, and `play_video()` so the TV wakes from `DreamActivity` screensaver when launching YouTube.
  - Added `find_videos(query, limit=5, latest_from_channel=False)` using Python stdlib (`urllib`, `ytInitialData`, and YouTube's channel Atom RSS feed when `latest_from_channel=True`) to find video IDs, titles, channels, and publish timestamps without altering the TV screen.
  - Added `extract_video_id(video_id_or_url)` and `play_video(video_id_or_url)` validating YouTube IDs/URLs (`youtube.com`, `youtu.be`) and launching `https://www.youtube.com/watch?v=<id>` directly on `com.google.android.youtube.tv`.

### Observation & Ad Handling (`homeos/observation/`)
- **`homeos/observation/screenshot.py` (`ScreenshotCapture`)**: Reusable wrapper around `ADBClient.screenshot` plus `load_image(path)` using Pillow.
- **`homeos/observation/screen_reader.py` (`ScreenReader`)**: Uses Pillow (`ImageOps.autocontrast` preprocessing + optional `crop_box`) and `pytesseract` (`Output.DICT`) to extract text lines, word positions, bounding boxes, and centers (`x`, `y`, `width`, `height`, `center_x`, `center_y`, `confidence`). Handles missing `tesseract` / `pytesseract` / `Pillow` gracefully (`ocr_available: False`).
- **`homeos/observation/ad_detector.py` (`AdDetector`)**: Combines OCR lines/words with `TVRemote.get_now_playing()` context to identify ad indicators (`Sponsored`, `Visit advertiser`, `Send to phone`, `Ad N of M`, etc.), countdowns, lower-right `Skip ad` controls, non-skippable ads, and normal playback, computing evidence-based confidence rather than hardcoded constants.
- **`homeos/observation/ad_skipper.py` (`AdSkipper`)**: Controlled 10-step observe → verify → D-pad navigate (`right` + pre-select re-check + `select`) → post-skip screenshot verification workflow with anti-repeat cooldown and explicit handling for `no_ad`, `countdown_running`, `skip_unavailable`, `button_not_detected`, `navigation_uncertain`, `ad_ended_naturally`, `screenshot_failed`, `tv_disconnected`, and `ocr_unavailable`.

### MCP Server (`homeos/mcp_server.py`)
- Implemented `MCPServer` (`name="homeos"`, `stdio` transport) with **23 tools**:
  - **TV controls:** `tv_get_volume`, `tv_set_volume`, `tv_volume_up`, `tv_volume_down`, `tv_mute`, `tv_press_button` (approved button allowlist only), `tv_go_home`, `tv_go_back`, `tv_get_now_playing`, `tv_screenshot` (PNG `Image` for vision LLMs), `tv_take_screenshot` (saves PNG + metadata), `tv_read_screen` (OCR + media state).
  - **YouTube controls:** `youtube_open`, `youtube_find_videos`, `youtube_play_video`, `youtube_search`, `youtube_play_pause`, `youtube_next_video`, `youtube_previous_video`, `youtube_forward_10_seconds`, `youtube_rewind_10_seconds`, `youtube_detect_ad`, `youtube_skip_ad`.
- Added LLM context via `SERVER_INSTRUCTIONS`, resources `homeos://tv/capabilities` and `homeos://tv/usage-guide`, and prompt `find_and_play_video`.

## 3. Dependencies Installed / Required

- Installed in `.venv`: `pillow==13.0.0`, `pytesseract==0.3.13` (alongside existing `mcp==2.3.0`).
- **System dependency still required for live OCR on Ubuntu:** `tesseract-ocr` is not yet installed on `PATH`:
  ```bash
  sudo apt update && sudo apt install -y tesseract-ocr
  ```

## 4. Verification Status

- **Unit & mocked STDIO tests (`tests/test_mcp_server.py`, `tests/test_observation.py`):** 35 tests passing (`OK`), covering screenshot capture, PNG validation, OCR extraction/cropping/missing-Tesseract fallback, ad detection, non-skippable ads, D-pad skip verification, TV disconnection, all 23 MCP tools, resources, prompts, and STDIO validation.
- **Live TCL Android TV checks (`10.115.107.184:5555`):**
  - `tests/test_tv_integration.py` (`HOMEOS_LIVE_TV_TEST=1`) passed.
  - Verified live MCP STDIO calls for TV volume/mute/navigation, YouTube search/playback, `youtube_find_videos` + `youtube_play_video`, `tv_get_now_playing`, `tv_screenshot`, `tv_take_screenshot` (`1280x720 PNG`), `tv_read_screen`, `youtube_detect_ad`, and `youtube_skip_ad` (which cleanly reported `ocr_unavailable` without interfering with the TV).
  - **Not yet verified on live TV:** Real-TV OCR text extraction and live `youtube_skip_ad` against an active YouTube ad on the TCL TV remain pending until `tesseract-ocr` is installed on Ubuntu and tested during an actual skippable ad.
