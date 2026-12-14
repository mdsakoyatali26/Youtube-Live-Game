"""Game engine: question cycle, countdown, fastest-winner detection, reveal and leaderboard.

Fairness model (important for live streams):
  * A comment's own YouTube `publishedAt` timestamp decides who was first, not the moment we poll it.
  * Each viewer's FIRST valid answer (A-D / 1-4 / text of an option) is final, so spamming A, B, C, D cannot win.
  * Viewers watch the stream with a delay (`stream_delay_seconds`). The answer window is therefore
    [opened_at + delay - skew, deadline + delay + 0.3s], so people who see the question late still
    get their full time, and answers to the *previous* question cannot win the new one.
  * All state lives in one asyncio loop (run a single worker). Persistent data lives in Firebase.

Daily winner: every correct answer also feeds a per-day counter (store.daily_leaders). `end_live` (admin
"End Live") stops the game, picks the day's best viewer (most correct answers; tie -> lower average answer
time -> reached the count earlier), stores the record in Firebase and announces it on the live screen.

Scoring: fastest correct viewer = base + speed bonus (and a "win"); every other correct viewer seen in
the same poll gets POINTS_OTHER_CORRECT; everyone who answered gets their answer counted (TRACK_ALL_PARTICIPANTS).
"""
from __future__ import annotations

import asyncio
import logging
import random
import time
import uuid
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable

from .ai_quiz import Question, QuizService
from .config import Settings
from .firebase_client import FirebaseStore
from .hub import Hub
from .imgbb import AvatarCache
from .text_utils import clean_ticker, display_name, extract_video_id, mask_name, resolve_answer
from .youtube_chat import ChatMessage

log = logging.getLogger("quiz.engine")

INTRO_AUDIO = Path(__file__).resolve().parent.parent / "frontend" / "assets" / "welcome_live.mp3"
INTRO_AUDIO_MS = 61_000                      # length of welcome_live.mp3

TEMPLATE_COUNT = 12  # question/option designs in frontend/assets/ui_templates.svg
WINNER_STATUSES = ("pending", "verified", "sent")


def _tzinfo(name: str):
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name)
    except Exception:  # noqa: BLE001 - tzdata missing: fall back to a fixed offset
        return timezone(timedelta(hours=6)) if name == "Asia/Dhaka" else timezone.utc


def _clean_mode(value: Any, default: str = "rotate") -> str:
    v = str(value or default).strip().lower()
    if v in {"rotate", "random"}:
        return v
    return v if v.isdigit() and 1 <= int(v) <= TEMPLATE_COUNT else default


@dataclass(frozen=True)
class RuntimeConfig:
    video_id: str = ""
    video_url: str = ""
    topic: str = "General Knowledge"
    language: str = "bn"
    timer_seconds: int = 20
    intermission_seconds: int = 6
    stream_delay_seconds: int = 6
    template_mode: str = "rotate"
    ticker: tuple[str, ...] = ()
    ticker_speed: int = 70

    @classmethod
    def from_dict(cls, data: dict[str, Any], s: Settings) -> "RuntimeConfig":
        def num(key: str, default: int, lo: int, hi: int) -> int:
            try:
                return max(lo, min(hi, int(float(data.get(key, default)))))
            except (TypeError, ValueError):
                return default

        language = str(data.get("language") or s.default_language).lower()
        ticker = data.get("ticker")
        return cls(
            video_id=str(data.get("videoId") or ""),
            video_url=str(data.get("videoUrl") or "")[:300],
            topic=(str(data.get("topic") or s.default_topic).strip() or s.default_topic)[:60],
            language=language if language in {"bn", "en"} else s.default_language,
            timer_seconds=num("timerSeconds", s.default_timer_seconds, 5, 180),
            intermission_seconds=num("intermissionSeconds", s.default_intermission_seconds, 2, 60),
            stream_delay_seconds=num("streamDelaySeconds", s.default_stream_delay_seconds, 0, 60),
            template_mode=_clean_mode(data.get("templateMode"), _clean_mode(s.default_template_mode)),
            ticker=tuple(clean_ticker(ticker)) if isinstance(ticker, list) else (),
            ticker_speed=num("tickerSpeed", s.default_ticker_speed, 20, 200),
        )

    def to_firebase(self) -> dict[str, Any]:
        return {
            "videoId": self.video_id,
            "videoUrl": self.video_url,
            "topic": self.topic,
            "language": self.language,
            "timerSeconds": self.timer_seconds,
            "intermissionSeconds": self.intermission_seconds,
            "streamDelaySeconds": self.stream_delay_seconds,
            "templateMode": self.template_mode,
            "ticker": list(self.ticker),
            "tickerSpeed": self.ticker_speed,
        }

    def public(self) -> dict[str, Any]:
        return {
            "topic": self.topic,
            "language": self.language,
            "timerSeconds": self.timer_seconds,
            "templateMode": self.template_mode,
            "ticker": list(self.ticker),
            "tickerSpeed": self.ticker_speed,
        }


