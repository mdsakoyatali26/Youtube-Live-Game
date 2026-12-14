"""Start Live opening tests (no API keys, no network): python tests/test_intro.py

Covers: the opening is scheduled only for the FIRST Start of a live session (a missing welcome_live.mp3 = no sound, still animated),
the first question is held back until it is over, Pause/Next cannot cut the hold short, Reset/End Live end it,
the "intro:skip" vote ends the wait only when EVERY connected screen cannot play it, and a normal question follows.
"""
from __future__ import annotations

import asyncio
import dataclasses
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
for key in list(os.environ):
    if key.endswith("_API_KEY") or key in ("FIREBASE_CREDENTIALS_JSON", "ADMIN_EMAILS"):
        del os.environ[key]
os.environ.update(ADMIN_EMAIL="admin@example.com", ADMIN_PASSWORD="test-password-123", DEFAULT_LANGUAGE="en")

from backend.ai_quiz import QuizService  # noqa: E402
from backend.config import Settings  # noqa: E402
from backend.firebase_client import FirebaseStore  # noqa: E402
from backend.game_engine import GameEngine  # noqa: E402
from backend.hub import Hub  # noqa: E402
from backend.imgbb import AvatarCache  # noqa: E402

passed = failed = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global passed, failed
    if ok:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed += 1
        print(f"  FAIL  {name} {detail}")


class FakeWS:
    """Just enough of a WebSocket for Hub: records every event the live screen would receive."""

    def __init__(self) -> None:
        self.events: list[dict] = []

    async def accept(self) -> None: ...
    async def close(self, code: int = 1000) -> None: ...

    async def send_text(self, data: str) -> None:
        import json

        self.events.append(json.loads(data))

    def kinds(self) -> list[str]:
        return [e["type"] for e in self.events if e["type"] != "chat"]


async def make_engine(intro_seconds: int, with_file: bool, enabled: bool = True):
    s = dataclasses.replace(Settings.from_env(), intro_seconds=intro_seconds, intro_enabled=enabled,
                            default_timer_seconds=30, default_intermission_seconds=2)
    store = FirebaseStore("")
    store.connect()
    hub, ws = Hub(), FakeWS()
    await hub.connect(ws)
    engine = GameEngine(s, store, QuizService(s, store), hub, AvatarCache(s, store))
    if with_file:
        f = Path(tempfile.mkdtemp()) / "welcome_live.mp3"
        f.write_bytes(b"ID3")
        engine.intro_file = f
    await engine.start()
    return engine, hub, ws


async def until(pred, timeout: float = 6.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        await asyncio.sleep(0.05)
    return False


async def main() -> None:
    print("opening is scheduled only when it can play")
    e, _, ws = await make_engine(1, with_file=False)
    check("no audio file -> the animation still plays (without sound)", e.intro_ready() and not e.intro_audio_found())
    await e.command("start")
    check("no audio file -> intro event says audio=False", await until(lambda: "intro" in ws.kinds(), 2) and next(x for x in ws.events if x["type"] == "intro")["audio"] is False)
    await e.stop()
    e, _, _ = await make_engine(1, with_file=True, enabled=False)
    check("INTRO_ENABLED=0 -> no intro", not e.intro_ready())
    await e.stop()

    print("first Start: intro event, question held back, then the normal flow")
    e, hub, ws = await make_engine(2, with_file=True)
    t0 = time.monotonic()
    await e.command("start")
    check("intro scheduled by the first Start", e._intro_due is True)
    check("intro event reaches the screen", await until(lambda: "intro" in ws.kinds(), 2))
    intro = next(x for x in ws.events if x["type"] == "intro")
    check("event carries id, duration and audio url", intro["durationMs"] == 2000 and intro["id"] and intro["audioUrl"].endswith("welcome_live.mp3"), str(intro))
    await asyncio.sleep(0.8)
    await e.command("pause"); await e.command("next")          # neither may shorten or freeze the hold
    await e.command("resume")
    check("no question / loading event during the opening", not {"question", "loading"} & set(ws.kinds()), str(ws.kinds()))
    check("a question follows after the opening", await until(lambda: "question" in ws.kinds(), 8))
    waited = next(x for x in ws.events if x["type"] == "question") and time.monotonic() - t0
    check("first question not earlier than the opening length", waited >= 1.9, f"{waited:.2f}s")
    check("timer starts only with the question", e.phase in {"question", "loading"} and e.opened_at >= t0 + 1.9, f"{e.opened_at - t0:.2f}")

    print("same session: no second opening")
    await e.command("reset_round")
    await asyncio.sleep(0.6)
    n_intro = ws.kinds().count("intro")
    await e.command("start")
    await until(lambda: ws.kinds().count("question") >= 2, 8)
    check("Reset + Start does not replay the opening", ws.kinds().count("intro") == n_intro)
    await e.command("reset_round")
    await asyncio.sleep(0.6)                                    # let the previous round loop notice the reset
    e.session_day = ""                                          # what End Live does
    await e.command("start")
    check("new live session (after End Live) plays it again", await until(lambda: ws.kinds().count("intro") == n_intro + 1, 2))
    await e.stop()

    print("Reset during the opening ends the wait")
    e, hub, ws = await make_engine(5, with_file=True)
    await e.command("start"); await until(lambda: "intro" in ws.kinds(), 2)
    await e.command("reset_round")
    await asyncio.sleep(0.5)
    check("no question appears after a reset", "question" not in ws.kinds() and not e.running)
    await e.stop()

    print("intro:skip vote needs every connected screen")
    e, hub, ws = await make_engine(5, with_file=True)
    ws2 = FakeWS(); await hub.connect(ws2)
    await e.command("start"); await until(lambda: "intro" in ws.kinds(), 2)
    e.intro_skip_vote(ws)
    await asyncio.sleep(0.5)
    check("one of two screens skipping keeps the hold", "question" not in ws.kinds())
    e.intro_skip_vote(ws2)
    check("all screens skipped -> game starts at once", await until(lambda: "question" in ws.kinds(), 3))
    await e.stop()

    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)


asyncio.run(main())
