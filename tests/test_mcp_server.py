import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from mcp import ClientSession, StdioServerParameters, stdio_client
from mcp.server.mcpserver.exceptions import ToolError

from homeos.adb import ADBClient
from homeos.mcp_server import APPROVED_BUTTONS, SERVER_INSTRUCTIONS, create_server
from homeos.tv import TVRemote
from homeos.youtube import YouTubeController

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class TestADBClient(unittest.TestCase):
    def test_timeout_raises_runtime_error(self):
        adb = ADBClient(device_id="10.133.235.184", timeout=2)
        with patch("homeos.adb.subprocess.run", side_effect=subprocess.TimeoutExpired("adb", 2)):
            with self.assertRaises(RuntimeError) as ctx:
                adb.shell("dumpsys", "audio")
        self.assertIn("timed out", str(ctx.exception))

    def test_missing_adb_binary_raises_runtime_error(self):
        adb = ADBClient()
        with patch("homeos.adb.subprocess.run", side_effect=FileNotFoundError()):
            with self.assertRaises(RuntimeError) as ctx:
                adb.get_devices()
        self.assertIn("not found", str(ctx.exception))

    def test_nonzero_exit_raises_runtime_error(self):
        adb = ADBClient(device_id="10.133.235.184")
        completed = subprocess.CompletedProcess(
            args=["adb"], returncode=1, stdout="", stderr="device offline"
        )
        with patch("homeos.adb.subprocess.run", return_value=completed):
            with self.assertRaises(RuntimeError) as ctx:
                adb.shell("input", "keyevent", "KEYCODE_HOME")
        self.assertIn("device offline", str(ctx.exception))

    def test_run_bytes_returns_binary_stdout(self):
        adb = ADBClient(device_id="10.133.235.184")
        completed = subprocess.CompletedProcess(
            args=["adb"], returncode=0, stdout=b"\x89PNG\r\n\x1a\nDATA", stderr=b""
        )
        with patch("homeos.adb.subprocess.run", return_value=completed):
            self.assertEqual(adb.run_bytes("exec-out", "screencap", "-p"), b"\x89PNG\r\n\x1a\nDATA")


class TestTVRemote(unittest.TestCase):
    def test_get_volume_prefers_stream_music(self):
        adb = MagicMock()
        adb.shell.return_value = "\n".join(
            [
                "- STREAM_VOICE_CALL:",
                "  Muted: false",
                "  Min: 1",
                "  Max: 5",
                "  streamVolume: 3",
                "- STREAM_MUSIC:",
                "  Muted: true",
                "  Min: 0",
                "  Max: 100",
                "  streamVolume: 24",
                "- STREAM_ALARM:",
                "  Muted: false",
                "  Min: 0",
                "  Max: 7",
                "  streamVolume: 6",
            ]
        )
        tv = TVRemote(adb)
        self.assertEqual(
            tv.get_volume(),
            {"current": 24, "minimum": 0, "maximum": 100, "muted": True},
        )
        adb.shell.assert_called_once_with("dumpsys", "audio")

    def test_get_volume_raises_on_unparseable_output(self):
        adb = MagicMock()
        adb.shell.return_value = "no audio info"
        tv = TVRemote(adb)
        with self.assertRaises(RuntimeError):
            tv.get_volume()

    def test_set_volume_validation(self):
        adb = MagicMock()
        tv = TVRemote(adb)
        self.assertEqual(tv.set_volume(35), "Volume set to 35%")
        adb.shell.assert_called_once_with(
            "cmd", "media_session", "volume", "--stream", "3", "--set", "35"
        )
        for bad in (-1, 101, True):
            with self.assertRaises(ValueError):
                tv.set_volume(bad)

    def test_get_now_playing_parses_active_session_and_foreground(self):
        adb = MagicMock()
        adb.shell.side_effect = [
            "\n".join(
                [
                    "  Sessions Stack - have 1 sessions:",
                    "    starboard_media com.google.android.youtube.tv/starboard_media (userId=0)",
                    "      package=com.google.android.youtube.tv",
                    "      active=true",
                    "      state=PlaybackState {state=3, position=12345, speed=1.0}",
                    "      metadata: size=3, description=MUTTON KABSA, Village Food Channel, null",
                    "  User Records:",
                ]
            ),
            "  mResumedActivity: ActivityRecord{abc u0 com.google.android.youtube.tv/.MainActivity t1}",
        ]
        tv = TVRemote(adb)
        self.assertEqual(
            tv.get_now_playing(),
            {
                "active": True,
                "package": "com.google.android.youtube.tv",
                "state": "playing",
                "title": "MUTTON KABSA, Village Food Channel, null",
                "position_ms": 12345,
                "foreground_app": "com.google.android.youtube.tv",
            },
        )

    def test_screenshot_strips_leading_noise_and_validates_png(self):
        import io
        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (16, 16), (0, 0, 0)).save(buf, format="PNG")
        valid_png = buf.getvalue()

        adb = MagicMock()
        adb.run_bytes.return_value = b"Init wrapper sys mutex\n" + valid_png
        tv = TVRemote(adb)
        self.assertEqual(tv.screenshot(), valid_png)

        adb.run_bytes.return_value = b"not a png"
        with self.assertRaises(RuntimeError):
            tv.screenshot()


