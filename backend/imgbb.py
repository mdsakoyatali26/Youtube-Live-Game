"""Profile-picture cache for the TOP 3 only, hosted on imgbb.

Nobody's picture is uploaded up front. Only when a viewer reaches rank 1, 2 or 3 is their YouTube avatar
sent to imgbb once; the resulting URL is stored on their leaderboard record in Firebase (`avatarCached`),
so the leaderboard loads instantly during the live and never depends on YouTube's image servers.
Without IMGBB_API_KEY this feature is simply off and the original YouTube picture URL is used.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import re
import time
from typing import Any, Awaitable, Callable

import httpx

from .config import Settings
from .firebase_client import FirebaseStore

log = logging.getLogger("quiz.imgbb")
UPLOAD_URL = "https://api.imgbb.com/1/upload"
# Only pictures that YouTube/Google serve are ever forwarded (nothing a viewer can point elsewhere).
_ALLOWED = re.compile(r"^https://[a-z0-9.-]*(ggpht\.com|googleusercontent\.com|ytimg\.com)/", re.IGNORECASE)
RETRY_AFTER_SECONDS = 600
MAX_IMAGE_BYTES = 2_000_000


class AvatarCache:
    def __init__(self, settings: Settings, store: FirebaseStore, client: httpx.AsyncClient | None = None) -> None:
        self.s = settings
        self.store = store
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(20.0), follow_redirects=True)
        self._busy: set[str] = set()
        self._retry_at: dict[str, float] = {}

    @property
    def enabled(self) -> bool:
        return self.s.imgbb_ready

    async def close(self) -> None:
        await self._client.aclose()

    async def _upload(self, source_url: str, name: str) -> str | None:
        """Uploads by URL first; if imgbb cannot fetch it, downloads it here and uploads base64."""
        attempts: list[Callable[[], Awaitable[Any]]] = [lambda: self._post(source_url, name), lambda: self._post_bytes(source_url, name)]
        for attempt in attempts:
            try:
                url = await attempt()
                if url:
                    return url
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                log.warning("imgbb attempt failed (%s)", type(exc).__name__)
        return None

    async def _post(self, image: str, name: str) -> str | None:
        resp = await self._client.post(UPLOAD_URL, data={"key": self.s.imgbb_api_key, "image": image, "name": name})
        resp.raise_for_status()
        data = resp.json()
        if not data.get("success"):
            return None
        info = data.get("data") or {}
        url = str(info.get("url") or info.get("display_url") or "")
        return url if url.startswith("https://") else None

    async def _post_bytes(self, source_url: str, name: str) -> str | None:
        resp = await self._client.get(source_url)
        resp.raise_for_status()
        if len(resp.content) > MAX_IMAGE_BYTES or not resp.headers.get("content-type", "").startswith("image/"):
            return None
        return await self._post(base64.b64encode(resp.content).decode(), name)

    async def ensure(self, players: list[dict[str, Any]]) -> bool:
        """Caches the picture of every given (top-3) player that has none yet. True if anything changed."""
        if not self.enabled:
            return False
        changed = False
        for player in players:
            uid, source = player.get("id", ""), player.get("avatarSource", "")
            if player.get("cached") or not source or not _ALLOWED.match(source):
                continue
            if uid in self._busy or self._retry_at.get(uid, 0) > time.monotonic():
                continue
            self._busy.add(uid)
            try:
                safe_name = re.sub(r"[^A-Za-z0-9_-]", "", uid)[:40] or "viewer"
                url = await self._upload(source, f"quiz-{safe_name}")
                if url:
                    await asyncio.to_thread(self.store.set_cached_avatar, uid, url)
                    changed = True
                    log.info("Cached avatar for top-3 viewer %s", safe_name)
                else:
                    self._retry_at[uid] = time.monotonic() + RETRY_AFTER_SECONDS
            finally:
                self._busy.discard(uid)
        return changed

    async def cache_url(self, uid: str, source: str) -> str:
        """Uploads ONE picture (e.g. the Daily Winner's) and returns the imgbb URL, or '' when not possible."""
        if not self.enabled or not source or not _ALLOWED.match(source):
            return ""
        safe_name = re.sub(r"[^A-Za-z0-9_-]", "", uid)[:40] or "viewer"
        return (await self._upload(source, f"quiz-winner-{safe_name}")) or ""
