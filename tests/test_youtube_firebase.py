"""Offline tests with a faked YouTube API: python tests/test_youtube_firebase.py"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for key in list(os.environ):
    if key.endswith("_API_KEY"):
        del os.environ[key]
os.environ["YOUTUBE_API_KEY"] = "fake-key"

import httpx  # noqa: E402

from backend.config import Settings  # noqa: E402
from backend.firebase_client import FirebaseStore  # noqa: E402
from backend.youtube_chat import YouTubeChatPoller  # noqa: E402

passed = failed = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global passed, failed
    passed += ok
    failed += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name} {'' if ok else detail}")


def iso(offset: float = 0.0) -> str:
    return datetime.fromtimestamp(time.time() + offset, timezone.utc).isoformat().replace("+00:00", "Z")


def chat_item(mid: str, author: str, text: str, ts: str, kind: str = "textMessageEvent") -> dict:
    return {
        "id": mid,
        "snippet": {"type": kind, "publishedAt": ts, "textMessageDetails": {"messageText": text}},
        "authorDetails": {
            "channelId": "UC" + author, "displayName": author,
            "profileImageUrl": "https://yt3.ggpht.com/abc=s88" if author != "Evil" else "https://evil.example/x.png",
        },
    }


async def poller_tests() -> None:
    print("youtube poller (mocked API)")
    calls: list[str] = []
    mode = {"v": "ok"}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls.append(path)
        if path.endswith("/videos"):
            if mode["v"] == "nolive":
                return httpx.Response(200, json={"items": [{"liveStreamingDetails": {}}]})
            return httpx.Response(200, json={"items": [{"liveStreamingDetails": {"activeLiveChatId": "CHAT1"}}]})
        if mode["v"] == "quota":
            return httpx.Response(403, json={"error": {"message": "quota", "errors": [{"reason": "quotaExceeded"}]}})
        token = request.url.params.get("pageToken")
        if token == "TOK1":
            return httpx.Response(200, json={"items": [chat_item("n1", "Next", "d", iso())], "nextPageToken": "TOK2", "pollingIntervalMillis": 100})
        items = [
            chat_item("a1", "Alice", "B", iso(-0.3)),
            chat_item("a1", "Alice", "B", iso(-0.3)),  # duplicate id
            chat_item("s1", "Spammer", "visit http://spam.xyz now", iso()),
            chat_item("e1", "Evil", "hello", iso()),
            chat_item("sup", "Donor", "thanks", iso(), kind="superChatEvent"),
            chat_item("b1", "Bob", "খ", iso(-0.1)),
        ]
        return httpx.Response(200, json={"items": items, "nextPageToken": "TOK1", "pollingIntervalMillis": 100})

    settings = Settings.from_env()
    got: list = []
    status: list = []

    async def on_messages(msgs):
        got.extend(msgs)

    poller = YouTubeChatPoller(settings, on_messages, lambda: True, lambda s, m: status.append((s, m)))
    await poller._client.aclose()
    poller._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    poller.set_video("dQw4w9WgXcQ")
    check("status connecting after set_video", status and status[-1][0] == "connecting")
    task = asyncio.create_task(poller.run())
    await asyncio.sleep(0.8)
    ids = [m.id for m in got]
    check("resolves liveChatId then reads chat", any(p.endswith("/videos") for p in calls) and any("liveChat" in p for p in calls))
    check("duplicate message ids dropped", ids.count("a1") == 1, str(ids))
    check("links / spam dropped", "s1" not in ids)
    check("non-text events (super chat) skipped", "sup" not in ids)
    check("normal comments forwarded in time order", ids[:2] == ["a1", "b1"], str(ids))
    check("untrusted avatar host removed", next(m for m in got if m.id == "e1").avatar == "")
    check("google avatar kept", next(m for m in got if m.id == "a1").avatar.startswith("https://yt3.ggpht.com"))
    check("timestamp parsed from publishedAt", abs(next(m for m in got if m.id == "a1").ts - (time.time() - 0.3)) < 2)
    check("poll interval never below the configured minimum", poller._next_at - time.monotonic() > 0.5)
    poller._next_at = 0  # force the next poll now (normally it waits YT_MIN_POLL_MS)
    await asyncio.sleep(0.5)
    check("next page token used on later poll", "n1" in [m.id for m in got], str([m.id for m in got]))
    check("status connected", any(s == "connected" for s, _ in status))
    mode["v"] = "quota"
    poller._next_at = 0
    await asyncio.sleep(0.6)
    check("quota error reported clearly", any(s == "error" and "quota" in m.lower() for s, m in status), str(status[-3:]))
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)

    # stream that is not live
    status.clear(); mode["v"] = "nolive"
    p2 = YouTubeChatPoller(settings, on_messages, lambda: True, lambda s, m: status.append((s, m)))
    await p2._client.aclose()
    p2._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    p2.set_video("dQw4w9WgXcQ")
    t2 = asyncio.create_task(p2.run())
    await asyncio.sleep(0.5)
    check("not-live stream gives a helpful message", any("No active live chat" in m for _, m in status), str(status))
    t2.cancel()
    await asyncio.gather(t2, return_exceptions=True)

    # polling is paused when no question is open (quota saving)
    before = len(calls)
    p3 = YouTubeChatPoller(settings, on_messages, lambda: False, lambda s, m: None)
    p3.set_video("dQw4w9WgXcQ")
    t3 = asyncio.create_task(p3.run())
    await asyncio.sleep(0.5)
    check("no API calls while should_poll() is False", len(calls) == before)
    t3.cancel()
    await asyncio.gather(t3, return_exceptions=True)

    # flood protection
    p4 = YouTubeChatPoller(settings, on_messages, lambda: True, lambda s, m: None)
    flood = [chat_item(f"f{i}", "Flooder", f"msg {i}", iso()) for i in range(12)]
    check("flooding limited to 5 per window", len(p4._parse(flood)) == 5)
    for p in (poller, p2, p3, p4):
        await p.close()


def firebase_tests() -> None:
    print("firebase client")
    creds = {"type": "service_account", "project_id": "demo", "private_key": "-----BEGIN PRIVATE KEY-----\\nABC\\n-----END PRIVATE KEY-----\\n", "client_email": "x@demo.iam.gserviceaccount.com"}
    raw = json.dumps(creds)
    check("parses plain JSON + fixes escaped newlines", FirebaseStore.parse_credentials(raw)["private_key"].count("\n") >= 2)
    check("parses base64 JSON", FirebaseStore.parse_credentials(base64.b64encode(raw.encode()).decode())["project_id"] == "demo")
    store = FirebaseStore("")
    store.connect()
    check("empty credentials -> in-memory fallback with warning", not store.enabled and "in-memory" in store.error)
    e = lambda uid, name, pts, ok, win=False: {"id": uid, "name": name, "avatar": "https://yt3.ggpht.com/" + uid, "points": pts, "correct": ok, "win": win}
    store.record_round([e("UC1", "A", 10, True, True), e("UC2", "B", 30, True, True), e("UC3", "C", 0, False)])
    top = store.record_round([e("UC1", "A", 25, True, True), e("UC3", "C", 0, False)])
    check("leaderboard ranks by points", [p["name"] for p in top[:2]] == ["A", "B"] and top[0]["points"] == 35 and top[0]["wins"] == 2 and top[0]["rank"] == 1)
    check("correct / answers counted per viewer", top[0]["correct"] == 2 and store._mem_board["UC3"]["answers"] == 2 and store._mem_board["UC3"]["correct"] == 0)
    check("ranking record saved", store._mem_meta["top"][0]["name"] == "A")
    store.set_cached_avatar("UC1", "https://i.ibb.co/x/y.jpg")
    first = store.top_players(3)[0]
    check("cached avatar preferred", first["avatar"] == "https://i.ibb.co/x/y.jpg" and first["cached"] and first["avatarSource"].startswith("https://yt3"))
    store.set_live_config({"videoId": "abcdefghijk"})
    check("live_config round trip", store.get_live_config()["videoId"] == "abcdefghijk")
    store.mark_seen("fp1", "q")
    check("seen questions persisted", "fp1" in store.load_seen_hashes())
    store.reset_leaderboard()
    check("reset leaderboard", store.top_players(3) == [])
    bad = FirebaseStore("{not json")
    bad.connect()
    check("broken JSON does not crash, falls back", not bad.enabled and bad.error.startswith("Firebase unavailable"))


if __name__ == "__main__":
    firebase_tests()
    asyncio.run(poller_tests())
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
