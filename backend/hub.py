"""WebSocket hub: pushes game events from the backend to every open live screen."""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import WebSocket

log = logging.getLogger("quiz.hub")


class Hub:
    def __init__(self, max_clients: int = 100) -> None:
        self._clients: set[WebSocket] = set()
        self._max = max_clients

    @property
    def count(self) -> int:
        return len(self._clients)

    def has_all(self, votes: set) -> bool:
        """True when every currently connected live screen is in `votes` (and at least one is connected)."""
        return bool(self._clients) and self._clients <= votes

    async def connect(self, ws: WebSocket) -> bool:
        if len(self._clients) >= self._max:
            await ws.close(code=1013)
            return False
        await ws.accept()
        self._clients.add(ws)
        return True

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def send(self, ws: WebSocket, message: dict) -> None:
        await ws.send_text(json.dumps(message, ensure_ascii=False))

    async def broadcast(self, message: dict) -> None:
        if not self._clients:
            return
        data = json.dumps(message, ensure_ascii=False)

        async def _one(ws: WebSocket) -> None:
            try:
                await asyncio.wait_for(ws.send_text(data), timeout=5)
            except Exception:
                self._clients.discard(ws)

        await asyncio.gather(*(_one(ws) for ws in list(self._clients)))

    async def heartbeat(self, interval: float = 20.0) -> None:
        """Keeps idle connections alive through proxies and lets clients detect dead links."""
        while True:
            await asyncio.sleep(interval)
            await self.broadcast({"type": "ping"})
