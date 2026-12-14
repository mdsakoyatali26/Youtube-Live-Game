"""Central configuration.

Every secret and tunable value is read from environment variables. Nothing in this
project hardcodes a key: on Render you paste values into the Environment tab, and for
local development you copy `.env.example` to `.env`.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _int(name: str, default: int, lo: int | None = None, hi: int | None = None) -> int:
    try:
        value = int(float(_env(name, str(default))))
    except ValueError:
        value = default
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


def _float(name: str, default: float, lo: float | None = None, hi: float | None = None) -> float:
    try:
        value = float(_env(name, str(default)))
    except ValueError:
        value = default
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


def _flag(name: str, default: bool) -> bool:
    return _env(name, "1" if default else "0").lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # YouTube
    youtube_api_key: str
    yt_min_poll_ms: int
    yt_poll_only_when_active: bool
    yt_max_comment_age_seconds: int
    # AI quiz generation
    ai_provider: str
    gemini_api_key: str
    gemini_model: str
    openai_api_key: str
    openai_model: str
    quiz_batch_size: int
    # Firebase
    firebase_credentials_json: str
    firebase_web_api_key: str
    # Admin login (Firebase Authentication user, or fixed env credentials)
    admin_emails: tuple[str, ...]
    admin_email: str
    admin_password: str
    admin_session_secret: str
    admin_token_ttl_minutes: int
    # Avatar cache for the top 3 (imgbb)
    imgbb_api_key: str
    # Game defaults
    default_topic: str
    default_language: str
    default_timer_seconds: int
    default_intermission_seconds: int
    default_stream_delay_seconds: int
    points_base: int
    points_speed_bonus: int
    points_other_correct: int
    track_all_participants: bool
    default_template_mode: str
    default_ticker_speed: int
    # Daily winner bonus
    timezone: str
    daily_prize_text: str
    telegram_handle: str
    answer_grace_seconds: float
    answer_clock_skew_seconds: float
    config_poll_seconds: int
    # Moderation / logging
    blocked_words: tuple[str, ...]
    log_level: str
    # "Start Live" opening animation + welcome audio (frontend/assets/welcome_live.mp3)
    intro_enabled: bool = True
    intro_seconds: int = 19

    @classmethod
    def from_env(cls) -> "Settings":
        language = _env("DEFAULT_LANGUAGE", "bn").lower()
        return cls(
            youtube_api_key=_env("YOUTUBE_API_KEY"),
            yt_min_poll_ms=_int("YT_MIN_POLL_MS", 5000, 1000, 60000),
            yt_poll_only_when_active=_flag("YT_POLL_ONLY_WHEN_ACTIVE", True),
            yt_max_comment_age_seconds=_int("YT_MAX_COMMENT_AGE_SECONDS", 45, 5, 600),
            ai_provider=_env("AI_PROVIDER", "gemini").lower(),
            gemini_api_key=_env("GEMINI_API_KEY"),
            gemini_model=_env("GEMINI_MODEL", "gemini-2.5-flash"),
            openai_api_key=_env("OPENAI_API_KEY"),
            openai_model=_env("OPENAI_MODEL", "gpt-4o-mini"),
            quiz_batch_size=_int("QUIZ_BATCH_SIZE", 5, 1, 10),
            firebase_credentials_json=_env("FIREBASE_CREDENTIALS_JSON"),
            firebase_web_api_key=_env("FIREBASE_WEB_API_KEY"),
            admin_emails=tuple(e.strip().casefold() for e in _env("ADMIN_EMAILS").split(",") if e.strip()),
            admin_email=_env("ADMIN_EMAIL").casefold(),
            admin_password=os.getenv("ADMIN_PASSWORD") or "",
            admin_session_secret=_env("ADMIN_SESSION_SECRET"),
            admin_token_ttl_minutes=_int("ADMIN_TOKEN_TTL_MINUTES", 720, 5, 10080),
            imgbb_api_key=_env("IMGBB_API_KEY"),
            default_topic=_env("DEFAULT_TOPIC", "General Knowledge")[:60],
            default_language=language if language in {"bn", "en"} else "bn",
            default_timer_seconds=_int("DEFAULT_TIMER_SECONDS", 20, 5, 180),
            default_intermission_seconds=_int("DEFAULT_INTERMISSION_SECONDS", 6, 2, 60),
            default_stream_delay_seconds=_int("DEFAULT_STREAM_DELAY_SECONDS", 6, 0, 60),
            points_base=_int("POINTS_BASE", 10, 0, 1000),
            points_speed_bonus=_int("POINTS_SPEED_BONUS", 10, 0, 1000),
            points_other_correct=_int("POINTS_OTHER_CORRECT", 5, 0, 1000),
            track_all_participants=_flag("TRACK_ALL_PARTICIPANTS", True),
            default_template_mode=_env("DEFAULT_TEMPLATE_MODE", "rotate").lower(),
            default_ticker_speed=_int("DEFAULT_TICKER_SPEED", 70, 20, 200),
            timezone=_env("TIMEZONE", "Asia/Dhaka"),
            daily_prize_text=_env("DAILY_PRIZE_TEXT", "")[:80],
            telegram_handle=_env("TELEGRAM_HANDLE", "").lstrip("@")[:40],
            answer_grace_seconds=_float("ANSWER_GRACE_SECONDS", 3.0, 0.0, 30.0),
            answer_clock_skew_seconds=_float("ANSWER_CLOCK_SKEW_SECONDS", 1.5, 0.0, 10.0),
            config_poll_seconds=_int("CONFIG_POLL_SECONDS", 10, 3, 120),
            blocked_words=tuple(
                w.strip().casefold() for w in _env("BLOCKED_WORDS").split(",") if w.strip()
            ),
            log_level=_env("LOG_LEVEL", "INFO"),
            intro_enabled=_flag("INTRO_ENABLED", True),
            intro_seconds=_int("INTRO_SECONDS", 19, 18, 20),
        )

    # ---- convenience flags used by the admin status panel ----
    @property
    def admin_mode(self) -> str:
        """'firebase' = Firebase Authentication user, 'env' = fixed ADMIN_EMAIL/ADMIN_PASSWORD, '' = disabled."""
        if self.firebase_web_api_key and self.admin_emails:
            return "firebase"
        if self.admin_email and len(self.admin_password) >= 8:
            return "env"
        return ""

    @property
    def admin_enabled(self) -> bool:
        return bool(self.admin_mode)

    @property
    def ai_ready(self) -> bool:
        if self.ai_provider == "gemini":
            return bool(self.gemini_api_key)
        if self.ai_provider == "openai":
            return bool(self.openai_api_key)
        return False

    @property
    def imgbb_ready(self) -> bool:
        return bool(self.imgbb_api_key)
