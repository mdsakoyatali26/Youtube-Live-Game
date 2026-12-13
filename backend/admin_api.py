"""Authenticated admin API (used only by frontend/admin.html).

Login = an email + password of a real *Authentication user*:
  * mode "firebase": the user exists in Firebase Authentication (Email/Password provider). The server asks
    Firebase to verify the password (REST `accounts:signInWithPassword`) and then requires the email to be in
    ADMIN_EMAILS, so other Firebase users can never become admins.
  * mode "env": a single fixed account from ADMIN_EMAIL + ADMIN_PASSWORD (8+ chars), no Firebase Auth needed.

After a successful login the browser receives a signed, expiring session token; passwords are never stored and
never returned. Admin actions are written to Firebase (`live_config/current`), which is what the live screen and
the backend read - so Live Screen and Admin Panel stay separate and meet only through the backend and Firebase.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import time
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .config import Settings

log = logging.getLogger("quiz.admin")

MAX_FAILURES = 5
LOCKOUT_SECONDS = 300
FIREBASE_SIGNIN = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"
BAD_LOGIN = "Wrong email or password."


class AuthError(Exception):
    def __init__(self, message: str, status: int = 401) -> None:
        super().__init__(message)
        self.message, self.status = message, status


class AdminAuth:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.s = settings
        self.mode = settings.admin_mode
        self.ttl_minutes = settings.admin_token_ttl_minutes
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(10.0))
        secret = (
            settings.admin_session_secret
            or settings.admin_password
            or settings.firebase_credentials_json
            or os.urandom(32).hex()  # last resort: sessions end whenever the server restarts
        )
        self._key = hashlib.sha256(f"quiz-admin-v2:{secret}".encode()).digest()
        self._failures: dict[str, tuple[int, float]] = {}

    @property
    def enabled(self) -> bool:
        return bool(self.mode)

    async def close(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------------ credentials
    async def authenticate(self, email: str, password: str) -> str:
        """Returns the verified admin email or raises AuthError."""
        email = (email or "").strip().casefold()
        if not email or not password or len(email) > 200 or len(password) > 200:
            raise AuthError(BAD_LOGIN)
        if self.mode == "env":
            ok_mail = hmac.compare_digest(email.encode(), self.s.admin_email.encode())
            ok_pass = hmac.compare_digest(password.encode(), self.s.admin_password.encode())
            if not (ok_mail and ok_pass):
                raise AuthError(BAD_LOGIN)
            return email
        if self.mode == "firebase":
            if email not in self.s.admin_emails:  # check first: never even try other accounts
                raise AuthError(BAD_LOGIN)
            try:
                resp = await self._client.post(
                    FIREBASE_SIGNIN,
                    params={"key": self.s.firebase_web_api_key},
                    json={"email": email, "password": password, "returnSecureToken": True},
                )
            except httpx.HTTPError as exc:
                log.warning("Firebase Auth unreachable: %s", type(exc).__name__)
                raise AuthError("Could not reach Firebase Authentication. Try again.", 503) from exc
            data = resp.json() if resp.content else {}
            if resp.status_code == 200 and data.get("registered", True):
                return str(data.get("email") or email).casefold()
            message = str((data.get("error") or {}).get("message", ""))
            log.warning("Firebase Auth rejected a login (%s)", message.split(" ")[0] or resp.status_code)
            if message.startswith("TOO_MANY_ATTEMPTS"):
                raise AuthError("Too many attempts. Wait a few minutes.", 429)
            if message.startswith("USER_DISABLED"):
                raise AuthError("This account is disabled.", 403)
            if "API key" in message or resp.status_code in (400, 403) and "API_KEY" in message:
                raise AuthError("FIREBASE_WEB_API_KEY is invalid or blocked for Identity Toolkit.", 503)
            if message.startswith("OPERATION_NOT_ALLOWED"):
                raise AuthError("Enable Email/Password sign-in in Firebase Authentication.", 503)
            raise AuthError(BAD_LOGIN)
        raise AuthError("Admin login is not configured.", 503)

    # ------------------------------------------------------------------ session tokens
    def _sign(self, payload: str) -> str:
        return hmac.new(self._key, payload.encode(), hashlib.sha256).hexdigest()

    def issue_token(self, email: str) -> str:
        body = base64.urlsafe_b64encode(f"{email}|{int(time.time()) + self.ttl_minutes * 60}".encode()).decode().rstrip("=")
        return f"{body}.{self._sign(body)}"

    def check_token(self, token: str) -> str | None:
        """Returns the admin email for a valid, unexpired token, else None."""
        body, _, signature = (token or "").partition(".")
        if not body or not signature or not hmac.compare_digest(signature, self._sign(body)):
            return None
        try:
            email, _, expiry = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode().rpartition("|")
            return email if int(expiry) > time.time() and email else None
        except (ValueError, UnicodeDecodeError):
            return None

    # ------------------------------------------------------------------ brute-force protection
    def locked_for(self, ip: str) -> int:
        count, until = self._failures.get(ip, (0, 0.0))
        return int(until - time.time()) + 1 if count >= MAX_FAILURES and until > time.time() else 0

    def register_failure(self, ip: str) -> None:
        count, _ = self._failures.get(ip, (0, 0.0))
        self._failures[ip] = (count + 1, time.time() + LOCKOUT_SECONDS)
        if len(self._failures) > 2000:
            self._failures.clear()

    def clear_failures(self, ip: str) -> None:
        self._failures.pop(ip, None)


async def require_admin(request: Request) -> str:
    auth: AdminAuth = request.app.state.auth
    if not auth.enabled:
        raise HTTPException(503, "Admin is disabled: configure admin login in the environment (see docs).")
    header = request.headers.get("authorization", "")
    email = auth.check_token(header[7:] if header.lower().startswith("bearer ") else "")
    if not email:
        raise HTTPException(401, "Not authorised. Please log in again.")
    request.state.admin_email = email
    return email


class LoginBody(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class UrlBody(BaseModel):
    url: str = Field(max_length=500)


class SettingsBody(BaseModel):
    topic: str | None = Field(default=None, max_length=60)
    timerSeconds: int | None = Field(default=None, ge=5, le=180)
    language: Literal["bn", "en"] | None = None
    intermissionSeconds: int | None = Field(default=None, ge=2, le=60)
    streamDelaySeconds: int | None = Field(default=None, ge=0, le=60)
    templateMode: str | None = Field(default=None, max_length=10, pattern=r"^(rotate|random|[0-9]{1,2})$")


class TickerBody(BaseModel):
    items: list[str] = Field(max_length=12)
    speed: int | None = Field(default=None, ge=20, le=200)


class ControlBody(BaseModel):
    action: Literal["start", "next", "pause", "resume", "toggle_pause", "reset_round"]


class EndLiveBody(BaseModel):
    force: bool = False


class WinnerStatusBody(BaseModel):
    status: Literal["pending", "verified", "sent"]
    note: str = Field(default="", max_length=200)
    day: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/auth-info")
async def auth_info(request: Request) -> dict:
    auth: AdminAuth = request.app.state.auth
    return {"enabled": auth.enabled, "mode": auth.mode}


@router.post("/login")
async def login(body: LoginBody, request: Request) -> dict:
    auth: AdminAuth = request.app.state.auth
    if not auth.enabled:
        raise HTTPException(503, "Admin is disabled: configure admin login in the environment (see docs).")
    ip = request.client.host if request.client else "unknown"
    wait = auth.locked_for(ip)
    if wait:
        raise HTTPException(429, f"Too many wrong attempts. Try again in {wait} seconds.")
    try:
        email = await auth.authenticate(body.email, body.password)
    except AuthError as exc:
        if exc.status == 401:
            auth.register_failure(ip)
        raise HTTPException(exc.status, exc.message) from exc
    auth.clear_failures(ip)
    return {"token": auth.issue_token(email), "email": email, "ttlMinutes": auth.ttl_minutes}


@router.get("/state", dependencies=[Depends(require_admin)])
async def state(request: Request) -> dict:
    data = request.app.state.engine.admin_state()
    data["adminEmail"] = request.state.admin_email
    return data


@router.post("/live-url", dependencies=[Depends(require_admin)])
async def live_url(body: UrlBody, request: Request) -> dict:
    try:
        video_id = await request.app.state.engine.set_live_url(body.url)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"videoId": video_id}


@router.post("/settings", dependencies=[Depends(require_admin)])
async def settings(body: SettingsBody, request: Request) -> dict:
    mode = body.templateMode
    if mode is not None and mode not in ("rotate", "random") and not 1 <= int(mode) <= request.app.state.engine.template_count:
        raise HTTPException(422, "Unknown template number.")
    await request.app.state.engine.update_settings(
        topic=body.topic,
        timer_seconds=body.timerSeconds,
        language=body.language,
        intermission_seconds=body.intermissionSeconds,
        stream_delay_seconds=body.streamDelaySeconds,
        template_mode=mode,
    )
    return {"ok": True}


@router.post("/ticker", dependencies=[Depends(require_admin)])
async def ticker(body: TickerBody, request: Request) -> dict:
    saved = await request.app.state.engine.set_ticker(body.items, body.speed)
    return {"ok": True, "items": saved}


@router.post("/control", dependencies=[Depends(require_admin)])
async def control(body: ControlBody, request: Request) -> dict:
    await request.app.state.engine.command(body.action)
    return {"ok": True}


@router.post("/reset-leaderboard", dependencies=[Depends(require_admin)])
async def reset_leaderboard(request: Request) -> dict:
    await request.app.state.engine.reset_leaderboard()
    return {"ok": True}


@router.post("/end-live", dependencies=[Depends(require_admin)])
async def end_live(request: Request, body: EndLiveBody | None = None) -> dict:
    """Stops the game and selects / announces today's Daily Winner (most correct answers)."""
    return await request.app.state.engine.end_live(force=bool(body and body.force))


@router.post("/winner-status", dependencies=[Depends(require_admin)])
async def winner_status(body: WinnerStatusBody, request: Request) -> dict:
    record = await request.app.state.engine.set_winner_status(body.status, body.note, body.day)
    if record is None:
        raise HTTPException(404, "There is no Daily Winner to update yet.")
    return {"ok": True, "winner": record}


@router.post("/show-winner", dependencies=[Depends(require_admin)])
async def show_winner(request: Request) -> dict:
    """Replays the Daily Winner card on the live screen (e.g. after a stream restart)."""
    if not await request.app.state.engine.announce_winner():
        raise HTTPException(404, "There is no Daily Winner to show yet.")
    return {"ok": True}
