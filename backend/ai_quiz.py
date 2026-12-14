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
        ("সূর্য কোন দিকে ওঠে?", "পূর্ব", ["পশ্চিম", "উত্তর", "দক্ষিণ"], "সূর্য পূর্ব দিকে ওঠে।"),
        ("পানির রাসায়নিক সংকেত কী?", "H₂O", ["CO₂", "O₂", "NaCl"], "পানি হাইড্রোজেন ও অক্সিজেনের যৌগ।"),
        ("বাংলাদেশের জাতীয় পাখি কোনটি?", "দোয়েল", ["ময়না", "টিয়া", "কাক"], "দোয়েল বাংলাদেশের জাতীয় পাখি।"),
        ("বিশ্বের সবচেয়ে বড় স্থলজ প্রাণী কোনটি?", "আফ্রিকান হাতি", ["জিরাফ", "গন্ডার", "উট"], "আফ্রিকান হাতি স্থলের সবচেয়ে বড় প্রাণী।"),
        ("প্রাপ্তবয়স্ক মানুষের দেহে কয়টি হাড় থাকে?", "২০৬টি", ["১০৬টি", "৩০৬টি", "২৫৬টি"], "প্রাপ্তবয়স্কের দেহে ২০৬টি হাড় থাকে।"),
        ("বাংলাদেশের বিজয় দিবস কবে?", "১৬ ডিসেম্বর", ["২৬ মার্চ", "২১ ফেব্রুয়ারি", "১৪ এপ্রিল"], "১৯৭১ সালের ১৬ ডিসেম্বর বিজয় অর্জিত হয়।"),
        ("আন্তর্জাতিক মাতৃভাষা দিবস কবে পালিত হয়?", "২১ ফেব্রুয়ারি", ["২৬ মার্চ", "১৬ ডিসেম্বর", "১ মে"], "২১ ফেব্রুয়ারি আন্তর্জাতিক মাতৃভাষা দিবস।"),
        ("কোন গ্রহকে লাল গ্রহ বলা হয়?", "মঙ্গল", ["শুক্র", "বৃহস্পতি", "শনি"], "আয়রন অক্সাইডের কারণে মঙ্গলকে লাল দেখায়।"),
        ("বিশ্বের সবচেয়ে উঁচু পর্বতশৃঙ্গ কোনটি?", "মাউন্ট এভারেস্ট", ["কে২", "কাঞ্চনজঙ্ঘা", "কিলিমাঞ্জারো"], "এভারেস্টের উচ্চতা প্রায় ৮,৮৪৯ মিটার।"),
        ("বিশ্বের দীর্ঘতম প্রাকৃতিক সমুদ্রসৈকত কোথায়?", "কক্সবাজার", ["কুয়াকাটা", "পতেঙ্গা", "সেন্ট মার্টিন"], "কক্সবাজার সৈকত প্রায় ১২০ কিলোমিটার দীর্ঘ।"),
        ("ক্রিকেটে এক ওভারে কয়টি বৈধ বল করা হয়?", "৬টি", ["৪টি", "৫টি", "৮টি"], "এক ওভার মানে ৬টি বৈধ বল।"),
        ("কোন ধাতু ঘরের তাপমাত্রায় তরল থাকে?", "পারদ", ["লোহা", "তামা", "সীসা"], "পারদ ঘরের তাপমাত্রায় তরল ধাতু।"),
        ("এক কিলোমিটারে কত মিটার?", "১০০০", ["১০০", "১০,০০০", "৫০০"], "১ কিলোমিটার = ১০০০ মিটার।"),
        ("সাহিত্যে নোবেল পুরস্কার পাওয়া প্রথম বাঙালি কে?", "রবীন্দ্রনাথ ঠাকুর", ["কাজী নজরুল ইসলাম", "বঙ্কিমচন্দ্র চট্টোপাধ্যায়", "শরৎচন্দ্র চট্টোপাধ্যায়"], "তিনি ১৯১৩ সালে নোবেল পান।"),
        ("বাংলাদেশের মুদ্রার নাম কী?", "টাকা", ["রুপি", "রিয়াল", "ডলার"], "বাংলাদেশের মুদ্রা টাকা।"),
        ("পৃথিবীর একমাত্র প্রাকৃতিক উপগ্রহ কোনটি?", "চাঁদ", ["ফোবোস", "টাইটান", "ইউরোপা"], "চাঁদ পৃথিবীর একমাত্র প্রাকৃতিক উপগ্রহ।"),
        ("বাংলাদেশ কোন মহাদেশে অবস্থিত?", "এশিয়া", ["আফ্রিকা", "ইউরোপ", "অস্ট্রেলিয়া"], "বাংলাদেশ এশিয়া মহাদেশে অবস্থিত।"),
        ("বিশ্বের বৃহত্তম ম্যানগ্রোভ বন কোনটি?", "সুন্দরবন", ["লাউয়াছড়া", "মধুপুর", "ভাওয়াল"], "সুন্দরবন বাংলাদেশ ও ভারতজুড়ে বিস্তৃত।"),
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
        ("What is the largest mammal on Earth?", "Blue whale", ["African elephant", "Giraffe", "Hippopotamus"], "The blue whale is the biggest animal ever known."),
        ("At sea level, water boils at how many degrees Celsius?", "100", ["90", "80", "120"], "Water boils at 100 C at sea level."),
        ("Who painted the Mona Lisa?", "Leonardo da Vinci", ["Michelangelo", "Raphael", "Vincent van Gogh"], "Leonardo painted it in the early 1500s."),
        ("What is the capital city of Australia?", "Canberra", ["Sydney", "Melbourne", "Perth"], "Canberra, not Sydney, is the capital."),
        ("What is the hardest natural substance?", "Diamond", ["Quartz", "Granite", "Iron"], "Diamond is the hardest natural material."),
        ("How many strings does a standard violin have?", "4", ["3", "5", "6"], "Violins have four strings."),
        ("Which organ pumps blood around the human body?", "Heart", ["Liver", "Lungs", "Kidney"], "The heart pumps blood through the body."),
        ("Which is the largest country in the world by area?", "Russia", ["Canada", "China", "United States"], "Russia covers about 17 million square kilometres."),
        ("How many sides does a hexagon have?", "6", ["5", "7", "8"], "Hex means six."),
        ("Which planet is famous for its bright rings?", "Saturn", ["Mars", "Mercury", "Venus"], "Saturn has the most visible ring system."),
        ("What is the currency of Japan?", "Yen", ["Won", "Yuan", "Baht"], "Japan uses the yen."),
        ("Who discovered penicillin?", "Alexander Fleming", ["Louis Pasteur", "Marie Curie", "Isaac Newton"], "Fleming noticed it in 1928."),
        ("Which chemical element has the atomic number 1?", "Hydrogen", ["Helium", "Oxygen", "Carbon"], "Hydrogen is the lightest element."),
        ("Which country won the 2022 FIFA World Cup?", "Argentina", ["France", "Brazil", "Croatia"], "Argentina beat France on penalties."),
        ("What is the tallest animal in the world?", "Giraffe", ["Elephant", "Ostrich", "Camel"], "Giraffes can reach about 5 metres."),
        ("Which Indian festival is known as the festival of lights?", "Diwali", ["Holi", "Eid", "Navratri"], "Diwali is celebrated with lamps and lights."),
    ],
}


