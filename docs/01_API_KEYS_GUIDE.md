# Step 1 - Where to get every API key (and what to paste where)

You need **up to five services**. Only two are mandatory to go live: **YouTube** (reads the chat) and **Firebase** (remembers
the live link + leaderboard). AI and imgbb are optional: without them the game uses a built-in question bank and the
YouTube originals of the top-3 profile pictures. (There is **no voice / TTS** any more - only music and sound effects.)

| # | Service | Needed for | Mandatory? | Cost |
|---|---------|-----------|------------|------|
| 1 | YouTube Data API v3 | Reading live-chat comments | **Yes** | Free (10,000 quota units/day) |
| 2 | Quiz AI (Gemini **or** OpenAI) | Writing fresh questions | Recommended | Gemini has a free tier; OpenAI is pay-as-you-go |
| 3 | imgbb | Caching the top-3 profile pictures | Optional | Free API key |
| 4 | Firebase (Firestore + Authentication) | Live URL, leaderboard, ticker, admin login | **Yes** | Free Spark plan |

> **Golden rule:** keys are pasted into the **Render Environment** page (see `02_RENDER_ENV_CHEATSHEET.md`). They never go
> into code, never into GitHub, never into the browser.

---

## 1. YouTube Data API v3  ->  `YOUTUBE_API_KEY`

**Where:** <https://console.cloud.google.com>

**Checklist (about 5 minutes):**
1. Sign in with the Google account that owns the channel -> **Select a project -> New project** -> name it `live-quiz`.
2. Left menu **APIs & Services -> Library** -> search **YouTube Data API v3** -> **Enable**.
3. **APIs & Services -> Credentials -> Create credentials -> API key**. Copy it.
4. Click the key -> **API restrictions -> Restrict key -> YouTube Data API v3** -> Save. (If someone steals the key, it can
   only do this one thing.)
5. Paste into Render as `YOUTUBE_API_KEY`.

