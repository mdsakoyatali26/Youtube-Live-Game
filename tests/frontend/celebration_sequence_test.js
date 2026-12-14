// Virtual-time test of the live-screen sequencer (no browser needed): loads the REAL main.js with stubbed DOM/SvgUI/Audio.
const fs = require("fs"), vm = require("vm");
let now = 0, seqId = 1; const timers = new Map();
const fakeSetTimeout = (fn, ms = 0) => { const id = seqId++; timers.set(id, { at: now + ms, fn }); return id; };
const fakeClear = (id) => timers.delete(id);
function advance(ms) {
  const end = now + ms;
  for (;;) {
    let nextId = null, nextAt = Infinity;
    for (const [id, t] of timers) if (t.at <= end && t.at < nextAt) { nextAt = t.at; nextId = id; }
    if (nextId === null) break;
    const t = timers.get(nextId); timers.delete(nextId); now = Math.max(now, t.at); t.fn();
  }
  now = end;
}
const log = [];
const made = {};
function mkEl(id) {
  if (made[id]) return made[id];
  const cls = new Set(); const kids = {};
  const e = {
    id, _cls: cls, dataset: {}, style: { setProperty() {}, cssText: "" }, children: [], textContent: "", scrollWidth: 0, clientWidth: 0, scrollHeight: 0, clientHeight: 0,
    classList: { add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)), contains: (x) => cls.has(x), toggle(c, f) { (f === undefined ? !cls.has(c) : f) ? cls.add(c) : cls.delete(c); } },
    set className(v) { cls.clear(); String(v).split(/\s+/).filter(Boolean).forEach((x) => cls.add(x)); }, get className() { return [...cls].join(" "); },
    appendChild(c) { return c; }, append() {}, prepend() {}, remove() {}, setAttribute() {}, setAttributeNS() {}, removeAttribute() {},
    addEventListener() {}, removeEventListener() {},
    querySelector(sel) { return kids[sel] || (kids[sel] = mkEl(id + ">" + sel)); },
    querySelectorAll() { return []; }, get lastChild() { return mkEl(id + ".last"); }, get firstElementChild() { return null; }, get lastElementChild() { return mkEl(id + ".lec"); }, get parentElement() { return mkEl(id + ".parent"); },
    getAttribute() { return null; }, hidden: false,
  };
  return (made[id] = e);
}
const opts = [0, 1, 2, 3].map((i) => { const o = mkEl("opt" + i); o.querySelector(".opt-text span"); return o; });
const pcards = [];
const doc = {
  getElementById: (id) => mkEl(id),
  querySelector: (s) => mkEl("q:" + s),
  querySelectorAll: (s) => (s === "#options .opt" ? opts : s.startsWith("#podium .pcard") ? pcards : []),
  documentElement: mkEl("html"), body: mkEl("body"), createElement: () => mkEl("new" + seqId++), createTextNode: () => mkEl("txt"),
  addEventListener() {},
};
let wsInst = null;
class FakeWS { constructor() { wsInst = this; this.readyState = 1; } send() {} close() {} }
const events = [];
const SvgUI = {
  init: async () => {}, applyTemplate: (n) => log.push("tpl" + n), fit() {}, avatar() {}, icon: () => mkEl("icon"),
  timer: { set() {}, setNumber() {}, setPaused() {} },
  firework: () => log.push("firework"), rain: () => log.push("rain"), burst: () => log.push("burst"), clearFx: () => log.push("clearFx"),
};
const AudioPlayer = { sfx: (n) => log.push("sfx:" + n), unlock: async () => true, silent: true, running: false };
const ctx = {
  document: doc, window: null, location: { search: "", protocol: "http:", host: "x" }, innerWidth: 1920, innerHeight: 1080,
  setTimeout: fakeSetTimeout, clearTimeout: fakeClear, setInterval: () => 0, clearInterval() {}, requestAnimationFrame: (f) => fakeSetTimeout(() => f(now), 16),
  WebSocket: FakeWS, URLSearchParams, Date: { now: () => now + 1e12 }, JSON, Math, Array, Set, Number, String, Object, Promise, console, SvgUI, AudioPlayer, addEventListener() {},
  matchMedia: () => ({ matches: false }),
};
ctx.window = ctx; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), ctx);

