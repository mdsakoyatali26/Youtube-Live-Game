/* intro.js - "Start Live" opening animation (code only, no video file).
 *
 * The backend sends {type:"intro", id, durationMs, audioUrl} when the host starts a live session and holds the first
 * question for that long. This module plays the HTML/CSS animation (css/intro.css) together with
 * frontend/assets/welcome_live.mp3 (see AudioPlayer.welcome) and removes everything again at the end.
 *
 * The animation always runs (the audio is a bonus): a missing mp3, blocked autoplay or ?nosound=1 only mean "no sound".
 * If autoplay is blocked, the first click / key press on the page starts the audio from the matching position.
 * It resolves false - and the caller tells the backend it can stop waiting - only when prefers-reduced-motion is on.
 * It never throws, and it never plays twice for the same session id (sessionStorage guards a refresh).
 *
 * Preview without a backend:  /?intro=preview  (plays the animation once; audio only if the browser allows it).
 */
(() => {
  "use strict";
  const root = document.getElementById("intro");
  const EXIT_MS = 1600;          // length of the .leave exit animation (see css/intro.css)
  const KEY = "qv_intro_played";
  const TAGS = { bn: "লাইভ কুইজ শো", en: "THE LIVE QUIZ SHOW" };

  let timers = [], active = false, done = null, lateOff = null;
  const RM = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };

  const store = {
    get() { try { return sessionStorage.getItem(KEY) || ""; } catch (_) { return ""; } },
    set(v) { try { sessionStorage.setItem(KEY, String(v)); } catch (_) {} },
  };

  function buildSparks() {
    const host = document.getElementById("in-sparks");
    if (!host) return;
    host.textContent = "";
    const frag = document.createDocumentFragment();
    for (let i = 0; i < 38; i++) {
      const el = document.createElement("i");
      const size = 6 + Math.random() * 14;
      el.style.setProperty("--x", (Math.random() * 1920).toFixed(0) + "px");
      el.style.setProperty("--s", size.toFixed(1) + "px");
      el.style.setProperty("--dx", ((Math.random() - 0.5) * 220).toFixed(0) + "px");
      el.style.setProperty("--d", (7 + Math.random() * 7).toFixed(1) + "s");
      el.style.setProperty("--t", (Math.random() * 7 - 6.5 + 7).toFixed(1) + "s");   // 0.5 .. 7.5 s start offsets
      frag.appendChild(el);
    }
    host.appendChild(frag);
  }

  function clearTimers() { timers.forEach(clearTimeout); timers = []; }

  function finish() {
    clearTimers();
    if (root) {
      root.classList.remove("show", "run", "leave");
      const host = document.getElementById("in-sparks");
      if (host) host.textContent = "";
    }
    active = false;
    if (lateOff) { lateOff(); lateOff = null; }                       // opening is over: a later click must not start the audio
    const resolve = done; done = null;
    if (resolve) resolve();
  }

  /** Autoplay was blocked: the first user gesture while the opening is on screen starts the audio from the right second. */
  function armLateAudio(totalMs, url, t0) {
    const events = ["pointerdown", "keydown", "touchstart"];
    const off = () => events.forEach((ev) => removeEventListener(ev, onGesture, true));
    const onGesture = async () => {
      off();
      if (!active) return;
      const elapsed = (performance.now() - t0) / 1000;
      try { await window.AudioPlayer.unlock(); await window.AudioPlayer.welcome.start(totalMs / 1000, url, elapsed); } catch (_) {}
    };
    events.forEach((ev) => addEventListener(ev, onGesture, { capture: true }));
    lateOff = off;
  }

  /** Quick exit (Reset round / End Live while the opening is on screen). */
  function abort() {
    if (!active) return;
    try { window.AudioPlayer.welcome.stop(0.6); } catch (_) {}
    clearTimers();
    root.classList.add("leave");
    timers.push(setTimeout(finish, 900));
  }

  /**
   * @param {{id:any, durationMs:number, audioUrl?:string}} msg
   * @param {{lang?:string, preview?:boolean}} opts
   * @returns {Promise<boolean>} true = the opening ran (or already ran for this id); false = skipped (reduced motion)
   */
  async function play(msg, opts = {}) {
    try {
      if (!root || active) return true;
      const id = String(msg.id);
      if (!opts.preview && store.get() === id) return true;           // same session: never twice (refresh, duplicate event)
      if (RM.matches) return false;                                   // reduced motion: straight to the game (backend is told)
      const total = Math.max(8000, Math.min(30000, Number(msg.durationMs) || 19000));

      active = true;
      if (!opts.preview) store.set(id);
      const t0 = performance.now();
      // Audio never blocks the picture: it starts in parallel; if the browser refuses, the first click starts it later.
      Promise.resolve().then(() => window.AudioPlayer.welcome.start(total / 1000, msg.audioUrl)).catch(() => false).then((ok) => {
        if (!ok && active && msg.audio !== false) armLateAudio(total, msg.audioUrl, t0);
      });
      document.getElementById("in-tag").textContent = TAGS[opts.lang] || TAGS.bn;
      buildSparks();
      root.classList.remove("run", "leave");
      root.classList.add("show");
      void root.offsetWidth;                                          // restart the CSS timeline from 0
      root.classList.add("run");
      timers.push(setTimeout(() => root.classList.add("leave"), total - EXIT_MS));
      timers.push(setTimeout(finish, total));
      await new Promise((resolve) => { done = resolve; });
      return true;
    } catch (err) {
      console.warn("intro skipped", err);
      try { finish(); } catch (_) {}
      return false;
    }
  }

  window.Intro = { play, abort, get active() { return active; } };
})();
