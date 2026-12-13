"""Pure helpers: YouTube URL parsing, comment moderation, name cleaning, answer matching."""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import parse_qs, urlparse

# --------------------------------------------------------------------------- video id
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YT_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtu.be", "www.youtu.be", "youtube-nocookie.com", "www.youtube-nocookie.com",
}
_ID_PATH_PREFIXES = {"live", "embed", "shorts", "v"}


def extract_video_id(url_or_id: str) -> str | None:
    """Accepts watch?v=, youtu.be/, /live/, /embed/, /shorts/ links or a bare 11-char ID."""
    s = (url_or_id or "").strip()
    if not s:
        return None
    if _VIDEO_ID_RE.match(s):
        return s
    if "://" not in s:
        s = "https://" + s
    try:
        url = urlparse(s)
    except ValueError:
        return None
    host = (url.hostname or "").lower()
    if host not in _YT_HOSTS:
        return None
    parts = [p for p in url.path.split("/") if p]
    candidate: str | None
    if host.endswith("youtu.be"):
        candidate = parts[0] if parts else None
    elif parts and parts[0] in _ID_PATH_PREFIXES:
        candidate = parts[1] if len(parts) > 1 else None
    else:
        candidate = (parse_qs(url.query).get("v") or [None])[0]
    return candidate if candidate and _VIDEO_ID_RE.match(candidate) else None


# --------------------------------------------------------------------------- moderation
# Removes control chars and bidi-override characters (used for text spoofing).
# Zero-width joiners (U+200C/U+200D) are kept because Bengali conjuncts need them.
_CONTROL_RE = re.compile("[\u0000-\u0008\u000b-\u001f\u007f-\u009f‎‏‪-‮⁦-⁩﻿]")
_URL_RE = re.compile(
    r"(https?://|www\.|\b[a-z0-9-]{2,}\.(?:com|net|org|io|me|ly|xyz|info|co|tv|gg|bd|in|ru|cc|top|site|link|live|app)\b)",
    re.IGNORECASE,
)
_REPEAT_RE = re.compile(r"(.)\1{9,}")
DEFAULT_BLOCKED = (
    "sub4sub", "sub for sub", "check my channel", "check out my channel", "whatsapp", "telegram",
    "t.me/", "giveaway", "free gift", "click here", "onlyfans",
    "fuck", "shit", "bitch", "porn", "nude", "xxx",
)
MAX_COMMENT_LEN = 300
DISPLAY_COMMENT_LEN = 140


def moderate_comment(text: str, extra_blocked: tuple[str, ...] = ()) -> str | None:
    """Returns the cleaned comment, or None when it should be dropped (links, spam, unsafe)."""
    t = unicodedata.normalize("NFC", text or "")
    t = _CONTROL_RE.sub("", t)
    t = re.sub(r"\s+", " ", t).strip()
    if not t or len(t) > MAX_COMMENT_LEN:
        return None
    if _URL_RE.search(t) or _REPEAT_RE.search(t):
        return None
    low = t.casefold()
    if any(word in low for word in DEFAULT_BLOCKED + tuple(extra_blocked)):
        return None
    if len(t) > DISPLAY_COMMENT_LEN:
        t = t[: DISPLAY_COMMENT_LEN - 1] + "…"
    return t


# --------------------------------------------------------------------------- names
def display_name(name: str, max_len: int = 28) -> str:
    """Name shown on screen: strips control/bidi characters and the leading @, caps the length."""
    s = _CONTROL_RE.sub("", unicodedata.normalize("NFC", name or ""))
    s = re.sub(r"\s+", " ", s).strip().lstrip("@").strip()
    if not s:
        return "Viewer"
    return s if len(s) <= max_len else s[: max_len - 1] + "…"


# --------------------------------------------------------------------------- answers
def normalize_text(s: str) -> str:
    """Case-folded text keeping only letters, digits and combining marks (safe for Bengali)."""
    s = unicodedata.normalize("NFKC", s or "").casefold()
    return "".join(ch for ch in s if unicodedata.category(ch)[0] in ("L", "N", "M"))


_LETTERS = {
    "a": 0, "b": 1, "c": 2, "d": 3,
    "1": 0, "2": 1, "3": 2, "4": 3,
    "১": 0, "২": 1, "৩": 2, "৪": 3,
    "ক": 0, "খ": 1, "গ": 2, "ঘ": 3,
}
_ANSWER_RE = re.compile(
    r"^(?:ans(?:wer)?|option|opt|উত্তর)?\s*[:\-.)\]]*\s*[(\[]?\s*([a-d1-4১-৪কখগঘ])\s*[)\].!]*$",
    re.IGNORECASE,
)


def resolve_answer(text: str, options: list[str]) -> int | None:
    """Maps a chat comment to an option index (A-D / 1-4 / ক-ঘ, or the option's own text)."""
    t = unicodedata.normalize("NFKC", text or "").strip().casefold()
    m = _ANSWER_RE.match(t)
    if m:
        return _LETTERS.get(m.group(1))
    norm = normalize_text(text)
    if len(norm) >= 2:
        for index, option in enumerate(options):
            if normalize_text(option) == norm:
                return index
    return None


# --------------------------------------------------------------------------- ticker
def clean_ticker(items: list[str], max_items: int = 12, max_len: int = 200) -> list[str]:
    """Admin-written scrolling-bar lines: plain text only, no control characters, bounded size."""
    out: list[str] = []
    for raw in items or []:
        t = _CONTROL_RE.sub("", unicodedata.normalize("NFC", str(raw)))
        t = re.sub(r"\s+", " ", t).strip()[:max_len]
        if t:
            out.append(t)
        if len(out) >= max_items:
            break
    return out


# --------------------------------------------------------------------------- privacy
def _graphemes(text: str) -> list[str]:
    """Splits text into user-perceived characters (base letter + following marks / virama clusters)."""
    out: list[str] = []
    join_next = False
    for ch in text:
        cat = unicodedata.category(ch)
        if out and (cat[0] == "M" or ch in "\u200c\u200d" or join_next):
            out[-1] += ch
        else:
            out.append(ch)
        join_next = ch == "\u09cd"  # Bengali virama: the next consonant belongs to the same cluster
    return out


def mask_name(name: str) -> str:
    """Privacy-safe public name: 'রাফি Hasan' -> 'রা** Ha***'. Never reveals the full name."""
    clean = display_name(name, 40)
    words = [w for w in clean.split(" ") if w][:2]
    masked: list[str] = []
    for word in words:
        g = _graphemes(word)
        keep = 1 if len(g) <= 3 else 2
        masked.append("".join(g[:keep]) + "*" * min(4, max(2, len(g) - keep)))
    return " ".join(masked) or "V***"