**Good to know**
- The stream must be **public or unlisted** with **live chat turned on**. No OAuth login is needed to *read* a public chat.
- Quota: default **10,000 units/day**; reading chat costs **5 units per call** and resolving the video costs 1 unit
  ([Google quota table](https://developers.google.com/youtube/v3/determine_quota_cost)). The app polls **only while a question is open**
  (`YT_POLL_ONLY_WHEN_ACTIVE=1`) and no faster than `YT_MIN_POLL_MS`. A question costs roughly 20-30 units, so the free
  quota covers about **3-4 hours of non-stop quiz per day**. It resets at midnight Pacific Time. For longer streams raise
  `YT_MIN_POLL_MS` (e.g. 8000) or request a quota extension from Google.

---

## 2. Quiz AI  ->  `AI_PROVIDER` + `GEMINI_API_KEY` (or `OPENAI_API_KEY`)

### Option A - Google Gemini (recommended, has a free tier)
1. Open <https://aistudio.google.com/apikey> and sign in.
2. **Create API key** (pick the `live-quiz` project) -> copy it.
3. Render: `AI_PROVIDER=gemini`, `GEMINI_API_KEY=<key>`. Optional: `GEMINI_MODEL` (default `gemini-2.5-flash`).

### Option B - OpenAI
1. Open <https://platform.openai.com/api-keys> -> **Create new secret key** (add a few dollars of credit under Billing).
2. Render: `AI_PROVIDER=openai`, `OPENAI_API_KEY=<key>`. Optional: `OPENAI_MODEL` (default `gpt-4o-mini`).

Free-tier limits and model names change over time - check the provider's current docs. The app asks for **5 questions per
request** (`QUIZ_BATCH_SIZE`), keeps them in a queue and fetches the next batch in the background, so one request serves
several questions. If the AI is down or the key is empty, the built-in Bengali/English question bank takes over.

---

## 3. imgbb (top-3 photo cache)  ->  `IMGBB_API_KEY`

Only when a viewer reaches **rank 1, 2 or 3** the server uploads *just that one* profile picture to imgbb and stores the
returned URL in the leaderboard record. Nobody else's photo is ever uploaded. Empty key = the YouTube original URL is used.
1. <https://api.imgbb.com> -> sign up / log in -> **Get API key**.
2. Render: `IMGBB_API_KEY=<key>`.

---

## 4. Firebase (Firestore + admin login)  ->  `FIREBASE_CREDENTIALS_JSON`, `FIREBASE_WEB_API_KEY`, `ADMIN_EMAILS`

**Where:** <https://console.firebase.google.com>

**Checklist (about 5 minutes):**
1. **Add project** -> name `live-quiz` (Analytics not needed).
2. **Build -> Firestore Database -> Create database** -> choose a region near you -> **Production mode**.
3. Open the **Rules** tab and make sure the rules say **deny everything**:
   ```
   rules_version = '2';
   service cloud.firestore { match /databases/{db}/documents { match /{doc=**} { allow read, write: if false; } } }
   ```
   The Python server uses the Admin SDK (service account), which bypasses rules - so browsers get **no** direct access to your
   data. That is exactly what you want.
4. **Project settings (gear) -> Service accounts -> Generate new private key** -> a `.json` file downloads.
5. Open the file in a text editor, **copy the entire content** and paste it into Render as `FIREBASE_CREDENTIALS_JSON`.
   (Base64 of the file also works.) Never commit this file - `.gitignore` already blocks it.

**Admin login (replaces the old PIN)** - choose ONE:

*Option A - Firebase Authentication (recommended)*
1. Firebase console -> **Build -> Authentication -> Get started -> Sign-in method -> Email/Password -> Enable**.
2. **Users -> Add user** -> your email + a strong password.
3. **Project settings -> General -> Web API Key** -> copy it into Render as `FIREBASE_WEB_API_KEY`.
4. Render: `ADMIN_EMAILS=you@example.com` (comma-separated allow-list; only these users may enter `/admin`).

*Option B - fixed credentials in Render (no Firebase Auth)*
Render: `ADMIN_EMAIL=you@example.com`, `ADMIN_PASSWORD=<8+ characters>`.

Optional: `ADMIN_SESSION_SECRET=<long random text>` signs the login token. If neither option is configured the admin panel stays **off**.

**What the app stores**

| Path | Content |
|------|---------|
| `live_config/current` | `videoId`, `videoUrl`, `topic`, `language`, `timerSeconds`, `intermissionSeconds`, `streamDelaySeconds`, `templateMode`, `ticker`, `tickerSpeed` |
| `leaderboard/{channelId}` | `name`, `points`, `wins`, `correct`, `answers`, `avatarSource`, `cached` (imgbb URL, top-3 only) |
| `leaderboard_meta/top3` | which players currently hold rank 1-3 |
| `daily/<date>/players/<id>` | per-day correct count, total answer time (tie-breaker) |
| `daily_winners/<date>`, `winner_meta/latest` | the Daily Winner record (real name, channel, status) - latest one feeds "Yesterday's winner" |
| `seen_questions/{hash}` | fingerprint of every asked question -> no repeats, even after a restart |

The server re-reads `live_config/current` every 10 seconds (~8,600 reads/day), well inside the Spark plan's free daily quota.

---

## Quick "did I get everything?" checklist
- [ ] `YOUTUBE_API_KEY` (restricted to YouTube Data API v3)
- [ ] `GEMINI_API_KEY` *or* `OPENAI_API_KEY` (optional)
- [ ] `IMGBB_API_KEY` (optional)
- [ ] `FIREBASE_CREDENTIALS_JSON` (whole service-account JSON)
- [ ] `FIREBASE_WEB_API_KEY` + `ADMIN_EMAILS` (Firebase login) **or** `ADMIN_EMAIL` + `ADMIN_PASSWORD`
