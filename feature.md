# HomeOS – Screenshot Observation & YouTube Ad Skip

You are a senior Python engineer helping develop HomeOS, a modular, maintainable and scalable AI personal assistant.

Your task is to extend the existing HomeOS project with two capabilities:

1. Android TV screenshot capture and visual observation.
2. YouTube advertisement detection and automatic Skip Ads functionality.

Do not rebuild the project from scratch. Inspect the existing implementation and reuse its architecture.

## 1. Existing Environment

- OS: Ubuntu 24.04
- Python: 3.12
- Device: TCL Android TV
- Communication: ADB over Wi-Fi
- ADB device example: `10.115.107.184:5555`
- YouTube package: `com.google.android.youtube.tv`
- MCP SDK: Installed and working.
- MCP transport: STDIO.
- LLM provider: Google Gemini.
- Existing architecture: Python controllers + MCP server.

The device address must remain configurable. Never permanently hardcode the example IP.

Existing project contains components such as:

- `ADBClient`
- `TVRemote`
- `YouTubeController`
- `mcp_server.py`
- `main.py`

Inspect the actual files before making changes.

## 2. Feature A: TV Screenshot Capture

Implement a reusable screenshot method inside `ADBClient`.

Requirements:

- Use ADB `exec-out screencap -p`.
- Save the PNG image locally on Ubuntu.
- Support a configurable output path.
- Use the existing ADB device configuration.
- Implement timeout handling.
- Handle connection errors.
- Validate that the resulting file is a valid PNG.
- Avoid creating unnecessary temporary files.
- Return the screenshot path and useful metadata.

Example:

```python
image = adb.screenshot("screenshots/tv_screen.png")
```

Expected information:

```json
{
  "success": true,
  "path": "screenshots/tv_screen.png",
  "width": 1280,
  "height": 720,
  "format": "PNG"
}
```

Do not assume a fixed screen resolution.

## 3. Feature B: Image Processing and OCR

Use:

- Tesseract OCR as the OCR engine.
- pytesseract as the Python interface.
- Pillow for image processing.

Requirements:

- Extract text from screenshots.
- Preserve useful text positions and bounding boxes.
- Allow image cropping.
- Allow preprocessing when necessary.
- Handle missing OCR dependencies gracefully.

Do not make OCR the only source of screen understanding.

## 4. Feature C: YouTube Advertisement Detection

Implement an advertisement detection component.

Suggested file:

`homeos/observation/ad_detector.py`

It should identify:

- Advertisement indicators.
- Advertisement countdown text.
- Skip Ads button.
- Non-skippable advertisement indicators.
- Normal YouTube video playback.

Use OCR text and screen coordinates.

Important rules:

- Do not assume every YouTube screen is an advertisement.
- Do not assume an advertisement is skippable.
- Do not click a button based only on its text appearing somewhere in an unrelated screen.
- Confirm that the detected Skip Ads control is actually visible.
- Use screenshot evidence before acting.
- Avoid repeatedly clicking the same button.

Return structured results:

```json
{
  "is_ad": true,
  "is_skippable": true,
  "skip_button_detected": true,
  "button_position": {
    "x": 1100,
    "y": 650
  },
  "confidence": 0.95
}
```

The confidence must be based on actual evidence, not an invented constant.

If confidence is insufficient, return an uncertain result rather than clicking.

## 5. Feature D: Automatic Skip Ads

Suggested file:

`homeos/observation/ad_skipper.py`

Implement a controlled workflow:

1. Capture the TV screenshot.
2. Extract screen text.
3. Detect whether an advertisement is playing.
4. Determine whether Skip Ads is visible.
5. Locate the Skip Ads button.
6. Navigate to it using approved TV controls.
7. Select it.
8. Capture another screenshot.
9. Verify whether the advertisement ended.
10. Return the result.

Important:

The TV remote is D-pad based.

Do not assume that the screen button's pixel coordinates correspond directly to D-pad navigation.

Use OCR coordinates as visual evidence, then implement a safe navigation strategy.

If exact button navigation cannot be determined, report that the button was detected but could not be safely selected.

Do not use blind fixed sequences such as pressing Down five times.

Handle:

- Countdown still running.
- Skip button unavailable.
- Advertisement ended naturally.
- Button not detected.
- Navigation failure.
- Screenshot failure.
- TV disconnection.

Never interfere with normal video playback.

## 6. Feature E: MCP Integration

Extend the existing MCP server without removing existing tools.

Add:

### `tv_take_screenshot`

Captures the current TV screen.

### `tv_read_screen`

Returns OCR text and relevant screen information.

### `youtube_detect_ad`

Checks whether a YouTube advertisement is visible and whether it can be skipped.

### `youtube_skip_ad`

Attempts to skip a detected advertisement using the controlled observation and verification workflow.

Use the existing MCP SDK version and API.

Do not assume an older FastMCP interface.

Keep tool descriptions clear so Gemini understands when each tool should be used.

Never expose arbitrary shell or ADB command execution to the LLM.

## 7. Feature F: Gemini Integration Readiness

Design the tools so Gemini can later use them in a closed-loop agent.

Expected interaction:

User:
"Skip the YouTube ad."

Gemini:
Calls `youtube_detect_ad`.

HomeOS:
Returns actual observation results.

Gemini:
Calls `youtube_skip_ad` only when appropriate.

HomeOS:
Captures a new screenshot and verifies the outcome.

Gemini:
Reports the actual result.

Gemini must never claim that an advertisement was skipped without verification.

## 8. Architecture

Keep responsibilities separated:

```text
homeos/
│
├── ai/
│
├── observation/
│   ├── __init__.py
│   ├── screenshot.py
│   ├── screen_reader.py
│   ├── ad_detector.py
│   └── ad_skipper.py
│
├── adb.py
├── tv.py
├── youtube.py
├── mcp_server.py
│
└── cli.py

main.py
```

Adapt this structure to the existing project rather than moving working files unnecessarily.

## 9. Engineering Requirements

- Maintainable and modular Python code.
- Reuse existing ADBClient and TVRemote.
- Follow object-oriented design where appropriate.
- Avoid duplicate ADB implementations.
- Use meaningful exceptions.
- Add logging.
- Validate inputs.
- Use configurable paths and timeouts.
- Avoid unnecessary dependencies.
- Do not break existing MCP tools.
- Do not introduce arbitrary shell access.
- Keep Ubuntu resource usage low.

## 10. Testing

Create tests for:

1. Screenshot capture.
2. PNG validation.
3. OCR extraction.
4. Advertisement detection.
5. Skip button detection.
6. Advertisement not skippable.
7. Screenshot failure.
8. TV disconnection.
9. Skip action verification.

Separate unit tests using sample images from real-TV integration tests.

Do not claim that automatic skipping works until tested against actual screenshots from the TCL TV.

## 11. Development Workflow

Follow this exact sequence:

1. Inspect the existing repository.
2. Explain the existing architecture
