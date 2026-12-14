/* intro.js - "Start Live" opening: a code-drawn animation (DOM + SVG + one small canvas, no video file)
 * together with the 61 s welcome audio (frontend/assets/welcome_live.mp3).
 *
 *  Timeline (the server holds the first question back for the same `durationMs`, 19 s by default):
 *    0 s .......... animation + audio start together; the game's own music / SFX are held silent
 *    ~17.8 s ...... exit animation (1.2 s); the audio eases down to 25 % (soft background)
 *    ~19 s ........ overlay removed and cleaned up -> first question can start
 *    57 s ......... audio fades out (1 s), is stopped at 58 s, and the normal game music + SFX come back
 *
 *  Never plays twice for the same live session (sid remembered in localStorage), plays nothing when the
 *  audio cannot start (missing file / autoplay blocked) or when prefers-reduced-motion is on.
 *  Preview without a server:  /?intro=preview
 */
(() => {
  "use strict";
  const AUDIO_URL = "/static/assets/welcome_live.mp3";
  const LOGO_URL = "/static/assets/logo/quizvault-live-logo-1024.png";
  const EXIT_MS = 1200;                       // must match .qv-intro.out in intro.css
  const DUCK_LEVEL = 0.25, DUCK_MS = 1400;    // background level after the animation
  const FADE_LEAD_MS = 4000, FADE_MS = 1000;  // fade-out starts 4 s before the end of the file (57 s of 61 s)
  const KILL_MS = 400;                        // quick fade when the operator resets the round mid-opening
  const PLAY_TIMEOUT_MS = 4000;
  const STORE_KEY = "qvl_intro_sid";
  const mq = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };

  let run = null;            // overlay currently on screen
  let welcome = null;        // welcome audio session (outlives the overlay: it keeps playing softly)
  let starting = false, abortRequested = false, seenSid = "";

  const clamp01 = (v) => Math.max(0, Math.min(1, v));
  const master = () => (window.AudioPlayer && typeof AudioPlayer.master === "number" ? AudioPlayer.master : 1);
  const hold = (on) => { try { if (window.AudioPlayer && AudioPlayer.hold) AudioPlayer.hold(on); } catch (_) { /* audio is optional */ } };

  function alreadyPlayed(sid) {
    if (!sid) return false;
    if (sid === seenSid) return true;
    try { return localStorage.getItem(STORE_KEY) === sid; } catch (_) { return false; }
  }
  function remember(sid) {
    seenSid = sid;
    try { localStorage.setItem(STORE_KEY, sid); } catch (_) { /* storage blocked: the in-memory copy still guards this page load */ }
  }

  // ------------------------------------------------------------------ welcome audio
  async function openAudio(info) {
    if (window.AudioPlayer && AudioPlayer.silent) return { ok: true, audio: null };     // ?nosound=1: animation only
    const a = new Audio(AUDIO_URL);
    a.preload = "auto";
    a.volume = clamp01(master());
    try {
      await Promise.race([
        a.play(),
        new Promise((_, rej) => setTimeout(() => rej(new Error("timeout")), PLAY_TIMEOUT_MS)),
      ]);
    } catch (e) {
      if (e && e.name === "NotAllowedError") {
        // A normal browser tab blocks sound until the first click. The animation still plays; the audio joins on the first click.
        console.info("[intro] autoplay blocked - animation runs silently, click the page once to start the welcome audio");
        return { ok: true, audio: a, blocked: true };
      }
      console.info("[intro] welcome audio could not be played:", e && (e.name || e.message));
      try { a.pause(); a.removeAttribute("src"); a.load(); } catch (__) { /* ignore */ }
      return { ok: !!info.preview, audio: null };      // missing file / network (a silent preview is fine)
    }
    return { ok: true, audio: a };
  }

  function startWelcome(a, info, ducked) {
    const audioMs = info.audioMs || 61000;
    const fadeAt = Math.max(1000, audioMs - FADE_LEAD_MS);
    const w = { a, duckAt: ducked ? performance.now() - DUCK_MS : 0, killAt: 0, done: false, timer: 0, deadline: performance.now() + audioMs + 4000 };
    hold(true);                                   // game music + SFX wait until the welcome audio is over
    w.timer = setInterval(() => {
      const now = performance.now();
      const t = (a.currentTime || 0) * 1000;
      let v = 1;
      if (w.duckAt) v = 1 - (1 - DUCK_LEVEL) * clamp01((now - w.duckAt) / DUCK_MS);
      if (t >= fadeAt) v *= clamp01(1 - (t - fadeAt) / FADE_MS);
      if (w.killAt) v *= clamp01(1 - (now - w.killAt) / KILL_MS);
      a.volume = clamp01(v * master());
      if (a.ended || t >= fadeAt + FADE_MS || now > w.deadline || (w.killAt && now - w.killAt >= KILL_MS)) endWelcome(w);
    }, 50);
    a.addEventListener("ended", () => endWelcome(w));
    a.addEventListener("error", () => endWelcome(w));
    welcome = w;
  }

  function endWelcome(w) {
    if (!w || w.done) return;
    w.done = true;
    clearInterval(w.timer);
    try { w.a.pause(); w.a.removeAttribute("src"); w.a.load(); } catch (_) { /* ignore */ }
    if (welcome === w) welcome = null;
    hold(false);                                  // normal game music + SFX are back immediately
  }

  // ------------------------------------------------------------------ canvas sparks (one small canvas, ~30 fps, removed with the overlay)
  function makeSparks(canvas) {
    const c = canvas.getContext && canvas.getContext("2d");
    if (!c) return { burst() {}, stop() {} };
    const W = canvas.width, H = canvas.height;
    const sprite = document.createElement("canvas");
    sprite.width = sprite.height = 32;
    const sc = sprite.getContext("2d");
    if (sc) {
      const g = sc.createRadialGradient(16, 16, 0, 16, 16, 16);
      g.addColorStop(0, "rgba(255,246,201,1)"); g.addColorStop(0.35, "rgba(246,194,50,.55)"); g.addColorStop(1, "rgba(246,194,50,0)");
      sc.fillStyle = g; sc.fillRect(0, 0, 32, 32);
    }
    const P = [];
    const ambient = () => ({ x: Math.random() * W, y: H + 10 + Math.random() * 60, vx: (Math.random() - 0.5) * 0.3, vy: -(0.4 + Math.random() * 0.9), life: 0, max: 220 + Math.random() * 200, size: 8 + Math.random() * 14, loop: true });
    for (let i = 0; i < 44; i++) { const p = ambient(); p.life = Math.random() * p.max; p.y = Math.random() * H; P.push(p); }
    let raf = 0, last = 0, stopped = false;
    function frame(ts) {
      if (stopped) return;
      raf = requestAnimationFrame(frame);
      if (ts - last < 33) return;                 // ~30 fps is plenty for drifting dust
      last = ts;
      c.clearRect(0, 0, W, H);
      c.globalCompositeOperation = "lighter";
      for (let i = P.length - 1; i >= 0; i--) {
        const p = P[i];
        p.life += 1; p.x += p.vx; p.y += p.vy;
        if (p.life >= p.max) { if (p.loop) Object.assign(p, ambient()); else { P.splice(i, 1); continue; } }
        c.globalAlpha = Math.sin(Math.PI * (p.life / p.max)) * (p.loop ? 0.7 : 1);
        c.drawImage(sprite, p.x - p.size / 2, p.y - p.size / 2, p.size, p.size);
      }
      c.globalAlpha = 1;
    }
    raf = requestAnimationFrame(frame);
    return {
      burst(cx, cy, n) {
        for (let i = 0; i < n; i++) {
          const a = Math.random() * Math.PI * 2, s = 1.5 + Math.random() * 4.5;
          P.push({ x: cx, y: cy, vx: Math.cos(a) * s, vy: Math.sin(a) * s, life: 0, max: 50 + Math.random() * 40, size: 10 + Math.random() * 14, loop: false });
        }
      },
      stop() { stopped = true; cancelAnimationFrame(raf); P.length = 0; },
    };
  }

  // ------------------------------------------------------------------ overlay
  function buildOverlay(info) {
    const root = document.createElement("div");
    root.className = "qv-intro";
    root.setAttribute("aria-hidden", "true");
    const letters = [..."QuizVault Live"].map((ch, i) => (ch === " " ? '<span class="sp"></span>' : `<span style="--i:${i}">${ch}</span>`)).join("");
    root.innerHTML =
      '<canvas class="qv-fx" width="960" height="540"></canvas>' +
      '<div class="qv-glow"></div>' +
      '<div class="qv-beams"><i></i><i></i><i></i></div>' +
      '<div class="qv-emblem">' +
        '<svg class="qv-dial d1" viewBox="0 0 600 600"><circle cx="300" cy="300" r="286"/></svg>' +
        '<svg class="qv-dial d2" viewBox="0 0 600 600"><circle cx="300" cy="300" r="262"/></svg>' +
        `<img class="qv-logo" src="${LOGO_URL}" width="360" height="360" alt="" decoding="async">` +
        '<div class="qv-flare"><i></i></div>' +
      "</div>" +
      `<h1 class="qv-name">${letters}<b class="qv-shine"></b></h1>` +
      '<div class="qv-sub"><span class="qv-livepill"><i></i>LIVE QUIZ</span><span class="qv-topic"></span></div>' +
      '<ol class="qv-steps"><li><b>১</b>প্রশ্ন দেখুন</li><li><b>২</b>চ্যাটে A, B, C বা D লিখুন</li><li><b>৩</b>সবার আগে সঠিক উত্তর দিয়ে জিতুন</li></ol>' +
      '<div class="qv-start">কুইজ শুরু হচ্ছে<span>.</span><span>.</span><span>.</span></div>' +
      '<div class="qv-sound">🔊 ক্লিক করে সাউন্ড চালু করুন</div>' +
      '<div class="qv-wipe"></div>';
    root.querySelector(".qv-topic").textContent = String(info.topic || "General Knowledge").slice(0, 60);   // text, never HTML
    return root;
  }

  async function start(info) {
    info = info || {};
    if (run || starting) return { played: false, reason: "busy" };
    if (!info.preview && alreadyPlayed(info.sid)) return { played: false, reason: "already-played" };
    if (info.sid) remember(info.sid);
    if (mq.matches) return { played: false, reason: "reduced-motion" };
    const stage = document.getElementById("stage");
    if (!stage) return { played: false, reason: "no-stage" };

    starting = true; abortRequested = false;
    let audio;
    try { audio = await openAudio(info); } catch (_) { audio = { ok: false, audio: null }; }
    starting = false;
    if (abortRequested) {
      if (audio.audio) { try { audio.audio.pause(); } catch (_) { /* ignore */ } }
      return { played: false, aborted: true };
    }
    if (!audio.ok) return { played: false, reason: "audio-unavailable" };   // no error, the game just starts
    if (audio.audio && !audio.blocked) startWelcome(audio.audio, info);

    const total = Math.max(14000, Math.min(25000, info.durationMs || 19000));
    const t0 = performance.now();
    return new Promise((resolve) => {
      const root = buildOverlay(info);
      const sparks = makeSparks(root.querySelector(".qv-fx"));
      const timers = [];
      const later = (fn, ms) => { timers.push(setTimeout(fn, ms)); };
      let finished = false;
      const logo = root.querySelector(".qv-logo");

      function cleanup(aborted) {
        if (finished) return;
        finished = true;
        timers.forEach(clearTimeout);
        if (run && run.offSound) run.offSound();      // overlay is gone: no more click-to-enable-sound
        sparks.stop();
        root.remove();                                   // no overlay, canvas, timer or listener survives
        run = null;
        requestAnimationFrame(() => resolve({ played: true, aborted: !!aborted }));
      }
      function beginExit() {
        if (finished) return;
        root.classList.add("out");
        if (welcome) welcome.duckAt = performance.now();  // audio eases down to the soft background level
        const onEnd = (e) => { if (e.target === root && e.animationName === "qvOut") { root.removeEventListener("animationend", onEnd); later(() => cleanup(false), 60); } };
        root.addEventListener("animationend", onEnd);
        later(() => cleanup(false), EXIT_MS + 400);      // safety net if animationend never arrives
      }

      run = { root, abort() { cleanup(true); } };
      stage.appendChild(root);
      if (audio.audio && audio.blocked) armSoundOnClick(audio.audio, info, root, () => finished, () => performance.now() - t0);
      const go = () => {
        if (finished) return;
        root.classList.add("run");
        later(() => sparks.burst(480, 215, 40), 900);
        later(() => sparks.burst(480, 400, 24), 3000);
        later(beginExit, total - EXIT_MS);
      };
      // start the motion once the logo is decoded (no pop-in), but never wait longer than 1.2 s
      let started = false;
      const kick = () => { if (!started) { started = true; requestAnimationFrame(go); } };
      if (logo && logo.decode) logo.decode().then(kick, kick); else kick();
      setTimeout(kick, 1200);
    });
  }

  /** Autoplay was blocked: the first click/key press starts the welcome audio, aligned with where the animation is by then. */
  function armSoundOnClick(a, info, root, overlayGone, elapsedMs) {
    root.classList.add("need-sound");
    const events = ["pointerdown", "keydown", "touchstart"];
    const off = () => events.forEach((ev) => removeEventListener(ev, onTap, true));
    const onTap = () => {
      off();
      root.classList.remove("need-sound");
      const el = elapsedMs();
      if (el > (info.audioMs || 61000) - FADE_LEAD_MS - 1500 || welcome) return;   // too late to be useful
      try { a.currentTime = el / 1000; } catch (_) { /* not seekable yet: starts from 0 */ }
      a.play().then(() => { if (!welcome) startWelcome(a, info, overlayGone()); }).catch(() => { /* still blocked: stay silent */ });
    };
    events.forEach((ev) => addEventListener(ev, onTap, true));
    run && (run.offSound = off);
  }

  /** Operator reset / End Live while the opening is running: remove everything now, fade the audio quickly. */
  function abort() {
    if (starting) abortRequested = true;
    if (run) { if (run.offSound) run.offSound(); run.abort(); }
    if (welcome && !welcome.killAt) welcome.killAt = performance.now();
  }

  window.Intro = { start, abort, alreadyPlayed, get active() { return !!run || starting; } };
})();
