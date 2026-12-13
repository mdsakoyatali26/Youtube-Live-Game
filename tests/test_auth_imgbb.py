"""Offline tests for admin login (Firebase Authentication + fixed env account) and the imgbb top-3 avatar cache.
Run: python tests/test_auth_imgbb.py"""
from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for key in list(os.environ):
    if key.startswith(("ADMIN_", "FIREBASE_", "IMGBB_")):
        del os.environ[key]

import httpx  # noqa: E402

from backend.admin_api import AdminAuth, AuthError  # noqa: E402
from backend.config import Settings  # noqa: E402
from backend.firebase_client import FirebaseStore  # noqa: E402
from backend.imgbb import AvatarCache  # noqa: E402

passed = failed = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global passed, failed
    passed += ok
    failed += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name} {'' if ok else detail}")


def settings(**env: str) -> Settings:
    for k in [k for k in os.environ if k.startswith(("ADMIN_", "FIREBASE_", "IMGBB_"))]:
        del os.environ[k]
    os.environ.update(env)
    return Settings.from_env()


async def raises(coro, status: int | None = None) -> bool:
    try:
        await coro
    except AuthError as exc:
        return status is None or exc.status == status
    return False


async def auth_tests() -> None:
    print("admin login: Firebase Authentication user")
    calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json
        body = json.loads(request.content)
        calls.append({"url": str(request.url), "body": body})
        assert request.url.params.get("key") == "WEBKEY"
        if body["password"] == "good-pass":
            return httpx.Response(200, json={"email": body["email"], "registered": True, "idToken": "x"})
        if body["password"] == "flood":
            return httpx.Response(400, json={"error": {"message": "TOO_MANY_ATTEMPTS_TRY_LATER"}})
        if body["password"] == "disabled":
            return httpx.Response(400, json={"error": {"message": "USER_DISABLED"}})
        return httpx.Response(400, json={"error": {"message": "INVALID_LOGIN_CREDENTIALS"}})

    s = settings(FIREBASE_WEB_API_KEY="WEBKEY", ADMIN_EMAILS="Boss@Example.com, second@example.com")
    check("mode is firebase", s.admin_mode == "firebase" and s.admin_enabled)
    auth = AdminAuth(s, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    check("valid Firebase user signs in", await auth.authenticate(" BOSS@example.com ", "good-pass") == "boss@example.com")
    check("Firebase received the real credentials", calls[-1]["body"]["email"] == "boss@example.com" and calls[-1]["body"]["returnSecureToken"] is True
          and calls[-1]["url"].startswith("https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"))
    check("wrong password rejected", await raises(auth.authenticate("boss@example.com", "bad"), 401))
    before = len(calls)
    check("Firebase user NOT in ADMIN_EMAILS rejected", await raises(auth.authenticate("stranger@example.com", "good-pass"), 401))
    check("...and Firebase was never even asked", len(calls) == before)
    check("too many attempts -> 429", await raises(auth.authenticate("boss@example.com", "flood"), 429))
    check("disabled user -> 403", await raises(auth.authenticate("boss@example.com", "disabled"), 403))
    check("empty password rejected", await raises(auth.authenticate("boss@example.com", ""), 401))
    await auth.close()

    print("admin login: fixed env account")
    s = settings(ADMIN_EMAIL="me@example.com", ADMIN_PASSWORD="longenough1")
    auth = AdminAuth(s)
    check("mode is env", auth.mode == "env")
    check("env account signs in", await auth.authenticate("ME@example.com", "longenough1") == "me@example.com")
    check("env wrong password rejected", await raises(auth.authenticate("me@example.com", "longenough2"), 401))
    check("short password disables admin", not settings(ADMIN_EMAIL="me@example.com", ADMIN_PASSWORD="short").admin_enabled)
    check("nothing configured -> disabled", not settings().admin_enabled)
    check("Firebase key without ADMIN_EMAILS -> disabled (nobody may become admin)", not settings(FIREBASE_WEB_API_KEY="k").admin_enabled)

    print("session tokens")
    tok = auth.issue_token("me@example.com")
    check("token round trip", auth.check_token(tok) == "me@example.com")
    check("tampered token rejected", auth.check_token(tok[:-3] + "abc") is None and auth.check_token("x" + tok) is None)
    other = AdminAuth(settings(ADMIN_EMAIL="me@example.com", ADMIN_PASSWORD="another-password"))
    check("token from another secret rejected", other.check_token(tok) is None)
    auth.ttl_minutes = -1
    check("expired token rejected", auth.check_token(auth.issue_token("me@example.com")) is None)
    for _ in range(5):
        auth.register_failure("1.2.3.4")
    check("brute force lockout after 5 failures", auth.locked_for("1.2.3.4") > 0 and auth.locked_for("5.6.7.8") == 0)
    await auth.close()
    await other.close()


async def imgbb_tests() -> None:
    print("imgbb top-3 avatar cache")
    log: list[str] = []
    mode = {"url_upload": "ok"}

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "api.imgbb.com":
            body = request.content.decode()
            log.append("imgbb:" + ("url" if "https%3A%2F%2F" in body else "base64"))
            assert "key=IMGKEY" in body, "api key must be sent"
            if "https%3A%2F%2F" in body and mode["url_upload"] == "fail":
                return httpx.Response(400, json={"success": False})
            return httpx.Response(200, json={"success": True, "data": {"url": "https://i.ibb.co/abc/pic.jpg"}})
        log.append("download:" + host)
        return httpx.Response(200, content=b"\xff\xd8\xff" + b"0" * 100, headers={"content-type": "image/jpeg"})

    s = settings(IMGBB_API_KEY="IMGKEY")
    store = FirebaseStore("")
    store.connect()
    store.record_round([{"id": f"UC{i}", "name": f"P{i}", "avatar": f"https://yt3.ggpht.com/p{i}", "points": 30 - i, "correct": True, "win": False} for i in range(1, 6)])
    cache = AvatarCache(s, store, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    top = store.top_players(3)
    check("only the top 3 are passed in", len(top) == 3 and all(not p["cached"] for p in top))
    check("upload happens for each top-3 viewer", await cache.ensure(top) and log.count("imgbb:url") == 3, str(log))
    check("URL cached on the leaderboard record", all(p["cached"] and p["avatar"] == "https://i.ibb.co/abc/pic.jpg" for p in store.top_players(3)))
    check("viewers outside the top 3 are never uploaded", all("avatarCached" not in store._mem_board[f"UC{i}"] for i in (4, 5)))
    log.clear()
    check("already cached -> no second upload", not await cache.ensure(store.top_players(3)) and not log)

    print("imgbb fallback + safety")
    mode["url_upload"] = "fail"
    store.record_round([{"id": "UCnew", "name": "New", "avatar": "https://lh3.googleusercontent.com/z", "points": 99, "correct": True, "win": True}])
    log.clear()
    top = store.top_players(3)
    ok = await cache.ensure([p for p in top if p["id"] == "UCnew"])
    check("when imgbb cannot fetch the URL it downloads and uploads base64", ok and "download:lh3.googleusercontent.com" in log and log[-1] == "imgbb:base64", str(log))
    log.clear()
    evil = [{"id": "UCevil", "avatarSource": "https://evil.example/x.png", "cached": False}]
    check("non-YouTube image hosts are never forwarded", not await cache.ensure(evil) and not log)
    off = AvatarCache(settings(), store)
    check("no IMGBB_API_KEY -> feature off", not off.enabled and not await off.ensure(top))
    await cache.close()
    await off.close()


if __name__ == "__main__":
    asyncio.run(auth_tests())
    asyncio.run(imgbb_tests())
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