# Sub-subjects used to steer every batch: one DIFFERENT angle per question, so the model cannot keep circling
# around the same famous facts (pyramids, Everest, capitals ...).
ANGLES_GENERAL = [
    "Bangladesh history and independence", "Bangladeshi culture, festivals and food", "Bangladeshi geography: rivers, districts, nature",
    "Bengali literature and poets", "Bengali music, film and art (family friendly)", "world geography: countries and capitals",
    "world rivers, lakes, mountains and deserts", "oceans, islands and seas", "animals and their abilities", "birds and insects",
    "plants, trees and fruits", "the human body and health basics", "space, planets and the solar system", "physics in daily life",
    "chemistry and elements", "mathematics and number puzzles (simple)", "famous inventions and inventors", "famous scientists",
    "computers, internet and mobile technology", "cricket records and rules", "football and the FIFA World Cup", "Olympics and other sports",
    "world history: ancient civilisations", "world history: modern events (non-political)", "famous world landmarks and architecture",
    "currencies, flags and languages of the world", "world food and drinks", "transport: trains, ships, planes, cars",
    "weather, climate and natural phenomena", "environment and wildlife conservation", "famous writers and books", "world music and instruments",
    "Nobel prizes and great achievements", "units, measurements and everyday science", "colours, shapes and patterns", "famous women who changed the world",
    "everyday English words and proverbs", "geography of Asia", "geography of Africa and Europe", "geography of the Americas and Oceania",
    "dinosaurs and prehistoric life", "volcanoes, earthquakes and the Earth's layers", "money, banking and business basics (simple)",
    "world festivals and traditions", "famous bridges, dams and engineering", "medicine and vaccines (simple)", "inventions of the 20th century",
    "space exploration and astronauts", "famous explorers and expeditions", "popular board games, puzzles and chess",
]
ANGLES_TOPIC = ["famous people", "records and numbers", "history and origins", "key terms and vocabulary", "places and locations",
                "rules and how things work", "inventions and discoveries", "lesser-known facts", "comparisons (biggest, oldest, first)", "popular culture"]
