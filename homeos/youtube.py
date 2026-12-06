import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


class YouTubeController:
    """YouTube actions. The ADB communication is reused from ADBClient."""

    PACKAGE = "com.google.android.youtube.tv"
    _VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
    _ALLOWED_HOSTS = {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
    }

    def __init__(self, adb):
        self.adb = adb

    def _wake_tv(self):
        """Wake the TV if it is showing the Android backdrop/screensaver."""
        self.adb.shell("input", "keyevent", "KEYCODE_WAKEUP")

    def open(self):
        self._wake_tv()
        return self.adb.shell("monkey", "-p", self.PACKAGE, "1")

    def search(self, query):
        if not query.strip():
            raise ValueError("Search query cannot be empty.")

        self._wake_tv()
        encoded_query = urllib.parse.quote_plus(query)
        url = f"https://www.youtube.com/results?search_query={encoded_query}"

        result = self.adb.run(
            "shell", "am", "start",
            "-a", "android.intent.action.VIEW",
            "-d", url,
            "-p", self.PACKAGE,
        )
        time.sleep(2)
        return result

    def play_pause(self):
        self.adb.shell("input", "keyevent", "KEYCODE_MEDIA_PLAY_PAUSE")

    def next_video(self):
        self.adb.shell("input", "keyevent", "KEYCODE_MEDIA_NEXT")

    def previous_video(self):
        self.adb.shell("input", "keyevent", "KEYCODE_MEDIA_PREVIOUS")

    def forward_10_seconds(self):
        # On the tested TV, the first press opens the seek overlay;
        # the second selects the 10-second jump; Enter confirms it.
        self.adb.shell("input", "keyevent", "KEYCODE_MEDIA_FAST_FORWARD")
        time.sleep(0.3)
        self.adb.shell("input", "keyevent", "KEYCODE_MEDIA_FAST_FORWARD")
        time.sleep(0.3)
        self.adb.shell("input", "keyevent", "KEYCODE_ENTER")

    def rewind_10_seconds(self):
        self.adb.shell("input", "keyevent", "KEYCODE_MEDIA_REWIND")
        time.sleep(0.3)
        self.adb.shell("input", "keyevent", "KEYCODE_MEDIA_REWIND")
        time.sleep(0.3)
        self.adb.shell("input", "keyevent", "KEYCODE_ENTER")

    @classmethod
    def extract_video_id(cls, video_id_or_url):
        """Extract and validate a YouTube 11-character video ID from an ID or URL."""
        raw = (video_id_or_url or "").strip()
        if not raw:
            raise ValueError("Video ID or URL cannot be empty.")

        if cls._VIDEO_ID_RE.match(raw):
            return raw

        parsed = urllib.parse.urlparse(raw)
        host = (parsed.netloc or "").lower()
        if parsed.scheme not in ("http", "https") or host not in cls._ALLOWED_HOSTS:
            raise ValueError(
                "Provide a valid 11-character YouTube video ID or a youtube.com / youtu.be URL."
            )

        candidate = None
        if host == "youtu.be":
            candidate = parsed.path.strip("/").split("/")[0]
        elif parsed.path == "/watch":
            candidate = urllib.parse.parse_qs(parsed.query).get("v", [None])[0]
        elif parsed.path.startswith(("/shorts/", "/embed/", "/live/")):
            parts = [part for part in parsed.path.split("/") if part]
            if len(parts) >= 2:
                candidate = parts[1]

        if not candidate or not cls._VIDEO_ID_RE.match(candidate):
            raise ValueError(f"Could not extract a valid YouTube video ID from: {video_id_or_url!r}")

        return candidate

    def play_video(self, video_id_or_url):
        """Play a specific YouTube video by ID or URL on the TV."""
        video_id = self.extract_video_id(video_id_or_url)
        watch_url = f"https://www.youtube.com/watch?v={video_id}"
        self._wake_tv()
        self.adb.shell(
            "am", "start",
            "-a", "android.intent.action.VIEW",
            "-d", watch_url,
            "-p", self.PACKAGE,
        )
        return watch_url

    @staticmethod
    def _fetch_url(url, timeout=8):
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Failed to query YouTube: {exc}") from exc

    @classmethod
    def _fetch_channel_latest(cls, channel_id, limit):
        feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={urllib.parse.quote(channel_id)}"
        xml_text = cls._fetch_url(feed_url)
        root = ET.fromstring(xml_text)
        ns = {
            "atom": "http://www.w3.org/2005/Atom",
            "yt": "http://www.youtube.com/xml/schemas/2015",
        }
        channel_title_el = root.find("atom:title", ns)
        channel_name = channel_title_el.text.strip() if channel_title_el is not None and channel_title_el.text else ""

        videos = []
        for entry in root.findall("atom:entry", ns)[:limit]:
            vid_el = entry.find("yt:videoId", ns)
            title_el = entry.find("atom:title", ns)
            pub_el = entry.find("atom:published", ns)
            if vid_el is None or not vid_el.text or title_el is None or not title_el.text:
                continue
            vid = vid_el.text.strip()
            videos.append(
                {
                    "video_id": vid,
                    "title": title_el.text.strip(),
                    "channel": channel_name,
                    "published": pub_el.text.strip() if pub_el is not None and pub_el.text else "",
                    "duration": "",
                    "url": f"https://www.youtube.com/watch?v={vid}",
                }
            )
        return videos

    def find_videos(self, query, limit=5, latest_from_channel=False):
        """Find matching YouTube videos (or a channel's newest uploads) without changing TV state."""
        cleaned = (query or "").strip()
        if not cleaned:
            raise ValueError("Search query cannot be empty.")
        if isinstance(limit, bool) or not 1 <= int(limit) <= 10:
            raise ValueError("Limit must be an integer between 1 and 10.")
        limit = int(limit)

        search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(cleaned)}"
        html = self._fetch_url(search_url)
        match = re.search(r"var ytInitialData = (\{.*?\});</script>", html)
        if not match:
            raise RuntimeError("Could not parse YouTube search results.")

        data = json.loads(match.group(1))
        videos = []
        channel_ids = []
        owner_channel_ids = []

        def walk(node):
            if isinstance(node, dict):
                if "videoRenderer" in node:
                    v = node["videoRenderer"]
                    vid = v.get("videoId")
                    title = "".join(run.get("text", "") for run in v.get("title", {}).get("runs", []))
                    owner_runs = v.get("ownerText", {}).get("runs", [])
                    channel = "".join(run.get("text", "") for run in owner_runs)
                    for run in owner_runs:
                        bid = run.get("navigationEndpoint", {}).get("browseEndpoint", {}).get("browseId")
                        if bid and bid.startswith("UC") and bid not in owner_channel_ids:
                            owner_channel_ids.append(bid)
                    published = v.get("publishedTimeText", {}).get("simpleText", "")
                    duration = v.get("lengthText", {}).get("simpleText", "")
                    if vid and title:
                        videos.append(
                            {
                                "video_id": vid,
                                "title": title,
                                "channel": channel,
                                "published": published,
                                "duration": duration,
                                "url": f"https://www.youtube.com/watch?v={vid}",
                            }
                        )
                elif "channelRenderer" in node:
                    cid = node["channelRenderer"].get("channelId")
                    if cid and cid not in channel_ids:
                        channel_ids.append(cid)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(data)

        resolved_channels = channel_ids or owner_channel_ids
        if latest_from_channel and resolved_channels:
            try:
                channel_videos = self._fetch_channel_latest(resolved_channels[0], limit)
                if channel_videos:
                    return channel_videos
            except (RuntimeError, ET.ParseError):
                pass

        return videos[:limit]
