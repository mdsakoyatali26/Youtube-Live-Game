/* main.js - live screen controller.
 * Receives events from the Python backend over a WebSocket and drives the SVG UI + audio.
 * Every piece of viewer-supplied text (names, comments) is inserted with textContent only.
 * URL options: ?transparent=1  ?nosound=1  ?music=0  ?vol=0.6  ?tpl=1..12 (force one template, handy for previews) */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const stage = $("stage");
  const params = new URLSearchParams(location.search);
  if (params.get("transparent") === "1") document.body.classList.add("transparent");
  const FORCE_TPL = (() => { const n = parseInt(params.get("tpl") || "", 10); return n >= 1 && n <= 12 ? n : 0; })();

  const T = {
    bn: {
      chat: "লাইভ চ্যাট", q: "প্রশ্ন", waiting: "কুইজ শুরু হচ্ছে… একটু অপেক্ষা করুন", loading: "পরবর্তী প্রশ্ন আসছে…",
      hintTitle: "চ্যাটে A, B, C বা D লিখে উত্তর দিন", hintSub: "যে সবার আগে সঠিক উত্তর দেবে সে-ই জয়ী!",
      idleTitle: "কুইজে স্বাগতম!", idleSub: "হোস্ট শুরু করলেই প্রথম প্রশ্ন আসবে। চ্যাটে অংশ নিন।",
      lockedState: "🔒 উত্তর লক", lockedTitle: "উত্তর লক হয়ে গেছে!", lockedSub: "সঠিক উত্তর এখনই জানা যাবে…",
      correctIs: "সঠিক উত্তর: ", timeUp: "সময় শেষ!", answerWas: "সঠিক উত্তর: ",
      fastest: "সবার আগে সঠিক উত্তর", pts: "পয়েন্ট", sec: "সেকেন্ডে", wins: "জয়", empty: "জায়গা খালি", fast: "দ্রুততম",
      others: (n) => `আরও ${n} জন সঠিক উত্তর দিয়েছেন 🎉`, timerIdle: "--", live: "লাইভ", ticker: "ঘোষণা",
      tickerDefault: ["চ্যাটে A, B, C বা D লিখে উত্তর দিন", "সবার আগে সঠিক উত্তর দিলেই আপনি জয়ী!", "লাইক ও সাবস্ক্রাইব করে আমাদের পাশে থাকুন"],
      dailyTitle: "আজকের ডেইলি উইনার", congrats: "🎉 অভিনন্দন! আজকের সেরা বিজয়ী",
      dcount: (n) => `আজ ${n} টি সঠিক উত্তর`, prize: "মোবাইল রিচার্জ বোনাস",
      step1: "চ্যানেল সাবস্ক্রাইব থাকতে হবে", step2: "এই লাইভে লাইক দিতে হবে",
      step3: (h) => h ? `টেলিগ্রামে (@${h}) নিজের YouTube চ্যানেলের @handle পাঠান` : "টেলিগ্রামে নিজের YouTube চ্যানেলের @handle পাঠান",
      foot: "অ্যাডমিন যাচাইয়ের পর রিচার্জ বোনাস পাঠানো হবে",
      ydToday: "আজকের বিজয়ী", ydYesterday: "গতকালের বিজয়ী", ydLast: "সর্বশেষ বিজয়ী",
      ydCount: (n) => `✔ ${n} টি সঠিক উত্তর`, ydEmpty: "প্রথম ডেইলি উইনার হতে পারেন আপনিই!",
      stPending: "🎁 টেলিগ্রামে ক্লেইম করুন", stVerified: "যাচাই হয়েছে", stSent: "✔ বোনাস পাঠানো হয়েছে",
      claimTicker: (n, c, p, h) => `🏆 ডেইলি উইনার ${n} (${c} টি সঠিক উত্তর)! ${p} পেতে চ্যানেল সাবস্ক্রাইব ও লাইভে লাইক রাখুন এবং টেলিগ্রামে${h ? " @" + h + "-এ" : ""} নিজের YouTube @handle পাঠান`,
      locale: "bn-BD",
    },
    en: {
      chat: "LIVE CHAT", q: "QUESTION", waiting: "Quiz starting soon… stay tuned", loading: "Next question coming…",
      hintTitle: "Type A, B, C or D in the chat to answer", hintSub: "The fastest correct answer wins!",
      idleTitle: "Welcome to the quiz!", idleSub: "The first question appears as soon as the host starts. Join the chat!",
      lockedState: "🔒 ANSWERS LOCKED", lockedTitle: "Answers are locked!", lockedSub: "The correct answer is coming up…",
      correctIs: "Correct answer: ", timeUp: "Time's up!", answerWas: "Correct answer: ",
      fastest: "FASTEST CORRECT ANSWER", pts: "pts", sec: "s", wins: "wins", empty: "Spot open", fast: "FASTEST",
      others: (n) => `${n} more viewer${n === 1 ? "" : "s"} got it right 🎉`, timerIdle: "--", live: "LIVE", ticker: "NEWS",
      tickerDefault: ["Type A, B, C or D in the chat to answer", "The fastest correct answer wins!", "Like and subscribe to support the show"],
      dailyTitle: "TODAY'S DAILY WINNER", congrats: "🎉 Congratulations! Today's top scorer",
      dcount: (n) => `${n} correct answer${n === "1" ? "" : "s"} today`, prize: "Mobile Recharge Bonus",
      step1: "Be subscribed to the channel", step2: "Like this live stream",
      step3: (h) => h ? `Send your YouTube @handle on Telegram (@${h})` : "Send your YouTube @handle on Telegram",
      foot: "The recharge bonus is sent after the admin verifies your claim",
      ydToday: "TODAY'S WINNER", ydYesterday: "YESTERDAY'S WINNER", ydLast: "LATEST WINNER",
      ydCount: (n) => `✔ ${n} correct answer${n === "1" ? "" : "s"}`, ydEmpty: "You could be the first Daily Winner!",
      stPending: "🎁 Claim on Telegram", stVerified: "Verified", stSent: "✔ Bonus sent",
      claimTicker: (n, c, p, h) => `🏆 Daily Winner ${n} (${c} correct)! To get the ${p}: stay subscribed, like the live and send your YouTube @handle on Telegram${h ? " (@" + h + ")" : ""}`,
      locale: "en-US",
    },
  };

  const S = {
    lang: "bn", phase: "idle", offset: 0, endsAt: 0, durationMs: 1, paused: false, frozenMs: 0, lastSec: null,
    board: [], locked: false, template: 1, timers: [], tickerKey: "", ticker: [], tickerSpeed: 70, notice: "", noticeTimer: 0, yesterday: null,
    optTimers: [], calmTimer: 0, enterTimer: 0, lastTick: 0, lastReveal: null,
    // Sequencer: while the winner celebration runs (busy) a new question/loading event is parked in `pending`
    // and released only after the overlay has fully exited and been cleaned up.
    seq: { busy: false, pending: null, gen: 0 },
    // Start Live opening: while it runs, question/loading events are parked in seq.pending (same slot as the celebration gate)
    intro: { active: false, timer: 0 },
  };
  const RM = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  const reduced = () => !!RM.matches;   // evaluated on every use, so a changed OS setting applies at once
  const t = (k) => (T[S.lang] || T.bn)[k];
  const nf = (n, digits = 0) =>
    Number(n).toLocaleString(S.lang === "bn" ? "bn-BD" : "en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });

  /** Shrinks a single-line element until it fits its own width. */
  function fitLine(el, maxPx, minPx) {
    let size = maxPx; el.style.fontSize = size + "px";
    while (size > minPx && el.scrollWidth > el.clientWidth + 1) { size -= 2; el.style.fontSize = size + "px"; }
  }
  function later(fn, ms) {
    const id = setTimeout(() => {
      const i = S.timers.indexOf(id);
      if (i >= 0) S.timers.splice(i, 1);          // fired timers never pile up in the list
      fn();
    }, ms);
    S.timers.push(id);
    return id;
  }
  function cancelTimers() { S.timers.forEach(clearTimeout); S.timers = []; }

  // ====================================================================== static labels
  function applyLanguage() {
    document.documentElement.lang = S.lang;
    $("chat-title").textContent = t("chat");
    $("sp-kicker").textContent = t("fastest");
    $("wp-kicker").textContent = t("fastest");
    $("tk-label").textContent = t("ticker");
    $("live-pill").lastChild.textContent = t("live");
    S.tickerKey = "";
    renderTicker();
    renderBoard(S.board, false);
    renderYesterday(S.yesterday, false);
  }

  function setInfo(icon, title, sub, cls = "") {
    const info = $("info");
    info.className = "info " + cls;
    const use = $("info-icon").querySelector("use");
    use.setAttribute("href", "#" + icon);
    use.setAttributeNS("http://www.w3.org/1999/xlink", "xlink:href", "#" + icon);
    $("info-title").textContent = title;
    $("info-sub").textContent = sub;
  }

  function setPhase(phase) { S.phase = phase; stage.dataset.phase = phase; }
  function timerIdle(text) { SvgUI.timer.set(0, 0, true); SvgUI.timer.setNumber(text); SvgUI.timer.setPaused(false); }

  function unlockState() {
    S.locked = false;
    stage.classList.remove("is-locked");
    document.querySelectorAll("#options .opt").forEach((el) => el.classList.remove("locked"));
  }

  /** Stops a running celebration at once: timers, overlay classes, leftover effect nodes, parked events. */
  function abortCelebration() {
    cancelTimers();
    S.seq.gen++; S.seq.busy = false; S.seq.pending = null;
    $("winner-pop").classList.remove("show", "leave");
    document.querySelectorAll("#podium .pcard.bump").forEach((c) => c.classList.remove("bump"));
    SvgUI.clearFx();
  }

  function clearWinner() {
    abortCelebration();
    $("banner").classList.remove("has-winner");
    hideDaily(true);
  }

  /** While a question appears only opacity/transform may move: the decorative loops (blurred orbs, sheens, glows) are paused briefly. */
  function enterCalm(ms) {
    stage.classList.add("calm");
    clearTimeout(S.calmTimer);
    S.calmTimer = setTimeout(() => stage.classList.remove("calm"), ms || 1500);
  }

  // ====================================================================== phases
  function showIdle() {
    setPhase("idle");
    if (S.intro.active) { S.intro.active = false; clearTimeout(S.intro.timer); if (window.Intro) Intro.abort(); }   // operator reset: opening stops at once
    clearWinner(); unlockState();
    enterCalm(1200);
    SvgUI.applyTemplate(FORCE_TPL || 1);
    $("q-no").textContent = "";
    $("q-state").textContent = "";
    $("q-text-inner").textContent = t("waiting");
    SvgUI.fit($("q-text-inner"), 54, 30);
    $("qcount").textContent = "Q 0";
    setInfo("icon-chat", t("idleTitle"), t("idleSub"));
    timerIdle(t("timerIdle"));
    document.querySelector(".q-bar i").style.transform = "scaleX(0)";
  }

  function showLoading() {
    setPhase("loading");
    clearWinner(); unlockState();
    $("q-state").textContent = "";
    $("q-text-inner").textContent = t("loading");
    SvgUI.fit($("q-text-inner"), 54, 30);
    setInfo("icon-chat", t("hintTitle"), t("hintSub"));
    timerIdle(t("timerIdle"));
  }

  function renderQuestion(q, restore) {
    setPhase("question");
    clearWinner(); unlockState();
    S.lastReveal = null;
    if (!restore) enterCalm(1500);          // before the template swap, so the backdrop does not cross-fade while the question enters
    S.template = FORCE_TPL || q.template || 1;
    SvgUI.applyTemplate(S.template);
    S.endsAt = q.endsAt; S.durationMs = Math.max(1, q.durationMs); S.paused = !!q.paused; S.frozenMs = q.remainingMs; S.lastSec = null;
    SvgUI.timer.setPaused(S.paused);
    $("q-no").textContent = `${t("q")} ${nf(q.number)}`;
    $("qcount").textContent = `Q ${nf(q.number)}`;
    $("q-state").textContent = q.topic || "";
    $("q-text-inner").textContent = q.text;
    SvgUI.fit($("q-text-inner"), 56, 26);
    S.optTimers.forEach(clearTimeout); S.optTimers = [];
    clearTimeout(S.enterTimer);
    if (!restore) {
      stage.classList.remove("enter-q");
      void stage.offsetWidth;
      stage.classList.add("enter-q");
      S.enterTimer = setTimeout(() => stage.classList.remove("enter-q"), 900);   // entrance class does not linger
      AudioPlayer.sfx("whoosh");
    }
    document.querySelectorAll("#options .opt").forEach((el, i) => {
      el.classList.remove("correct", "dim");
      const span = el.querySelector(".opt-text span");
      span.textContent = q.options[i] || "";
      SvgUI.fit(span, 40, 20);
      if (restore || reduced()) { el.classList.remove("hidden"); return; }
      el.classList.add("hidden");
      S.optTimers.push(setTimeout(() => el.classList.remove("hidden"), 350 + i * 140));   // one after another, light opacity/transform only
    });
    setInfo("icon-chat", t("hintTitle"), t("hintSub"));
  }

  /** Timer reached zero: answers are closed until the reveal. */
  function lockAnswers() {
    S.locked = true;
    stage.classList.add("is-locked");
    document.querySelectorAll("#options .opt").forEach((el) => el.classList.add("locked"));
    $("q-state").textContent = t("lockedState");
    setInfo("icon-lock", t("lockedTitle"), t("lockedSub"), "timeout");
    AudioPlayer.sfx("lock");
  }

  function applyReveal(r, quiet) {
    setPhase("reveal");
    unlockState();
    S.lastReveal = r;
    if (r.timedOut) abortCelebration();     // nobody answered correctly: no overlay, no confetti, no leftovers
    document.querySelectorAll("#options .opt").forEach((el, i) => {
      el.classList.toggle("correct", i === r.correctIndex);
      el.classList.toggle("dim", i !== r.correctIndex);
    });
    const topic = document.getElementById("topic-chip").textContent;
    $("q-state").textContent = topic;
    if (r.timedOut) {
      setInfo("icon-clock", t("timeUp"), `${t("answerWas")}${r.correctText}${r.explanation ? " — " + r.explanation : ""}`, "timeout");
      timerIdle("0");
      if (!quiet) AudioPlayer.sfx("timeout");
    } else {
      setInfo("icon-check", `${t("correctIs")}${r.correctText}`, r.explanation || "", "reveal");
      timerIdle("✓");
      if (!quiet) AudioPlayer.sfx("correct");
    }
    SvgUI.timer.set(0, 0, true);
  }

  // ====================================================================== winner celebration
  function fillWinner(w) {
    const comment = `“${w.text}”`;
    // compact banner card
    SvgUI.avatar($("sp-avatar"), w.name, w.avatar);
    $("sp-name").textContent = w.name;
    $("sp-comment").textContent = comment;
    $("sp-time").textContent = `⚡ ${nf(w.elapsedMs / 1000, 1)} ${t("sec")}`;
    $("sp-points").textContent = `+${nf(w.points)} ${t("pts")}`;
    // big pop-out card
    SvgUI.avatar($("wp-avatar"), w.name, w.avatar);
    $("wp-name").textContent = w.name;
    fitLine($("wp-name"), 84, 40);
    const c = $("wp-comment"); c.textContent = w.text; SvgUI.fit(c, 52, 24);
    $("wp-more").textContent = w.othersCorrect > 0 ? t("others")(nf(w.othersCorrect)) : "";
    const pts = $("wp-points"); pts.textContent = `+${nf(w.points)}`;
    const unit = document.createElement("small"); unit.textContent = t("pts"); pts.appendChild(unit);
    $("wp-time").textContent = `⚡ ${nf(w.elapsedMs / 1000, 1)} ${t("sec")}`;
  }

  /** Sequential celebration: reveal -> overlay in -> overlay visible (3.3 s) -> overlay exit animation ENDS -> cleanup -> podium bump -> next question may start. */
  function applyWinner(w, quiet) {
    // Only a correct, first answer of a question that did not time out ever gets a celebration.
    if (!w || S.phase !== "reveal" || (S.lastReveal && S.lastReveal.timedOut)) return;
    if (!quiet && S.seq.busy) return;                       // duplicate event while a celebration is already running
    S.board = w.leaderboard || S.board;
    fillWinner(w);
    highlightWinnerChat(w);
    renderBoard(S.board, false);
    const banner = $("banner"), pop = $("winner-pop"), card = pop.querySelector(".wp-card");
    if (quiet) { banner.classList.add("has-winner"); return; }   // reconnect: just show the compact card

    const SHOW_AT = 700, VISIBLE_MS = 3300, EXIT_FALLBACK_MS = 900, BUMP_MS = 1000;
    const gen = ++S.seq.gen;                                // an abort bumps gen, which silently disarms every callback below
    const alive = () => gen === S.seq.gen;
    S.seq.busy = true; S.seq.pending = null;
    const fx = !reduced();

    later(() => {
      pop.classList.remove("leave"); pop.classList.add("show");
      AudioPlayer.sfx("celebrate");
      if (fx) {
        SvgUI.firework(300, 300, "#fff3b8"); SvgUI.firework(1620, 320, "#7be9ff"); SvgUI.firework(960, 160, "#ff9bd5");
        SvgUI.rain(60);
      }
    }, SHOW_AT);
    if (fx) {
      [1100, 1600, 2100, 2600].forEach((ms, i) => later(() => {
        AudioPlayer.sfx("pop");
        SvgUI.firework(140 + Math.random() * 1640, 120 + Math.random() * 840, ["#ffe08a", "#7be9ff", "#ff9bd5", "#34d399"][i % 4]);
      }, ms));
      later(() => SvgUI.burst(960, 540, 50), 1700);
    }

    // exit: start the exit animation, then wait until it has REALLY ended before touching anything
    later(() => {
      pop.classList.remove("show"); pop.classList.add("leave");
      let done = false;
      const finish = () => { if (done || !alive()) return; done = true; card.removeEventListener("animationend", onEnd); afterExit(); };
      const onEnd = (e) => { if (e.target === card && e.animationName === "celOut") later(finish, 80); };
      card.addEventListener("animationend", onEnd);
      later(finish, EXIT_FALLBACK_MS);                      // safety net if the event never arrives
    }, SHOW_AT + VISIBLE_MS);

    // cleanup, then one small podium bump, then (and only then) the parked next-question event is released
    function afterExit() {
      pop.classList.remove("leave", "show");
      SvgUI.clearFx();                                      // no temporary effect node survives the overlay
      banner.classList.add("has-winner");
      requestAnimationFrame(() => {
        if (!alive()) return;
        document.querySelectorAll("#podium .pcard:not(.empty)").forEach((c) => { c.classList.remove("bump"); void c.offsetWidth; c.classList.add("bump"); });
      });
      later(() => {
        document.querySelectorAll("#podium .pcard.bump").forEach((c) => c.classList.remove("bump"));
        S.seq.busy = false;
        const next = S.seq.pending; S.seq.pending = null;
        if (next) handle(next);
      }, BUMP_MS);
    }
  }

  /** Adds the metallic shine sweep + twinkling sparks layer inside a card (clipped to the card's own rectangle). */
  function decorate(host, box, radius) {
    const layer = document.createElement("div");
    layer.className = "cshine";
    layer.style.cssText = `left:${box[0]}px;top:${box[1]}px;right:${box[2]}px;bottom:${box[3]}px;border-radius:${radius}px`;
    layer.appendChild(Object.assign(document.createElement("i"), { className: "sweep" }));
    for (let i = 0; i < 6; i++) {
      const tw = document.createElement("i"); tw.className = "tw";
      tw.style.left = 6 + ((i * 17 + 9) % 86) + "%"; tw.style.top = 10 + ((i * 29 + 7) % 74) + "%";
      tw.style.animationDelay = (i * 0.45).toFixed(2) + "s";
      layer.appendChild(tw);
    }
    host.appendChild(layer);
  }

  // ====================================================================== yesterday's winner + daily winner bonus card
  function dateLabel(day) {
    const d = new Date(`${day}T00:00:00Z`);
    return isNaN(d) ? "" : d.toLocaleDateString(t("locale"), { day: "numeric", month: "long", timeZone: "UTC" });
  }

  function renderYesterday(w, fresh) {
    S.yesterday = w || null;
    const card = $("yesterday");
    card.classList.toggle("empty", !w);
    if (!w) {
      $("yd-label").textContent = t("ydYesterday");
      SvgUI.avatar($("yd-avatar"), "?", "");
      $("yd-name").textContent = t("ydEmpty");
      $("yd-count").textContent = ""; $("yd-date").textContent = ""; $("yd-status").textContent = "";
      return;
    }
    $("yd-label").textContent = w.kind === "today" ? t("ydToday") : w.kind === "yesterday" ? t("ydYesterday") : t("ydLast");
    SvgUI.avatar($("yd-avatar"), w.name, w.avatar);
    $("yd-name").textContent = w.name;
    fitLine($("yd-name"), 36, 22);
    $("yd-count").textContent = t("ydCount")(nf(w.dailyCorrect));
    $("yd-date").textContent = dateLabel(w.day);
    const st = $("yd-status");
    st.className = "yd-chip st " + (w.status || "pending");
    st.textContent = w.status === "sent" ? t("stSent") : w.status === "verified" ? t("stVerified") : t("stPending");
    if (fresh) { card.classList.remove("fresh"); void card.offsetWidth; card.classList.add("fresh"); }
  }

  function setNotice(text) {
    S.notice = text; S.tickerKey = ""; renderTicker();
    clearTimeout(S.noticeTimer);
    S.noticeTimer = setTimeout(() => { S.notice = ""; S.tickerKey = ""; renderTicker(); }, 10 * 60 * 1000);
  }

  function hideDaily(instant) {
    const card = $("daily-card"), dim = $("daily-dim");
    dim.classList.remove("show");
    if (instant) { card.classList.remove("show", "leave"); return; }
    if (card.classList.contains("show")) { card.classList.remove("show"); card.classList.add("leave"); setTimeout(() => card.classList.remove("leave"), 650); }
  }

  function fillDaily(w) {
    $("dc-title").textContent = t("dailyTitle");
    $("dc-congrats").textContent = t("congrats");
    SvgUI.avatar($("dc-avatar"), w.name, w.avatar);
    $("dc-name").textContent = w.name; fitLine($("dc-name"), 100, 50);
    $("dc-count").textContent = t("dcount")(nf(w.dailyCorrect));
    $("dc-prize").textContent = w.prize || t("prize"); fitLine($("dc-prize"), 52, 30);
    $("dc-s1").textContent = t("step1"); $("dc-s2").textContent = t("step2"); $("dc-s3").textContent = t("step3")(w.telegram);
    $("dc-foot").textContent = t("foot");
  }

  /** Admin pressed "End Live": festive card with fireworks + music, then it slides away and Yesterday's card updates. */
  function showDailyWinner(w) {
    abortCelebration();
    fillDaily(w);
    const card = $("daily-card"), dim = $("daily-dim");
    card.classList.remove("show", "leave"); void card.offsetWidth;
    dim.classList.add("show"); card.classList.add("show");
    AudioPlayer.sfx("fanfare");
    later(() => AudioPlayer.sfx("celebrate"), 900);
    const colours = ["#fff3b8", "#7be9ff", "#ff9bd5", "#34d399", "#ffe08a"];
    const shoot = (i) => {
      AudioPlayer.sfx("pop");
      SvgUI.firework(160 + Math.random() * 1600, 120 + Math.random() * 800, colours[i % colours.length]);
    };
    if (!reduced()) {
      later(() => { SvgUI.rain(70); [250, 960, 1650].forEach((x, i) => SvgUI.firework(x, 330 + i * 40, colours[i])); }, 500);
      for (let i = 0; i < 14; i++) later(() => shoot(i), 1100 + i * 1500);
      for (let k = 0; k < 5; k++) later(() => SvgUI.rain(45), 3500 + k * 4500);
    }
    later(() => AudioPlayer.sfx("celebrate"), 11000);
    later(() => AudioPlayer.sfx("fanfare"), 21000);
    later(() => { hideDaily(false); }, 28000);
    later(() => SvgUI.clearFx(), 29000);
    later(() => renderYesterday(w, true), 28700);
    setNotice(t("claimTicker")(w.name, nf(w.dailyCorrect), w.prize || t("prize"), w.telegram));
  }

  // ====================================================================== timer loop
  function tickLoop(ts) {
    if (S.phase === "question" && (ts - S.lastTick >= 33 || !S.lastTick)) {
      S.lastTick = ts;
      const remaining = S.paused ? S.frozenMs : Math.max(0, S.endsAt - (Date.now() + S.offset));
      const sec = Math.ceil(remaining / 1000);
      SvgUI.timer.set(remaining / S.durationMs, remaining / 1000, false);
      SvgUI.timer.setNumber(nf(sec));
      if (!S.paused && sec !== S.lastSec) {
        if (S.lastSec !== null && sec <= 5 && sec > 0) AudioPlayer.sfx("tick");
        S.lastSec = sec;
      }
      if (remaining <= 0 && !S.locked && !S.paused) lockAnswers();
    }
    requestAnimationFrame(tickLoop);
  }

  // ====================================================================== chat
  function makeMsg(m) {
    const el = document.createElement("div");
    el.className = "cmsg";
    el.dataset.id = m.id;
    const av = document.createElement("div"); av.className = "cav";
    SvgUI.avatar(av, m.name, m.avatar);
    const body = document.createElement("div"); body.className = "cbody";
    const name = document.createElement("div"); name.className = "cname"; name.textContent = m.name;
    const text = document.createElement("div"); text.className = "ctext"; text.textContent = m.text;
    body.append(name, text);
    const badge = document.createElement("div"); badge.className = "badge";
    badge.append(SvgUI.icon("icon-bolt"), document.createTextNode(t("fast")));
    el.append(av, body, badge);
    return el;
  }

  function pushMsg(m) {
    const list = $("chat-list");
    list.appendChild(makeMsg(m));
    while (list.children.length > 9) {
      const old = list.firstElementChild;
      if (old.classList.contains("winner") && list.children.length < 12) { list.appendChild(old); break; }
      old.remove();
    }
    return list.lastElementChild;
  }

  function addChat(messages) {
    messages.slice(-6).forEach((m, i) => setTimeout(() => pushMsg(m), i * 160));
  }

  function highlightWinnerChat(w) {
    const list = $("chat-list");
    let el = [...list.children].find((c) => c.dataset.id === w.messageId);
    if (!el) el = pushMsg({ id: w.messageId, name: w.name, avatar: w.avatar, text: w.text });
    el.classList.add("winner");
    el.querySelector(".cname").textContent = w.name;
  }

  // ====================================================================== leaderboard
  const RANK = [
    { cls: "r1", frame: "frame-podium-gold", medal: "medal-gold" },
    { cls: "r2", frame: "frame-podium-silver", medal: "medal-silver" },
    { cls: "r3", frame: "frame-podium-bronze", medal: "medal-bronze" },
  ];
  const cards = [];

  function buildBoard() {
    const host = $("podium");
    host.textContent = "";
    [1, 0, 2].forEach((rank) => {  // visual order: 2nd, 1st, 3rd
      const cfg = RANK[rank];
      const card = document.createElement("div");
      card.className = `pcard ${cfg.cls} empty`;
      const frame = SvgUI.icon(cfg.frame, "frame");
      const medal = SvgUI.icon(cfg.medal, "medal");
      const pf = document.createElement("div"); pf.className = "avf pf";
      const av = document.createElement("div"); av.className = "pav disc";
      const fimg = document.createElement("img"); fimg.className = "avf-img"; fimg.alt = "";
      fimg.src = `/static/assets/frames/rank-${rank + 1}.svg`;
      pf.append(av, fimg);
      const shine = document.createElement("div"); shine.className = "shine";
      const spk = document.createElement("div"); spk.className = "spk";
      for (let i = 0; i < 7; i++) spk.appendChild(document.createElement("i"));
      shine.appendChild(spk);
      const name = document.createElement("div"); name.className = "pname";
      const pts = document.createElement("div"); pts.className = "ppts num";
      const wins = document.createElement("div"); wins.className = "pwins";
      card.append(frame);
            card.append(pf, name, pts, wins, shine);
      host.appendChild(card);
      cards[rank] = { card, av, name, pts, wins, key: "" };
    });
  }

  function renderBoard(top, animate) {
    top = top || [];
    cards.forEach((c, rank) => {
      const p = top[rank];
      if (!p) {
        c.card.classList.add("empty");
        c.av.textContent = "?"; c.av.style.background = "rgba(255,255,255,.08)";
        c.name.textContent = t("empty");
        c.pts.textContent = "";
        c.wins.textContent = "";
        c.key = "";
        return;
      }
      c.card.classList.remove("empty");
      const key = `${p.id}:${p.points}:${p.avatar}`;
      if (key !== c.key) {          // avatar (cached imgbb URL) may arrive later: only redraw when something changed
        SvgUI.avatar(c.av, p.name, p.avatar);
        c.name.textContent = p.name;
        c.pts.textContent = nf(p.points);
        const small = document.createElement("small"); small.textContent = t("pts");
        c.pts.appendChild(small);
        c.wins.textContent = `${nf(p.correct != null ? p.correct : p.wins)} ${p.correct != null ? "✔" : t("wins")}`;
        if (animate) { c.card.classList.remove("bump"); void c.card.offsetWidth; c.card.classList.add("bump"); }
      }
      c.key = key;
    });
  }

  // ====================================================================== ticker (text comes from the admin panel)
  function renderTicker() {
    const track = $("tk-track");
    const base = S.ticker.length ? S.ticker : t("tickerDefault");
    const list = S.notice ? [S.notice, ...base] : base;
    const key = JSON.stringify([list, S.tickerSpeed, S.lang]);
    if (key === S.tickerKey) return;
    S.tickerKey = key;
    const build = (sets) => {
      track.textContent = "";
      for (let r = 0; r < sets; r++) {
        list.forEach((text) => {
          const item = document.createElement("span"); item.className = "tk-item"; item.textContent = text;
          track.append(item, SvgUI.icon("icon-diamond", "tk-sep"));
        });
      }
    };
    build(1);
    const view = track.parentElement.clientWidth || 1500;
    const reps = Math.max(1, Math.ceil(view / Math.max(track.scrollWidth, 1)));
    build(reps * 2);                                  // two identical halves -> seamless -50% loop
    const half = track.scrollWidth / 2;
    track.style.setProperty("--tk-dur", Math.max(8, half / S.tickerSpeed) + "s");
    track.style.animation = "none"; void track.offsetWidth; track.style.animation = "";
  }

  // ====================================================================== websocket
  let ws = null, retry = 1000;
  function syncClock(msg) { if (msg.serverNow) S.offset = msg.serverNow - Date.now(); }

  function handle(msg) {
    syncClock(msg);
    // Sequential flow: a new question (or its loading screen) never starts while the celebration is still running.
    if ((S.seq.busy || S.intro.active) && (msg.type === "question" || msg.type === "loading")) { S.seq.pending = msg; return; }
    switch (msg.type) {
      case "intro": startIntro(msg); break;
      case "snapshot": {
        applyConfig(msg.config);
        S.board = msg.leaderboard || [];
        renderBoard(S.board, false);
        renderYesterday(msg.yesterday, false);
        if (msg.question && (msg.phase === "question" || msg.phase === "reveal")) {
          renderQuestion(msg.question, true);
          if (msg.phase === "reveal" && msg.reveal) {
            applyReveal(msg.reveal, true);
            if (msg.winner) applyWinner(msg.winner, true);
          }
        } else if (msg.phase === "loading") showLoading();
        else showIdle();
        break;
      }
      case "config": applyConfig(msg.config); break;
      case "idle": showIdle(); break;
      case "loading": showLoading(); break;
      case "question": renderQuestion(msg, false); break;
      case "timer":
        S.paused = !!msg.paused; S.endsAt = msg.endsAt; S.frozenMs = msg.remainingMs; S.durationMs = Math.max(1, msg.durationMs);
        SvgUI.timer.setPaused(S.paused);
        break;
      case "reveal": applyReveal(msg, false); break;
      case "winner": applyWinner(msg, false); break;
      case "dailyWinner": if (msg.winner) showDailyWinner(msg.winner); break;
      case "yesterday": renderYesterday(msg.winner, true); break;
      case "chat": addChat(msg.messages || []); break;
      case "leaderboard": S.board = msg.top || []; renderBoard(S.board, false); break;
      default: break; // "ping"
    }
  }

  function applyConfig(cfg) {
    if (!cfg) return;
    $("topic-chip").textContent = cfg.topic || "LIVE QUIZ";
    S.ticker = Array.isArray(cfg.ticker) ? cfg.ticker : [];
    S.tickerSpeed = cfg.tickerSpeed || 70;
    if (cfg.language && cfg.language !== S.lang) { S.lang = cfg.language; applyLanguage(); if (S.phase === "idle") showIdle(); }
    else renderTicker();
  }

  function wsSend(obj) { try { if (ws && ws.readyState === 1) ws.send(JSON.stringify(obj)); } catch (_) { /* socket closing: nothing to report */ } }

  // ====================================================================== Start Live opening (see intro.js)
  /** Opening animation + welcome audio. The server holds the first question back for the same time; anything that
   *  arrives earlier (question / loading) is parked and released only after the overlay has been fully removed. */
  function startIntro(msg) {
    if (!window.Intro || S.intro.active) return;
    const sid = String(msg.sid || "");
    S.intro.active = true; S.seq.pending = null;
    clearTimeout(S.intro.timer);
    S.intro.timer = setTimeout(endIntro, (msg.durationMs || 19000) + 6000);     // failsafe: the game must never stay parked
    Intro.start({ sid, durationMs: msg.durationMs, audioMs: msg.audioMs, topic: $("topic-chip").textContent })
      .then((res) => {
        // could not play (reduced motion / autoplay blocked): tell the server, which then shortens its wait if every screen says so
        if (!res.played && !res.aborted && res.reason !== "busy") wsSend({ type: "intro_skip", sid });
        endIntro();
      })
      .catch(() => { wsSend({ type: "intro_skip", sid }); endIntro(); });
  }

  function endIntro() {
    clearTimeout(S.intro.timer);
    if (!S.intro.active) return;
    S.intro.active = false;
    const next = S.seq.pending; S.seq.pending = null;
    if (next) handle(next);
  }

  function connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws`);
    let keepAlive = null;
    ws.onopen = () => {
      retry = 1000;
      // Render's free tier sleeps after 15 min without INBOUND traffic (client->server WebSocket
      // messages count). The server's own pings do not, so the open live screen sends one too.
      keepAlive = setInterval(() => { if (ws.readyState === 1) ws.send("ping"); }, 40000);
    };
    ws.onmessage = (e) => { try { handle(JSON.parse(e.data)); } catch (err) { console.error("bad event", err); } };
    ws.onclose = () => { clearInterval(keepAlive); setTimeout(connect, retry); retry = Math.min(retry * 1.7, 10000); };
    ws.onerror = () => ws.close();
  }

  // Web fonts arrive after the first layout; re-measure so text never clips with the final font.
  function refitAll() {
    const big = S.phase === "question" || S.phase === "reveal";
    SvgUI.fit($("q-text-inner"), big ? 56 : 54, big ? 26 : 30);
    document.querySelectorAll("#options .opt-text span").forEach((el) => SvgUI.fit(el, 40, 20));
    S.tickerKey = ""; renderTicker();
  }

  // ====================================================================== boot
  function setupSoundHint() {
    const hint = $("sound-hint");
    const unlock = async () => { if (await AudioPlayer.unlock()) hint.hidden = true; };
    ["pointerdown", "keydown", "touchstart"].forEach((ev) => addEventListener(ev, unlock, { once: false }));
    hint.addEventListener("click", unlock);
    AudioPlayer.unlock().then(() => {
      setTimeout(() => { hint.hidden = AudioPlayer.silent || AudioPlayer.running; }, 900);
    });
  }

  async function boot() {
    await SvgUI.init();
    buildBoard();
    decorate($("yesterday"), [4, 24, 4, 8], 14);
    decorate($("daily-card"), [8, 48, 8, 10], 20);
    decorate(document.querySelector("#winner-pop .wp-card"), [8, 48, 8, 12], 22);
    applyLanguage();
    showIdle();
    if (document.fonts) {
      document.fonts.ready.then(refitAll);
      document.fonts.addEventListener("loadingdone", refitAll);
    }
    setupSoundHint();
    requestAnimationFrame(tickLoop);
    connect();
    // /?intro=preview plays the opening once, without the server (to check it in OBS before going live)
    if (params.get("intro") === "preview" && window.Intro) {
      setTimeout(() => Intro.start({ sid: "preview-" + Date.now(), preview: true, durationMs: 19000, audioMs: 61000, topic: $("topic-chip").textContent }), 800);
    }
  }
  boot();
})();
