"""Offline test of the question generator (no network): diversity plan, repeat filtering, failover, error visibility."""
import asyncio, importlib.abc, importlib.machinery, json, sys, types
from pathlib import Path
from unittest.mock import MagicMock

class _Fake(importlib.abc.MetaPathFinder, importlib.abc.Loader):          # third-party packages are not needed here
    ROOTS = {"fastapi", "firebase_admin", "dotenv", "google", "uvicorn", "starlette"}
    def find_spec(self, name, path, target=None):
        if name.split(".")[0] in self.ROOTS:
            return importlib.machinery.ModuleSpec(name, self, is_package=True)
    def create_module(self, spec):
        m = MagicMock(); m.__path__ = []; m.__spec__ = spec; m.__name__ = spec.name; return m
    def exec_module(self, module): pass

class HTTPStatusError(Exception):
    def __init__(self, status, text): super().__init__(text); self.response = types.SimpleNamespace(status_code=status, text=text)
httpx = types.ModuleType("httpx"); httpx.HTTPStatusError = HTTPStatusError
httpx.AsyncClient = lambda *a, **k: MagicMock(); httpx.Timeout = lambda *a, **k: None
sys.modules["httpx"] = httpx
sys.meta_path.insert(0, _Fake())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend import ai_quiz as aq
from backend.config import Settings

ok = lambda c, m: print(("ok  : " if c else "FAIL: ") + m) or (c or sys.exit(1))

def mk(gem="G-KEY", oai=""):
    import os
    os.environ["GEMINI_API_KEY"], os.environ["OPENAI_API_KEY"] = gem, oai
    svc = aq.QuizService(Settings.from_env(), MagicMock())
    return svc

def q(text, right, extra=("x1", "x2", "x3")):
    return {"question": text, "options": [right, *extra], "correct_index": 0, "explanation": "e"}

async def main():
    # 1) the bank is no longer tiny
    ok(len(aq.FALLBACK_BANK["bn"]) >= 30 and len(aq.FALLBACK_BANK["en"]) >= 26, f"fallback bank grown: bn={len(aq.FALLBACK_BANK['bn'])} en={len(aq.FALLBACK_BANK['en'])}")
    for lang, rows in aq.FALLBACK_BANK.items():
        for t, right, wrong, _ in rows:
            assert len({right, *wrong}) == 4 and len(t) <= 110, (lang, t)
    ok(True, "every fallback row has 4 distinct options")
    # 2) prompt carries a different subject per question + the avoid lists
    svc = mk(); p1 = svc._prompt("General Knowledge", "bn", 5); p2 = svc._prompt("General Knowledge", "bn", 5)
    subjects = lambda p: [l.split("subject: ")[1].split(";")[0] for l in p.split("\n") if "subject: " in l]
    s1, s2 = subjects(p1), subjects(p2)
    ok(len(set(s1)) == 5 and not (set(s1) & set(s2)), "each batch: 5 different subjects, none repeated in the next batch")
    # 3) repeats / paraphrases / same answer are filtered out
    svc = mk()
    svc._recent.append("Egypt er pyramid kon desh e ache?"); svc._recent_answers.append(aq.normalize_text("Egypt"))
    batch = {"questions": [
        q("Egypt er pyramid kon desh e ache?", "Egypt"),            # exact repeat
        q("Kon desh e pyramid ache Egypt er?", "Egypt"),            # paraphrase + same answer
        q("Sun is a star or planet?", "Egypt"),                     # same answer again
        q("Which gas do bees need?", "Oxygen"),                     # fine
        q("What is the speed of light unit?", "Metres per second"), # fine
    ]}
    calls = []
    async def fake(provider, prompt): calls.append(provider); return json.dumps(batch)
    svc._call_provider = fake
    await svc._refill("General Knowledge", "en", ("general knowledge", "en"))
    got = [x.text for x in svc._queues[("general knowledge", "en")]]
    ok(got == ["Which gas do bees need?", "What is the speed of light unit?"], f"repeats filtered, fresh kept: {got}")
    # 4) failover to the second provider, error text visible and key-free
    svc = mk("G-KEY", "O-KEY")
    async def flaky(provider, prompt):
        if provider == "gemini": raise HTTPStatusError(429, "quota exceeded for key G-KEY")
        return json.dumps({"questions": [q("A new one?", "Alpha")]})
    svc._call_provider = flaky
    await svc._refill("General Knowledge", "en", ("general knowledge", "en"))
    st = svc.status()
    ok(len(svc._queues[("general knowledge", "en")]) == 1 and st["last_provider"] == "openai", "Gemini quota error -> OpenAI answered automatically")
    ok("429" in st["last_error"] and "G-KEY" not in st["last_error"], f"admin sees the reason, key hidden: {st['last_error']}")
    # 5) everything down -> short cooldown (15 s), fallback bank used without immediate repeats
    svc = mk()
    async def down(provider, prompt): raise HTTPStatusError(403, "API key not valid")
    svc._call_provider = down
    first = await svc.next_question("General Knowledge", "bn")
    ok(first.source == "fallback" and svc.status()["working"] is False and "403" in svc.stats["last_error"], "AI down: fallback used and the cause is recorded")
    seen = set()
    for _ in range(25):
        x = await svc.next_question("General Knowledge", "bn"); svc.mark_asked(x) if False else svc._recent.append(x.text); seen.add(x.text)
    ok(len(seen) >= 25, f"25 fallback questions in a row without a repeat ({len(seen)} different)")
asyncio.run(main())
