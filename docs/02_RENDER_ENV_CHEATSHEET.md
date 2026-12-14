# Step 2 - Render Environment Variables cheat sheet

In Render: **Dashboard -> your service -> Environment -> Add Environment Variable**. Type the **Key** exactly as written
below (case-sensitive, no spaces), paste the **Value**, then **Save changes** (Render redeploys automatically).
You never edit any code - the app reads these at start-up.

## Required / main variables

| Key (exact) | What to paste as the Value | Used by |
|---|---|---|
| `YOUTUBE_API_KEY` | The YouTube Data API v3 key | `backend/youtube_chat.py` |
| `AI_PROVIDER` | `gemini` **or** `openai` (anything else = built-in question bank) | `backend/ai_quiz.py` |
| `GEMINI_API_KEY` | Gemini key from aistudio.google.com/apikey (when `AI_PROVIDER=gemini`) | `backend/ai_quiz.py` |
| `OPENAI_API_KEY` | OpenAI key (when `AI_PROVIDER=openai`) | `backend/ai_quiz.py` |
| `FIREBASE_CREDENTIALS_JSON` | The **whole** service-account JSON file content (or its base64) | `backend/firebase_client.py` |
| `IMGBB_API_KEY` | imgbb key (top-3 photo cache; optional) | `backend/imgbb.py` |
| `FIREBASE_WEB_API_KEY` | Firebase Web API Key (Project settings) - enables email/password admin login | `backend/admin_api.py` |
| `ADMIN_EMAILS` | Comma-separated emails allowed into `/admin` (must exist in Firebase Authentication) | `backend/admin_api.py` |
| `ADMIN_EMAIL` + `ADMIN_PASSWORD` | Alternative: one fixed login (password 8+ chars), no Firebase Auth needed | `backend/admin_api.py` |

> Without a configured login (`FIREBASE_WEB_API_KEY`+`ADMIN_EMAILS`, or `ADMIN_EMAIL`+`ADMIN_PASSWORD`) the admin panel is switched **off** on purpose.

## Optional variables (sensible defaults - skip unless you want to tune)

| Key | Default | Meaning |
|---|---|---|
| `GEMINI_MODEL` / `OPENAI_MODEL` | `gemini-2.5-flash` / `gpt-4o-mini` | Which AI model writes the questions |
| `ADMIN_SESSION_SECRET` | derived | Secret that signs admin session tokens |
| `POINTS_OTHER_CORRECT` | `5` | Points for other viewers who also answer correctly |
| `TRACK_ALL_PARTICIPANTS` | `1` | Store every participant (wrong answers too); set `0` to save Firestore writes |
| `DEFAULT_TEMPLATE_MODE` | `rotate` | `rotate`, `random` or `1`-`12` |
| `DEFAULT_TICKER_SPEED` | `60` | Ticker speed (px/s) |
| `TIMEZONE` | `Asia/Dhaka` | Which timezone defines a "day" for the Daily Winner counter |
| `DAILY_PRIZE_TEXT` | built-in text | Prize wording on the winner card, e.g. `মোবাইল রিচার্জ ৫০ টাকা` |
| `TELEGRAM_HANDLE` | empty | Your Telegram username (no @): winners are told to send their YouTube `@handle` there |
| `DEFAULT_TOPIC`, `DEFAULT_LANGUAGE` | `General Knowledge`, `bn` | Start values (admin panel can change them live) |
| `DEFAULT_TIMER_SECONDS`, `DEFAULT_INTERMISSION_SECONDS` | `20`, `6` | Answer time and break between questions |
| `DEFAULT_STREAM_DELAY_SECONDS` | `6` | Seconds viewers lag behind your encoder (see README, "Fairness") |
| `POINTS_BASE`, `POINTS_SPEED_BONUS` | `10`, `10` | Winner gets base + up to bonus for speed |
| `QUIZ_BATCH_SIZE` | `5` | Questions fetched per AI request |
| `INTRO_ENABLED` | `1` | `0` turns the **Start Live** opening animation + welcome audio off |
| `INTRO_SECONDS` | `19` | Length of the opening animation = how long the first question waits (18-20) |
| `BLOCKED_WORDS` | empty | Extra comma-separated words to hide from the chat |
| `YT_MIN_POLL_MS` | `5000` | Fastest chat polling (raise to save YouTube quota) |
| `YT_POLL_ONLY_WHEN_ACTIVE` | `1` | Poll chat only while a question is open |
| `YT_MAX_COMMENT_AGE_SECONDS` | `45` | Ignore comments older than this |
| `ADMIN_TOKEN_TTL_MINUTES` | `720` | How long an admin login lasts |
| `LOG_LEVEL` | `INFO` | `DEBUG` for troubleshooting |

## Copy-paste starter set (minimum for a full-featured stream)

```
YOUTUBE_API_KEY        = <paste>
AI_PROVIDER            = gemini
GEMINI_API_KEY         = <paste>
IMGBB_API_KEY          = <paste>
FIREBASE_WEB_API_KEY   = <paste>
ADMIN_EMAILS           = you@example.com
FIREBASE_CREDENTIALS_JSON = { ...whole JSON... }
```

With the **Blueprint** (`render.yaml`) Render already creates these keys for you (marked `sync: false`) and simply asks you
to fill in the secret values - they never touch Git.

## Tips
- Paste values **without quotes** and without leading/trailing spaces.
- The Firebase JSON may stay multi-line - paste it as it is.
- After changing a variable, Render restarts the service (live state resets, Firebase data stays).
- Local testing only: copy `.env.example` to `.env`, fill it, run `uvicorn app:app --reload`. `.env` is git-ignored.
