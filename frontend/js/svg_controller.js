/* svg_controller.js - everything that touches the SVG template sheet:
 *   - loads assets/ui_templates.svg once and injects it into the page
 *   - stamps <svg data-use="symbol-id"> placeholders with the matching <symbol>
 *   - timer ring, auto-fit text, avatars and the confetti / spark bursts
 */
(() => {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const XLINK = "http://www.w3.org/1999/xlink";

  // ---- effect budget: effects are always short-lived, capped in number, and skipped when the viewer prefers reduced motion
  const MAX_FX = 400;
  const mq = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  const noMotion = () => !!mq.matches;                      // read on every call, so a changed OS setting applies immediately
  const fxHost = () => document.getElementById("fx");
  const fxRoom = () => Math.max(0, MAX_FX - fxHost().childElementCount);

  const SvgUI = {
    async init() {
      try {
        const res = await fetch("/static/assets/ui_templates.svg", { cache: "no-cache" });
        if (!res.ok) throw new Error("template sheet " + res.status);
        const doc = new DOMParser().parseFromString(await res.text(), "image/svg+xml");
        if (doc.getElementsByTagName("parsererror").length) throw new Error("template sheet is not valid XML");
        const sheet = document.importNode(doc.documentElement, true);
        sheet.id = "ui-templates";
        document.body.prepend(sheet);
      } catch (err) {
        console.error("Could not load SVG templates:", err);
      }
      this.mount(document);
      this.fitStage();
      addEventListener("resize", () => this.fitStage());
    },

    /** Scales the fixed 1920x1080 stage to the window (browser tab or OBS source of any size). */
    fitStage() {
      const s = Math.min(innerWidth / 1920, innerHeight / 1080);
      document.getElementById("stage").style.setProperty("--s", String(s));
    },

    /** Replaces every <svg data-use="id"> with a sized viewBox + <use>. */
    mount(root) {
      root.querySelectorAll("svg[data-use]").forEach((svg) => {
        const id = svg.getAttribute("data-use");
        svg.removeAttribute("data-use");
        this.stamp(svg, id);
      });
    },

    stamp(svg, id) {
      const sym = document.getElementById(id);
      if (sym && sym.viewBox && sym.viewBox.baseVal) {
        const vb = sym.viewBox.baseVal;
        svg.setAttribute("viewBox", `${vb.x} ${vb.y} ${vb.width} ${vb.height}`);
      }
      svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
      svg.setAttribute("aria-hidden", "true");
      const use = document.createElementNS(NS, "use");
      use.setAttribute("href", "#" + id);
      use.setAttributeNS(XLINK, "xlink:href", "#" + id);
      svg.appendChild(use);
      return svg;
    },

    /** Creates a standalone svg element for a symbol. */
    icon(id, className) {
      const svg = document.createElementNS(NS, "svg");
      if (className) svg.setAttribute("class", className);
      return this.stamp(svg, id);
    },

    /** Shrinks the font until the text fits its box, so nothing is ever clipped. */
    fit(el, maxPx, minPx = 22) {
      const box = el.parentElement;
      let size = maxPx;
      el.style.fontSize = size + "px";
      const over = () => el.scrollHeight > box.clientHeight + 1 || el.scrollWidth > box.clientWidth + 1;
      while (size > minPx && over()) {
        size -= 2;
        el.style.fontSize = size + "px";
      }
    },

    // ------------------------------------------------------------------ timer ring
    timer: {
      C: 2 * Math.PI * 82,
      set(fraction, seconds, idle) {
        const root = document.getElementById("timer");
        const bar = root.querySelector(".t-bar");
        const f = Math.max(0, Math.min(1, fraction));
        bar.style.strokeDashoffset = String(this.C * (1 - f));
        document.getElementById("q-bar-fill").style.transform = `scaleX(${f})`;
        const left = idle ? null : seconds;
        root.classList.toggle("idle", !!idle);
        const danger = left !== null && left <= 5;
        const warn = left !== null && left <= 10 && !danger;
        root.classList.toggle("danger", danger);
        root.classList.toggle("warn", warn);
        const qbar = document.querySelector(".q-bar");
        qbar.classList.toggle("danger", danger);
        qbar.classList.toggle("warn", warn);
      },
      setNumber(text) { document.getElementById("t-num").textContent = text; },
      setPaused(p) { document.getElementById("timer").classList.toggle("paused", p); },
    },

    // ------------------------------------------------------------------ avatars
    /** Fills an avatar box with the photo, falling back to a coloured initial (or a star) if it is missing or slow. */
    avatar(box, name, url) {
      box.textContent = "";
      const first = Array.from(name || "?")[0] || "?";
      const hasLetter = /[\p{L}\p{N}]/u.test(first);
      const hue = [...(name || "?")].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 360, 7);
      box.style.background = `linear-gradient(135deg, hsl(${hue} 75% 70%), hsl(${(hue + 40) % 360} 70% 55%))`;
      const letter = document.createElement("span");
      letter.textContent = hasLetter ? first.toUpperCase() : "\u2605";
      box.appendChild(letter);
      if (!url) return;
      const img = document.createElement("img");
      img.referrerPolicy = "no-referrer";
      img.alt = "";
      img.style.opacity = "0";
      const giveUp = setTimeout(() => img.remove(), 3500);   // slow image: keep the fallback
      img.onload = () => { clearTimeout(giveUp); img.style.opacity = "1"; letter.remove(); };
      img.onerror = () => { clearTimeout(giveUp); img.remove(); };
      img.src = url;
      box.appendChild(img);
    },

    // ------------------------------------------------------------------ templates
    /** Switches the question card, the four option frames and the A-D badges to template n (1-12). */
    applyTemplate(n) {
      const stage = document.getElementById("stage");
      [...stage.classList].filter((c) => /^tpl-\d+$/.test(c)).forEach((c) => stage.classList.remove(c));
      stage.classList.add("tpl-" + n);
      const swap = (svg, id) => {
        const use = svg && svg.querySelector("use");
        if (!use) return;
        use.setAttribute("href", "#" + id);
        use.setAttributeNS(XLINK, "xlink:href", "#" + id);
      };
      swap(document.querySelector("#question-card > svg.frame"), `tpl-${n}-question`);
      document.querySelectorAll("#options .opt").forEach((opt) => {
        swap(opt.querySelector(":scope > svg.frame"), `tpl-${n}-option`);
        swap(opt.querySelector(".letter svg"), `tpl-${n}-badge`);
      });
    },

    // ------------------------------------------------------------------ effects
    /** Removes every temporary effect node and cancels its animation. Called after each celebration. */
    clearFx() {
      const fx = fxHost();
      if (!fx) return;
      if (fx.getAnimations) fx.getAnimations({ subtree: true }).forEach((a) => a.cancel());
      fx.textContent = "";
    },

    burst(cx, cy, count = 70) {
      if (noMotion()) return;
      count = Math.min(count, fxRoom());
      const fx = fxHost();
      const colors = ["#ffe08a", "#f6c232", "#7be9ff", "#8b7bff", "#fb7185", "#34d399", "#ffffff"];
      for (let i = 0; i < count; i++) {
        const piece = document.createElementNS(NS, i % 3 ? "rect" : "circle");
        const size = 8 + Math.random() * 10;
        if (piece.tagName === "rect") {
          piece.setAttribute("width", size); piece.setAttribute("height", size * 0.5);
        } else {
          piece.setAttribute("r", size / 2.4);
        }
        piece.setAttribute("fill", colors[i % colors.length]);
        piece.setAttribute("x", cx); piece.setAttribute("y", cy);
        piece.setAttribute("cx", cx); piece.setAttribute("cy", cy);
        fx.appendChild(piece);
        const angle = Math.random() * Math.PI * 2;
        const dist = 160 + Math.random() * 380;
        const dx = Math.cos(angle) * dist;
        const dy = Math.sin(angle) * dist - 140;
        const anim = piece.animate(
          [
            { transform: "translate(0,0) rotate(0deg)", opacity: 1 },
            { transform: `translate(${dx}px, ${dy}px) rotate(${Math.random() * 540}deg)`, opacity: 1, offset: 0.55 },
            { transform: `translate(${dx * 1.15}px, ${dy + 380}px) rotate(${Math.random() * 900}deg)`, opacity: 0 },
          ],
          { duration: 1700 + Math.random() * 900, easing: "cubic-bezier(.2,.7,.3,1)" }
        );
        anim.onfinish = () => piece.remove();
      }
    },
  };

  // ---------------------------------------------------------------------- celebration effects
  const PALETTE = ["#ffe08a", "#f6c232", "#7be9ff", "#8b7bff", "#fb7185", "#34d399", "#ffffff", "#ff9bd5"];

  /** Firework-cracker burst: a flash ring, radial spark lines and glitter dots. */
  SvgUI.firework = function (cx, cy, color) {
    if (noMotion() || fxRoom() < 40) return;
    const fx = fxHost();
    const ring = document.createElementNS(NS, "circle");
    ring.setAttribute("cx", cx); ring.setAttribute("cy", cy); ring.setAttribute("r", 10);
    ring.setAttribute("fill", "none"); ring.setAttribute("stroke", color || "#fff3b8"); ring.setAttribute("stroke-width", 6);
    fx.appendChild(ring);
    ring.animate([{ transform: "scale(1)", opacity: 0.9 }, { transform: "scale(11)", opacity: 0 }], { duration: 700, easing: "ease-out" })
      .onfinish = () => ring.remove();
    ring.style.transformOrigin = `${cx}px ${cy}px`;
    const rays = 16;
    for (let i = 0; i < rays; i++) {
      const ang = (i / rays) * Math.PI * 2 + Math.random() * 0.2;
      const len = 26 + Math.random() * 22;
      const dist = 150 + Math.random() * 190;
      const line = document.createElementNS(NS, "line");
      line.setAttribute("x1", cx); line.setAttribute("y1", cy);
      line.setAttribute("x2", cx + Math.cos(ang) * len); line.setAttribute("y2", cy + Math.sin(ang) * len);
      line.setAttribute("stroke", color || PALETTE[i % PALETTE.length]); line.setAttribute("stroke-width", 6); line.setAttribute("stroke-linecap", "round");
      fx.appendChild(line);
      line.animate(
        [{ transform: "translate(0,0)", opacity: 1 }, { transform: `translate(${Math.cos(ang) * dist}px, ${Math.sin(ang) * dist}px)`, opacity: 0 }],
        { duration: 800 + Math.random() * 500, easing: "cubic-bezier(.1,.8,.3,1)" }
      ).onfinish = () => line.remove();
      const dot = document.createElementNS(NS, "circle");
      dot.setAttribute("cx", cx); dot.setAttribute("cy", cy); dot.setAttribute("r", 3 + Math.random() * 3);
      dot.setAttribute("fill", PALETTE[(i + 3) % PALETTE.length]);
      fx.appendChild(dot);
      dot.animate(
        [{ transform: "translate(0,0)", opacity: 1 }, { transform: `translate(${Math.cos(ang) * dist * 0.8}px, ${Math.sin(ang) * dist * 0.8 + 90}px)`, opacity: 0 }],
        { duration: 1300 + Math.random() * 700, easing: "cubic-bezier(.2,.7,.4,1)" }
      ).onfinish = () => dot.remove();
    }
  };

  /** Confetti falling from the top of the stage. */
  SvgUI.rain = function (count = 70) {
    if (noMotion()) return;
    count = Math.min(count, fxRoom());
    const fx = fxHost();
    for (let i = 0; i < count; i++) {
      const piece = document.createElementNS(NS, i % 4 ? "rect" : "circle");
      const size = 9 + Math.random() * 10;
      const x = Math.random() * 1920;
      if (piece.tagName === "rect") { piece.setAttribute("width", size); piece.setAttribute("height", size * 0.55); piece.setAttribute("x", 0); piece.setAttribute("y", 0); }
      else { piece.setAttribute("r", size / 2.4); piece.setAttribute("cx", 0); piece.setAttribute("cy", 0); }
      piece.setAttribute("fill", PALETTE[i % PALETTE.length]);
      fx.appendChild(piece);
      const sway = (Math.random() - 0.5) * 220;
      const delay = Math.random() * 900;
      piece.animate(
        [
          { transform: `translate(${x}px, -30px) rotate(0deg)`, opacity: 1 },
          { transform: `translate(${x + sway}px, 560px) rotate(${360 + Math.random() * 360}deg)`, opacity: 1, offset: 0.6 },
          { transform: `translate(${x - sway * 0.4}px, 1120px) rotate(${720 + Math.random() * 360}deg)`, opacity: 0.9 },
        ],
        { duration: 2600 + Math.random() * 2000, delay, easing: "cubic-bezier(.3,.4,.6,1)", fill: "backwards" }
      ).onfinish = () => piece.remove();
    }
  };

  // prefers-reduced-motion is handled inside burst / firework / rain (checked on every call).

  window.SvgUI = SvgUI;
})();
