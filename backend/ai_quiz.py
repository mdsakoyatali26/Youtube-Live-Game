"""AI quiz generation with repeat tracking and an offline fallback question bank.

Flow: questions are generated in small batches (Gemini or OpenAI), validated, de-duplicated against
everything already asked (persisted in Firebase), shuffled, queued, and handed to the game engine.
If the AI is unavailable, the built-in bank keeps the stream running.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import re
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any

import httpx

from .config import Settings
from .firebase_client import FirebaseStore
from .text_utils import normalize_text

log = logging.getLogger("quiz.ai")


@dataclass
class Question:
    id: str
    text: str
    options: list[str]
    correct_index: int
    explanation: str
    topic: str
    language: str
    source: str  # "gemini" | "openai" | "fallback"

    @property
    def correct_text(self) -> str:
        return self.options[self.correct_index]

    def public(self) -> dict[str, Any]:
        """What viewers may see. The correct answer is never included."""
        return {"id": self.id, "text": self.text, "options": self.options}


def fingerprint(text: str) -> str:
    return hashlib.sha1(normalize_text(text).encode("utf-8")).hexdigest()[:20]


# (question, correct answer, [3 wrong answers], explanation)
FALLBACK_BANK: dict[str, list[tuple[str, str, list[str], str]]] = {
    "bn": [
        ("বাংলাদেশের রাজধানীর নাম কী?", "ঢাকা", ["চট্টগ্রাম", "খুলনা", "রাজশাহী"], "ঢাকা বাংলাদেশের রাজধানী ও বৃহত্তম শহর।"),
        ("বাংলাদেশের জাতীয় ফুল কোনটি?", "শাপলা", ["গোলাপ", "বেলি", "শিউলি"], "জাতীয় ফুল শাপলা।"),
        ("বাংলাদেশের জাতীয় ফল কোনটি?", "কাঁঠাল", ["আম", "লিচু", "কলা"], "কাঁঠাল বাংলাদেশের জাতীয় ফল।"),
        ("বাংলাদেশের জাতীয় পশু কোনটি?", "রয়েল বেঙ্গল টাইগার", ["হাতি", "চিতল হরিণ", "গরু"], "জাতীয় পশু রয়েল বেঙ্গল টাইগার।"),
        ("পৃথিবীর বৃহত্তম মহাসাগর কোনটি?", "প্রশান্ত মহাসাগর", ["আটলান্টিক মহাসাগর", "ভারত মহাসাগর", "আর্কটিক মহাসাগর"], "প্রশান্ত মহাসাগর সবচেয়ে বড় ও গভীর।"),
        ("এক ঘণ্টায় কত মিনিট?", "৬০", ["৩০", "৯০", "১২০"], "১ ঘণ্টা = ৬০ মিনিট।"),
        ("বাংলাদেশের স্বাধীনতা দিবস কবে?", "২৬ মার্চ", ["১৬ ডিসেম্বর", "২১ ফেব্রুয়ারি", "১৪ এপ্রিল"], "২৬ মার্চ স্বাধীনতা দিবস।"),
        ("সূর্য কোন দিকে ওঠে?", "পূর্ব", ["পশ্চিম", "উত্তর", "দক্ষিণ"], "সূর্য পূর্ব দিকে ওঠে।"),
        ("পানির রাসায়নিক সংকেত কোনটি?", "H₂O", ["CO₂", "NaCl", "O₂"], "দুটি হাইড্রোজেন ও একটি অক্সিজেন পরমাণু মিলে পানি।"),
        ("প্রাপ্তবয়স্ক মানুষের দেহে হাড়ের সংখ্যা কত?", "২০৬", ["১৯৬", "২১৬", "৩০৬"], "প্রাপ্তবয়স্ক মানুষের দেহে ২০৬টি হাড় থাকে।"),
        ("কম্পিউটারের মস্তিষ্ক বলা হয় কোনটিকে?", "সিপিইউ (CPU)", ["মাউস", "মনিটর", "কিবোর্ড"], "সিপিইউ সব নির্দেশ প্রক্রিয়া করে।"),
        ("ফুটবলে মাঠে এক দলের কতজন খেলোয়াড় থাকে?", "১১ জন", ["৯ জন", "১০ জন", "১২ জন"], "এক দলে মাঠে ১১ জন খেলে।"),
        ("বাংলাদেশের জাতীয় সংগীতের রচয়িতা কে?", "রবীন্দ্রনাথ ঠাকুর", ["কাজী নজরুল ইসলাম", "জীবনানন্দ দাশ", "মাইকেল মধুসূদন দত্ত"], "'আমার সোনার বাংলা' রচনা করেন রবীন্দ্রনাথ ঠাকুর।"),
    ],
    "en": [
        ("What is the capital city of Japan?", "Tokyo", ["Seoul", "Beijing", "Bangkok"], "Tokyo is Japan's capital."),
        ("Which planet is called the Red Planet?", "Mars", ["Venus", "Jupiter", "Mercury"], "Iron oxide gives Mars its red colour."),
        ("What is the largest planet in our solar system?", "Jupiter", ["Saturn", "Earth", "Neptune"], "Jupiter is the biggest planet."),
        ("Who wrote 'Romeo and Juliet'?", "William Shakespeare", ["Charles Dickens", "Mark Twain", "Jane Austen"], "Shakespeare wrote it in the 1590s."),
        ("What is the chemical symbol for gold?", "Au", ["Ag", "Gd", "Go"], "Au comes from the Latin word aurum."),
        ("How many continents are there on Earth?", "7", ["5", "6", "8"], "Africa, Antarctica, Asia, Australia, Europe and the Americas (2)."),
        ("Which animal is the fastest on land?", "Cheetah", ["Lion", "Horse", "Leopard"], "Cheetahs can reach about 100 km/h."),
        ("What is the smallest prime number?", "2", ["0", "1", "3"], "2 is the smallest and only even prime."),
        ("Which is the largest ocean on Earth?", "Pacific Ocean", ["Atlantic Ocean", "Indian Ocean", "Arctic Ocean"], "The Pacific covers about a third of the planet."),
        ("Which gas do plants absorb from the air?", "Carbon dioxide", ["Oxygen", "Nitrogen", "Hydrogen"], "Plants use CO2 for photosynthesis."),
        ("How many players does one football (soccer) team have on the pitch?", "11", ["9", "10", "12"], "Each side plays with eleven players."),
        ("Which country is the home of the kangaroo?", "Australia", ["New Zealand", "South Africa", "Brazil"], "Kangaroos are native to Australia."),
    ],
}


def _extract_json(raw: str) -> Any:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.IGNORECASE | re.MULTILINE).strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start != -1 and end > start:
            return json.loads(raw[start : end + 1])
        raise


class QuizService:
    def __init__(self, settings: Settings, store: FirebaseStore) -> None:
        self.s = settings
        self.store = store
        self._queues: dict[tuple[str, str], deque[Question]] = defaultdict(deque)
        self._seen: set[str] = set()
        self._recent: deque[str] = deque(maxlen=30)
        self._lock = asyncio.Lock()
        self._cooldown_until = 0.0
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(20.0))
        self.last_source = "none"

    # ------------------------------------------------------------------ lifecycle
    async def load_seen(self) -> None:
        try:
            self._seen = await asyncio.to_thread(self.store.load_seen_hashes, 1000)
            log.info("Loaded %d previously asked questions", len(self._seen))
        except Exception:  # noqa: BLE001
            log.exception("Could not load seen questions")

    async def close(self) -> None:
        await self._client.aclose()

    @property
    def mode(self) -> str:
        return self.s.ai_provider if self.s.ai_ready else "fallback bank"

    def clear_queue(self) -> None:
        self._queues.clear()

    # ------------------------------------------------------------------ public API
    async def next_question(self, topic: str, language: str) -> Question:
        key = (topic.casefold(), language)
        async with self._lock:
            question = self._pop(key)
            if question is None:
                await self._refill(topic, language, key)
                question = self._pop(key)
        return question or self._fallback(topic, language)

    async def prefetch(self, topic: str, language: str) -> None:
        """Warms the queue in the background so the next question appears instantly."""
        key = (topic.casefold(), language)
        if len(self._queues[key]) > 1 or self._lock.locked():
            return
        async with self._lock:
            if len(self._queues[key]) <= 1:
                await self._refill(topic, language, key)

    def mark_asked(self, question: Question) -> None:
        fp = fingerprint(question.text)
        self._seen.add(fp)
        self._recent.append(question.text)
        self.last_source = question.source
        asyncio.get_running_loop().create_task(self._persist_seen(fp, question.text))

    async def _persist_seen(self, fp: str, text: str) -> None:
        try:
            await asyncio.to_thread(self.store.mark_seen, fp, text)
        except Exception:  # noqa: BLE001
            log.warning("Could not persist seen question")

    # ------------------------------------------------------------------ queue helpers
    def _pop(self, key: tuple[str, str]) -> Question | None:
        queue = self._queues[key]
        while queue:
            candidate = queue.popleft()
            if fingerprint(candidate.text) not in self._seen:
                return candidate
        return None

    async def _refill(self, topic: str, language: str, key: tuple[str, str]) -> None:
        if not self.s.ai_ready or time.monotonic() < self._cooldown_until:
            return
        try:
            raw = await self._call_provider(self._prompt(topic, language, self.s.quiz_batch_size))
            data = _extract_json(raw)
            items = data.get("questions") if isinstance(data, dict) else data
            if not isinstance(items, list):
                raise ValueError("AI response had no question list")
        except Exception as exc:  # noqa: BLE001
            self._cooldown_until = time.monotonic() + 45
            log.warning("AI generation failed (%s); using fallback bank for a while", type(exc).__name__)
            return
        queued = {fingerprint(q.text) for qs in self._queues.values() for q in qs}
        added = 0
        for item in items:
            question = self._build(item, topic, language)
            if question is None:
                continue
            fp = fingerprint(question.text)
            if fp in self._seen or fp in queued:
                continue
            queued.add(fp)
            self._queues[key].append(question)
            added += 1
        log.info("AI added %d new questions for '%s' (%s)", added, topic, language)
        if added == 0:
            self._cooldown_until = time.monotonic() + 20

    def _build(self, item: Any, topic: str, language: str) -> Question | None:
        if not isinstance(item, dict):
            return None
        text = str(item.get("question") or "").strip()
        options = item.get("options")
        if not text or len(text) > 160 or not isinstance(options, list) or len(options) != 4:
            return None
        options = [str(o).strip() for o in options]
        try:
            correct = int(item.get("correct_index"))
        except (TypeError, ValueError):
            return None
        if not 0 <= correct < 4 or any(not o or len(o) > 60 for o in options):
            return None
        if len({normalize_text(o) for o in options}) != 4:
            return None
        right = options[correct]
        random.shuffle(options)  # AI models over-use position A; shuffle to stay unpredictable
        return Question(
            id=uuid.uuid4().hex[:12],
            text=text,
            options=options,
            correct_index=options.index(right),
            explanation=str(item.get("explanation") or "").strip()[:140],
            topic=topic,
            language=language,
            source=self.s.ai_provider,
        )

    def _fallback(self, topic: str, language: str) -> Question:
        bank = FALLBACK_BANK.get(language) or FALLBACK_BANK["en"]
        fresh = [row for row in bank if fingerprint(row[0]) not in self._seen]
        pool = fresh or [row for row in bank if row[0] not in self._recent] or bank
        text, right, wrong, explanation = random.choice(pool)
        options = [right, *wrong]
        random.shuffle(options)
        return Question(
            id=uuid.uuid4().hex[:12], text=text, options=options, correct_index=options.index(right),
            explanation=explanation, topic=topic, language=language, source="fallback",
        )

    # ------------------------------------------------------------------ providers
    def _prompt(self, topic: str, language: str, count: int) -> str:
        lang_name = {"bn": "Bengali (Bangla script)", "en": "English"}.get(language, language)
        avoid = "\n".join(f"- {t}" for t in list(self._recent)[-20:]) or "(none yet)"
        return (
            "You write questions for a fast, friendly YouTube live quiz.\n"
            f"Topic: {topic}\n"
            f"Language: {lang_name}. Write every field in this language.\n"
            f"Create {count} different multiple-choice questions.\n"
            "Rules:\n"
            "- Each question is short (max 110 characters) with exactly ONE clearly correct answer.\n"
            "- Exactly 4 options, each max 40 characters, plausible and distinct.\n"
            "- Mix easy and medium difficulty. Family-friendly. No politics, religion or tragedies.\n"
            "- Only well-established facts. No trick questions.\n"
            "- explanation: one short sentence (max 100 characters).\n"
            "- Do NOT repeat or paraphrase any of these recent questions:\n"
            f"{avoid}\n"
            'Return ONLY JSON in exactly this shape: {"questions":[{"question":"...",'
            '"options":["...","...","...","..."],"correct_index":0,"explanation":"..."}]}\n'
            "correct_index is the 0-based index of the right option."
        )

    async def _call_provider(self, prompt: str) -> str:
        if self.s.ai_provider == "gemini":
            return await self._gemini(prompt)
        if self.s.ai_provider == "openai":
            return await self._openai(prompt)
        raise ValueError("Unknown AI_PROVIDER")

    async def _gemini(self, prompt: str) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.s.gemini_model}:generateContent"
        resp = await self._client.post(
            url,
            headers={"x-goog-api-key": self.s.gemini_api_key},
            json={
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json"},
            },
        )
        resp.raise_for_status()
        return resp.json()["candidates"][0]["content"]["parts"][0]["text"]

    async def _openai(self, prompt: str) -> str:
        resp = await self._client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.s.openai_api_key}"},
            json={
                "model": self.s.openai_model,
                "temperature": 0.9,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": "You output only valid JSON."},
                    {"role": "user", "content": prompt},
                ],
            },
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
