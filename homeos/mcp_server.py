import json
import os
import sys
from pathlib import Path
from typing import Annotated, Callable, Literal, TypedDict, TypeVar

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field, StrictInt

if __name__ == "__main__" and __package__ is None:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from homeos.adb import ADBClient
from homeos.observation import AdDetector, AdSkipper, ScreenReader, ScreenshotCapture
from homeos.tv import TVRemote
from homeos.youtube import YouTubeController

T = TypeVar("T")

ApprovedButton = Literal[
    "up",
    "down",
    "left",
    "right",
    "select",
    "back",
    "home",
    "volume_up",
    "volume_down",
    "mute",
    "play_pause",
]

APPROVED_BUTTONS: tuple[str, ...] = (
    "up",
    "down",
    "left",
    "right",
    "select",
    "back",
    "home",
    "volume_up",
    "volume_down",
    "mute",
    "play_pause",
)

SERVER_INSTRUCTIONS = (
    "You control the user's Android TV and YouTube TV app through HomeOS over ADB.\n\n"
    "Recommended workflows:\n"
    "1. Find and play a specific video or a channel's latest video:\n"
    "   - First call `youtube_find_videos(query=..., latest_from_channel=...)` "
    "(set `latest_from_channel=True` when the user asks for the latest/newest video "
    "from a channel like 'Village Food Channel' or 'M4Tech'; otherwise leave it False).\n"
    "   - Pick the matching item from the returned `videos` list and call "
    "`youtube_play_video(video_id_or_url=...)` to start playback directly on the TV.\n"
    "   - Optionally call `tv_get_now_playing()` to confirm playback state and title.\n"
    "2. YouTube advertisement detection & skipping (closed-loop):\n"
    "   - When asked to check or skip an ad, call `youtube_detect_ad()` first.\n"
    "   - Only call `youtube_skip_ad()` when `is_ad=True` and `is_skippable=True`.\n"
    "   - Never claim an advertisement was skipped unless `youtube_skip_ad()` returns "
    "`skipped=True` and `verified=True`. Report the actual status if countdown is still "
    "running, skip is unavailable, or OCR is unavailable.\n"
    "3. Screen observation & TV menu navigation:\n"
    "   - Use `tv_take_screenshot()` to save a PNG screenshot and get dimensions.\n"
    "   - Use `tv_read_screen()` for OCR text + bounding boxes combined with media state.\n"
    "   - Use `tv_screenshot()` when a vision-capable model needs the raw PNG image.\n"
    "   - Use `youtube_search` only when the user wants search results displayed on screen.\n"
    "   - Only pass approved button names to `tv_press_button`.\n"
    "4. Volume & playback control:\n"
    "   - Check `tv_get_volume` before large volume changes; `tv_set_volume` takes 0..100.\n"
    "   - Use `youtube_play_pause`, `youtube_forward_10_seconds`, `youtube_rewind_10_seconds`, "
    "`youtube_next_video`, and `youtube_previous_video` for playback control."
)


class VolumeStatus(TypedDict):
    """Volume state returned by TVRemote.get_volume."""

    current: int
    minimum: int
    maximum: int
    muted: bool


class NowPlayingStatus(TypedDict):
    """Playback and foreground app state returned by TVRemote.get_now_playing."""

    active: bool
    package: str | None
    state: str
    title: str | None
    position_ms: int | None
    foreground_app: str | None


class VideoItem(TypedDict):
    """A single YouTube video candidate returned by YouTubeController.find_videos."""

    video_id: str
    title: str
    channel: str
    published: str
    duration: str
    url: str


class VideoSearchResponse(TypedDict):
    """Search result payload returned by youtube_find_videos."""

    query: str
    latest_from_channel: bool
    videos: list[VideoItem]


class ScreenshotMetadata(TypedDict):
    """Metadata returned by tv_take_screenshot."""

    success: bool
    path: str
    width: int
    height: int
    format: str


class OCRLineItem(TypedDict):
    """Positioned OCR text line."""

    text: str
    x: int
    y: int
    width: int
    height: int
    center_x: int
    center_y: int
    confidence: float


class ScreenObservation(TypedDict):
    """Combined OCR and TV media state returned by tv_read_screen."""

    ocr_available: bool
    error: str | None
    path: str
    width: int
    height: int
    text: str
    lines: list[OCRLineItem]
    now_playing: NowPlayingStatus


