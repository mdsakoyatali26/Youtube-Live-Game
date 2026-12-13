"""YouTube Live Chat poller (YouTube Data API v3).

videoId --videos.list--> activeLiveChatId --liveChatMessages.list (paged)--> comments.

Quota notes (verified against Google's quota table): videos.list = 1 unit, liveChatMessages.list =
5 units, default project quota = 10,000 units/day. To save quota the poller only runs while a
question is open (YT_POLL_ONLY_WHEN_ACTIVE=1) and never polls faster than YT_MIN_POLL_MS or the
interval YouTube returns, whichever is larger.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from datetime import datetime
from typing import Awaitable, Callable

import httpx

from .config import Settings
from .text_utils import moderate_comment

log = logging.getLogger("quiz.youtube")
API = "https://www.googleapis.com/youtube/v3"

# Only avatars served by Google/YouTube image hosts are forwarded to the live screen.
_AVATAR_RE = re.compile(r"^https://[a-z0-9.-]*(ggpht\.com|googleusercontent\.com|ytimg\.com)/", re.IGNORECASE)


@dataclass
class ChatMessage:
    id: str
    channel_id: str
    name: str
    avatar: str
    text: str
    ts: float  # epoch seconds, from YouTube's publishedAt

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "avatar": self.avatar, "text": self.text, "ts": int(self.ts * 1000)}


def _parse_ts(value: str | None) -> float:
    if not value:
        return time.time()
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        trimmed = re.sub(r"(\.\d{1,6})\d*", r"\1", value.replace("Z", "+00:00"))
        try:
            return datetime.fromisoformat(trimmed).timestamp()
        except ValueError:
            return time.time()


class YouTubeChatPoller:
    def __init__(
        self,
        settings: Settings,
        on_messages: Callable[[list[ChatMessage]], Awaitable[None]],
        should_poll: Callable[[], bool],
        on_status: Callable[[str, str], None],
    ) -> None:
        self.s = settings
        self._on_messages = on_messages
        self._should_poll = should_poll
        self._on_status = on_status
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(15.0))
        self.video_id = ""
        self._chat_id = ""
        self._page_token = ""
        self._next_at = 0.0
        self._seen_ids: OrderedDict[str, None] = OrderedDict()
        self._recent_by_author: dict[str, deque[float]] = {}

    async def close(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------------ control
    def set_video(self, video_id: str) -> None:
        if video_id == self.video_id:
            return
        self.video_id = video_id
        self._chat_id = ""
        self._page_token = ""
        self._next_at = 0.0
        self._seen_ids.clear()
        if not video_id:
            self._on_status("idle", "No live URL connected yet.")
        elif not self.s.youtube_api_key:
            self._on_status("error", "YOUTUBE_API_KEY is not set.")
        else:
            self._on_status("connecting", "Connecting to live chat...")

    async def run(self) -> None:
        while True:
            try:
                if not self.video_id or not self.s.youtube_api_key or not self._should_poll():
                    await asyncio.sleep(0.3)
                    continue
                if time.monotonic() < self._next_at:
                    await asyncio.sleep(0.2)
                    continue
                if not self._chat_id and not await self._resolve_chat_id():
                    continue
                await self._poll_once()
            except asyncio.CancelledError:
                raise
            except httpx.HTTPError as exc:
                log.warning("YouTube request failed: %s", type(exc).__name__)
                self._on_status("error", "Network problem talking to YouTube; retrying.")
                self._next_at = time.monotonic() + 8
            except Exception:  # noqa: BLE001
                log.exception("Unexpected chat poller error")
                self._next_at = time.monotonic() + 8

    # ------------------------------------------------------------------ API calls
    def _error_delay(self, resp: httpx.Response) -> float:
        """Interprets a YouTube error and returns how long to back off (seconds)."""
        reason, message = "", ""
        try:
            err = resp.json().get("error", {})
            message = str(err.get("message", ""))[:140]
            reason = (err.get("errors") or [{}])[0].get("reason", "")
        except ValueError:
            pass
        log.warning("YouTube API error %s (%s)", resp.status_code, reason or "unknown")
        if reason in {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"}:
            self._on_status("error", "YouTube API quota exhausted. It resets at midnight Pacific Time.")
            return 120
        if reason in {"liveChatEnded"}:
            self._chat_id = ""
            self._on_status("error", "The live chat has ended.")
            return 20
        if reason in {"liveChatNotFound", "liveChatDisabled"} or resp.status_code == 404:
            self._chat_id = ""
            self._on_status("error", "Live chat not found or disabled for this video.")
            return 20
        if reason in {"keyInvalid", "badRequest"} and "API key" in message:
            self._on_status("error", "YOUTUBE_API_KEY is invalid or not allowed for YouTube Data API v3.")
            return 60
        if resp.status_code == 400:  # most often an expired page token
            self._page_token = ""
            self._on_status("connecting", "Refreshing chat position...")
            return 3
        self._on_status("error", f"YouTube API error {resp.status_code}: {reason or message or 'unknown'}")
        return 15

    async def _resolve_chat_id(self) -> bool:
        resp = await self._client.get(
            f"{API}/videos",
            params={"part": "liveStreamingDetails", "id": self.video_id, "key": self.s.youtube_api_key},
        )
        if resp.status_code != 200:
            self._next_at = time.monotonic() + self._error_delay(resp)
            return False
        items = resp.json().get("items") or []
        if not items:
            self._on_status("error", "Video not found. Check the link and that the video is public/unlisted.")
            self._next_at = time.monotonic() + 20
            return False
        chat_id = (items[0].get("liveStreamingDetails") or {}).get("activeLiveChatId")
        if not chat_id:
            self._on_status("error", "No active live chat. Is the stream live with chat enabled?")
            self._next_at = time.monotonic() + 20
            return False
        self._chat_id = chat_id
        self._on_status("connected", "Live chat connected.")
        log.info("Resolved live chat for video %s", self.video_id)
        return True

    async def _poll_once(self) -> None:
        params = {
            "liveChatId": self._chat_id,
            "part": "snippet,authorDetails",
            "maxResults": 200,
            "key": self.s.youtube_api_key,
        }
        if self._page_token:
            params["pageToken"] = self._page_token
        resp = await self._client.get(f"{API}/liveChat/messages", params=params)
        if resp.status_code != 200:
            self._next_at = time.monotonic() + self._error_delay(resp)
            return
        data = resp.json()
        self._page_token = data.get("nextPageToken", "") or ""
        interval = max(int(data.get("pollingIntervalMillis") or 0), self.s.yt_min_poll_ms) / 1000
        self._next_at = time.monotonic() + interval
        self._on_status("connected", "Live chat connected.")
        messages = self._parse(data.get("items") or [])
        if messages:
            await self._on_messages(messages)

    # ------------------------------------------------------------------ parsing / filtering
    def _parse(self, items: list[dict]) -> list[ChatMessage]:
        out: list[ChatMessage] = []
        now = time.time()
        for item in items:
            msg_id = str(item.get("id") or "")
            snippet = item.get("snippet") or {}
            if not msg_id or msg_id in self._seen_ids or snippet.get("type") != "textMessageEvent":
                continue
            self._seen_ids[msg_id] = None
            if len(self._seen_ids) > 3000:
                self._seen_ids.popitem(last=False)
            raw = (snippet.get("textMessageDetails") or {}).get("messageText") or snippet.get("displayMessage") or ""
            text = moderate_comment(raw, self.s.blocked_words)
            if text is None:
                continue
            author = item.get("authorDetails") or {}
            channel_id = str(author.get("channelId") or msg_id)
            if not self._within_rate_limit(channel_id, now):
                continue
            avatar = str(author.get("profileImageUrl") or "")
            out.append(
                ChatMessage(
                    id=msg_id,
                    channel_id=channel_id,
                    name=str(author.get("displayName") or "Viewer"),
                    avatar=avatar if _AVATAR_RE.match(avatar) else "",
                    text=text,
                    ts=_parse_ts(snippet.get("publishedAt")),
                )
            )
        out.sort(key=lambda m: m.ts)
        return out

    def _within_rate_limit(self, author: str, now: float, limit: int = 5, window: float = 10.0) -> bool:
        """Drops flooding: at most `limit` accepted comments per author per `window` seconds."""
        stamps = self._recent_by_author.setdefault(author, deque())
        while stamps and now - stamps[0] > window:
            stamps.popleft()
        if len(stamps) >= limit:
            return False
        stamps.append(now)
        if len(self._recent_by_author) > 5000:
            self._recent_by_author.clear()
        return True
