"""End-to-end smoke test (no API keys needed): python tests/smoke_test.py

Starts the real server in-process with the offline question bank and in-memory storage, then checks:
admin PIN gate, YouTube URL parsing, WebSocket events, fastest-winner selection by timestamp,
stale-answer rejection, timeout auto-reveal, leaderboard persistence layer and the text helpers.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
for key in list(os.environ):
    if key.endswith("_API_KEY") or key in ("FIREBASE_CREDENTIALS_JSON", "ADMIN_EMAILS", "ADMIN_PIN"):
        del os.environ[key]
os.environ.update(ADMIN_EMAIL="Admin@Example.com", ADMIN_PASSWORD="test-password-123", DEFAULT_TOPIC="Test", DEFAULT_LANGUAGE="en")

import httpx  # noqa: E402
import uvicorn  # noqa: E402
import websockets  # noqa: E402

from backend.text_utils import (  # noqa: E402
    clean_ticker, display_name, extract_video_id, moderate_comment, resolve_answer,
)
from backend.youtube_chat import ChatMessage  # noqa: E402
import app as appmod  # noqa: E402

PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
passed = failed = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global passed, failed
    if ok:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed += 1
        print(f"  FAIL  {name} {detail}")


def unit_tests() -> None:
    print("text helpers")
    vid = "dQw4w9WgXcQ"
    for url in (
        f"https://www.youtube.com/watch?v={vid}", f"youtube.com/watch?v={vid}&t=5s", f"https://youtu.be/{vid}?si=abc",
        f"https://www.youtube.com/live/{vid}?feature=share", f"https://m.youtube.com/watch?v={vid}", vid,
        f"https://www.youtube.com/embed/{vid}",
    ):
        check(f"video id from {url[:48]}", extract_video_id(url) == vid)
    for bad in ("", "https://evil.com/watch?v=" + vid, "https://youtube.com/", "hello world", "https://youtube.com/watch?v=short"):
        check(f"rejects {bad[:40]!r}", extract_video_id(bad) is None)

    check("link comment dropped", moderate_comment("join https://spam.example.com now") is None)
    check("bare domain dropped", moderate_comment("visit mysite.xyz") is None)
    check("profanity dropped", moderate_comment("this is shit") is None)
    check("flood dropped", moderate_comment("aaaaaaaaaaaaaaaa") is None)
    check("bengali comment kept", moderate_comment("আমার উত্তর খ") == "আমার উত্তর খ")
    check("long comment truncated", len(moderate_comment("ab " * 90) or "") <= 140)
    check("display strips @", display_name("@rahim") == "rahim")
    check("ticker lines cleaned and bounded", clean_ticker(["  a \n b ", "", "x" * 500] + ["y"] * 20) == ["a b", "x" * 200] + ["y"] * 10)
    opts = ["Dhaka", "Chittagong", "Khulna", "Rajshahi"]
    for text, idx in (("A", 0), ("b", 1), (" c ", 2), ("D.", 3), ("answer: b", 1), ("2", 1), ("খ", 1), ("dhaka", 0), ("(c)", 2)):
        check(f"answer {text!r} -> {idx}", resolve_answer(text, opts) == idx)
    for text in ("hello", "I think it is a nice city", "ab", "e", "5"):
        check(f"not an answer {text!r}", resolve_answer(text, opts) is None)


async def collect(ws, events: list) -> None:
    try:
        async for raw in ws:
            events.append(json.loads(raw))
    except Exception:  # noqa: BLE001
        pass


async def wait_for(events: list, kind: str, start: int = 0, timeout: float = 25.0) -> dict | None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        for ev in events[start:]:
            if ev.get("type") == kind:
                return ev
        await asyncio.sleep(0.05)
    return None


async def integration() -> None:
    config = uvicorn.Config(appmod.app, host="127.0.0.1", port=PORT, log_level="warning")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)
    engine = appmod.app.state.engine
    try:
        async with httpx.AsyncClient(base_url=BASE, timeout=10) as http:
            print("pages + auth")
            for path in ("/healthz", "/", "/admin", "/static/assets/ui_templates.svg", "/static/js/main.js", "/static/css/style.css", "/api/admin/auth-info"):
                check(f"GET {path}", (await http.get(path)).status_code == 200)
            check("admin api needs token", (await http.get("/api/admin/state")).status_code == 401)
            check("auth mode reported", (await http.get("/api/admin/auth-info")).json() == {"enabled": True, "mode": "env"})
            check("old PIN login no longer exists", (await http.post("/api/admin/login", json={"pin": "123456"})).status_code == 422)
            check("wrong password rejected", (await http.post("/api/admin/login", json={"email": "admin@example.com", "password": "nope"})).status_code == 401)
            check("wrong email rejected", (await http.post("/api/admin/login", json={"email": "other@example.com", "password": "test-password-123"})).status_code == 401)
            r = await http.post("/api/admin/login", json={"email": "ADMIN@example.com ", "password": "test-password-123"})
            check("right email + password accepted (case-insensitive email)", r.status_code == 200 and r.json()["email"] == "admin@example.com")
            auth = {"Authorization": "Bearer " + r.json()["token"]}
            check("forged token rejected", (await http.get("/api/admin/state", headers={"Authorization": "Bearer 9999999999.abc"})).status_code == 401)
            check("garbage token rejected", appmod.app.state.auth.check_token("1.deadbeef") is None)

            print("admin: live url + settings")
            r = await http.post("/api/admin/live-url", json={"url": "https://youtu.be/dQw4w9WgXcQ?si=x"}, headers=auth)
            check("live url -> videoId", r.status_code == 200 and r.json()["videoId"] == "dQw4w9WgXcQ")
            check("bad url -> 400", (await http.post("/api/admin/live-url", json={"url": "https://example.com"}, headers=auth)).status_code == 400)
            check("videoId stored in live_config", engine.store.get_live_config().get("videoId") == "dQw4w9WgXcQ")
            r = await http.post("/api/admin/settings", json={"topic": "Science", "timerSeconds": 5, "streamDelaySeconds": 0, "intermissionSeconds": 2, "language": "en", "templateMode": "rotate"}, headers=auth)
            check("settings saved", r.status_code == 200 and engine.config.timer_seconds == 5 and engine.config.topic == "Science")
            check("template number validated", (await http.post("/api/admin/settings", json={"templateMode": "99"}, headers=auth)).status_code == 422)
            r = await http.post("/api/admin/ticker", json={"items": ["  Type A, B, C or D  ", "", "Subscribe!"], "speed": 55}, headers=auth)
            check("ticker saved + cleaned", r.status_code == 200 and r.json()["items"] == ["Type A, B, C or D", "Subscribe!"])
            check("ticker stored in firebase live_config", engine.store.get_live_config().get("ticker") == ["Type A, B, C or D", "Subscribe!"] and engine.store.get_live_config().get("tickerSpeed") == 55)
            check("settings validated", (await http.post("/api/admin/settings", json={"timerSeconds": 9999}, headers=auth)).status_code == 422)

            print("websocket + game round 1 (winner)")
            events: list = []
            async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws") as ws:
                reader = asyncio.create_task(collect(ws, events))
                snap = await wait_for(events, "snapshot", timeout=5)
                check("snapshot on connect", snap is not None and snap["phase"] == "idle")
                check("start command", (await http.post("/api/admin/control", json={"action": "start"}, headers=auth)).status_code == 200)
                q = await wait_for(events, "question", timeout=10)
                check("question broadcast", q is not None and len(q["options"]) == 4)
                check("answer NOT leaked to viewers", q is not None and "correctIndex" not in q and "correct_index" not in q)
                check("question carries its template (rotation starts at 1)", q is not None and q["template"] == 1)
                check("ticker reached the screen config", snap is not None and snap["config"]["ticker"] in (["Type A, B, C or D", "Subscribe!"], []))
                mark = len(events)
                letter = "ABCD"[engine.question.correct_index]
                wrong = "ABCD"[(engine.question.correct_index + 1) % 4]
                t0 = engine.opened_at
                msgs = [
                    ChatMessage("m3", "UC_slow", "Slow Sam", "", letter.lower(), t0 + 2.5),
                    ChatMessage("m1", "UC_wrong", "Wrong Wendy", "", wrong, t0 + 0.4),
                    ChatMessage("m2", "UC_fast", "🔥Fast_Farhan🔥", "", f"answer {letter}", t0 + 1.2),
                    ChatMessage("m4", "UC_spam", "Spam Sam", "", wrong, t0 + 0.5),   # first answer wrong ...
                    ChatMessage("m5", "UC_spam", "Spam Sam", "", letter, t0 + 0.6),  # ... then right, earlier than Farhan
                ]
                await engine.on_chat_messages(msgs)
                chat = await wait_for(events, "chat", mark, 3)
                check("all comments forwarded to screen", chat is not None and len(chat["messages"]) == 5)
                rev = await wait_for(events, "reveal", mark, 8)
                check("reveal sent", rev is not None and rev["correctIndex"] == engine.question.correct_index and not rev["timedOut"])
                win = await wait_for(events, "winner", mark, 8)
                check("earliest correct timestamp wins (not arrival order)", win is not None and win["messageId"] == "m2", str(win))
                check("first answer per viewer is final (answer-spam cannot win)", win is not None and win["messageId"] == "m2")
                check("winner points computed", win is not None and win["points"] >= 10)
                check("other correct viewers counted", win is not None and win["othersCorrect"] == 1, str(win))
                board = engine.store._mem_board
                check("everyone who answered is stored", {"UC_fast", "UC_slow", "UC_wrong", "UC_spam"} <= set(board), str(list(board)))
                check("other correct viewer gets POINTS_OTHER_CORRECT", board["UC_slow"]["points"] == 5 and board["UC_slow"]["correct"] == 1)
                check("wrong answerer counted as participant with 0 points", board["UC_wrong"]["points"] == 0 and board["UC_wrong"]["answers"] == 1 and board["UC_wrong"]["correct"] == 0)
                check("top-3 ranking record saved", [p["rank"] for p in engine.store._mem_meta["top"]] == [1, 2, 3])
                check("leaderboard has winner", win is not None and win["leaderboard"][0]["name"] == "🔥Fast_Farhan🔥")
                check("no voice events exist any more", not any(e.get("type") == "voice" for e in events))
                check("no TTS route", (await http.get("/tts/0123456789abcdef")).status_code == 404)

                print("game round 2 (stale answer ignored, timeout auto-reveal)")
                mark = len(events)
                q2 = await wait_for(events, "question", mark, 15)
                check("next question advances automatically", q2 is not None and q2["number"] == 2)
                check("template rotates to the next design", q2 is not None and q2["template"] == 2, str(q2 and q2.get("template")))
                letter2 = "ABCD"[engine.question.correct_index]
                await engine.on_chat_messages([ChatMessage("old1", "UC_late", "Old Olga", "", letter2, engine.opened_at - 20)])
                await asyncio.sleep(0.3)
                check("answer from before the question does not win", engine.winner is None)
                mark2 = len(events)
                rev2 = await wait_for(events, "reveal", mark2, 20)
                check("timeout reveals the right answer", rev2 is not None and rev2["timedOut"] and rev2["correctIndex"] == engine.question.correct_index)
                check("no winner declared on timeout", not any(e.get("type") == "winner" for e in events[mark2:]))

                print("admin controls")
                for action in ("pause", "resume", "toggle_pause", "next"):
                    r = await http.post("/api/admin/control", json={"action": action}, headers=auth)
                    check(f"control {action}", r.status_code == 200)
                state = (await http.get("/api/admin/state", headers=auth)).json()
                check("admin state has services + leaderboard", "services" in state and len(state["leaderboard"]) == 3 and "voice" not in state["services"] and state["adminEmail"] == "admin@example.com")
                cfg = state["config"]
                check(
                    "admin state config uses the keys admin.html reads",
                    cfg.get("videoId") == "dQw4w9WgXcQ" and cfg.get("timerSeconds") == 5 and cfg.get("topic") == "Science"
                    and cfg.get("language") == "en" and cfg.get("intermissionSeconds") == 2 and cfg.get("streamDelaySeconds") == 0
                    and cfg.get("templateMode") == "rotate" and cfg.get("ticker") == ["Type A, B, C or D", "Subscribe!"] and cfg.get("tickerSpeed") == 55,
                    str(cfg),
                )
                check("reset round", (await http.post("/api/admin/control", json={"action": "reset_round"}, headers=auth)).status_code == 200)
                check("idle after reset", await wait_for(events, "idle", 0, 3) is not None and not engine.running)
                check("reset leaderboard", (await http.post("/api/admin/reset-leaderboard", json={}, headers=auth)).status_code == 200 and engine.top == [])
                reader.cancel()
    finally:
        server.should_exit = True
        await task


if __name__ == "__main__":
    unit_tests()
    asyncio.run(integration())
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