DIFFICULTY = ["easy", "easy", "medium", "medium", "hard-ish but fair"]
GENERIC_TOPICS = {"", "general knowledge", "general", "gk", "সাধারণ জ্ঞান", "সাধারণজ্ঞান"}


def _tokens(text: str) -> set[str]:
    return {w for w in re.split(r"[\s,.;:!?()\[\]\"'।\-–—/]+", (text or "").casefold()) if len(w) > 1}


def _similar(a: str, b: str, threshold: float = 0.6) -> bool:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / len(ta | tb) >= threshold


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
        self._recent: deque[str] = deque(maxlen=80)
        self._recent_answers: deque[str] = deque(maxlen=40)   # correct answers of recent questions (stops "always Egypt / always Dhaka")
        self._recent_angles: deque[str] = deque(maxlen=30)
        self.stats = {"ok": 0, "fail": 0, "fallback": 0, "last_error": "", "last_error_at": 0.0, "last_ok_at": 0.0, "last_provider": ""}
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
        if 0 <= question.correct_index < len(question.options):
            self._recent_answers.append(normalize_text(question.options[question.correct_index]))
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

    def _providers(self) -> list[str]:
        """Configured provider first, then the other one if it also has a key (automatic failover)."""
        order = [self.s.ai_provider, "openai" if self.s.ai_provider == "gemini" else "gemini"]
        keys = {"gemini": self.s.gemini_api_key, "openai": self.s.openai_api_key}
        return [p for p in order if keys.get(p)]

    def _note_error(self, provider: str, exc: Exception) -> None:
        detail = type(exc).__name__
        if isinstance(exc, httpx.HTTPStatusError):
            body = (exc.response.text or "").replace("\n", " ")[:160]
            detail = f"HTTP {exc.response.status_code} {body}"
        elif str(exc):
            detail = f"{type(exc).__name__}: {str(exc)[:120]}"
        for key in (self.s.gemini_api_key, self.s.openai_api_key):
            if key:
                detail = detail.replace(key, "***")          # never let a key reach logs or the admin panel
        self.stats["fail"] += 1
        self.stats["last_error"] = f"{provider}: {detail}"
        self.stats["last_error_at"] = time.time()
        log.warning("AI generation failed with %s - %s", provider, detail)

    def status(self) -> dict[str, Any]:
        """For the admin panel: is the AI really producing questions, or is the small fallback bank carrying the stream?"""
        st = dict(self.stats)
        st["providers"] = self._providers()
        st["lastSource"] = self.last_source
        st["working"] = bool(self.stats["last_ok_at"]) and self.stats["last_ok_at"] >= self.stats["last_error_at"]
        return st

    def _plan(self, topic: str, count: int) -> list[tuple[str, str]]:
        generic = topic.strip().casefold() in GENERIC_TOPICS
        pool = ANGLES_GENERAL if generic else ANGLES_TOPIC
        fresh = [a for a in pool if a not in self._recent_angles] or pool
        angles = random.sample(fresh, min(count, len(fresh)))
        while len(angles) < count:
            angles.append(random.choice(pool))
        for a in angles:
            self._recent_angles.append(a)
        return [(a, random.choice(DIFFICULTY)) for a in angles]

    async def _refill(self, topic: str, language: str, key: tuple[str, str]) -> None:
        providers = self._providers()
        if not providers or time.monotonic() < self._cooldown_until:
            return
        items: list[Any] | None = None
        for provider in providers:
            for attempt in (1, 2):                      # one quick retry: truncated / malformed JSON is usually a one-off
                try:
                    raw = await self._call_provider(provider, self._prompt(topic, language, self.s.quiz_batch_size))
                    data = _extract_json(raw)
                    found = data.get("questions") if isinstance(data, dict) else data
                    if not isinstance(found, list) or not found:
                        raise ValueError("AI response had no question list")
                    items = found
                    self.stats["last_provider"] = provider
                    break
                except Exception as exc:  # noqa: BLE001
                    self._note_error(provider, exc)
                    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (400, 401, 403, 404, 429):
                        break                          # retrying the same provider will not help (bad key / model / quota)
            if items is not None:
                break
        if items is None:
            self._cooldown_until = time.monotonic() + 15
            return
        queued = {fingerprint(q.text) for qs in self._queues.values() for q in qs}
        queued_texts = [q.text for qs in self._queues.values() for q in qs]
        added = skipped = 0
        for item in items:
            question = self._build(item, topic, language)
            if question is None:
                continue
            fp = fingerprint(question.text)
            right = normalize_text(question.options[question.correct_index])
            if (
                fp in self._seen or fp in queued
                or any(_similar(question.text, t) for t in (*self._recent, *queued_texts))
                or right in self._recent_answers
            ):
                skipped += 1                           # same question, a paraphrase, or the same answer again
                continue
            queued.add(fp)
            queued_texts.append(question.text)
            self._queues[key].append(question)
            added += 1
        log.info("AI (%s) added %d new questions for '%s' (%s), skipped %d repeats", self.stats["last_provider"], added, topic, language, skipped)
        if added:
            self.stats["ok"] += 1
            self.stats["last_ok_at"] = time.time()
        else:
            self._cooldown_until = time.monotonic() + 8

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
            source=self.stats.get("last_provider") or self.s.ai_provider,
        )

    def _fallback(self, topic: str, language: str) -> Question:
        bank = FALLBACK_BANK.get(language) or FALLBACK_BANK["en"]
        self.stats["fallback"] += 1
        fresh = [row for row in bank if fingerprint(row[0]) not in self._seen and row[0] not in self._recent]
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
        avoid = "\n".join(f"- {t}" for t in list(self._recent)[-40:]) or "(none yet)"
        used = ", ".join(sorted(set(self._recent_answers))[:40]) or "(none yet)"
        plan = "\n".join(f"  {i}. subject: {a}; difficulty: {d}" for i, (a, d) in enumerate(self._plan(topic, count), 1))
        return (
            "You write questions for a fast, friendly YouTube live quiz watched by a general audience.\n"
            f"Topic: {topic}\n"
            f"Language: {lang_name}. Write every field in this language.\n"
            f"Create exactly {count} multiple-choice questions, ONE per line of this plan, each about a clearly DIFFERENT subject:\n"
            f"{plan}\n"
            "Rules:\n"
            "- Each question is short (max 110 characters) with exactly ONE clearly correct answer.\n"
            "- Exactly 4 options, each max 40 characters, plausible and distinct.\n"
            "- Family-friendly. No politics, religion or tragedies. Only well-established facts. No trick questions.\n"
            "- Vary the kind of answer (a name, a number, a place, a year, a thing). Do not start every question the same way.\n"
            "- Avoid the most over-used textbook questions (capital of Bangladesh, national symbols, pyramids of Egypt, Mount Everest,\n"
            "  largest ocean, 'how many days in a week'). Prefer interesting but fair questions.\n"
            "- explanation: one short sentence (max 100 characters).\n"
            "- Do NOT repeat or paraphrase any of these recent questions:\n"
            f"{avoid}\n"
            f"- Do NOT use any of these as the correct answer again: {used}\n"
            f"Variation seed: {uuid.uuid4().hex[:8]}\n"
            'Return ONLY JSON in exactly this shape: {"questions":[{"question":"...",'
            '"options":["...","...","...","..."],"correct_index":0,"explanation":"..."}]}\n'
            "correct_index is the 0-based index of the right option."
        )

    async def _call_provider(self, provider: str, prompt: str) -> str:
        if provider == "gemini":
            return await self._gemini(prompt)
        if provider == "openai":
            return await self._openai(prompt)
        raise ValueError("Unknown AI provider")

    async def _gemini(self, prompt: str) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.s.gemini_model}:generateContent"
        resp = await self._client.post(
            url,
            headers={"x-goog-api-key": self.s.gemini_api_key},
            json={
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 1.0, "maxOutputTokens": 8192, "responseMimeType": "application/json"},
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
                "temperature": 1.0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": "You output only valid JSON."},
                    {"role": "user", "content": prompt},
                ],
            },
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
