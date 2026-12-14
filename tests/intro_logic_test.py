import sys, types, asyncio, importlib.abc, importlib.machinery, tempfile, pathlib
from unittest.mock import MagicMock
# stand-in for third-party packages that are not installed in this sandbox
class _Fake(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    ROOTS = {"fastapi", "firebase_admin", "httpx", "dotenv", "google", "uvicorn", "pydantic", "starlette", "zoneinfo_x"}
    def find_spec(self, name, path, target=None):
        if name.split(".")[0] in self.ROOTS:
            return importlib.machinery.ModuleSpec(name, self, is_package=True)
    def create_module(self, spec):
        m = MagicMock(); m.__path__ = []; m.__spec__ = spec; m.__name__ = spec.name; return m
    def exec_module(self, module): pass
sys.meta_path.insert(0, _Fake())
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent))
from backend import game_engine as ge
from backend.config import Settings
import os
os.environ.setdefault("TIMEZONE", "UTC")
s = Settings.from_env()
assert s.intro_enabled is True and s.intro_seconds == 19, (s.intro_enabled, s.intro_seconds)

class Hub:
    def __init__(self): self.sent = []; self.count = 1
    async def broadcast(self, m): self.sent.append(m)
def make():
    eng = ge.GameEngine.__new__(ge.GameEngine)
    eng.s = s; eng.hub = Hub(); eng.running = False; eng.paused = False; eng.session_day = ""; eng._skip = False
    eng._epoch = 0; eng.intro_sid = None; eng._intro_until = 0.0; eng._intro_skips = set()
    eng.phase = "idle"; eng.question = None; eng.question_number = 0; eng.winner = None; eng._answers = {}
    eng._last_reveal = eng._last_winner = None
    eng.today = lambda: "2026-12-14"; eng._duration = 15.0; eng.remaining = 0.0
    return eng
ok = lambda c, m: print(("ok  : " if c else "FAIL: ") + m) or (c or sys.exit(1))

async def main():
    tmp = pathlib.Path(tempfile.mkdtemp()) / "welcome_live.mp3"
    # 1) audio file missing -> no intro, game starts at once
    ge.INTRO_AUDIO = tmp
    e = make(); await e.command("start")
    ok(e.running and not e.hub.sent and e._intro_until == 0.0 and e.intro_sid, "no audio file: no intro event, no wait (session still marked)")
    # 2) with audio file -> intro broadcast once, first round waits
    tmp.write_bytes(b"ID3")
    e = make(); await e.command("start")
    msgs = [m for m in e.hub.sent if m["type"] == "intro"]
    ok(len(msgs) == 1 and msgs[0]["durationMs"] == 19000 and msgs[0]["audioMs"] == 61000, "Start Live: one intro event (19 s, 61 s audio)")
    import time
    t0 = time.monotonic(); await e._wait_intro(e._epoch); waited = time.monotonic() - t0
    # shorten for test speed: rerun with 0.3 s window
    e2 = make(); await e2.command("start"); e2._intro_until = time.monotonic() + 0.3
    t0 = time.monotonic(); await e2._wait_intro(e2._epoch); w2 = time.monotonic() - t0
    ok(0.25 < w2 < 0.6, f"first round waits for the opening ({w2:.2f}s)")
    # 3) pause/resume, 'next', repeated start in the same session never replays
    e3 = make(); await e3.command("start"); n = len(e3.hub.sent)
    await e3.command("pause")
    e3.running = False; await e3.command("start"); await e3.command("next")
    ok(len([m for m in e3.hub.sent if m["type"] == "intro"]) == 1, "same session: opening never plays a second time")
    # 4) end live resets, next session plays again
    e3.intro_sid = None; e3.running = False; await e3.command("start")
    ok(len([m for m in e3.hub.sent if m["type"] == "intro"]) == 2, "after End Live a new session plays the opening again")
    # 5) skip only when every connected screen reports
    e4 = make(); await e4.command("start"); sid = e4.intro_sid
    await e4.intro_skip(1, sid, 2); ok(e4._intro_until > 0, "one of two screens skipping does not cut the opening")
    await e4.intro_skip(2, sid, 2); ok(e4._intro_until == 0.0, "all screens skipping ends the wait immediately")
    e5 = make(); await e5.command("start"); await e5.intro_skip(1, "wrong-sid", 1); ok(e5._intro_until > 0, "skip with a wrong session id is ignored")
    # 6) reset round stops a waiting intro
    e6 = make(); await e6.command("start"); e6._intro_until = time.monotonic() + 5
    e6.running = False; t0 = time.monotonic(); await e6._wait_intro(e6._epoch); ok(time.monotonic() - t0 < 0.3, "stopping the game ends the wait at once")
asyncio.run(main())
