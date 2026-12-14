"""YouTube Live Quiz - FastAPI entry point.

Serves the Live Screen (/), the authenticated Admin Panel (/admin), the WebSocket feed (/ws),
the admin API (/api/admin/*) and runs the background workers (game loop, YouTube chat poller).

Run ONE process only: game state lives in memory. Persistent data lives in Firebase.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.admin_api import AdminAuth
from backend.admin_api import router as admin_router
from backend.ai_quiz import QuizService
from backend.config import Settings
from backend.firebase_client import FirebaseStore
from backend.game_engine import GameEngine
from backend.hub import Hub
from backend.imgbb import AvatarCache
from backend.youtube_chat import YouTubeChatPoller

load_dotenv()  # local development only; on Render the real environment is used

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR / "frontend"
log = logging.getLogger("quiz.app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # httpx logs full request URLs at INFO level, which would include API keys passed as query params.
    for noisy in ("httpx", "httpcore", "google", "urllib3", "grpc"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    store = FirebaseStore(settings.firebase_credentials_json)
    await asyncio.to_thread(store.connect)

    hub = Hub()
    quiz = QuizService(settings, store)
    avatars = AvatarCache(settings, store)
    engine = GameEngine(settings, store, quiz, hub, avatars)
    engine.intro_file = FRONTEND_DIR / "assets" / "welcome_live.mp3"  # opening audio; missing file = no intro
    poller = YouTubeChatPoller(settings, engine.on_chat_messages, engine.should_poll_chat, engine.set_chat_status)
    engine.on_video_change = poller.set_video

    app.state.settings = settings
    app.state.hub = hub
    app.state.engine = engine
    app.state.auth = AdminAuth(settings)

    if not settings.admin_enabled:
        log.warning(
            "Admin login is NOT configured: set FIREBASE_WEB_API_KEY + ADMIN_EMAILS (Firebase Authentication user) "
            "or ADMIN_EMAIL + ADMIN_PASSWORD. The admin panel is DISABLED until then."
        )
    await engine.start()
    workers = [
        asyncio.create_task(poller.run(), name="youtube-poller"),
        asyncio.create_task(hub.heartbeat(), name="ws-heartbeat"),
    ]
    log.info(
        "Quiz server ready (AI: %s, firebase: %s, admin login: %s, imgbb: %s)",
        quiz.mode, store.enabled, app.state.auth.mode or "off", avatars.enabled,
    )
    try:
        yield
    finally:
        for task in workers:
            task.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
        await engine.stop()
        await asyncio.gather(poller.close(), quiz.close(), avatars.close(), app.state.auth.close(), return_exceptions=True)


app = FastAPI(title="YouTube Live Quiz", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(admin_router)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")  # lets YouTube avatars load
    if request.url.path.startswith("/static/") and request.url.path.endswith((".js", ".css", ".html")):
        response.headers["Cache-Control"] = "no-cache"  # always revalidate (ETag): a stale main.js would ignore the intro event
    if request.url.path in {"/admin", "/admin.html"}:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/healthz")
async def healthz() -> dict:
    return {"ok": True}


@app.get("/")
@app.get("/index.html")
async def live_screen() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/admin")
@app.get("/admin.html")
async def admin_panel() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "admin.html")


@app.websocket("/ws")
async def live_socket(ws: WebSocket) -> None:
    hub: Hub = ws.app.state.hub
    if not await hub.connect(ws):
        return
    try:
        await hub.send(ws, ws.app.state.engine.snapshot())
        while True:
            text = await ws.receive_text()  # clients only listen (+ keep-alive pings); this keeps the socket open
            if text == "intro:skip":  # this screen cannot play the opening (no autoplay / reduced motion)
                ws.app.state.engine.intro_skip_vote(ws)
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        log.debug("socket closed", exc_info=True)
    finally:
        hub.disconnect(ws)


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