class TestYouTubeController(unittest.TestCase):
    def test_extract_video_id_accepts_valid_inputs_and_rejects_bad_urls(self):
        self.assertEqual(YouTubeController.extract_video_id("yGmvB1KH7Pg"), "yGmvB1KH7Pg")
        self.assertEqual(
            YouTubeController.extract_video_id("https://www.youtube.com/watch?v=yGmvB1KH7Pg"),
            "yGmvB1KH7Pg",
        )
        self.assertEqual(
            YouTubeController.extract_video_id("https://youtu.be/yGmvB1KH7Pg?si=abc"),
            "yGmvB1KH7Pg",
        )
        self.assertEqual(
            YouTubeController.extract_video_id("https://youtube.com/shorts/yGmvB1KH7Pg"),
            "yGmvB1KH7Pg",
        )
        for bad in ("", "not-an-id", "https://evil.example/watch?v=yGmvB1KH7Pg", "javascript:alert(1)"):
            with self.assertRaises(ValueError):
                YouTubeController.extract_video_id(bad)

    def test_play_video_uses_youtube_tv_package(self):
        adb = MagicMock()
        yt = YouTubeController(adb)
        url = yt.play_video("yGmvB1KH7Pg")
        self.assertEqual(url, "https://www.youtube.com/watch?v=yGmvB1KH7Pg")
        adb.shell.assert_any_call("input", "keyevent", "KEYCODE_WAKEUP")
        adb.shell.assert_any_call(
            "am",
            "start",
            "-a",
            "android.intent.action.VIEW",
            "-d",
            "https://www.youtube.com/watch?v=yGmvB1KH7Pg",
            "-p",
            YouTubeController.PACKAGE,
        )

    def test_find_videos_and_channel_latest_rss(self):
        adb = MagicMock()
        yt = YouTubeController(adb)
        fake_yt_initial = {
            "contents": [
                {
                    "channelRenderer": {
                        "channelId": "UCuSD-BXA1p8S3HfE8LsEkHA",
                    }
                },
                {
                    "videoRenderer": {
                        "videoId": "abc12345678",
                        "title": {"runs": [{"text": "Search Video"}]},
                        "ownerText": {"runs": [{"text": "Some Channel"}]},
                        "publishedTimeText": {"simpleText": "3 days ago"},
                        "lengthText": {"simpleText": "5:10"},
                    }
                },
            ]
        }
        fake_html = f"<html><script>var ytInitialData = {json.dumps(fake_yt_initial)};</script></html>"
        fake_rss = """<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">
          <title>Village Food Channel</title>
          <entry>
            <yt:videoId>yGmvB1KH7Pg</yt:videoId>
            <title>MUTTON KABSA</title>
            <published>2026-12-03T13:15:31+00:00</published>
          </entry>
        </feed>"""

        with patch.object(YouTubeController, "_fetch_url", side_effect=[fake_html, fake_html, fake_rss]):
            normal = yt.find_videos("Search Video", limit=3, latest_from_channel=False)
            self.assertEqual(len(normal), 1)
            self.assertEqual(normal[0]["video_id"], "abc12345678")

            latest = yt.find_videos("Village Food Channel", limit=3, latest_from_channel=True)
            self.assertEqual(len(latest), 1)
            self.assertEqual(latest[0]["video_id"], "yGmvB1KH7Pg")
            self.assertEqual(latest[0]["channel"], "Village Food Channel")