class ButtonPosition(TypedDict):
    """Screen coordinates of a detected UI button."""

    x: int
    y: int


class AdDetectionResult(TypedDict):
    """Structured YouTube advertisement detection result."""

    is_ad: bool
    is_skippable: bool
    skip_button_detected: bool
    button_position: ButtonPosition | None
    confidence: float
    uncertain: bool
    ocr_available: bool
    countdown_text: str | None
    indicators: list[str]
    reason: str
    screenshot_path: str


class AdSkipResult(TypedDict):
    """Structured outcome returned by youtube_skip_ad."""

    status: str
    ad_detected: bool
    skipped: bool
    verified: bool
    message: str
    before: dict | None
    after: dict | None
    screenshot: dict | None


def _execute(action: Callable[[], T]) -> T:
    """Run a controller action and translate expected errors into MCP ToolError."""
    try:
        return action()
    except ToolError:
        raise
    except (ValueError, RuntimeError, OSError) as exc:
        raise ToolError(str(exc)) from exc


def create_server(
    device_id: str | None = None,
    *,
    adb: ADBClient | None = None,
    tv: TVRemote | None = None,
    youtube: YouTubeController | None = None,
    screenshot_capture: ScreenshotCapture | None = None,
    screen_reader: ScreenReader | None = None,
    ad_detector: AdDetector | None = None,
    ad_skipper: AdSkipper | None = None,
) -> MCPServer:
    """Create and configure the HomeOS MCP server using existing controllers."""
    resolved_device_id = device_id if device_id is not None else os.getenv("HOMEOS_TV_DEVICE")
    adb_client = adb or ADBClient(device_id=resolved_device_id)
    tv_remote = tv or TVRemote(adb_client)
    youtube_controller = youtube or YouTubeController(adb_client)
    capture_service = screenshot_capture or ScreenshotCapture(adb_client)
    reader_service = screen_reader or ScreenReader()
    detector_service = ad_detector or AdDetector(youtube_package=youtube_controller.PACKAGE)
    skipper_service = ad_skipper or AdSkipper(
        capture_service,
        reader_service,
        detector_service,
        tv_remote,
    )

    button_actions: dict[str, Callable[[], None]] = {
        "up": tv_remote.up,
        "down": tv_remote.down,
        "left": tv_remote.left,
        "right": tv_remote.right,
        "select": tv_remote.select,
        "back": tv_remote.back,
        "home": tv_remote.home,
        "volume_up": tv_remote.volume_up,
        "volume_down": tv_remote.volume_down,
        "mute": tv_remote.mute,
        "play_pause": tv_remote.play_pause,
    }

    mcp = MCPServer(
        name="homeos",
        title="HomeOS TV & YouTube MCP Server",
        description="Control an Android TV and YouTube TV app through HomeOS over ADB.",
        instructions=SERVER_INSTRUCTIONS,
    )

    @mcp.resource(
        "homeos://tv/capabilities",
        name="tv_capabilities",
        title="HomeOS TV Capabilities",
        description="Supported TV buttons, YouTube package, and configured ADB target.",
        mime_type="application/json",
    )
    def tv_capabilities() -> str:
        """Expose static HomeOS capability metadata as an MCP resource."""
        return json.dumps(
            {
                "device_id": adb_client.device_id or "default",
                "approved_buttons": list(APPROVED_BUTTONS),
                "volume_range": {"min": 0, "max": 100},
                "youtube_package": youtube_controller.PACKAGE,
            },
            indent=2,
        )

    @mcp.resource(
        "homeos://tv/usage-guide",
        name="tv_usage_guide",
        title="HomeOS LLM Usage Guide",
        description="Step-by-step instructions for finding and playing YouTube videos and verifying TV state.",
        mime_type="text/plain",
    )
    def tv_usage_guide() -> str:
        """Expose LLM usage context and workflow patterns as an MCP resource."""
        return SERVER_INSTRUCTIONS

    @mcp.prompt(
        name="find_and_play_video",
        title="Find and Play YouTube Video",
        description="Prompt template guiding the LLM to find a requested YouTube video or channel's latest upload and play it on the TV.",
    )
    def find_and_play_video_prompt(request: str) -> str:
        """Guide an LLM to resolve and play a user's video request via HomeOS tools."""
        return (
            f"User request: {request}\n\n"
            "Use HomeOS MCP tools to fulfill this on the TV:\n"
            "1. Call `youtube_find_videos` (set `latest_from_channel=True` if asking for a channel's latest video).\n"
            "2. Select the best matching `video_id` and call `youtube_play_video`.\n"
            "3. Call `tv_get_now_playing` to confirm the video is playing and report the title."
        )

    @mcp.tool(
        name="tv_get_volume",
        title="Get TV Volume",
        description="Get the Android TV's current volume level, minimum, maximum, and mute status.",
        annotations=ToolAnnotations(
            title="Get TV Volume",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def tv_get_volume() -> VolumeStatus:
        """Return current, minimum, maximum volume and mute state from the TV."""
        status = _execute(tv_remote.get_volume)
        return VolumeStatus(
            current=int(status["current"]),
            minimum=int(status["minimum"]),
            maximum=int(status["maximum"]),
            muted=bool(status["muted"]),
        )

    @mcp.tool(
        name="tv_get_now_playing",
        title="Get TV Now Playing",
        description=(
            "Inspect the Android TV's active media session (playing/paused state, title, "
            "position, package) and current foreground app."
        ),
        annotations=ToolAnnotations(
            title="Get TV Now Playing",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def tv_get_now_playing() -> NowPlayingStatus:
        """Return current media playback state and foreground app from the TV."""
        info = _execute(tv_remote.get_now_playing)
        return NowPlayingStatus(
            active=bool(info.get("active", False)),
            package=info.get("package"),
            state=str(info.get("state", "unknown")),
            title=info.get("title"),
            position_ms=info.get("position_ms"),
            foreground_app=info.get("foreground_app"),
        )

    @mcp.tool(
        name="tv_screenshot",
        title="Capture TV Screenshot",
        description=(
            "Capture a PNG screenshot of the Android TV UI so a vision-capable LLM can "
            "verify what is currently focused or displayed on screen."
        ),
        annotations=ToolAnnotations(
            title="Capture TV Screenshot",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def tv_screenshot() -> Image:
        """Capture the TV UI screen as a PNG image."""
        png_bytes = _execute(tv_remote.screenshot)
        return Image(data=png_bytes, format="png")

    @mcp.tool(
        name="tv_take_screenshot",
        title="Take and Save TV Screenshot",
        description=(
            "Capture the current Android TV screen as a validated PNG file on Ubuntu "
            "and return its file path, width, height, and format."
        ),
        annotations=ToolAnnotations(
            title="Take and Save TV Screenshot",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def tv_take_screenshot(
        output_path: Annotated[
            str,
            Field(
                min_length=1,
                description="Local output path for the saved PNG screenshot.",
            ),
        ] = "screenshots/tv_screen.png",
    ) -> ScreenshotMetadata:
        """Capture and save a TV screenshot using ADBClient."""
        meta = _execute(lambda: capture_service.capture(output_path))
        return ScreenshotMetadata(
            success=bool(meta["success"]),
            path=str(meta["path"]),
            width=int(meta["width"]),
            height=int(meta["height"]),
            format=str(meta["format"]),
        )

    @mcp.tool(
        name="tv_read_screen",
        title="Read TV Screen (OCR + State)",
        description=(
            "Capture a TV screenshot, extract OCR text and bounding-box coordinates, "
            "and include active media-session / foreground app context."
        ),
        annotations=ToolAnnotations(
            title="Read TV Screen (OCR + State)",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def tv_read_screen(
        output_path: Annotated[
            str,
            Field(
                min_length=1,
                description="Local output path for the captured screenshot before OCR.",
            ),
        ] = "screenshots/tv_screen.png",
        preprocess: Annotated[
            bool,
            Field(description="Whether to apply grayscale autocontrast preprocessing before OCR."),
        ] = True,
        crop_box: Annotated[
            list[StrictInt] | None,
            Field(
                description="Optional [left, top, right, bottom] pixel crop region.",
            ),
        ] = None,
    ) -> ScreenObservation:
        """Capture the TV screen and return OCR lines/positions plus now-playing state."""
        crop_tuple = tuple(crop_box) if crop_box is not None else None
        meta = _execute(lambda: capture_service.capture(output_path))
        ocr = _execute(
            lambda: reader_service.read(meta["path"], crop_box=crop_tuple, preprocess=preprocess)
        )
        now_playing = _execute(tv_remote.get_now_playing)
        return ScreenObservation(
            ocr_available=bool(ocr.get("ocr_available", False)),
            error=ocr.get("error"),
            path=str(ocr.get("path", meta["path"])),
            width=int(ocr.get("width") or meta["width"]),
            height=int(ocr.get("height") or meta["height"]),
            text=str(ocr.get("text", "")),
            lines=[
                OCRLineItem(
                    text=line["text"],
                    x=int(line["x"]),
                    y=int(line["y"]),
                    width=int(line["width"]),
                    height=int(line["height"]),
                    center_x=int(line["center_x"]),
                    center_y=int(line["center_y"]),
                    confidence=float(line["confidence"]),
                )
                for line in (ocr.get("lines") or [])
            ],
            now_playing=NowPlayingStatus(
                active=bool(now_playing.get("active", False)),
                package=now_playing.get("package"),
                state=str(now_playing.get("state", "unknown")),
                title=now_playing.get("title"),
                position_ms=now_playing.get("position_ms"),
                foreground_app=now_playing.get("foreground_app"),
            ),
        )

    @mcp.tool(
        name="youtube_detect_ad",
        title="Detect YouTube Advertisement",
        description=(
            "Capture a TV screenshot and combine OCR visual evidence with media session state "
            "to determine whether a YouTube ad is playing and whether Skip Ads is visible."
        ),
        annotations=ToolAnnotations(
            title="Detect YouTube Advertisement",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def youtube_detect_ad(
        output_path: Annotated[
            str,
            Field(min_length=1, description="Local path to save the inspected TV screenshot."),
        ] = "screenshots/tv_screen.png",
    ) -> AdDetectionResult:
        """Detect whether a YouTube ad and Skip Ads button are visible on screen."""
        meta = _execute(lambda: capture_service.capture(output_path))
        ocr = _execute(lambda: reader_service.read(meta["path"]))
        now_playing = _execute(tv_remote.get_now_playing)
        det = detector_service.detect(ocr, now_playing=now_playing)
        pos = det.get("button_position")
        return AdDetectionResult(
            is_ad=bool(det["is_ad"]),
            is_skippable=bool(det["is_skippable"]),
            skip_button_detected=bool(det["skip_button_detected"]),
            button_position=ButtonPosition(x=int(pos["x"]), y=int(pos["y"])) if pos else None,
            confidence=float(det["confidence"]),
            uncertain=bool(det["uncertain"]),
            ocr_available=bool(det["ocr_available"]),
            countdown_text=det.get("countdown_text"),
            indicators=list(det.get("indicators") or []),
            reason=str(det["reason"]),
            screenshot_path=str(meta["path"]),
        )

    @mcp.tool(
        name="youtube_skip_ad",
        title="Skip YouTube Advertisement",
        description=(
            "Run the controlled observation-navigation-verification workflow to skip a visible "
            "YouTube Skip Ads button, then capture another screenshot to verify whether the ad ended. "
            "Call youtube_detect_ad first and never claim an ad was skipped unless skipped=True and verified=True."
        ),
        annotations=ToolAnnotations(
            title="Skip YouTube Advertisement",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def youtube_skip_ad(
        output_path: Annotated[
            str,
            Field(min_length=1, description="Local path for observation screenshots."),
        ] = "screenshots/tv_screen.png",
    ) -> AdSkipResult:
        """Safely attempt to skip a YouTube advertisement and verify the outcome."""
        res = _execute(lambda: skipper_service.skip_ad(output_path))
        return AdSkipResult(
            status=str(res["status"]),
            ad_detected=bool(res["ad_detected"]),
            skipped=bool(res["skipped"]),
            verified=bool(res["verified"]),
            message=str(res["message"]),
            before=res.get("before"),
            after=res.get("after"),
            screenshot=res.get("screenshot"),
        )

    @mcp.tool(
        name="tv_set_volume",
        title="Set TV Volume",
        description="Set the Android TV media volume to an integer level between 0 and 100.",
        annotations=ToolAnnotations(
            title="Set TV Volume",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def tv_set_volume(
        level: Annotated[
            StrictInt,
            Field(ge=0, le=100, description="Target volume level (integer from 0 to 100)."),
        ],
    ) -> str:
        """Validate and set the TV volume level."""
        if isinstance(level, bool):
            raise ToolError("Volume level must be an integer between 0 and 100, not a boolean.")
        return _execute(lambda: tv_remote.set_volume(level))

    @mcp.tool(
        name="tv_volume_up",
        title="TV Volume Up",
        description="Increase the Android TV volume by one step.",
        annotations=ToolAnnotations(
            title="TV Volume Up",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def tv_volume_up() -> str:
        """Press volume up on the TV remote."""
        _execute(tv_remote.volume_up)
        return "Increased TV volume by one step."

    @mcp.tool(
        name="tv_volume_down",
        title="TV Volume Down",
        description="Decrease the Android TV volume by one step.",
        annotations=ToolAnnotations(
            title="TV Volume Down",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def tv_volume_down() -> str:
        """Press volume down on the TV remote."""
        _execute(tv_remote.volume_down)
        return "Decreased TV volume by one step."

    @mcp.tool(
        name="tv_mute",
        title="Mute / Unmute TV",
        description="Toggle mute on the Android TV.",
        annotations=ToolAnnotations(
            title="Mute / Unmute TV",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def tv_mute() -> str:
        """Toggle mute on the TV."""
        _execute(tv_remote.mute)
        return "Toggled TV mute."

    @mcp.tool(
        name="tv_press_button",
        title="Press TV Remote Button",
        description=(
            "Press an approved Android TV remote button: up, down, left, right, "
            "select, back, home, volume_up, volume_down, mute, or play_pause."
        ),
        annotations=ToolAnnotations(
            title="Press TV Remote Button",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def tv_press_button(
        button: Annotated[
            ApprovedButton,
            Field(
                description=(
                    "Approved remote button name: up, down, left, right, select, "
                    "back, home, volume_up, volume_down, mute, or play_pause."
                )
            ),
        ],
    ) -> str:
        """Press one of the approved TV remote buttons."""
        action = button_actions.get(button)
        if action is None:
            raise ToolError(
                f"Unsupported button {button!r}. Approved buttons: {', '.join(APPROVED_BUTTONS)}."
            )
        _execute(action)
        return f"Pressed TV button '{button}'."

    @mcp.tool(
        name="tv_go_home",
        title="TV Go Home",
        description="Navigate to the Android TV home screen.",
        annotations=ToolAnnotations(
            title="TV Go Home",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def tv_go_home() -> str:
        """Press Home on the TV remote."""
        _execute(tv_remote.home)
        return "Navigated to the TV home screen."

    @mcp.tool(
        name="tv_go_back",
        title="TV Go Back",
        description="Navigate back on the Android TV.",
        annotations=ToolAnnotations(
            title="TV Go Back",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def tv_go_back() -> str:
        """Press Back on the TV remote."""
        _execute(tv_remote.back)
        return "Navigated back on the TV."

    @mcp.tool(
        name="youtube_open",
        title="Open YouTube",
        description="Launch the YouTube app on the Android TV.",
        annotations=ToolAnnotations(
            title="Open YouTube",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )
    def youtube_open() -> str:
        """Open the YouTube Android TV application."""
        _execute(youtube_controller.open)
        return "Opened YouTube on the TV."

    @mcp.tool(
        name="youtube_find_videos",
        title="Find YouTube Videos",
        description=(
            "Search YouTube and return candidate videos (video_id, title, channel, "
            "published, url) without changing the TV screen. Set latest_from_channel=True "
            "when looking for the newest upload from a specific channel, then pass the "
            "chosen video_id or url to youtube_play_video."
        ),
        annotations=ToolAnnotations(
            title="Find YouTube Videos",
            readOnlyHint=True,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=True,
        ),
    )
    def youtube_find_videos(
        query: Annotated[
            str,
            Field(min_length=1, description="Video title, topic, or channel name to look up."),
        ],
        limit: Annotated[
            StrictInt,
            Field(ge=1, le=10, description="Maximum number of video results to return (1-10)."),
        ] = 5,
        latest_from_channel: Annotated[
            bool,
            Field(
                description=(
                    "Set True when the user asks for the latest/newest video from a channel "
                    "so results are ordered newest-first from that channel's upload feed."
                )
            ),
        ] = False,
    ) -> VideoSearchResponse:
        """Find YouTube videos or a channel's latest uploads for selection before playback."""
        cleaned = query.strip()
        if not cleaned:
            raise ToolError("Search query cannot be empty.")
        items = _execute(
            lambda: youtube_controller.find_videos(
                cleaned, limit=limit, latest_from_channel=latest_from_channel
            )
        )
        return VideoSearchResponse(
            query=cleaned,
            latest_from_channel=latest_from_channel,
            videos=[
                VideoItem(
                    video_id=item["video_id"],
                    title=item["title"],
                    channel=item.get("channel", ""),
                    published=item.get("published", ""),
                    duration=item.get("duration", ""),
                    url=item["url"],
                )
                for item in items
            ],
        )

    @mcp.tool(
        name="youtube_play_video",
        title="Play YouTube Video",
        description=(
            "Play a specific YouTube video directly on the Android TV using its "
            "11-character video_id or a youtube.com / youtu.be watch URL (typically "
            "obtained from youtube_find_videos)."
        ),
        annotations=ToolAnnotations(
            title="Play YouTube Video",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=True,
        ),
    )
    def youtube_play_video(
        video_id_or_url: Annotated[
            str,
            Field(
                min_length=1,
                description="11-character YouTube video ID or a valid youtube.com / youtu.be URL.",
            ),
        ],
    ) -> str:
        """Launch a specific YouTube video on the TV."""
        watch_url = _execute(lambda: youtube_controller.play_video(video_id_or_url))
        return f"Started playing YouTube video on TV: {watch_url}"

    @mcp.tool(
        name="youtube_search",
        title="Search YouTube on TV Screen",
        description=(
            "Open the YouTube search results page on the TV screen. Prefer "
            "youtube_find_videos + youtube_play_video when the goal is to play a specific video."
        ),
        annotations=ToolAnnotations(
            title="Search YouTube on TV Screen",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=True,
        ),
    )
    def youtube_search(
        query: Annotated[
            str,
            Field(min_length=1, description="Non-empty search query to display on YouTube TV."),
        ],
    ) -> str:
        """Open YouTube search results for the given query on the TV."""
        cleaned = query.strip()
        if not cleaned:
            raise ToolError("Search query cannot be empty.")
        _execute(lambda: youtube_controller.search(cleaned))
        return f"Opened YouTube search for '{cleaned}' on the TV."

    @mcp.tool(
        name="youtube_play_pause",
        title="YouTube Play / Pause",
        description="Toggle play or pause in YouTube on the Android TV.",
        annotations=ToolAnnotations(
            title="YouTube Play / Pause",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def youtube_play_pause() -> str:
        """Toggle playback in YouTube."""
        _execute(youtube_controller.play_pause)
        return "Toggled YouTube play/pause."

    @mcp.tool(
        name="youtube_next_video",
        title="YouTube Next Video",
        description="Skip to the next video in YouTube on the Android TV.",
        annotations=ToolAnnotations(
            title="YouTube Next Video",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def youtube_next_video() -> str:
        """Skip to the next YouTube video."""
        _execute(youtube_controller.next_video)
        return "Skipped to the next YouTube video."

    @mcp.tool(
        name="youtube_previous_video",
        title="YouTube Previous Video",
        description="Go back to the previous video in YouTube on the Android TV.",
        annotations=ToolAnnotations(
            title="YouTube Previous Video",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def youtube_previous_video() -> str:
        """Go to the previous YouTube video."""
        _execute(youtube_controller.previous_video)
        return "Returned to the previous YouTube video."

    @mcp.tool(
        name="youtube_forward_10_seconds",
        title="YouTube Forward 10 Seconds",
        description="Seek forward 10 seconds in the currently playing YouTube video.",
        annotations=ToolAnnotations(
            title="YouTube Forward 10 Seconds",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def youtube_forward_10_seconds() -> str:
        """Fast-forward YouTube playback by 10 seconds."""
        _execute(youtube_controller.forward_10_seconds)
        return "Forwarded YouTube video by 10 seconds."

    @mcp.tool(
        name="youtube_rewind_10_seconds",
        title="YouTube Rewind 10 Seconds",
        description="Rewind 10 seconds in the currently playing YouTube video.",
        annotations=ToolAnnotations(
            title="YouTube Rewind 10 Seconds",
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    def youtube_rewind_10_seconds() -> str:
        """Rewind YouTube playback by 10 seconds."""
        _execute(youtube_controller.rewind_10_seconds)
        return "Rewinded YouTube video by 10 seconds."

    return mcp


server = create_server()


def main() -> None:
    """Run the HomeOS MCP server over STDIO."""
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
