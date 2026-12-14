# YouTube Live Quiz

A premium, free-hosted interactive quiz for YouTube Live. Viewers answer in the **live chat** (type `A`, `B`, `C`, `D`).
The **first correct comment (by YouTube's own timestamp)** is highlighted, its author (photo, name and the real comment) pops up with confetti and a happy sound, and a persistent
**Gold / Silver / Bronze** leaderboard is updated. 12 premium design templates rotate per question, a ticker bar scrolls
your announcements, and there is **no voice** - only music and sound effects. If nobody answers in time, the right answer is revealed automatically.

Stack: **Python (FastAPI)** - **Firebase Firestore** - **GitHub** - **Render free tier**. No database server, no paid host.

```
 Host's browser            Render (one Python process)                          Viewers
 +-----------+  login   +-------------------------------+   YouTube Data API   +-----------+
 | /admin    |--------->| admin_api  <-> game_engine    |<--- live chat ------ | YouTube   |
 +-----------+          |   |              |  |  |     |                      | live chat |
                        |   |   ai_quiz  imgbb     youtube_chat              +-----------+
        Firebase <------|---+  (Gemini/   (top-3                                    ^
  live_config/current   |       OpenAI)    photo cache)                     |
  leaderboard/*         |                |                                          |
  seen_questions/*      |         WebSocket /ws                                     |
                        +----------------+--------------+                           |
                                         v                                          |
                                 +---------------+      OBS Browser Source / any browser, shown on your stream
                                 |  /  live screen|--------------------------------+
                                 +---------------+
```

The two user-facing parts are separate and meet only through the backend and Firebase:
**Part A - Live screen** (`/`) and **Part B - Admin panel** (`/admin`, email + password login).

---

## Step 3 - Project structure

```
quiz-live/
├── app.py                      # FastAPI entry point: routes, WebSocket, background workers
├── requirements.txt
├── render.yaml                 # Render Blueprint (secrets are sync:false -> pasted in the dashboard)
├── .env.example                # copy to .env for LOCAL use only
├── .gitignore                  # blocks .env and service-account JSON
├── backend/
│   ├── config.py               # reads every setting from environment variables
│   ├── firebase_client.py      # Firestore access (+ in-memory fallback)
│   ├── ai_quiz.py              # Gemini/OpenAI question generation, repeat tracking, offline bank
│   ├── youtube_chat.py         # videoId -> liveChatId, safe polling, spam/link filtering
│   ├── game_engine.py          # countdown, fastest-winner, reveal, leaderboard, state machine
│   ├── imgbb.py                # uploads ONLY the top-3 profile pictures to imgbb and caches the URL
│   ├── admin_api.py            # Firebase-Auth / env email+password login (signed token) + admin endpoints
│   ├── hub.py                  # WebSocket broadcast to live screens
│   └── text_utils.py           # URL parsing, moderation, name cleaning, answer matching
├── frontend/                  # assets/logo/ = QuizVault Live logo (SVG + PNG 1024/800/512/256/98/48)
│   ├── index.html              # PART A - live screen (1920x1080 stage, scales to any size)
│   ├── admin.html              # PART B - admin panel
│   ├── assets/ui_templates.svg # all SVG frames, medals, badges, icons
│   ├── assets/audio/           # optional own music / sound effects (README inside)
│   ├── css/style.css
│   └── js/{main.js, svg_controller.js, audio_player.js}
├── docs/
│   ├── 01_API_KEYS_GUIDE.md    # Step 1
│   └── 02_RENDER_ENV_CHEATSHEET.md   # Step 2
├── tools/gen_templates.py      # regenerates the 12 design templates inside ui_templates.svg
└── tests/                      # smoke_test.py (end-to-end), test_youtube_firebase.py, test_auth_imgbb.py, test_daily_winner.py - no keys needed
```

Steps 1 and 2 (API keys and the exact Render variable names) are in `docs/`. Steps 4-6 are the code.

---

## Step 7 - Free hosting and live operations

### A. Push to GitHub
```bash
cd quiz-live
git init && git add . && git commit -m "Live quiz"
git branch -M main
git remote add origin https://github.com/<you>/<repo>.git
git push -u origin main
```
Check that `.env` and any `*firebase-adminsdk*.json` do **not** appear in `git status` (`.gitignore` blocks them). A private
repo is fine for Render.

### B. Deploy on Render (free)
1. <https://render.com> -> **New + -> Blueprint** -> connect the GitHub repo. Render reads `render.yaml`.
   (Or **New + -> Web Service**: build `pip install -r requirements.txt`, start
   `uvicorn app:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips="*"`, health check `/healthz`.)
2. Open **Environment** and fill the secret values using `docs/02_RENDER_ENV_CHEATSHEET.md`.
3. Wait for **Live**. Open `https://<your-service>.onrender.com/healthz` -> `{"ok":true}`.
4. **Run exactly one process.** Game state lives in memory; do not add `--workers`.

### C. Free-tier facts you must plan around ([Render docs](https://render.com/docs/free))
- A free service **spins down after 15 minutes without inbound traffic** and takes **about a minute** to wake up.
  -> **Open your Render URL ~10 minutes before going live.** While the live screen is open it sends a tiny keep-alive
  every 40 s, so the service stays awake for the whole stream. Do not rely on the admin tab alone.
- **750 free instance hours per month** per workspace - enough for one always-on service, not for several.
- The filesystem is **ephemeral**. That is why the live link, leaderboard and asked-questions are stored in **Firebase**.
  If Render restarts, the game returns to *idle* (press **Start**), but nothing important is lost.

### D. Going live - checklist
1. Start your YouTube stream (public or unlisted, **chat on**). Copy its link.
2. Open `https://<service>.onrender.com/admin` -> sign in with your admin email + password (see `docs/01_API_KEYS_GUIDE.md`, section 4).
3. Check the status pills: **Firebase connected**, **AI**, **Photos**.
4. Paste the YouTube Live URL (any of `watch?v=`, `youtu.be/`, `youtube.com/live/`) -> **Connect**. The `videoId` is extracted
   and saved to Firebase `live_config/current`; the backend connects to the chat by itself. The pill turns **Chat: connected**.
5. Set topic, language, timer and **stream delay**, then **Save settings**.
6. Add the live screen to your stream:
   - **OBS:** Sources -> **+ Browser** -> URL `https://<service>.onrender.com/` -> width **1920**, height **1080**.
     Tick *Control audio via OBS* if you want it on the mixer. Use `?transparent=1` for a see-through background.
   - or open the URL in a browser tab and capture that window.
7. Press **Start** in the admin panel. Use **Next question**, **Pause/Resume**, **Reset round** during the show.

Live-screen URL options: `?transparent=1` (no background) - `?nosound=1` (silent) - `?music=0` (no music) - `?vol=0.6` (master volume) - `?tpl=1..12` (force one design, handy for previews).

### D2. Designs, winner card, ticker, ranking
- **12 templates** (Aurora Glass, Royal Gold, Neon Cyber, Emerald Luxe, Sunset Ribbon, Ocean Wave, Crimson Arena, Violet Galaxy,
  Quiz Show, Retro Arcade, Mint Fresh, Hexa Midnight). Admin -> *Design*: `rotate` (in order), `random`, or lock one number.
  Text auto-fits (Bengali + English); the timer, answer lock and green reveal work in every design.
- **Winner pop card:** the fastest correct viewer gets a big animated card (photo with a fallback avatar, name, their real comment,
  points) with confetti, sparks and a happy sound. Other correct viewers are counted ("+N others").
- **Ticker:** edit the scrolling announcement lines (up to 12) and speed in Admin -> *Ticker*; saved in Firebase, live instantly.
- **Scoring:** fastest correct = `POINTS_BASE` + speed bonus; other correct viewers = `POINTS_OTHER_CORRECT`; each viewer's
  **first** answer counts (changing it later is ignored). With `TRACK_ALL_PARTICIPANTS=1` every participant is stored.
  That is one batched Firestore write per question (max 450 viewers); set it to `0` if you hit the free write quota.
- **Daily Winner (End Live):** every correct answer also feeds a per-day counter (`daily/<date>/players/<id>` in Firestore).
  Press **End Live & pick Daily Winner** in `/admin` -> the quiz stops, the viewer with the most correct answers that day is chosen
  (tie -> lower average answer time -> reached the count first) and saved in `daily_winners/<date>` and `winner_meta/latest`.
  The live screen shows a festive **Daily Winner Bonus Card** (photo, *masked* name like `রা** Ha***`, correct count, recharge bonus,
  claim steps: stay subscribed + like the live + send your YouTube `@handle` to your Telegram) with fireworks and music (no voice),
  and the ticker repeats the claim notice for 10 minutes. The real name and channel link are only visible in the admin panel.
  A second press re-shows the same winner (confirm to recompute). Admin section 5 tracks the recharge: **Pending -> Verified -> Sent**.
- **Yesterday's winner card:** fixed spot above the live chat; always shows the latest saved winner (label: today / yesterday / latest)
  with photo, masked name, correct count, date and recharge status. Env: `TIMEZONE`, `DAILY_PRIZE_TEXT`, `TELEGRAM_HANDLE`.
  Firestore cost: one extra write per correct viewer per question (batched).
- **Round premium avatar frames:** every place that shows a profile photo uses your animated SVG frames in `frontend/assets/frames/`
  (`rank-1/2/3.svg` on the leaderboard, `rank-1.svg` on Yesterday's winner and the fastest-answer banner card, `owner-frame.svg` on the
  full-screen celebration, `owner-frame-sm.svg` on the Daily Winner card). The photo is a circle (`object-fit: cover`, gradient + initial
  fallback) under the transparent-centre frame; the frames carry their own animation and `prefers-reduced-motion` switch. Replace a file
  with another SVG of the same viewBox / ring centre to restyle it. Leaderboard cards keep their 390x150 size;
  they gain brushed-metal glass, a double border, a periodic sheen and a small sparkle burst (clipped inside the card) whenever a rank changes.
  The **first correct answer** of every question triggers a full-screen celebration overlay (photo, real comment, fireworks, about 3.3 s) that exits
  by itself; if nobody answers correctly it never appears. With `prefers-reduced-motion` all animations (and the confetti) are switched off.
  Regenerate the sheet after editing symbols with `python tools/gen_templates.py`.
- **Top-3 photos:** only when someone reaches rank 1-3 is *that* photo uploaded to imgbb (`IMGBB_API_KEY`) and cached in
  `leaderboard/{id}.cached`; `leaderboard_meta/top3` tracks the podium. No key = YouTube's own URL is used.

### D3. Start Live opening (animation + welcome audio)

Pressing **Start Live** for the first time in a live session plays a code-drawn opening on the live screen (no video file:
HTML/CSS/SVG + one small canvas) together with your 61-second welcome audio.

1. Put the audio at **`frontend/assets/welcome_live.mp3`** (same folder level as `ui_templates.svg`; on Render commit it with the project).
2. The logo is read from `frontend/assets/logo/quizvault-live-logo-1024.png`.
3. Timeline: animation + audio start together -> after ~19 s (`INTRO_SECONDS`) the animation exits and is removed, the first
   question starts, and the audio keeps playing at about 25 % volume -> at 57 s it fades out and stops by 58 s, and the normal
   game music and sound effects start at once. Game music / SFX are silent while the welcome audio plays.
4. It plays only once per session: refreshing the page, pausing, resuming, resetting the round or the next question never replays it.
   **End Live** closes the session, so the next Start Live plays it again.
5. No file, autoplay blocked, or `prefers-reduced-motion` on: no error, the game and its normal audio simply start.
   (Server side: without the file the first question is not delayed at all.) `INTRO_ENABLED=0` switches the feature off.
6. Check the animation without going live: open the live screen with **`/?intro=preview`** (plays once, without the server).

### E. Fairness (read this once)
- The winner is chosen by the **timestamp YouTube stamps on each comment**, not by when the server downloaded it, so polling
  delay never changes who was first. Comments are sorted and the earliest correct one wins.
- YouTube viewers watch a few seconds behind. **Stream delay** (default 6 s) is the lag you assume. Answers sent *before*
  `question start + delay` are ignored (they belong to the previous question); the countdown on screen already shows
  the delayed viewer's view. Set it to your stream's real latency: ultra-low ~3 s, low ~5-6 s, normal 10 s or more.
  If viewers say their fast answers are rejected, **lower** it; if answers to the previous question sneak in, **raise** it.
- After the timer ends, the server listens a few more seconds (`ANSWER_GRACE_SECONDS`) so slow-lagging viewers who answered
  in time are not lost to polling lag. Only answers stamped inside the window can win.

### F. Avoid repetition and copyright trouble
- **Repeats:** every asked question is fingerprinted and stored in Firebase; the AI is told the recent questions and the
  server drops any duplicate. After a restart the memory is kept.
- **Music/sfx:** the default music and effects are **synthesised in the browser** - there is no audio file to claim. If you add
  your own `frontend/assets/audio/background.mp3`, use only music you own or that is licensed for monetised live streams
  (e.g. the YouTube Audio Library) and keep the licence text.
- **Chat safety:** links, spam, repeated characters, flooding (max 5 comments/10 s per viewer) and a block-list of unsafe words
  never reach the screen; add your own words with `BLOCKED_WORDS`. Viewer text is only ever inserted as plain text.
- **Questions:** the AI is told to avoid politics, religion and tragedies and to use well-established facts. Skim the first
  few questions of a new topic before a big stream - AI can still be wrong.

### G. Troubleshooting
| Symptom | Fix |
|---|---|
| Admin says "disabled" | Set `FIREBASE_WEB_API_KEY` + `ADMIN_EMAILS` (and create the user in Firebase Authentication), or `ADMIN_EMAIL` + `ADMIN_PASSWORD` (8+ chars) |
| `Chat: error - No active live chat` | The stream is not live yet, or chat is off |
| `YouTube API quota exhausted` | Resets at midnight Pacific; raise `YT_MIN_POLL_MS` next time |
| `Firebase OFF` warning | Re-paste the **complete** service-account JSON; check Firestore is created |
| Questions are always the same few | AI key missing/invalid -> the small offline bank is in use |
| No sound in a browser tab | Click the page once (browsers block autoplay); OBS plays automatically |
| Screen blank for a minute | Free service was asleep; open the URL earlier |

- **The same kind of questions keep coming back.** Look at the admin panel: the **AI** pill must say `✓`. If it says `no key` or `✗ failing`,
  the AI is not producing questions and only the small built-in bank (about 60 questions) is used - that is what repeats. A red box under the
  pills shows the real reason (wrong or missing `GEMINI_API_KEY`, quota used up, wrong `GEMINI_MODEL` ...). Fix the key/model and press Next.
  If you set both `GEMINI_API_KEY` and `OPENAI_API_KEY`, the second one is used automatically when the first fails.
  When the AI works, every batch is steered to a different subject per question, and repeats, paraphrases and an answer used in the last
  40 questions are rejected.
- **The opening animation / welcome audio does not appear.** The admin pill **Opening** must say `ready` (the file `frontend/assets/welcome_live.mp3`
  must be on the server: commit it and redeploy). The Render log then says `Start Live: opening announced ...` (or why it was not).
  In a normal browser tab the sound starts after your first click (a hint is shown); OBS plays it without a click.
  Pressing **Reset round** and then **Start** plays the opening again; refresh, pause, resume and Next never replay it.

### H. Run locally
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # set ADMIN_EMAIL + ADMIN_PASSWORD at least
uvicorn app:app --reload                               # http://localhost:8000  and  /admin
python tests/smoke_test.py                             # optional self-test, no keys needed
```
