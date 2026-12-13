"""Daily Winner tests (no API keys): python tests/test_daily_winner.py

Covers: masked names, per-day correct counters + tie-breakers, End Live -> winner record, public/private data split,
idempotent re-press, forced recompute, recharge status, Yesterday's-winner snapshot/event, auth on the new routes.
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
os.environ.update(ADMIN_EMAIL="admin@example.com", ADMIN_PASSWORD="test-password-123", DEFAULT_TOPIC="Test",
                  DEFAULT_LANGUAGE="en", DAILY_PRIZE_TEXT="Mobile Recharge Bonus", TELEGRAM_HANDLE="@quizadmin")

import httpx  # noqa: E402
import uvicorn  # noqa: E402
import websockets  # noqa: E402

from backend.firebase_client import FirebaseStore  # noqa: E402
from backend.text_utils import mask_name  # noqa: E402
import app as appmod  # noqa: E402

PORT = 8766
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


async def collect(ws, events: list) -> None:
    try:
        async for raw in ws:
            events.append(json.loads(raw))
    except Exception:  # noqa: BLE001
        pass


async def wait_for(events: list, kind: str, start: int = 0, timeout: float = 8.0) -> dict | None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        for ev in events[start:]:
            if ev.get("type") == kind:
                return ev
        await asyncio.sleep(0.05)
    return None


def entry(uid: str, name: str, ms: int, correct: bool = True) -> dict:
    return {"id": uid, "name": name, "avatar": f"https://yt3.ggpht.com/{uid}", "points": 5 if correct else 0,
            "correct": correct, "win": False, "elapsedMs": ms}


def unit() -> None:
    print("masked names")
    for raw in ("রাফি Hasan", "Sadia Islam", "Jo", "ক্ষমা আক্তার", "@rahim_the_great"):
        m = mask_name(raw)
        check(f"{raw!r} -> {m!r} hides the rest", "*" in m and raw.strip("@") not in m and len(m) <= 20)
    check("masked name keeps at most two words", len(mask_name("a b c d").split()) <= 2)

    print("daily counters + tie-breakers")
    store = FirebaseStore("")
    store.connect()
    day = "2026-12-13"
    store.record_round([entry("A", "Anika", 5000), entry("B", "Bashir", 3000), entry("C", "Chitra", 3000), entry("D", "Dip", 1000)], day)
    store.record_round([entry("A", "Anika", 5000), entry("B", "Bashir", 3000), entry("C", "Chitra", 3000), entry("E", "Eva", 900, False)], day)
    store.record_round([entry("A", "Anika", 5000), entry("C", "Chitra", 3000), entry("B", "Bashir", 3000)], day)
    lead = store.daily_leaders(day, 5)
    check("only correct answers count (wrong-only viewer absent)", "E" not in [r["id"] for r in lead])
    check("most correct answers first", lead[0]["correct"] == 3 and lead[-1]["id"] == "D" and lead[-1]["correct"] == 1)
    check("tie -> lower average answer time", [r["id"] for r in lead[:3]][0] in ("B", "C") and lead[2]["id"] == "A", str([(r["id"], r["avgMs"]) for r in lead]))
    check("tie on average -> reached the count earlier (B before C)", [r["id"] for r in lead[:2]] == ["B", "C"], str([r["id"] for r in lead]))
    check("ranks assigned", [r["rank"] for r in lead] == [1, 2, 3, 4])
    check("other days are separate", store.daily_leaders("2026-12-12", 5) == [])


async def integration() -> None:
    server = uvicorn.Server(uvicorn.Config(appmod.app, host="127.0.0.1", port=PORT, log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)
    eng = appmod.app.state.engine
    try:
        async with httpx.AsyncClient(base_url=BASE, timeout=10) as http:
            r = await http.post("/api/admin/login", json={"email": "admin@example.com", "password": "test-password-123"})
            auth = {"Authorization": "Bearer " + r.json()["token"]}

            print("auth on new routes")
            for path in ("/end-live", "/winner-status", "/show-winner"):
                check(f"POST {path} needs login", (await http.post("/api/admin" + path, json={})).status_code == 401)

            print("End Live with nobody answering")
            r = await http.post("/api/admin/end-live", json={}, headers=auth)
            check("no winner, friendly message", r.status_code == 200 and r.json()["winner"] is None and r.json()["message"])
            check("show-winner 404 without a winner", (await http.post("/api/admin/show-winner", json={}, headers=auth)).status_code == 404)
            snap_events: list = []
            async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws") as ws0:
                reader0 = asyncio.create_task(collect(ws0, snap_events))
                s0 = await wait_for(snap_events, "snapshot", timeout=5)
                reader0.cancel()
            check("snapshot has an empty yesterday slot", s0 is not None and s0.get("yesterday") is None)

            print("live round feeds the daily counter")
            await http.post("/api/admin/settings", json={"timerSeconds": 5, "streamDelaySeconds": 0, "intermissionSeconds": 2}, headers=auth)
            events: list = []
            async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws") as ws:
                reader = asyncio.create_task(collect(ws, events))
                await wait_for(events, "snapshot", timeout=5)
                await http.post("/api/admin/control", json={"action": "start"}, headers=auth)
                check("session day is set on Start", eng.session_day == eng.today())
                check("question opened", await wait_for(events, "question", timeout=10) is not None)
                from backend.youtube_chat import ChatMessage
                letter = "ABCD"[eng.question.correct_index]
                t0 = eng.opened_at
                await eng.on_chat_messages([
                    ChatMessage("m1", "UCaaaaaaaaaaaaaaaaaaaaaa", "রাফি Hasan", "https://yt3.ggpht.com/a=s64", letter, t0 + 1.0),
                    ChatMessage("m2", "UCbbbbbbbbbbbbbbbbbbbbbb", "Slow Sam", "", letter, t0 + 2.0),
                ])
                check("winner event", await wait_for(events, "winner", timeout=10) is not None)
                await asyncio.sleep(0.4)
                day = eng.today()
                lead = eng.store.daily_leaders(day, 5)
                check("both correct viewers counted today", sorted(r["correct"] for r in lead) == [1, 1] and len(lead) == 2, str(lead))
                check("avg answer time recorded (fast viewer first on tie)", lead[0]["id"] == "UCaaaaaaaaaaaaaaaaaaaaaa" and 0 < lead[0]["avgMs"] < lead[1]["avgMs"], str(lead))
                st = (await http.get("/api/admin/state", headers=auth)).json()
                check("admin state lists today's top viewers", [x["rank"] for x in st["daily"]["leaders"]] == [1, 2] and st["daily"]["winner"] is None)

                print("End Live picks + announces the Daily Winner")
                mark = len(events)
                r = await http.post("/api/admin/end-live", json={}, headers=auth)
                j = r.json()
                check("end-live ok with winner", r.status_code == 200 and j["winner"] and j["winner"]["dailyCorrect"] == 1 and j["alreadyDecided"] is False, str(j))
                check("winner has real name + channel for the admin", j["winner"]["name"] == "রাফি Hasan" and j["winner"]["channelUrl"].endswith("UCaaaaaaaaaaaaaaaaaaaaaa"))
                check("game stopped", not eng.running and eng.phase == "idle")
                ev = await wait_for(events, "dailyWinner", mark, 5)
                check("dailyWinner broadcast to the live screen", ev is not None)
                w = ev["winner"] if ev else {}
                check("public data is masked (no real name, no channel id)", w.get("name") == mask_name("রাফি Hasan") and "রাফি" not in json.dumps(ev, ensure_ascii=False) and "UCaaaa" not in json.dumps(ev))
                check("public card carries count, prize, telegram, status", w.get("dailyCorrect") == 1 and w.get("prize") == "Mobile Recharge Bonus" and w.get("telegram") == "quizadmin" and w.get("status") == "pending" and w.get("kind") == "today")
                check("idle event comes before the card", [e["type"] for e in events[mark:]].index("idle") < [e["type"] for e in events[mark:]].index("dailyWinner"))
                rec = eng.store.get_daily_winner(day)
                check("record saved under daily_winners/<day>", rec is not None and rec["channelId"] == "UCaaaaaaaaaaaaaaaaaaaaaa" and rec["status"] == "pending")
                check("record saved as latest (yesterdayWinner source)", (eng.store.get_latest_winner() or {}).get("day") == day)
                check("session day cleared after End Live", eng.session_day == "")

                print("re-press, recompute, status, replay")
                mark = len(events)
                r = await http.post("/api/admin/end-live", json={}, headers=auth)
                check("second press re-announces the same winner", r.json()["alreadyDecided"] is True and r.json()["winner"]["channelId"] == "UCaaaaaaaaaaaaaaaaaaaaaa")
                check("card replayed", await wait_for(events, "dailyWinner", mark, 5) is not None)
                eng.store.record_round([entry("UCbbbbbbbbbbbbbbbbbbbbbb", "Slow Sam", 800)], day)
                r = await http.post("/api/admin/end-live", json={"force": True}, headers=auth)
                check("force recomputes (Slow Sam now leads with 2)", r.json()["alreadyDecided"] is False and r.json()["winner"]["channelId"] == "UCbbbbbbbbbbbbbbbbbbbbbb" and r.json()["winner"]["dailyCorrect"] == 2, str(r.json()))
                check("runners-up kept for the admin", r.json()["winner"]["runnersUp"][0]["dailyCorrect"] == 1)
                mark = len(events)
                r = await http.post("/api/admin/winner-status", json={"status": "sent", "note": "@slowsam 017xx"}, headers=auth)
                check("status -> sent saved", r.status_code == 200 and r.json()["winner"]["status"] == "sent" and r.json()["winner"]["note"].startswith("@slowsam"))
                y = await wait_for(events, "yesterday", mark, 5)
                check("yesterday card event with new status", y is not None and y["winner"]["status"] == "sent")
                check("status stored in both records", eng.store.get_daily_winner(day)["status"] == "sent" and eng.store.get_latest_winner()["status"] == "sent")
                check("bad status rejected", (await http.post("/api/admin/winner-status", json={"status": "paid"}, headers=auth)).status_code == 422)
                check("show-winner replays the card", (await http.post("/api/admin/show-winner", json={}, headers=auth)).status_code == 200)
                st = (await http.get("/api/admin/state", headers=auth)).json()
                check("admin state shows latest winner + statuses", st["daily"]["winner"]["status"] == "sent" and st["daily"]["statuses"] == ["pending", "verified", "sent"])
                reader.cancel()

            print("Yesterday's winner on a fresh connection")
            ev2: list = []
            async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws") as ws2:
                rd = asyncio.create_task(collect(ws2, ev2))
                s2 = await wait_for(ev2, "snapshot", timeout=5)
                rd.cancel()
            y2 = (s2 or {}).get("yesterday") or {}
            check("snapshot carries the latest winner (masked)", y2.get("name") == mask_name("Slow Sam") and y2.get("status") == "sent" and "channelId" not in y2 and "note" not in y2, str(y2))
            eng.latest_winner = {**eng.latest_winner, "day": "2020-01-01"}
            check("older winners are labelled 'last'", eng.public_winner(eng.latest_winner)["kind"] == "last")
            check("static pages still served", (await http.get("/")).status_code == 200 and (await http.get("/admin")).status_code == 200)
    finally:
        server.should_exit = True
        await task


if __name__ == "__main__":
    unit()
    asyncio.run(integration())
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
