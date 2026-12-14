/* audio_player.js - music and happy sound effects only (no voice / speech anywhere).
 *
 *  * Background music: a calm generative loop synthesised live with the Web Audio API, so there is
 *    no audio file and nothing a Content-ID system can claim. To use your own track instead, drop a
 *    file you hold the licence for at frontend/assets/audio/background.mp3 - it is picked up automatically
 *    (YouTube Audio Library tracks and other copyright-free music are fine).
 *  * Sound effects are synthesised too. Optional overrides: frontend/assets/audio/<name>.mp3 for any of the
 *    names in SFX below (whoosh, tick, lock, correct, timeout, pop, celebrate, fanfare).
 *  * "celebrate" is the festive jingle (bells + cheering) played when the fastest correct viewer appears;
 *    the background music dips briefly so it stays clear.
 *
 *  * Start Live opening: AudioPlayer.welcome plays frontend/assets/welcome_live.mp3 (about 61 s). While it plays the
 *    game music is gated off; after the opening animation it continues at ~25 % volume, fades out at ~57 s and then
 *    the normal game music opens again. SFX keep working the whole time.
 *
 *  URL options: ?nosound=1 (silent), ?music=0 (no music), ?vol=0.5 (master volume 0..1)
 */
(() => {
  "use strict";
  const params = new URLSearchParams(location.search);
  const SILENT = params.get("nosound") === "1";
  const MUSIC_ENABLED = params.get("music") !== "0";
  const MASTER = Math.max(0, Math.min(1, parseFloat(params.get("vol") || "1") || 1));
  const MUSIC_LEVEL = 0.2;
  const DUCK_LEVEL = 0.07;

  const WELCOME_URL = "/static/assets/welcome_live.mp3";
  const WELCOME_TAIL_LEVEL = 0.25;   // background volume after the opening animation has left the screen
  const WELCOME_FADE_AT = 56.6;      // seconds into the file: start fading (before the closing tag of the audio)
  const WELCOME_FADE_LEN = 1.4;      // ... and stop ~58 s

  let ctx = null, master = null, musicBus = null, musicGate = null, sfxBus = null, noiseBuf = null, welcome = null;
  let musicStarted = false, musicTimer = null, mediaMusic = null, duckUntil = 0;
  const overrides = {};

  function ensure() {
    if (SILENT) return null;
    if (ctx) return ctx;
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    ctx = new AC();
    master = ctx.createGain(); master.gain.value = MASTER; master.connect(ctx.destination);
    musicGate = ctx.createGain(); musicGate.gain.value = 1; musicGate.connect(master);   // closed while the welcome audio plays
    musicBus = ctx.createGain(); musicBus.gain.value = MUSIC_LEVEL; musicBus.connect(musicGate);
    sfxBus = ctx.createGain(); sfxBus.gain.value = 0.9; sfxBus.connect(master);
    return ctx;
  }

  // ------------------------------------------------------------------ synthesis helpers
  function tone({ freq, start = 0, dur = 0.3, type = "sine", gain = 0.3, attack = 0.01, bus = sfxBus, slideTo = null, lp = null }) {
    const t0 = ctx.currentTime + start;
    const osc = ctx.createOscillator();
    const g = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, t0);
    if (slideTo) osc.frequency.exponentialRampToValueAtTime(slideTo, t0 + dur);
    g.gain.setValueAtTime(0.0001, t0);
    g.gain.exponentialRampToValueAtTime(gain, t0 + attack);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    let node = osc;
    if (lp) {
      const f = ctx.createBiquadFilter(); f.type = "lowpass"; f.frequency.value = lp;
      osc.connect(f); node = f;
    }
    node.connect(g); g.connect(bus);
    osc.start(t0); osc.stop(t0 + dur + 0.05);
  }

  function noise({ start = 0, dur = 0.2, gain = 0.2, type = "highpass", freq = 2000, q = 0.7, swell = 0, tremolo = 0 }) {
    if (!noiseBuf) {
      noiseBuf = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
      const d = noiseBuf.getChannelData(0);
      for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    }
    const t0 = ctx.currentTime + start;
    const src = ctx.createBufferSource(); src.buffer = noiseBuf; src.loop = true;
    const f = ctx.createBiquadFilter(); f.type = type; f.frequency.value = freq; f.Q.value = q;
    const g = ctx.createGain();
    g.gain.setValueAtTime(0.0001, t0);
    g.gain.exponentialRampToValueAtTime(gain, t0 + (swell || 0.005));
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    src.connect(f); f.connect(g);
    if (tremolo) {  // clapping texture
      const lfo = ctx.createOscillator(), depth = ctx.createGain();
      lfo.frequency.value = tremolo; depth.gain.value = gain * 0.6;
      lfo.connect(depth); depth.connect(g.gain); lfo.start(t0); lfo.stop(t0 + dur + 0.05);
    }
    g.connect(sfxBus);
    src.start(t0, Math.random()); src.stop(t0 + dur + 0.05);
  }

  function bell(freq, start, dur = 0.9, gain = 0.16) {
    tone({ freq, start, dur, type: "sine", gain, attack: 0.005 });
    tone({ freq: freq * 2.01, start, dur: dur * 0.6, type: "sine", gain: gain * 0.45, attack: 0.005 });
    tone({ freq: freq * 3.02, start, dur: dur * 0.3, type: "triangle", gain: gain * 0.2, attack: 0.005 });
  }

  function duck(seconds) {
    if (!ctx) return;
    duckUntil = Math.max(duckUntil, ctx.currentTime + seconds);
    musicBus.gain.cancelScheduledValues(ctx.currentTime);
    musicBus.gain.setTargetAtTime(DUCK_LEVEL, ctx.currentTime, 0.08);
    musicBus.gain.setTargetAtTime(MUSIC_LEVEL, ctx.currentTime + seconds, 0.5);
  }

  const SFX = {
    tick() { tone({ freq: 1100, dur: 0.07, type: "square", gain: 0.07, lp: 3000 }); },
    whoosh() {
      tone({ freq: 220, slideTo: 1400, dur: 0.45, type: "sawtooth", gain: 0.06, lp: 2200 });
      tone({ freq: 660, start: 0.32, dur: 0.25, type: "triangle", gain: 0.12 });
    },
    lock() {  // answers closed
      tone({ freq: 520, dur: 0.09, type: "square", gain: 0.08, lp: 1800 });
      tone({ freq: 330, start: 0.1, dur: 0.18, type: "square", gain: 0.09, lp: 1400 });
    },
    correct() {  // right answer revealed
      [523.25, 659.25, 783.99, 1046.5].forEach((f, i) => bell(f, i * 0.09, 0.7, 0.13));
    },
    timeout() { tone({ freq: 220, slideTo: 110, dur: 0.6, type: "sawtooth", gain: 0.12, lp: 900 }); },
    pop() {  // party popper / firecracker: crack + thump + sparkle
      noise({ dur: 0.18, gain: 0.35, type: "highpass", freq: 1800 });
      tone({ freq: 160, slideTo: 50, dur: 0.18, type: "sine", gain: 0.3 });
      [1568, 2093, 2637].forEach((f, i) => bell(f, 0.05 + i * 0.05, 0.35, 0.04));
    },
    celebrate() {  // festive jingle: bell melody over a bouncy bass, then cheering and clapping
      duck(4.6);
      const melody = [[523.25, 0], [659.25, 0.16], [783.99, 0.32], [1046.5, 0.48], [783.99, 0.72], [1046.5, 0.88], [1318.5, 1.04], [1568, 1.28], [1318.5, 1.6], [1568, 1.76], [2093, 1.92]];
      melody.forEach(([f, t]) => bell(f, t, 0.9, 0.15));
      [[130.8, 0], [196, 0.32], [130.8, 0.64], [196, 0.96], [174.6, 1.28], [196, 1.6]].forEach(([f, t]) =>
        tone({ freq: f, start: t, dur: 0.3, type: "triangle", gain: 0.2 }));
      [0.2, 0.5, 0.8, 1.1, 1.4, 1.75].forEach((t) => SFX_pop(t));
      noise({ start: 0.5, dur: 2.8, gain: 0.07, type: "bandpass", freq: 1500, q: 0.6, swell: 0.6 });                 // crowd cheer
      noise({ start: 0.9, dur: 2.4, gain: 0.1, type: "highpass", freq: 2500, q: 0.5, swell: 0.3, tremolo: 9 });        // applause
    },
    fanfare() {  // short brass-like sting (kept for custom files / compatibility)
      [[523.25, 0], [659.25, 0.12], [783.99, 0.24], [1046.5, 0.36], [783.99, 0.6], [1046.5, 0.72], [1318.5, 0.84]].forEach(([f, s]) => {
        tone({ freq: f, start: s, dur: 0.55, type: "triangle", gain: 0.2 });
        tone({ freq: f / 2, start: s, dur: 0.55, type: "sine", gain: 0.1 });
      });
    },
  };
  function SFX_pop(offset) {
    noise({ start: offset, dur: 0.14, gain: 0.22, type: "highpass", freq: 2200 });
    tone({ freq: 180, slideTo: 60, start: offset, dur: 0.14, type: "sine", gain: 0.2 });
  }

  // ------------------------------------------------------------------ generative music
  // Am - F - C - G, slow pad + soft pentatonic plucks. 78 BPM, 4 beats per chord.
  const CHORDS = [
    [220.0, 261.63, 329.63], [174.61, 220.0, 261.63], [196.0, 261.63, 329.63], [196.0, 246.94, 293.66],
  ];
  const PLUCKS = [440.0, 523.25, 587.33, 659.25, 783.99];
  let nextBeat = 0, beatIndex = 0;
  const BEAT = 60 / 78;

  function schedulePad(chord, t0) {
    chord.forEach((f, i) => {
      [1, 2].forEach((mult, k) => {
        const osc = ctx.createOscillator(); const g = ctx.createGain(); const lp = ctx.createBiquadFilter();
        osc.type = k ? "sine" : "triangle";
        osc.frequency.value = f * mult; osc.detune.value = (i - 1) * 4;
        lp.type = "lowpass"; lp.frequency.value = 1100;
        const peak = k ? 0.035 : 0.06;
        g.gain.setValueAtTime(0.0001, t0);
        g.gain.linearRampToValueAtTime(peak, t0 + 1.2);
        g.gain.linearRampToValueAtTime(peak * 0.6, t0 + BEAT * 4 - 0.4);
        g.gain.linearRampToValueAtTime(0.0001, t0 + BEAT * 4 + 1.2);
        osc.connect(lp); lp.connect(g); g.connect(musicBus);
        osc.start(t0); osc.stop(t0 + BEAT * 4 + 1.3);
      });
    });
  }

  function pump() {
    if (!ctx || !musicStarted || mediaMusic) return;
    while (nextBeat < ctx.currentTime + 1.5) {
      const beatInBar = beatIndex % 4;
      const chord = CHORDS[Math.floor(beatIndex / 4) % CHORDS.length];
      if (beatInBar === 0) schedulePad(chord, nextBeat);
      if (beatIndex % 2 === 1 || Math.random() < 0.4) {
        const f = PLUCKS[Math.floor(Math.random() * PLUCKS.length)];
        const t0 = nextBeat + (Math.random() < 0.5 ? 0 : BEAT / 2);
        const osc = ctx.createOscillator(); const g = ctx.createGain();
        osc.type = "sine"; osc.frequency.value = f;
        g.gain.setValueAtTime(0.0001, t0);
        g.gain.exponentialRampToValueAtTime(0.05, t0 + 0.01);
        g.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.9);
        osc.connect(g); g.connect(musicBus); osc.start(t0); osc.stop(t0 + 1);
      }
      nextBeat += BEAT; beatIndex++;
    }
  }

  async function startMusic() {
    if (!MUSIC_ENABLED || musicStarted || !ensure()) return;
    musicStarted = true;
    try {
      const head = await fetch("/static/assets/audio/background.mp3", { method: "HEAD" });
      if (head.ok && /audio|octet/i.test(head.headers.get("content-type") || "")) {
        mediaMusic = new Audio("/static/assets/audio/background.mp3");
        mediaMusic.loop = true;
        ctx.createMediaElementSource(mediaMusic).connect(musicBus);
        await mediaMusic.play();
        return;
      }
    } catch (_) { /* no custom track: use the generated one */ }
    nextBeat = ctx.currentTime + 0.2; beatIndex = 0;
    musicTimer = setInterval(pump, 250);
    pump();
  }

  // ------------------------------------------------------------------ public API
  async function playSfx(name) {
    if (!ensure()) return;
    if (ctx.state === "suspended") { try { await ctx.resume(); } catch (_) {} }
    if (overrides[name] === undefined) {
      overrides[name] = false;
      try {
        const head = await fetch(`/static/assets/audio/${name}.mp3`, { method: "HEAD" });
        if (head.ok && /audio|octet/i.test(head.headers.get("content-type") || "")) overrides[name] = `/static/assets/audio/${name}.mp3`;
      } catch (_) {}
    }
    if (overrides[name]) {
      if (name === "celebrate" || name === "fanfare") duck(4);
      const a = new Audio(overrides[name]); a.volume = 0.8 * MASTER; a.play().catch(() => {});
      return;
    }
    if (SFX[name]) SFX[name]();
  }

  async function unlock() {
    if (!ensure()) return true;
    if (ctx.state === "suspended") { try { await ctx.resume(); } catch (_) {} }
    if (ctx.state === "running") startMusic();
    return ctx.state === "running";
  }

  // ------------------------------------------------------------------ welcome audio (Start Live opening)
  function gateMusic(open, tau) {
    if (!ctx || !musicGate) return;
    musicGate.gain.cancelScheduledValues(ctx.currentTime);
    musicGate.gain.setTargetAtTime(open ? 1 : 0, ctx.currentTime, tau);
  }

  /** Ends the welcome audio (fade `fadeSec`), then re-opens the normal game music. Safe to call twice. */
  function finishWelcome(fadeSec) {
    const w = welcome;
    if (!w || w.ending) return;
    w.ending = true;
    clearTimeout(w.timer);
    const done = () => {
      if (welcome !== w) return;
      welcome = null;
      try { w.el.pause(); w.src.disconnect(); w.gain.disconnect(); } catch (_) {}
      gateMusic(true, 0.4);
      startMusic();   // no-op when the music is already running behind the gate
    };
    if (fadeSec > 0 && ctx) {
      const now = ctx.currentTime;
      const level = Math.max(w.gain.gain.value, 0.0001);
      w.gain.gain.cancelScheduledValues(now);
      w.gain.gain.setValueAtTime(level, now);
      w.gain.gain.linearRampToValueAtTime(0.0001, now + fadeSec);
      setTimeout(done, fadeSec * 1000 + 60);
    } else done();
  }

  /** Starts the welcome audio. Resolves true when it is really playing, false when it cannot (no file, autoplay blocked, silent). */
  async function startWelcome(introSeconds, url, offset = 0) {
    if (!ensure()) return false;
    if (ctx.state === "suspended") { try { await ctx.resume(); } catch (_) {} }
    if (ctx.state !== "running") return false;
    if (welcome) finishWelcome(0);
    const el = new Audio(url || WELCOME_URL);
    el.preload = "auto";
    let src = null, gain = null;
    try {
      if (offset > 0) { try { el.currentTime = offset; } catch (_) {} }
      src = ctx.createMediaElementSource(el);
      gain = ctx.createGain(); gain.gain.value = 1;
      src.connect(gain); gain.connect(master);
      await el.play();
    } catch (_) {
      try { el.pause(); if (src) src.disconnect(); if (gain) gain.disconnect(); } catch (__) {}
      return false;
    }
    const w = (welcome = { el, src, gain, ending: false, timer: 0 });
    gateMusic(false, 0.12);

    const dur = Number.isFinite(el.duration) && el.duration > 0 ? el.duration : 61;
    const fadeAt = Math.max(introSeconds + 3, Math.min(WELCOME_FADE_AT, dur - WELCOME_FADE_LEN - 0.2));
    if (offset >= fadeAt) { finishWelcome(0); return false; }   // too late to be worth starting
    const t0 = ctx.currentTime - offset, g = gain.gain;       // same timeline as when started on time
    g.setValueAtTime(offset > introSeconds + 1.2 ? WELCOME_TAIL_LEVEL : 1, ctx.currentTime);
    g.setValueAtTime(1, t0);
    g.setValueAtTime(1, t0 + introSeconds);                                        // full volume while the opening animation plays
    g.linearRampToValueAtTime(WELCOME_TAIL_LEVEL, t0 + introSeconds + 1.2);         // then ~25 % background
    g.setValueAtTime(WELCOME_TAIL_LEVEL, t0 + fadeAt);
    g.linearRampToValueAtTime(0.0001, t0 + fadeAt + WELCOME_FADE_LEN);              // smooth fade-out before the outro
    w.timer = setTimeout(() => finishWelcome(0), (fadeAt + WELCOME_FADE_LEN - offset) * 1000 + 80);
    el.addEventListener("ended", () => finishWelcome(0), { once: true });
    return true;
  }

  window.AudioPlayer = {
    unlock,
    sfx: playSfx,
    welcome: { start: startWelcome, stop: (fadeSec = 0.6) => finishWelcome(fadeSec), get active() { return !!welcome; } },
    get silent() { return SILENT; },
    get running() { return !!ctx && ctx.state === "running"; },
  };
})();
