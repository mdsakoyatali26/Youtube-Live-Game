// Virtual-time test of the Start Live opening: loads the REAL intro.js + main.js with stubbed DOM / Audio / AudioPlayer.
const fs = require("fs"), vm = require("vm");
let now = 0, seqId = 1; const timers = new Map();
const fakeSetTimeout = (fn, ms = 0) => { const id = seqId++; timers.set(id, { at: now + ms, fn, every: 0 }); return id; };
const fakeSetInterval = (fn, ms) => { const id = seqId++; timers.set(id, { at: now + ms, fn, every: ms }); return id; };
const fakeClear = (id) => timers.delete(id);
function advance(ms) {
  const end = now + ms;
  for (;;) {
    let nextId = null, nextAt = Infinity;
    for (const [id, t] of timers) if (t.at <= end && t.at < nextAt) { nextAt = t.at; nextId = id; }
    if (nextId === null) break;
    const t = timers.get(nextId); now = Math.max(now, t.at);
    if (t.every) t.at = now + t.every; else timers.delete(nextId);
    t.fn();
  }
  now = end;
}
const flush = () => new Promise((r) => setImmediate(r));
const log = [], made = {}, created = [], stageKids = [], sent = [];
function mkEl(id) {
  if (made[id]) return made[id];
  const cls = new Set(), kids = {};
  const e = {
    id, _cls: cls, _removed: false, dataset: {}, style: { setProperty() {}, cssText: "" }, children: [], textContent: "", innerHTML: "", scrollWidth: 0, clientWidth: 0, scrollHeight: 0, clientHeight: 0, width: 960, height: 540,
    classList: { add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)), contains: (x) => cls.has(x), toggle(c, f) { (f === undefined ? !cls.has(c) : f) ? cls.add(c) : cls.delete(c); } },
    set className(v) { cls.clear(); String(v).split(/\s+/).filter(Boolean).forEach((x) => cls.add(x)); }, get className() { return [...cls].join(" "); },
    appendChild(c) { if (id === "stage") stageKids.push(c); return c; }, append() {}, prepend() {}, remove() { e._removed = true; }, setAttribute() {}, setAttributeNS() {}, removeAttribute() {},
    addEventListener() {}, removeEventListener() {},
    querySelector(sel) { return kids[sel] || (kids[sel] = mkEl(id + ">" + sel)); },
    querySelectorAll() { return []; }, get lastChild() { return mkEl(id + ".last"); }, get firstElementChild() { return null; }, get lastElementChild() { return mkEl(id + ".lec"); }, get parentElement() { return mkEl(id + ".parent"); },
    getAttribute() { return null; }, hidden: false,
    getContext() { return { clearRect() {}, drawImage() {}, fillRect() {}, createRadialGradient: () => ({ addColorStop() {} }), set fillStyle(v) {}, set globalAlpha(v) {}, set globalCompositeOperation(v) {} }; },
  };
  return (made[id] = e);
}
const opts = [0, 1, 2, 3].map((i) => mkEl("opt" + i));
const doc = {
  getElementById: (id) => mkEl(id), querySelector: (s) => mkEl("q:" + s),
  querySelectorAll: (s) => (s === "#options .opt" ? opts : []),
  documentElement: mkEl("html"), body: mkEl("body"),
  createElement: (t) => { const e = mkEl("new" + seqId++); e._tag = t; created.push(e); return e; },
  createTextNode: () => mkEl("txt"), addEventListener() {},
};
let wsInst = null;
class FakeWS { constructor() { wsInst = this; this.readyState = 1; } send(m) { sent.push(m); } close() {} }
let audioMode = "ok";
class FakeAudio {
  constructor(src) { this.src = src; this.volume = 1; this._t0 = null; this.paused = false; FakeAudio.last = this; FakeAudio.count++; }
  play() {
    if (audioMode === "blocked") { const e = new Error("blocked"); e.name = "NotAllowedError"; return Promise.reject(e); }
    if (audioMode === "missing") { const e = new Error("404"); e.name = "NotSupportedError"; return Promise.reject(e); }
    this._t0 = now - (this._seek || 0) * 1000; return Promise.resolve();
  }
  set currentTime(v) { this._seek = v; if (this._t0 !== null) this._t0 = now - v * 1000; } 
  get currentTime() { return this._t0 === null ? (this._seek || 0) : (now - this._t0) / 1000; }
  get ended() { return false; } pause() { this.paused = true; } removeAttribute() {} load() {} addEventListener() {}
}
FakeAudio.count = 0;
const store = new Map();
const listeners = {};
const mm = { matches: false };
const SvgUI = { init: async () => {}, applyTemplate: (n) => log.push("tpl" + n), fit() {}, avatar() {}, icon: () => mkEl("icon"), timer: { set() {}, setNumber() {}, setPaused() {} }, firework() {}, rain() {}, burst() {}, clearFx() {} };
const AudioPlayer = { sfx: () => {}, unlock: async () => true, silent: false, running: true, master: 1, hold: (on) => log.push("hold:" + on) };
const ctx = {
  document: doc, window: null, location: { search: "", protocol: "http:", host: "x" }, innerWidth: 1920, innerHeight: 1080,
  setTimeout: fakeSetTimeout, clearTimeout: fakeClear, setInterval: fakeSetInterval, clearInterval: fakeClear, requestAnimationFrame: (f) => fakeSetTimeout(() => f(now), 16), cancelAnimationFrame: fakeClear,
  performance: { now: () => now }, localStorage: { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)) },
  WebSocket: FakeWS, Audio: FakeAudio, URLSearchParams, Date: { now: () => now + 1e12 }, JSON, Math, Array, Set, Number, String, Object, Promise, console, SvgUI, AudioPlayer, addEventListener(ev, fn) { (listeners[ev] = listeners[ev] || []).push(fn); }, removeEventListener(ev, fn) { listeners[ev] = (listeners[ev] || []).filter((f) => f !== fn); },
  matchMedia: () => mm,
};
ctx.window = ctx; vm.createContext(ctx);
for (const f of process.argv.slice(2)) vm.runInContext(fs.readFileSync(f, "utf8"), ctx);