class GameEngine:
    template_count = TEMPLATE_COUNT

    def __init__(
        self, settings: Settings, store: FirebaseStore, quiz: QuizService, hub: Hub, avatars: AvatarCache
    ) -> None:
        self.s = settings
        self.store = store
        self.quiz = quiz
        self.hub = hub
        self.avatars = avatars
        self.on_video_change: Callable[[str], None] | None = None

        self.config = RuntimeConfig.from_dict({}, settings)
        self.phase = "idle"  # idle | loading | question | reveal
        self.running = False
        self.paused = False
        self.question: Question | None = None
        self.question_number = 0
        self.template = 1
        self.winner: ChatMessage | None = None
        self.top: list[dict[str, Any]] = []
        self.chat_status: dict[str, Any] = {"state": "idle", "message": "No live URL connected yet.", "at": time.time()}

        self.opened_at = 0.0
        self.deadline_ts = 0.0
        self.remaining = 0.0
        self._duration = 20.0
        self._delay = 0.0
        self._skip = False
        self._epoch = 0
        self._answers: dict[str, tuple[ChatMessage, int]] = {}
        self._tpl_cursor = 0
        self._last_reveal: dict[str, Any] | None = None
        self._last_winner: dict[str, Any] | None = None
        self._tasks: list[asyncio.Task] = []
        self._tz = _tzinfo(settings.timezone)
        self.session_day = ""                       # live day being played (set on Start, cleared by End Live)
        # Start Live opening animation: played once per live session; the first question waits until it is over.
        self.intro_sid: str | None = None
        self._intro_until = 0.0                     # time.monotonic() when the opening ends (0 = not running)
        self._intro_skips: set[int] = set()
        self.daily_top: list[dict[str, Any]] = []   # today's best viewers (admin panel + tie-break view)
        self.latest_winner: dict[str, Any] | None = None

    # ================================================================== lifecycle
    async def start(self) -> None:
        try:
            stored = await asyncio.to_thread(self.store.get_live_config)
            self.config = RuntimeConfig.from_dict(stored, self.s)
            self.top = await asyncio.to_thread(self.store.top_players, 3)
            self.latest_winner = await asyncio.to_thread(self.store.get_latest_winner)
            self.daily_top = await asyncio.to_thread(self.store.daily_leaders, self._day(), 5)
        except Exception:  # noqa: BLE001
            log.exception("Could not load stored state; starting with defaults")
        await self.quiz.load_seen()
        if self.on_video_change:
            self.on_video_change(self.config.video_id)
        self._tasks = [
            asyncio.create_task(self._loop(), name="game-loop"),
            asyncio.create_task(self._config_watcher(), name="config-watcher"),
            asyncio.create_task(self._cache_avatars(), name="avatar-cache"),
        ]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _config_watcher(self) -> None:
        """Picks up changes made directly in Firebase (e.g. the console) as well as from the admin panel."""
        while True:
            await asyncio.sleep(self.s.config_poll_seconds)
            try:
                stored = await asyncio.to_thread(self.store.get_live_config)
                if not stored:
                    continue
                new = RuntimeConfig.from_dict(stored, self.s)
                if new != self.config:
                    await self._apply_config(new, persist=False)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.warning("Config sync failed", exc_info=True)

    # ================================================================== admin-facing API
    async def _apply_config(self, new: RuntimeConfig, persist: bool) -> None:
        old = self.config
        self.config = new
        if (old.topic, old.language) != (new.topic, new.language):
            self.quiz.clear_queue()
        if old.video_id != new.video_id and self.on_video_change:
            self.on_video_change(new.video_id)
        if persist:
            await asyncio.to_thread(self.store.set_live_config, new.to_firebase())
        await self.hub.broadcast({"type": "config", "config": new.public()})

    async def set_live_url(self, url: str) -> str:
        video_id = extract_video_id(url)
        if not video_id:
            raise ValueError("Could not find a YouTube video ID in that link.")
        await self._apply_config(replace(self.config, video_id=video_id, video_url=url.strip()[:300]), persist=True)
        return video_id

    async def update_settings(
        self,
        topic: str | None = None,
        timer_seconds: int | None = None,
        language: str | None = None,
        intermission_seconds: int | None = None,
        stream_delay_seconds: int | None = None,
        template_mode: str | None = None,
    ) -> None:
        changes: dict[str, Any] = {}
        if topic is not None and topic.strip():
            changes["topic"] = topic.strip()[:60]
        if timer_seconds is not None:
            changes["timer_seconds"] = timer_seconds
        if language is not None:
            changes["language"] = language
        if intermission_seconds is not None:
            changes["intermission_seconds"] = intermission_seconds
        if stream_delay_seconds is not None:
            changes["stream_delay_seconds"] = stream_delay_seconds
        if template_mode is not None:
            changes["template_mode"] = _clean_mode(template_mode)
        await self._apply_config(replace(self.config, **changes), persist=True)

    async def set_ticker(self, items: list[str], speed: int | None = None) -> list[str]:
        cleaned = clean_ticker(items)
        changes: dict[str, Any] = {"ticker": tuple(cleaned)}
        if speed is not None:
            changes["ticker_speed"] = max(20, min(200, int(speed)))
        await self._apply_config(replace(self.config, **changes), persist=True)
        return cleaned

    async def command(self, action: str) -> None:
        if action == "start":
            if not self.running:
                self.running, self.paused = True, False
                self.session_day = self.session_day or self.today()
                await self._begin_intro()
            elif self.paused:
                await self._set_paused(False)
        elif action == "next":
            if not self.running:
                self.running, self.paused = True, False
                self.session_day = self.session_day or self.today()
                await self._begin_intro()
            else:
                if self.paused:
                    await self._set_paused(False)
                self._skip = True
        elif action == "pause":
            if self.running and not self.paused:
                await self._set_paused(True)
        elif action == "resume":
            if self.paused:
                await self._set_paused(False)
        elif action == "toggle_pause":
            if self.running:
                await self._set_paused(not self.paused)
        elif action == "reset_round":
            await self._reset_round()
        elif action == "end_live":
            await self.end_live()
        else:
            raise ValueError(f"Unknown action: {action}")

    # ================================================================== Start Live opening (animation + welcome audio)
    def _intro_available(self) -> bool:
        return bool(self.s.intro_enabled and self.s.intro_seconds > 0 and INTRO_AUDIO.is_file())

    async def _begin_intro(self) -> None:
        """First Start of a live session: tell every live screen to play the opening and hold the first question back.

        Runs synchronously up to the broadcast, so the game loop can never start a round before `_intro_until` is set.
        Without the audio file (or with INTRO_ENABLED=0) nothing is announced and the game starts at once."""
        if self.intro_sid:                        # same session (pause/resume, refresh, reset round): never a second time
            return
        self.intro_sid = uuid.uuid4().hex[:12]
        if not self._intro_available():
            if not self.s.intro_enabled:
                reason = "INTRO_ENABLED=0"
            elif not INTRO_AUDIO.is_file():
                reason = f"audio file not found at {INTRO_AUDIO} (put welcome_live.mp3 in frontend/assets/ and redeploy)"
            else:
                reason = "INTRO_SECONDS is 0"
            log.warning("Start Live: opening NOT played - %s", reason)
            return
        log.info("Start Live: opening announced to %d live screen(s), first question in %d s", self.hub.count, self.s.intro_seconds)
        duration_ms = int(self.s.intro_seconds * 1000)
        self._intro_until = time.monotonic() + duration_ms / 1000
        self._intro_skips = set()
        await self.hub.broadcast({"type": "intro", "sid": self.intro_sid, "durationMs": duration_ms, "audioMs": INTRO_AUDIO_MS})

    async def intro_skip(self, client_id: int, sid: str, connected: int) -> None:
        """A live screen could not play the opening (autoplay blocked / reduced motion). The wait is shortened only
        when EVERY connected screen says so, so a muted preview tab can never cut the opening short for OBS."""
        if not self._intro_until or sid != self.intro_sid:
            return
        self._intro_skips.add(client_id)
        if len(self._intro_skips) >= max(1, connected):
            self._intro_until = 0.0

    async def _wait_intro(self, epoch: int) -> None:
        while self._intro_until > time.monotonic():
            if epoch != self._epoch or not self.running:
                return
            await asyncio.sleep(0.1)
        self._intro_until = 0.0

    async def reset_leaderboard(self) -> None:
        await asyncio.to_thread(self.store.reset_leaderboard)
        self.top = []
        await self.hub.broadcast({"type": "leaderboard", "top": self.top})

    # ================================================================== daily winner
    def today(self) -> str:
        return datetime.now(self._tz).strftime("%Y-%m-%d")

    def _day(self) -> str:
        return self.session_day or self.today()

    def public_winner(self, record: dict[str, Any] | None) -> dict[str, Any] | None:
        """What the (public) live screen may see: masked name, picture, count, date, status. No ids, no real name."""
        if not record:
            return None
        day = str(record.get("day") or "")
        today = self.today()
        yesterday = (datetime.now(self._tz) - timedelta(days=1)).strftime("%Y-%m-%d")
        return {
            "day": day,
            "kind": "today" if day == today else "yesterday" if day == yesterday else "last",
            "name": record.get("maskedName") or "V***",
            "avatar": record.get("avatar") or "",
            "dailyCorrect": int(record.get("dailyCorrect") or 0),
            "status": record.get("status") or "pending",
            "prize": self.s.daily_prize_text,
            "telegram": self.s.telegram_handle,
        }

    def admin_winner(self, record: dict[str, Any] | None) -> dict[str, Any] | None:
        if not record:
            return None
        return {
            **{k: record.get(k) for k in ("day", "name", "maskedName", "avatar", "dailyCorrect", "avgMs", "status", "note", "channelId", "channelUrl", "decidedAt", "statusUpdatedAt")},
            "runnersUp": record.get("runnersUp") or [],
        }

    async def end_live(self, force: bool = False) -> dict[str, Any]:
        """Admin 'End Live': stops the game, then picks / announces the Daily Winner of this live day."""
        day = self._day()
        await self._reset_round()
        self.intro_sid = None                   # the next Start Live (a new session) plays the opening again
        existing = await asyncio.to_thread(self.store.get_daily_winner, day)
        already = bool(existing) and not force
        record = existing if already else None
        if record is None:
            leaders = await asyncio.to_thread(self.store.daily_leaders, day, 5)
            if not leaders:
                self.session_day = ""
                return {"ok": True, "winner": None, "message": "Nobody answered correctly in this live, so there is no Daily Winner."}
            top = leaders[0]
            source = top["avatar"]
            cached = ""
            try:
                cached = await self.avatars.cache_url(top["id"], source)
            except Exception:  # noqa: BLE001
                log.warning("Winner avatar caching failed", exc_info=True)
            channel = top["id"] if top["id"].startswith("UC") else ""
            record = {
                "day": day,
                "channelId": top["id"],
                "channelUrl": f"https://www.youtube.com/channel/{channel}" if channel else "",
                "name": display_name(top["name"]),
                "maskedName": mask_name(top["name"]),
                "avatar": cached or source,
                "avatarSource": source,
                "avatarCached": bool(cached),
                "dailyCorrect": top["correct"],
                "avgMs": top["avgMs"],
                "runnersUp": [
                    {"maskedName": mask_name(r["name"]), "dailyCorrect": r["correct"], "avgMs": r["avgMs"]} for r in leaders[1:4]
                ],
                "status": "pending",
                "note": "",
                "decidedAt": time.time(),
            }
            await asyncio.to_thread(self.store.save_daily_winner, record)
        self.latest_winner = record
        self.session_day = ""
        await self.announce_winner()
        return {"ok": True, "winner": self.admin_winner(record), "alreadyDecided": already}

    async def announce_winner(self) -> bool:
        """(Re)plays the Daily Winner Bonus Card on the live screen."""
        if not self.latest_winner:
            return False
        await self.hub.broadcast({"type": "dailyWinner", "winner": self.public_winner(self.latest_winner)})
        return True

    async def set_winner_status(self, status: str, note: str = "", day: str | None = None) -> dict[str, Any] | None:
        if status not in WINNER_STATUSES:
            raise ValueError("Unknown status")
        target = day or (self.latest_winner or {}).get("day")
        if not target:
            return None
        record = await asyncio.to_thread(self.store.update_winner_status, target, status, note)
        if record and (self.latest_winner or {}).get("day") == target:
            self.latest_winner = record
            await self.hub.broadcast({"type": "yesterday", "winner": self.public_winner(record)})
        return self.admin_winner(record)

    async def _refresh_daily(self) -> None:
        try:
            self.daily_top = await asyncio.to_thread(self.store.daily_leaders, self._day(), 5)
        except Exception:  # noqa: BLE001
            log.warning("Could not refresh daily ranking", exc_info=True)

    async def _set_paused(self, paused: bool) -> None:
        self.paused = paused
        await self.hub.broadcast(self._timer_event())

    async def _reset_round(self) -> None:
        self._epoch += 1
        self.running = False
        self.paused = False
        self._skip = False
        self._intro_until = 0.0                 # a reset also ends a running opening
        self.intro_sid = None                   # ... and the next Start Live is a fresh start: the opening plays again
        self.phase = "idle"
        self.question = None
        self.question_number = 0
        self.winner = None
        self._answers = {}
        self._last_reveal = self._last_winner = None
        await self.hub.broadcast({"type": "idle", "message": "idle"})

    # ================================================================== templates
    def _pick_template(self) -> int:
        mode = self.config.template_mode
        if mode.isdigit():
            return int(mode)
        if mode == "random":
            choices = [n for n in range(1, TEMPLATE_COUNT + 1) if n != self.template]
            return random.choice(choices)
        self._tpl_cursor += 1
        return (self._tpl_cursor - 1) % TEMPLATE_COUNT + 1

    # ================================================================== chat intake
    def set_chat_status(self, state: str, message: str) -> None:
        self.chat_status = {"state": state, "message": message, "at": time.time()}

    def should_poll_chat(self) -> bool:
        if not self.config.video_id:
            return False
        if not self.s.yt_poll_only_when_active:
            return True
        return self.running and self.phase == "question" and not self.paused

    def _collect_answers(self, messages: list[ChatMessage]) -> ChatMessage | None:
        """Registers each viewer's first valid answer; returns the earliest correct one (by timestamp)."""
        q = self.question
        if q is None or self.phase != "question" or self.winner is not None:
            return None
        lower = self.opened_at + self._delay - self.s.answer_clock_skew_seconds
        upper = self.deadline_ts + self._delay + 0.3
        first_correct: ChatMessage | None = None
        for msg in sorted(messages, key=lambda m: m.ts):  # earliest YouTube timestamp first
            if not lower <= msg.ts <= upper or msg.channel_id in self._answers:
                continue
            idx = resolve_answer(msg.text, q.options)
            if idx is None:
                continue
            self._answers[msg.channel_id] = (msg, idx)
            if idx == q.correct_index and first_correct is None:
                first_correct = msg
        return first_correct

    async def on_chat_messages(self, messages: list[ChatMessage]) -> None:
        now = time.time()
        fresh = [m for m in messages if now - m.ts <= self.s.yt_max_comment_age_seconds]
        if not fresh:
            return
        epoch = self._epoch
        candidate = self._collect_answers(fresh)  # judged on timestamps, before any await
        await self.hub.broadcast({"type": "chat", "messages": [m.public() for m in fresh]})
        if candidate and epoch == self._epoch and self.phase == "question" and self.winner is None:
            self.winner = candidate

    # ================================================================== main loop
    async def _loop(self) -> None:
        while True:
            try:
                if not self.running:
                    await asyncio.sleep(0.2)
                    continue
                await self._play_one()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("Round failed; continuing")
                await asyncio.sleep(2)

    async def _play_one(self) -> None:
        epoch = self._epoch
        await self._wait_intro(epoch)           # opening animation first; no loading screen / timer / question during it
        if epoch != self._epoch or not self.running:
            return
        self.phase = "loading"
        await self.hub.broadcast({"type": "loading"})
        q = await self.quiz.next_question(self.config.topic, self.config.language)
        if epoch != self._epoch or not self.running:
            return
        asyncio.create_task(self._prefetch())
        outcome = await self._ask(q)
        if epoch != self._epoch or outcome in {"stopped", "skip"}:
            return
        await self._resolve(q, outcome, epoch)

    async def _prefetch(self) -> None:
        try:
            await self.quiz.prefetch(self.config.topic, self.config.language)
        except Exception:  # noqa: BLE001
            log.debug("prefetch failed", exc_info=True)

    async def _ask(self, q: Question) -> str:
        cfg = self.config
        self._skip = False
        self.question = q
        self.question_number += 1
        self.template = self._pick_template()
        self.winner = None
        self._answers = {}
        self._last_reveal = self._last_winner = None
        self._duration = float(cfg.timer_seconds)
        self._delay = float(cfg.stream_delay_seconds)
        self.remaining = self._duration
        self.opened_at = time.time()
        self.deadline_ts = self.opened_at + self._duration
        self.phase = "question"
        self.quiz.mark_asked(q)
        await self.hub.broadcast(self._question_event())

        grace = max(self.s.answer_grace_seconds, self.s.yt_min_poll_ms / 1000 + 0.5)
        last = time.monotonic()
        while True:
            await asyncio.sleep(0.1)
            now = time.monotonic()
            dt, last = now - last, now
            if not self.running:
                return "stopped"
            if self._skip:
                self._skip = False
                return "skip"
            if self.paused:
                continue
            self.remaining -= dt
            if self.remaining > 0:
                self.deadline_ts = time.time() + self.remaining  # freezes once the timer hits zero
            if self.winner is not None:
                return "winner"
            if self.remaining <= -(self._delay + grace):
                return "timeout"

    async def _wait(self, seconds: float) -> str:
        remaining, last = float(seconds), time.monotonic()
        while remaining > 0:
            await asyncio.sleep(0.1)
            now = time.monotonic()
            dt, last = now - last, now
            if not self.running:
                return "stopped"
            if self._skip:
                self._skip = False
                return "skip"
            if not self.paused:
                remaining -= dt
        return "done"

    async def _resolve(self, q: Question, outcome: str, epoch: int) -> None:
        self.phase = "reveal"
        timed_out = outcome == "timeout"
        self._last_reveal = {
            "type": "reveal",
            "number": self.question_number,
            "correctIndex": q.correct_index,
            "correctText": q.correct_text,
            "explanation": q.explanation,
            "timedOut": timed_out,
        }
        await self.hub.broadcast(self._last_reveal)
        if not timed_out and self.winner is not None:
            await self._declare_winner(q, epoch)
        elif self.s.track_all_participants and self._answers:
            await self._save_round(q, winner_id=None, points=0)
        if epoch != self._epoch:
            return
        # The winner celebration (pop card, confetti) needs time on screen before the next question.
        hold = max(self.config.intermission_seconds, 5 if timed_out else 9)
        await self._wait(hold)

    # ================================================================== scoring
    async def _save_round(self, q: Question, winner_id: str | None, points: int) -> int:
        """Stores everyone who answered; returns how many OTHER viewers were also correct."""
        entries: list[dict[str, Any]] = []
        others = 0
        ordered = sorted(self._answers.items(), key=lambda kv: kv[1][0].ts)
        for channel_id, (msg, idx) in ordered:
            correct = idx == q.correct_index
            is_winner = channel_id == winner_id
            if correct and not is_winner:
                others += 1
            if not (correct or self.s.track_all_participants):
                continue
            pts = points if is_winner else (self.s.points_other_correct if correct else 0)
            elapsed_ms = int(max(0.0, msg.ts - self.opened_at - self._delay) * 1000)
            entries.append(
                {
                    "id": channel_id, "name": msg.name, "avatar": msg.avatar, "points": pts,
                    "correct": correct, "win": is_winner, "elapsedMs": min(elapsed_ms, int(self._duration * 1000) + 5000),
                }
            )
        if entries:
            try:
                self.top = await asyncio.to_thread(self.store.record_round, entries, self._day())
            except Exception:  # noqa: BLE001
                log.exception("Could not update leaderboard; continuing")
            asyncio.create_task(self._cache_avatars())
            asyncio.create_task(self._refresh_daily())
        return others

    async def _cache_avatars(self) -> None:
        """After the ranking changed: upload ONLY the (new) top-3 profile pictures to imgbb and cache the URLs."""
        try:
            if await self.avatars.ensure(self.top):
                self.top = await asyncio.to_thread(self.store.refresh_top)
                await self.hub.broadcast({"type": "leaderboard", "top": self.top})
        except Exception:  # noqa: BLE001
            log.warning("Avatar caching failed", exc_info=True)

    async def _declare_winner(self, q: Question, epoch: int) -> None:
        w = self.winner
        if w is None:
            return
        elapsed = max(0.0, w.ts - self.opened_at - self._delay)  # time after the viewer could see it
        fraction = max(0.0, 1.0 - elapsed / max(self._duration, 1.0))
        points = self.s.points_base + round(self.s.points_speed_bonus * fraction)
        others = await self._save_round(q, winner_id=w.channel_id, points=points)
        if epoch != self._epoch:
            return
        self._last_winner = {
            "type": "winner",
            "messageId": w.id,
            "name": display_name(w.name),
            "avatar": w.avatar,
            "text": w.text,
            "elapsedMs": int(elapsed * 1000),
            "points": points,
            "othersCorrect": others,
            "leaderboard": self.top,
        }
        await self.hub.broadcast(self._last_winner)

    # ================================================================== event builders
    def _ends_at_ms(self) -> int:
        return int((time.time() + max(self.remaining, 0.0)) * 1000)

    def _question_event(self) -> dict[str, Any]:
        q = self.question
        assert q is not None
        return {
            "type": "question",
            **q.public(),
            "number": self.question_number,
            "topic": q.topic,
            "template": self.template,
            "durationMs": int(self._duration * 1000),
            "endsAt": self._ends_at_ms(),
            "remainingMs": int(max(self.remaining, 0.0) * 1000),
            "paused": self.paused,
            "serverNow": int(time.time() * 1000),
        }

    def _timer_event(self) -> dict[str, Any]:
        return {
            "type": "timer",
            "paused": self.paused,
            "durationMs": int(self._duration * 1000),
            "endsAt": self._ends_at_ms(),
            "remainingMs": int(max(self.remaining, 0.0) * 1000),
            "serverNow": int(time.time() * 1000),
        }

    def snapshot(self) -> dict[str, Any]:
        """Full state for a screen that just connected or reconnected."""
        snap: dict[str, Any] = {
            "type": "snapshot",
            "phase": self.phase,
            "running": self.running,
            "paused": self.paused,
            "config": self.config.public(),
            "leaderboard": self.top,
            "yesterday": self.public_winner(self.latest_winner),
            "serverNow": int(time.time() * 1000),
        }
        if self.question and self.phase in {"question", "reveal"}:
            snap["question"] = self._question_event()
            if self.phase == "reveal":
                snap["reveal"] = self._last_reveal
                snap["winner"] = self._last_winner
        return snap

    def admin_state(self) -> dict[str, Any]:
        q = self.question
        return {
            "serverTime": int(time.time() * 1000),
            "config": self.config.to_firebase(),  # camelCase keys, exactly what admin.html reads
            "templateCount": TEMPLATE_COUNT,
            "game": {
                "phase": self.phase,
                "running": self.running,
                "paused": self.paused,
                "questionNumber": self.question_number,
                "template": self.template,
                "answered": len(self._answers),
                "remainingSeconds": round(max(self.remaining, 0.0), 1) if self.phase == "question" else 0,
                "question": (
                    {"text": q.text, "options": q.options, "correctIndex": q.correct_index, "source": q.source}
                    if q and self.phase in {"question", "reveal"}
                    else None
                ),
                "winner": (
                    {"name": display_name(self.winner.name), "text": self.winner.text}
                    if self.winner and self.phase in {"question", "reveal"}
                    else None
                ),
            },
            "chat": self.chat_status,
            "leaderboard": self.top,
            "daily": {
                "day": self._day(),
                "leaders": [
                    {"rank": r["rank"], "name": display_name(r["name"]), "correct": r["correct"], "avgMs": r["avgMs"]}
                    for r in self.daily_top
                ],
                "winner": self.admin_winner(self.latest_winner),
                "statuses": list(WINNER_STATUSES),
                "prize": self.s.daily_prize_text,
                "telegram": self.s.telegram_handle,
            },
            "viewers": self.hub.count,
            "services": {
                "firebase": {"connected": self.store.enabled, "error": self.store.error},
                "ai": self.quiz.mode,
                "aiStatus": self.quiz.status(),
                "intro": {"enabled": self.s.intro_enabled, "fileFound": INTRO_AUDIO.is_file(), "seconds": self.s.intro_seconds},
                "images": "imgbb cache" if self.avatars.enabled else "YouTube originals",
                "youtubeKey": bool(self.s.youtube_api_key),
            },
        }