class TestMCPServerTools(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.adb = MagicMock(spec=ADBClient)
        self.adb.device_id = "10.133.235.184"
        self.tv = MagicMock(spec=TVRemote)
        self.youtube = MagicMock(spec=YouTubeController)
        self.youtube.PACKAGE = YouTubeController.PACKAGE
        self.server = create_server(adb=self.adb, tv=self.tv, youtube=self.youtube)

    async def test_all_expected_tools_registered(self):
        tools = await self.server.list_tools()
        names = {tool.name for tool in tools}
        expected = {
            "tv_get_volume",
            "tv_get_now_playing",
            "tv_screenshot",
            "tv_take_screenshot",
            "tv_read_screen",
            "tv_set_volume",
            "tv_volume_up",
            "tv_volume_down",
            "tv_mute",
            "tv_press_button",
            "tv_go_home",
            "tv_go_back",
            "youtube_open",
            "youtube_find_videos",
            "youtube_play_video",
            "youtube_detect_ad",
            "youtube_skip_ad",
            "youtube_search",
            "youtube_play_pause",
            "youtube_next_video",
            "youtube_previous_video",
            "youtube_forward_10_seconds",
            "youtube_rewind_10_seconds",
        }
        self.assertEqual(names, expected)
        for tool in tools:
            self.assertTrue(tool.description, f"Missing description for {tool.name}")

    async def test_capabilities_usage_guide_and_prompt(self):
        resources = await self.server.list_resources()
        uris = {str(r.uri) for r in resources}
        self.assertIn("homeos://tv/capabilities", uris)
        self.assertIn("homeos://tv/usage-guide", uris)

        contents = await self.server.read_resource("homeos://tv/capabilities")
        payload = json.loads(contents[0].content)
        self.assertEqual(payload["device_id"], "10.133.235.184")
        self.assertEqual(payload["approved_buttons"], list(APPROVED_BUTTONS))
        self.assertEqual(payload["youtube_package"], "com.google.android.youtube.tv")

        guide = await self.server.read_resource("homeos://tv/usage-guide")
        self.assertEqual(guide[0].content, SERVER_INSTRUCTIONS)

        prompts = await self.server.list_prompts()
        self.assertIn("find_and_play_video", {p.name for p in prompts})
        rendered = await self.server.get_prompt(
            "find_and_play_video", {"request": "play M4Tech latest video"}
        )
        self.assertIn("youtube_find_videos", rendered.messages[0].content.text)

    async def test_tv_get_volume_success_and_error(self):
        self.tv.get_volume.return_value = {
            "current": 15,
            "minimum": 0,
            "maximum": 100,
            "muted": False,
        }
        result = await self.server.call_tool("tv_get_volume", {})
        self.assertFalse(result.is_error)
        self.assertEqual(
            result.structured_content,
            {"current": 15, "minimum": 0, "maximum": 100, "muted": False},
        )

        self.tv.get_volume.side_effect = RuntimeError("TV unreachable")
        with self.assertRaises(ToolError) as ctx:
            await self.server.call_tool("tv_get_volume", {})
        self.assertIn("TV unreachable", str(ctx.exception))

    async def test_tv_get_now_playing_and_screenshot(self):
        self.tv.get_now_playing.return_value = {
            "active": True,
            "package": "com.google.android.youtube.tv",
            "state": "playing",
            "title": "MUTTON KABSA",
            "position_ms": 5000,
            "foreground_app": "com.google.android.youtube.tv",
        }
        np = await self.server.call_tool("tv_get_now_playing", {})
        self.assertEqual(np.structured_content["state"], "playing")

        self.tv.screenshot.return_value = b"\x89PNG\r\n\x1a\nFAKEPNG"
        shot = await self.server.call_tool("tv_screenshot", {})
        self.assertEqual(shot.content[0].type, "image")
        self.assertEqual(shot.content[0].mime_type, "image/png")

    async def test_tv_set_volume_valid_and_invalid(self):
        self.tv.set_volume.return_value = "Volume set to 42%"
        result = await self.server.call_tool("tv_set_volume", {"level": 42})
        self.assertFalse(result.is_error)
        self.tv.set_volume.assert_called_once_with(42)

        for bad_level in (-5, 105, True, "loud"):
            with self.assertRaises(ToolError):
                await self.server.call_tool("tv_set_volume", {"level": bad_level})

    async def test_tv_simple_remote_tools(self):
        await self.server.call_tool("tv_volume_up", {})
        self.tv.volume_up.assert_called_once_with()

        await self.server.call_tool("tv_volume_down", {})
        self.tv.volume_down.assert_called_once_with()

        await self.server.call_tool("tv_mute", {})
        self.tv.mute.assert_called_once_with()

        await self.server.call_tool("tv_go_home", {})
        self.tv.home.assert_called_once_with()

        await self.server.call_tool("tv_go_back", {})
        self.tv.back.assert_called_once_with()

    async def test_tv_press_button_allowlist(self):
        for button in APPROVED_BUTTONS:
            result = await self.server.call_tool("tv_press_button", {"button": button})
            self.assertFalse(result.is_error)
            getattr(self.tv, button).assert_called_once_with()

        for disallowed in ("reboot", "KEYCODE_POWER", "shell rm -rf /", ""):
            with self.assertRaises(ToolError):
                await self.server.call_tool("tv_press_button", {"button": disallowed})

    async def test_youtube_tools_including_find_and_play(self):
        await self.server.call_tool("youtube_open", {})
        self.youtube.open.assert_called_once_with()

        self.youtube.find_videos.return_value = [
            {
                "video_id": "yGmvB1KH7Pg",
                "title": "MUTTON KABSA",
                "channel": "Village Food Channel",
                "published": "2026-12-03T13:15:31+00:00",
                "duration": "",
                "url": "https://www.youtube.com/watch?v=yGmvB1KH7Pg",
            }
        ]
        found = await self.server.call_tool(
            "youtube_find_videos",
            {"query": "Village Food Channel", "limit": 3, "latest_from_channel": True},
        )
        self.assertEqual(found.structured_content["videos"][0]["video_id"], "yGmvB1KH7Pg")
        self.youtube.find_videos.assert_called_once_with(
            "Village Food Channel", limit=3, latest_from_channel=True
        )

        self.youtube.play_video.return_value = "https://www.youtube.com/watch?v=yGmvB1KH7Pg"
        played = await self.server.call_tool(
            "youtube_play_video", {"video_id_or_url": "yGmvB1KH7Pg"}
        )
        self.assertIn("yGmvB1KH7Pg", played.content[0].text)
        self.youtube.play_video.assert_called_once_with("yGmvB1KH7Pg")

        await self.server.call_tool("youtube_search", {"query": "  M4Tech  "})
        self.youtube.search.assert_called_once_with("M4Tech")

        for bad_query in ("", "   "):
            with self.assertRaises(ToolError):
                await self.server.call_tool("youtube_search", {"query": bad_query})
            with self.assertRaises(ToolError):
                await self.server.call_tool("youtube_find_videos", {"query": bad_query})

        await self.server.call_tool("youtube_play_pause", {})
        self.youtube.play_pause.assert_called_once_with()

        await self.server.call_tool("youtube_next_video", {})
        self.youtube.next_video.assert_called_once_with()

        await self.server.call_tool("youtube_previous_video", {})
        self.youtube.previous_video.assert_called_once_with()

        await self.server.call_tool("youtube_forward_10_seconds", {})
        self.youtube.forward_10_seconds.assert_called_once_with()

        await self.server.call_tool("youtube_rewind_10_seconds", {})
        self.youtube.rewind_10_seconds.assert_called_once_with()


class TestMCPStdioIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_handshake_and_validation(self):
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "homeos.mcp_server"],
            cwd=str(PROJECT_ROOT),
        )
        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                init_result = await session.initialize()
                self.assertEqual(init_result.server_info.name, "homeos")
                self.assertIn("youtube_find_videos", init_result.instructions)

                tools_result = await session.list_tools()
                self.assertEqual(len(tools_result.tools), 23)

                resource_result = await session.read_resource("homeos://tv/capabilities")
                caps = json.loads(resource_result.contents[0].text)
                self.assertIn("select", caps["approved_buttons"])

                bad_volume = await session.call_tool("tv_set_volume", {"level": 105})
                self.assertTrue(bad_volume.is_error)

                bad_button = await session.call_tool(
                    "tv_press_button", {"button": "shell reboot"}
                )
                self.assertTrue(bad_button.is_error)


if __name__ == "__main__":
    unittest.main()