const pop = mkEl("winner-pop"), banner = mkEl("banner"), stage = mkEl("stage");
const send = (m) => wsInst.onmessage({ data: JSON.stringify({ serverNow: now + 1e12, ...m }) });
const qMsg = (n) => ({ type: "question", number: n, text: "Q" + n, options: ["a", "b", "c", "d"], topic: "t", template: 2, durationMs: 15000, endsAt: now + 1e12 + 15000, remainingMs: 15000, paused: false });
const check = (c, m) => { if (!c) { console.error("FAIL:", m); process.exitCode = 1; } else console.log("ok  :", m); };

(async () => {
await new Promise((r) => setImmediate(r));
advance(10); // boot
send({ type: "snapshot", phase: "idle", config: { language: "bn" }, leaderboard: [] });

// ---------- scenario 1: correct answer -> celebration -> next question strictly after cleanup
send(qMsg(1)); advance(50);
check(stage._cls.has("calm"), "calm window active while question enters");
advance(1600); check(!stage._cls.has("calm"), "calm window ends by itself");
check(!stage._cls.has("enter-q"), "enter-q class removed after entrance");
send({ type: "reveal", number: 1, correctIndex: 1, correctText: "b", explanation: "", timedOut: false });
send({ type: "winner", messageId: "m1", name: "Rina", avatar: "", text: "B", elapsedMs: 2100, points: 20, othersCorrect: 2, leaderboard: [] });
advance(800); check(pop._cls.has("show"), "overlay shown ~0.7 s after reveal");
advance(3300); check(pop._cls.has("leave") && !pop._cls.has("show"), "overlay exit starts after 3.3 s visible");
// a NEW question arrives while the overlay is still exiting -> must be parked
log.length = 0; send({ type: "loading" }); send(qMsg(2));
check(!log.includes("tpl2") && mkEl("q-text-inner").textContent !== "Q2", "next question is parked while celebration runs");
advance(100); check(pop._cls.has("leave"), "overlay still exiting (cleanup not yet done)");
advance(900); // exit fallback + cleanup
check(!pop._cls.has("leave") && !pop._cls.has("show"), "overlay classes removed after exit");
check(log.includes("clearFx"), "effect nodes cleaned up after exit");
check(mkEl("q-text-inner").textContent !== "Q2", "question still not rendered until bump finished");
advance(1100);
check(mkEl("q-text-inner").textContent === "Q2", "parked question rendered after the full sequence");
check(log.indexOf("clearFx") < log.indexOf("tpl2"), "order: cleanup -> next question");
advance(1700);

// ---------- scenario 2: nobody correct -> no overlay / confetti, normal next question
log.length = 0;
send({ type: "reveal", number: 2, correctIndex: 0, correctText: "a", explanation: "", timedOut: true });
send({ type: "winner", messageId: "x", name: "Ghost", avatar: "", text: "A", elapsedMs: 1, points: 1, othersCorrect: 0, leaderboard: [] }); // must be ignored
advance(6000);
check(!pop._cls.has("show") && !pop._cls.has("leave"), "timeout: overlay never shown");
check(!["firework", "rain", "burst", "sfx:celebrate"].some((x) => log.includes(x)), "timeout: no fireworks / confetti / celebrate sound");
send({ type: "loading" }); send(qMsg(3)); advance(50);
check(mkEl("q-text-inner").textContent === "Q3", "timeout: next question starts immediately in normal flow");

// ---------- scenario 3: admin resets during celebration -> immediate idle, nothing left
send({ type: "reveal", number: 3, correctIndex: 0, correctText: "a", explanation: "", timedOut: false });
send({ type: "winner", messageId: "m3", name: "Tom", avatar: "", text: "A", elapsedMs: 900, points: 10, othersCorrect: 0, leaderboard: [] });
advance(2000); log.length = 0; send({ type: "idle" }); advance(10);
check(!pop._cls.has("show") && !pop._cls.has("leave"), "idle during celebration: overlay removed at once");
check(log.includes("clearFx"), "idle during celebration: effects cleared");
advance(8000); check(timers.size < 6, "no runaway timers after abort (" + timers.size + " pending)");

})();
