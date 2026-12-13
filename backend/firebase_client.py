"""Firebase (Firestore) client.

Collections used:
  live_config/current   -> {videoId, videoUrl, topic, language, timerSeconds, intermissionSeconds,
                            streamDelaySeconds, updatedAt}   (written by the Admin Panel)
  leaderboard/<userId>  -> {name, avatar, avatarCached, points, correct, answers, wins, updatedAt}
                           (every viewer who answered; the top 3 are shown on screen)
  leaderboard_meta/top3 -> {top: [{rank, id, name, points, correct, wins, avatar}], updatedAt}
  seen_questions/<hash> -> {text, createdAt}                          (repeat avoidance)
  daily/<YYYY-MM-DD>/players/<userId> -> {name, avatar, channelId, correct, totalMs, updatedAt}
                           (correct answers per viewer for that live day; wrong answers are not stored here)
  daily_winners/<YYYY-MM-DD> -> the decided Daily Winner (see save_daily_winner)
  winner_meta/latest    -> same record, always the newest winner (the "Yesterday's winner" card reads it)

If no credentials are configured (or Firestore is unreachable) the store transparently falls back
to an in-memory copy so the game still runs locally. The admin panel shows a warning in that case,
because in-memory data disappears whenever Render restarts the service.

All methods are synchronous; the async code calls them through `asyncio.to_thread`.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import time
from typing import Any

log = logging.getLogger("quiz.firebase")

CONFIG_COLLECTION = "live_config"
CONFIG_DOC = "current"
LEADERBOARD = "leaderboard"
META = "leaderboard_meta"
MAX_BATCH = 450  # Firestore allows 500 writes per batch
SEEN = "seen_questions"
DAILY = "daily"
DAILY_WINNERS = "daily_winners"
WINNER_META = "winner_meta"
STATUSES = ("pending", "verified", "sent")


def _safe_id(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", raw or "")[:128] or "anon"


def _player(uid: str, data: dict[str, Any]) -> dict[str, Any]:
    cached = str(data.get("avatarCached") or "")
    source = str(data.get("avatar") or "")
    return {
        "id": uid,
        "name": str(data.get("name") or "Viewer"),
        "avatar": cached or source,        # what the live screen loads (cached copy wins)
        "avatarSource": source,            # original YouTube picture
        "cached": bool(cached),
        "points": int(data.get("points") or 0),
        "wins": int(data.get("wins") or 0),
        "correct": int(data.get("correct") or 0),
        "answers": int(data.get("answers") or 0),
    }


class FirebaseStore:
    def __init__(self, credentials_json: str) -> None:
        self._raw = credentials_json
        self._db: Any = None
        self._fs: Any = None
        self.enabled = False
        self.error = ""
        self._mem_config: dict[str, Any] = {}
        self._mem_board: dict[str, dict[str, Any]] = {}
        self._mem_seen: dict[str, float] = {}
        self._mem_meta: dict[str, Any] = {}
        self._mem_daily: dict[str, dict[str, dict[str, Any]]] = {}
        self._mem_winners: dict[str, dict[str, Any]] = {}
        self._mem_latest: dict[str, Any] = {}

    # ------------------------------------------------------------------ connection
    @staticmethod
    def parse_credentials(raw: str) -> dict[str, Any]:
        raw = raw.strip()
        if not raw.startswith("{"):  # allow base64-encoded JSON
            raw = base64.b64decode(raw).decode("utf-8")
        data = json.loads(raw)
        key = data.get("private_key")
        if isinstance(key, str) and "\\n" in key:
            data["private_key"] = key.replace("\\n", "\n")
        return data

    def connect(self) -> None:
        """Initialises Firebase Admin. Safe to call once at startup (blocking)."""
        if not self._raw:
            self.error = "FIREBASE_CREDENTIALS_JSON is empty - using temporary in-memory storage."
            log.warning(self.error)
            return
        try:
            import firebase_admin
            from firebase_admin import credentials, firestore

            data = self.parse_credentials(self._raw)
            if firebase_admin._apps:  # noqa: SLF001 - reuse on reload
                app = firebase_admin.get_app()
            else:
                app = firebase_admin.initialize_app(credentials.Certificate(data))
            self._db = firestore.client(app)
            self._fs = firestore
            self._db.collection(CONFIG_COLLECTION).document(CONFIG_DOC).get()  # connectivity probe
            self.enabled = True
            self.error = ""
            log.info("Firestore connected (project %s)", data.get("project_id", "?"))
        except Exception as exc:  # noqa: BLE001
            self._db = None
            self.enabled = False
            self.error = f"Firebase unavailable ({type(exc).__name__}): {str(exc)[:160]}"
            log.error(self.error)

    # ------------------------------------------------------------------ live config
    def get_live_config(self) -> dict[str, Any]:
        if not self.enabled:
            return dict(self._mem_config)
        snap = self._db.collection(CONFIG_COLLECTION).document(CONFIG_DOC).get()
        return snap.to_dict() or {} if snap.exists else {}

    def set_live_config(self, data: dict[str, Any]) -> None:
        payload = {**data, "updatedAt": time.time()}
        if not self.enabled:
            self._mem_config.update(payload)
            return
        self._db.collection(CONFIG_COLLECTION).document(CONFIG_DOC).set(payload, merge=True)

    # ------------------------------------------------------------------ leaderboard
    def top_players(self, n: int = 3) -> list[dict[str, Any]]:
        if not self.enabled:
            ranked = sorted(self._mem_board.items(), key=lambda kv: (-kv[1]["points"], -kv[1].get("wins", 0)))
            players = [_player(uid, d) for uid, d in ranked[:n]]
        else:
            query = (
                self._db.collection(LEADERBOARD)
                .order_by("points", direction=self._fs.Query.DESCENDING)
                .limit(n)
            )
            players = [_player(doc.id, doc.to_dict() or {}) for doc in query.stream()]
        for rank, player in enumerate(players, start=1):
            player["rank"] = rank
        return players

    def record_round(self, entries: list[dict[str, Any]], day: str = "") -> list[dict[str, Any]]:
        """Saves one finished question for everyone who answered, then returns the refreshed top 3.

        entry = {id, name, avatar, points, correct: bool, win: bool, elapsedMs: int}.
        With `day` set, every CORRECT answer also bumps that viewer's daily counter (tie-break data: total
        answer time and the time of the first correct answer). Writes are chunked below Firestore's batch limit.
        """
        entries = entries[:MAX_BATCH]
        now = time.time()
        if not self.enabled:
            for e in entries:
                row = self._mem_board.setdefault(_safe_id(e["id"]), {"points": 0, "wins": 0, "correct": 0, "answers": 0})
                row.update(name=e["name"], avatar=e["avatar"], updatedAt=now)
                row["points"] += int(e["points"])
                row["wins"] += 1 if e.get("win") else 0
                row["correct"] += 1 if e.get("correct") else 0
                row["answers"] += 1
                if day and e.get("correct"):
                    d = self._mem_daily.setdefault(day, {}).setdefault(
                        _safe_id(e["id"]), {"correct": 0, "totalMs": 0}
                    )
                    d.update(name=e["name"], avatar=e["avatar"], channelId=e["id"], updatedAt=now)
                    d["correct"] += 1
                    d["totalMs"] += int(e.get("elapsedMs") or 0)
        elif entries:
            ops: list[tuple[Any, dict[str, Any]]] = []
            for e in entries:
                ops.append((
                    self._db.collection(LEADERBOARD).document(_safe_id(e["id"])),
                    {
                        "name": e["name"],
                        "avatar": e["avatar"],
                        "updatedAt": now,
                        "points": self._fs.Increment(int(e["points"])),
                        "wins": self._fs.Increment(1 if e.get("win") else 0),
                        "correct": self._fs.Increment(1 if e.get("correct") else 0),
                        "answers": self._fs.Increment(1),
                    },
                ))
                if day and e.get("correct"):
                    ops.append((
                        self._db.collection(DAILY).document(day).collection("players").document(_safe_id(e["id"])),
                        {
                            "name": e["name"],
                            "avatar": e["avatar"],
                            "channelId": e["id"],
                            "updatedAt": now,
                            "correct": self._fs.Increment(1),
                            "totalMs": self._fs.Increment(int(e.get("elapsedMs") or 0)),
                        },
                    ))
            for start in range(0, len(ops), MAX_BATCH):
                batch = self._db.batch()
                for ref, data in ops[start : start + MAX_BATCH]:
                    batch.set(ref, data, merge=True)
                batch.commit()
        top = self.top_players(3)
        self._save_top3(top)
        return top

    def _save_top3(self, top: list[dict[str, Any]]) -> None:
        """Ranking record: the current 1st/2nd/3rd, stored for the live screen and for you in the console."""
        doc = {
            "top": [
                {k: p[k] for k in ("rank", "id", "name", "points", "correct", "wins", "avatar")} for p in top
            ],
            "updatedAt": time.time(),
        }
        if not self.enabled:
            self._mem_meta = doc
            return
        self._db.collection(META).document("top3").set(doc)

    def refresh_top(self) -> list[dict[str, Any]]:
        """Re-reads the top 3 (e.g. after an avatar was cached) and re-saves the ranking record."""
        top = self.top_players(3)
        self._save_top3(top)
        return top

    def set_cached_avatar(self, uid: str, url: str) -> None:
        uid = _safe_id(uid)
        if not self.enabled:
            if uid in self._mem_board:
                self._mem_board[uid]["avatarCached"] = url
            return
        self._db.collection(LEADERBOARD).document(uid).set({"avatarCached": url}, merge=True)

    def reset_leaderboard(self) -> None:
        if not self.enabled:
            self._mem_board.clear()
            self._mem_meta = {}
            return
        self._db.collection(META).document("top3").delete()
        col = self._db.collection(LEADERBOARD)
        while True:
            docs = list(col.limit(300).stream())
            if not docs:
                break
            batch = self._db.batch()
            for doc in docs:
                batch.delete(doc.reference)
            batch.commit()

    # ------------------------------------------------------------------ daily winner
    @staticmethod
    def _daily_row(uid: str, d: dict[str, Any]) -> dict[str, Any]:
        correct = int(d.get("correct") or 0)
        total = int(d.get("totalMs") or 0)
        return {
            "id": str(d.get("channelId") or uid),
            "name": str(d.get("name") or "Viewer"),
            "avatar": str(d.get("avatar") or ""),
            "correct": correct,
            "avgMs": int(total / correct) if correct else 0,
            "reachedAt": float(d.get("updatedAt") or 0.0),  # when they last scored = when they reached this count
        }

    def daily_leaders(self, day: str, n: int = 5) -> list[dict[str, Any]]:
        """Best viewers of a day: most correct answers; ties -> lower average answer time -> reached that count earlier."""
        if not self.enabled:
            rows = [self._daily_row(uid, d) for uid, d in self._mem_daily.get(day, {}).items()]
        else:
            query = (
                self._db.collection(DAILY).document(day).collection("players")
                .order_by("correct", direction=self._fs.Query.DESCENDING)
                .limit(max(n, 60))  # extra rows so a tie at the cut-off is still resolved by the tie-breakers
            )
            rows = [self._daily_row(doc.id, doc.to_dict() or {}) for doc in query.stream()]
        rows = [r for r in rows if r["correct"] > 0]
        rows.sort(key=lambda r: (-r["correct"], r["avgMs"], r["reachedAt"] or 1e18))
        for rank, row in enumerate(rows[:n], start=1):
            row["rank"] = rank
        return rows[:n]

    def get_daily_winner(self, day: str) -> dict[str, Any] | None:
        if not self.enabled:
            return dict(self._mem_winners[day]) if day in self._mem_winners else None
        snap = self._db.collection(DAILY_WINNERS).document(day).get()
        return snap.to_dict() if snap.exists else None

    def get_latest_winner(self) -> dict[str, Any] | None:
        if not self.enabled:
            return dict(self._mem_latest) or None
        snap = self._db.collection(WINNER_META).document("latest").get()
        return snap.to_dict() if snap.exists else None

    def save_daily_winner(self, record: dict[str, Any]) -> None:
        """Stores the decided winner under its day AND as the 'latest' record used for Yesterday's Winner."""
        day = str(record["day"])
        if not self.enabled:
            self._mem_winners[day] = dict(record)
            self._mem_latest = dict(record)
            return
        self._db.collection(DAILY_WINNERS).document(day).set(record)
        self._db.collection(WINNER_META).document("latest").set(record)

    def update_winner_status(self, day: str, status: str, note: str = "") -> dict[str, Any] | None:
        """Admin-side recharge tracking: pending -> verified -> sent. Keeps the 'latest' copy in sync."""
        if status not in STATUSES:
            raise ValueError("Unknown status")
        patch = {"status": status, "note": note[:200], "statusUpdatedAt": time.time()}
        record = self.get_daily_winner(day)
        if record is None:
            return None
        record = {**record, **patch}
        if not self.enabled:
            self._mem_winners[day] = record
            if self._mem_latest.get("day") == day:
                self._mem_latest = dict(record)
            return record
        self._db.collection(DAILY_WINNERS).document(day).set(patch, merge=True)
        latest = self.get_latest_winner()
        if latest and latest.get("day") == day:
            self._db.collection(WINNER_META).document("latest").set(patch, merge=True)
        return record

    # ------------------------------------------------------------------ seen questions
    def load_seen_hashes(self, limit: int = 1000) -> set[str]:
        if not self.enabled:
            return set(self._mem_seen)
        query = (
            self._db.collection(SEEN)
            .order_by("createdAt", direction=self._fs.Query.DESCENDING)
            .limit(limit)
        )
        return {doc.id for doc in query.stream()}

    def mark_seen(self, fingerprint: str, text: str) -> None:
        if not self.enabled:
            self._mem_seen[fingerprint] = time.time()
            return
        self._db.collection(SEEN).document(fingerprint).set({"text": text[:200], "createdAt": time.time()})