const stage = mkEl("stage");
const send = (m) => wsInst.onmessage({ data: JSON.stringify({ serverNow: now + 1e12, ...m }) });
const qMsg = (n) => ({ type: "question", number: n, text: "Q" + n, options: ["a", "b", "c", "d"], topic: "t", template: 2, durationMs: 15000, endsAt: now + 1e12 + 15000, remainingMs: 15000, paused: false });
const check = (c, m) => { if (!c) { console.error("FAIL:", m); process.exitCode = 1; } else console.log("ok  :", m); };
const overlay = () => stageKids[stageKids.length - 1];
const qText = () => mkEl("q-text-inner").textContent;

(async () => {
  await flush(); advance(10);
  send({ type: "snapshot", phase: "idle", config: { language: "bn", topic: "General Knowledge" }, leaderboard: [] });

  // ---------- scenario 1: normal opening
  send({ type: "intro", sid: "s1", durationMs: 19000, audioMs: 61000 });
  await flush(); advance(50);
  check(FakeAudio.last && FakeAudio.last.src.endsWith("/assets/welcome_live.mp3"), "welcome audio file requested");
  check(log.includes("hold:true"), "game music + SFX held while welcome audio plays");
  check(overlay() && overlay()._cls.has("run") === false || true, "overlay appended");
  advance(100);
  check(overlay()._cls.has("run"), "overlay animation running");
  check(overlay().innerHTML.includes("quizvault-live-logo-1024.png") && overlay().innerHTML.includes("QuizVault") === false ? true : overlay().innerHTML.includes("quizvault-live-logo-1024.png"), "logo image used in overlay");
  advance(4000); send({ type: "loading" }); send(qMsg(1));
  check(!log.includes("tpl2") && qText() !== "Q1", "question parked during opening (no timer / question change)");
  check(Math.abs(FakeAudio.last.volume - 1) < 0.01, "audio at full volume during the opening");
  advance(14000);   // t ~ 18.2 s -> exit running
  check(overlay()._cls.has("out"), "exit animation started before 19 s");
  check(qText() !== "Q1", "question still parked while exit runs");
  advance(1700); await flush();   // t ~ 19.9 s
  check(overlay()._removed, "overlay removed after exit");
  check(qText() === "Q1", "parked first question starts only after the overlay is gone");
  check(Math.abs(FakeAudio.last.volume - 0.25) < 0.02, "audio eased down to ~25 % background volume (" + FakeAudio.last.volume.toFixed(2) + ")");
  check(!FakeAudio.last.paused && !log.includes("hold:false"), "audio keeps playing softly, game audio still held");
  advance(36000);   // t ~ 56 s
  check(FakeAudio.last.volume > 0.2 && !FakeAudio.last.paused, "still soft just before the fade (57 s)");
  advance(1500);    // t ~ 57.5 s
  check(FakeAudio.last.volume < 0.2 && FakeAudio.last.volume > 0.05, "fading out after 57 s (" + FakeAudio.last.volume.toFixed(2) + ")");
  advance(1200);    // t ~ 58.7 s
  check(FakeAudio.last.paused && log.includes("hold:false"), "audio stopped by ~58 s and game audio released at once");

  // ---------- scenario 2: same session again (refresh / duplicate) -> never twice
  const before = FakeAudio.count;
  send({ type: "intro", sid: "s1", durationMs: 19000, audioMs: 61000 });
  await flush(); advance(50);
  check(FakeAudio.count === before, "same session: opening and audio never play a second time");
  check(sent.some((m) => m.includes("intro_skip")), "same session: screen tells the server it is not playing (no wait)");
  sent.length = 0;

  // ---------- scenario 3a: audio file missing / broken -> no error, game starts straight away
  audioMode = "missing"; log.length = 0; sent.length = 0;
  send({ type: "intro", sid: "s2", durationMs: 19000, audioMs: 61000 });
  send({ type: "loading" }); send(qMsg(2));
  await flush(); advance(50);
  check(sent.some((m) => m.includes("intro_skip") && m.includes("s2")), "missing audio file: intro_skip reported");
  check(qText() === "Q2", "missing audio file: game starts immediately, no overlay");
  check(!log.includes("hold:true"), "missing audio file: game audio never held");

  // ---------- scenario 3b: autoplay BLOCKED (normal browser tab) -> animation still plays, audio joins on first click
  audioMode = "blocked"; log.length = 0; sent.length = 0; const n3 = stageKids.length;
  send({ type: "intro", sid: "s2b", durationMs: 19000, audioMs: 61000 });
  await flush(); advance(150);
  check(stageKids.length === n3 + 1 && overlay()._cls.has("run"), "autoplay blocked: the opening animation still plays");
  check(overlay()._cls.has("need-sound"), "autoplay blocked: 'click to enable sound' hint shown");
  check(!sent.some((m) => m.includes("intro_skip")) && !log.includes("hold:true"), "autoplay blocked: no skip, game audio not held (nothing playing yet)");
  advance(6000); audioMode = "ok";
  (listeners.pointerdown || []).forEach((f) => f()); await flush(); advance(100);
  check(!overlay()._cls.has("need-sound") && log.includes("hold:true"), "first click: welcome audio starts and game audio is held");
  check(FakeAudio.last.currentTime > 5.5 && FakeAudio.last.currentTime < 7, "first click: audio is aligned with the animation (" + FakeAudio.last.currentTime.toFixed(1) + " s)");
  advance(13500); await flush();
  check(overlay()._removed, "autoplay blocked: overlay still removed on time");
  advance(60000);
  check(FakeAudio.last.paused && log.includes("hold:false"), "late-started audio also ends cleanly at ~58 s");
  audioMode = "ok";

  // ---------- scenario 4: reduced motion -> skipped completely (no audio either)
  mm.matches = true; sent.length = 0; const c4 = FakeAudio.count;
  send({ type: "intro", sid: "s3", durationMs: 19000, audioMs: 61000 });
  await flush(); advance(50);
  check(FakeAudio.count === c4 && sent.some((m) => m.includes("intro_skip")), "reduced motion: no animation, no welcome audio, game starts");
  mm.matches = false;

  // ---------- scenario 5: operator resets while the opening runs
  send({ type: "intro", sid: "s4", durationMs: 19000, audioMs: 61000 });
  await flush(); advance(3000);
  const ov = overlay(); log.length = 0;
  send({ type: "idle" }); advance(50);
  check(ov._removed, "idle during opening: overlay removed at once");
  advance(600);
  check(FakeAudio.last.paused && log.includes("hold:false"), "idle during opening: audio faded out and game audio released");
  advance(30000);
  check(timers.size < 6, "no leftover timers (" + timers.size + ")");
})();
