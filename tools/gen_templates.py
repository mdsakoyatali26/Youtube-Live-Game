#!/usr/bin/env python3
"""Generates the 12 question/option/badge templates (+ the layout frames) inside
frontend/assets/ui_templates.svg.   Run:  python tools/gen_templates.py

Everything between the BEGIN/END markers of the sheet is machine-written; the gradients, filters,
podium cards, medals and icons above it are hand-written and left untouched.
Each template n provides three symbols (same sizes for all, so the live screen can swap them freely):
    tpl-n-question  1240 x 260      tpl-n-option  610 x 108      tpl-n-badge  68 x 68
Option frames honour two CSS custom properties set by the page:
    --o-correct (0/1) green reveal   and   --o-dim (0/1) dark overlay for the wrong answers.
Never write two hyphens in a row inside an XML comment (browsers refuse to parse the file).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

SHEET = Path(__file__).resolve().parent.parent / "frontend" / "assets" / "ui_templates.svg"
BEGIN, END = "<!-- BEGIN GENERATED TEMPLATES -->", "<!-- END GENERATED TEMPLATES -->"
REPLACED = ["frame-podium-gold", "frame-podium-silver", "frame-podium-bronze", "ring-gold", "ring-silver", "ring-bronze", "ring-royal", "sq-gold", "sq-silver", "sq-bronze", "sq-royal", "frame-chat", "frame-banner-full", "frame-banner-half", "frame-winner", "frame-daily", "frame-yesterday", "icon-trophy", "icon-phone"]  # re-created below with new sizes
QW, QH, OW, OH = 1240, 260, 610, 108


# ----------------------------------------------------------------------------- outlines
def rr(w, h, r, i=4):
    x0, y0, x1, y1 = i, i, w - i, h - i
    return (f"M{x0 + r} {y0}H{x1 - r}A{r} {r} 0 0 1 {x1} {y0 + r}V{y1 - r}A{r} {r} 0 0 1 {x1 - r} {y1}"
            f"H{x0 + r}A{r} {r} 0 0 1 {x0} {y1 - r}V{y0 + r}A{r} {r} 0 0 1 {x0 + r} {y0}Z")


def chamfer(w, h, c, i=4):
    x0, y0, x1, y1 = i, i, w - i, h - i
    return f"M{x0 + c} {y0}H{x1 - c}L{x1} {y0 + c}V{y1 - c}L{x1 - c} {y1}H{x0 + c}L{x0} {y1 - c}V{y0 + c}Z"


def slant(w, h, s, i=4):
    x0, y0, x1, y1 = i, i, w - i, h - i
    return f"M{x0 + s} {y0}H{x1}L{x1 - s} {y1}H{x0}Z"


def hexend(w, h, s, i=4):
    x0, y0, x1, y1 = i, i, w - i, h - i
    return f"M{x0 + s} {y0}H{x1 - s}L{x1} {h / 2}L{x1 - s} {y1}H{x0 + s}L{x0} {h / 2}Z"


def pixel(w, h, p, i=4):
    x0, y0, x1, y1 = i, i, w - i, h - i
    return (f"M{x0 + 2 * p} {y0}H{x1 - 2 * p}V{y0 + p}H{x1 - p}V{y0 + 2 * p}H{x1}V{y1 - 2 * p}H{x1 - p}V{y1 - p}"
            f"H{x1 - 2 * p}V{y1}H{x0 + 2 * p}V{y1 - p}H{x0 + p}V{y1 - 2 * p}H{x0}V{y0 + 2 * p}H{x0 + p}V{y0 + p}H{x0 + 2 * p}Z")


def ticket(w, h, r, i=4):
    x0, y0, x1, y1 = i, i, w - i, h - i
    return (f"M{x0 + r} {y0}H{x1 - r}A{r} {r} 0 0 0 {x1} {y0 + r}V{y1 - r}A{r} {r} 0 0 0 {x1 - r} {y1}"
            f"H{x0 + r}A{r} {r} 0 0 0 {x0} {y1 - r}V{y0 + r}A{r} {r} 0 0 0 {x0 + r} {y0}Z")


def wave(w, h, r, i=4):
    x0, y0, x1, y1 = i, i, w - i, h - 10
    return (f"M{x0 + r} {y0}H{x1 - r}A{r} {r} 0 0 1 {x1} {y0 + r}V{y1 - 18}"
            f"C{x1 - 140} {y1 + 6} {x1 - 320} {y1 - 34} {w / 2} {y1 - 14}S{x0 + 140} {y1 + 6} {x0} {y1 - 18}"
            f"V{y0 + r}A{r} {r} 0 0 1 {x0 + r} {y0}Z")


# ----------------------------------------------------------------------------- badge shapes (68 x 68)
def b_circle(a): return f'<circle cx="34" cy="34" r="31" {a}/>'
def b_diamond(a): return f'<path d="M34 3L65 34L34 65L3 34Z" stroke-linejoin="round" {a}/>'
def b_hex(a): return f'<path d="M18 5H50L64 34L50 63H18L4 34Z" stroke-linejoin="round" {a}/>'
def b_square(a): return f'<rect x="5" y="5" width="58" height="58" rx="16" {a}/>'
def b_pixel(a): return f'<path d="M14 4H54V10H60V14H64V54H60V58H54V64H14V58H8V54H4V14H8V10H14Z" {a}/>'
def b_shield(a): return f'<path d="M8 6H60V36Q60 56 34 64Q8 56 8 36Z" stroke-linejoin="round" {a}/>'


# ----------------------------------------------------------------------------- builders
def question(n, d, fill, stroke, sw, under="", over="", shadow="url(#fSoft)", glow=False):
    f = ' filter="url(#fGlow)"' if glow else ""
    return (f'<symbol id="tpl-{n}-question" viewBox="0 0 {QW} {QH}">'
            f'{under}<path d="{d}" fill="{fill}" filter="{shadow}"/>'
            f'<path d="{d}" fill="url(#gShineTop)"/>{over}'
            f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round"{f}/></symbol>')


def option(n, d, fill, stroke, sw, under="", over="", glow=False):
    f = ' filter="url(#fGlow)"' if glow else ""
    return (f'<symbol id="tpl-{n}-option" viewBox="0 0 {OW} {OH}">'
            f'{under}<path d="{d}" fill="{fill}" filter="url(#fSoft)"/>{over}'
            f'<path d="{d}" fill="url(#gGreen)" style="opacity:var(--o-correct,0)"/>'
            f'<path d="{d}" fill="url(#gShineTop)"/>'
            f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round"{f} style="opacity:calc(1 - var(--o-correct,0))"/>'
            f'<path d="{d}" fill="none" stroke="url(#gGreenEdge)" stroke-width="5" stroke-linejoin="round" filter="url(#fGlow)" style="opacity:var(--o-correct,0)"/>'
            f'<path d="{d}" fill="#050818" style="opacity:calc(var(--o-dim,0) * 0.62)"/></symbol>')


def badge(n, shape, fill, ring, rw=3.5):
    return (f'<symbol id="tpl-{n}-badge" viewBox="0 0 68 68">{shape(f"fill=\"{fill}\"")}'
            f'{shape(f"fill=\"none\" stroke=\"{ring}\" stroke-width=\"{rw}\" style=\"opacity:calc(1 - var(--o-correct,0))\"")}'
            f'{shape("fill=\"url(#gGreenEdge)\" style=\"opacity:var(--o-correct,0)\"")}</symbol>')


def offset(d, dx, dy, fill, op=1):
    return f'<path d="{d}" fill="{fill}" opacity="{op}" transform="translate({dx} {dy})"/>'


GRADS = """
<linearGradient id="gShineTop" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="0.2"/><stop offset="0.45" stop-color="#fff" stop-opacity="0"/></linearGradient>
<linearGradient id="gRoyalFill" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3a1424"/><stop offset="1" stop-color="#12060c"/></linearGradient>
<linearGradient id="gNeonEdge" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#00f0ff"/><stop offset="1" stop-color="#ff2bd6"/></linearGradient>
<linearGradient id="gNeonFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0d1236"/><stop offset="1" stop-color="#05071a"/></linearGradient>
<linearGradient id="gEmFill" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0a4a43"/><stop offset="1" stop-color="#021a1c"/></linearGradient>
<linearGradient id="gEmEdge" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#9bffd1"/><stop offset="1" stop-color="#d9b24c"/></linearGradient>
<linearGradient id="gSunFill" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ff8a3d"/><stop offset="1" stop-color="#c2185b"/></linearGradient>
<linearGradient id="gPlum" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4a1448"/><stop offset="1" stop-color="#1d0824"/></linearGradient>
<linearGradient id="gSunEdge" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#ffd08a"/><stop offset="1" stop-color="#ff4f9a"/></linearGradient>
<linearGradient id="gOceanFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1160c9"/><stop offset="1" stop-color="#082468"/></linearGradient>
<linearGradient id="gOceanOpt" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0f3c94"/><stop offset="1" stop-color="#06184a"/></linearGradient>
<linearGradient id="gOceanEdge" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#9ff5ff"/><stop offset="1" stop-color="#4aa8ff"/></linearGradient>
<linearGradient id="gCrimFill" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4a0a16"/><stop offset="1" stop-color="#12030a"/></linearGradient>
<linearGradient id="gCrimEdge" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#ffb199"/><stop offset="1" stop-color="#ff1744"/></linearGradient>
<linearGradient id="gGalFill" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3c1c7a"/><stop offset="1" stop-color="#0f082a"/></linearGradient>
<linearGradient id="gGalEdge" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#d8b4ff"/><stop offset="1" stop-color="#ff8ad8"/></linearGradient>
<linearGradient id="gPaper" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fffdf5"/><stop offset="1" stop-color="#f0e4c4"/></linearGradient>
<linearGradient id="gArcFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#14143a"/><stop offset="1" stop-color="#07071a"/></linearGradient>
<linearGradient id="gMint" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f2fffa"/><stop offset="1" stop-color="#c3f3e0"/></linearGradient>
<linearGradient id="gMintEdge" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#14b8a6"/><stop offset="1" stop-color="#0f766e"/></linearGradient>
<linearGradient id="gHexFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#18205a"/><stop offset="1" stop-color="#070a26"/></linearGradient>
<radialGradient id="gPopGlow" cx="0.5" cy="0.4" r="0.7"><stop offset="0" stop-color="#6b4a08"/><stop offset="0.6" stop-color="#2b2008"/><stop offset="1" stop-color="#120e18"/></radialGradient>
<linearGradient id="gPodGold" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4a3510"/><stop offset="0.55" stop-color="#241a0a"/><stop offset="1" stop-color="#150f06"/></linearGradient>
<linearGradient id="gPodSilver" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#34405a"/><stop offset="0.55" stop-color="#1a2238"/><stop offset="1" stop-color="#10152a"/></linearGradient>
<linearGradient id="gPodBronze" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4b2c18"/><stop offset="0.55" stop-color="#26160d"/><stop offset="1" stop-color="#160c07"/></linearGradient>
<linearGradient id="gRingRoyal" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff3b8"/><stop offset="0.35" stop-color="#ff9bd5"/><stop offset="0.65" stop-color="#f6c232"/><stop offset="1" stop-color="#b87400"/></linearGradient>
<pattern id="pBrush" width="14" height="14" patternUnits="userSpaceOnUse" patternTransform="rotate(35)"><rect width="14" height="14" fill="none"/><rect width="2" height="14" fill="#fff" opacity="0.045"/></pattern>
<radialGradient id="gDailyFill" cx="0.5" cy="0.35" r="0.85"><stop offset="0" stop-color="#5b1a6e"/><stop offset="0.55" stop-color="#2a0f4d"/><stop offset="1" stop-color="#0f0a2a"/></radialGradient>
<linearGradient id="gDailyRibbon" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#ff4f9a"/><stop offset="0.5" stop-color="#ff8a3d"/><stop offset="1" stop-color="#ffcf4a"/></linearGradient>
<linearGradient id="gYesFill" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2d1b5e"/><stop offset="1" stop-color="#120a30"/></linearGradient>
<linearGradient id="gTickerFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1a2352"/><stop offset="1" stop-color="#0a1030"/></linearGradient>
"""


def stars(seed, count, w, h, color="#fff"):
    out, x = [], seed
    for _ in range(count):
        x = (x * 1103515245 + 12345) & 0x7FFFFFFF
        px = 60 + x % (w - 120)
        x = (x * 1103515245 + 12345) & 0x7FFFFFFF
        py = 20 + x % (h - 40)
        r = 1.2 + (x % 3) * 0.9
        out.append(f'<circle cx="{px}" cy="{py}" r="{r}" fill="{color}" opacity="{0.35 + (x % 5) * 0.12:.2f}"/>')
    return "".join(out)


def build_templates() -> str:
    t: list[str] = []

    # 1 Aurora Glass: rounded glass, cyan to violet edge
    t += [question(1, rr(QW, QH, 38), "url(#gPanel)", "url(#gEdge)", 3,
                   over='<path d="M44 4H112" stroke="url(#gGold)" stroke-width="5" stroke-linecap="round"/><circle cx="36" cy="34" r="5" fill="url(#gGold)"/>'),
          option(1, rr(OW, OH, 30), "url(#gPanelSoft)", "url(#gEdge)", 2.5),
          badge(1, b_circle, "#0a1030", "url(#gEdge)")]

    # 2 Royal Gold: chamfered corners, double gold border
    t += [question(2, chamfer(QW, QH, 34), "url(#gRoyalFill)", "url(#gGold)", 4,
                   over=f'<path d="{chamfer(QW, QH, 26, 18)}" fill="none" stroke="#f6c232" stroke-opacity="0.55" stroke-width="1.5"/>'
                        '<path d="M600 4H640L620 18Z" fill="url(#gGold)"/><path d="M600 256H640L620 242Z" fill="url(#gGold)"/>'),
          option(2, chamfer(OW, OH, 22), "url(#gRoyalFill)", "url(#gGold)", 3,
                 over=f'<path d="{chamfer(OW, OH, 16, 13)}" fill="none" stroke="#f6c232" stroke-opacity="0.4" stroke-width="1.2"/>'),
          badge(2, b_diamond, "#1c0a12", "url(#gGold)")]

    # 3 Neon Cyber: slanted edges, neon glow
    t += [question(3, slant(QW, QH, 56), "url(#gNeonFill)", "url(#gNeonEdge)", 3.5, glow=True,
                   over='<path d="M70 232L100 232M110 232L124 232" stroke="#00f0ff" stroke-width="5" stroke-linecap="round"/>'
                        '<path d="M1108 28L1136 28M1146 28L1158 28" stroke="#ff2bd6" stroke-width="5" stroke-linecap="round"/>'),
          option(3, slant(OW, OH, 26), "url(#gNeonFill)", "url(#gNeonEdge)", 2.5, glow=True),
          badge(3, b_hex, "#05071a", "url(#gNeonEdge)")]

    # 4 Emerald Luxe: soft round, emerald and gold, dotted inner line
    t += [question(4, rr(QW, QH, 56), "url(#gEmFill)", "url(#gEmEdge)", 3.5,
                   over=f'<path d="{rr(QW, QH, 44, 18)}" fill="none" stroke="#9bffd1" stroke-opacity="0.35" stroke-width="2" stroke-dasharray="2 9" stroke-linecap="round"/>'),
          option(4, rr(OW, OH, 44), "url(#gEmFill)", "url(#gEmEdge)", 2.5),
          badge(4, b_circle, "#032a28", "url(#gEmEdge)")]

    # 5 Sunset Ribbon: warm gradient card, plum options
    t += [question(5, rr(QW, QH, 30), "url(#gSunFill)", "url(#gSunEdge)", 3.5,
                   over='<path d="M4 34H1236" stroke="#fff" stroke-opacity="0.18" stroke-width="2"/>'
                        '<path d="M4 4H210L170 34H4Z" fill="#fff" opacity="0.14"/>'),
          option(5, rr(OW, OH, 26), "url(#gPlum)", "url(#gSunEdge)", 2.5),
          badge(5, b_square, "#2a0b2c", "url(#gSunEdge)")]

    # 6 Ocean Wave: wavy bottom edge
    t += [question(6, wave(QW, QH, 40), "url(#gOceanFill)", "url(#gOceanEdge)", 3.5,
                   over='<path d="M4 40C300 14 600 70 900 36S1180 20 1236 40V4H4Z" fill="#fff" opacity="0.07"/>'),
          option(6, rr(OW, OH, 54), "url(#gOceanOpt)", "url(#gOceanEdge)", 2.5),
          badge(6, b_circle, "#06184a", "url(#gOceanEdge)")]

    # 7 Crimson Arena: heavy slanted banner
    t += [question(7, slant(QW, QH, 70), "url(#gCrimFill)", "url(#gCrimEdge)", 4,
                   under=offset(slant(QW, QH, 70), 0, 0, "none"),
                   over=f'<path d="{slant(QW, QH, 70, 18)}" fill="none" stroke="#fff" stroke-opacity="0.22" stroke-width="1.5"/>'
                        '<path d="M80 4L40 4L10 256L50 256Z" fill="#ff1744" opacity="0.35" transform="translate(40 0)"/>'),
          option(7, slant(OW, OH, 34), "url(#gCrimFill)", "url(#gCrimEdge)", 3),
          badge(7, b_shield, "#1a050c", "url(#gCrimEdge)")]

    # 8 Violet Galaxy: big pills with stars
    t += [question(8, rr(QW, QH, 80), "url(#gGalFill)", "url(#gGalEdge)", 3.5,
                   over=stars(7, 34, QW, QH)),
          option(8, rr(OW, OH, 54), "url(#gGalFill)", "url(#gGalEdge)", 2.5, over=stars(3, 8, OW, OH)),
          badge(8, b_circle, "#150a34", "url(#gGalEdge)")]

    # 9 Quiz Show (light paper card with hard shadow)
    qd, od = rr(QW, QH, 26, 8), rr(OW, OH, 22, 8)
    t += [question(9, qd, "url(#gPaper)", "#14224d", 6, shadow="none",
                   under=offset(qd, 8, 8, "#14224d"),
                   over='<rect x="40" y="226" width="1160" height="6" rx="3" fill="#14224d" opacity="0.12"/>'),
          option(9, od, "url(#gPaper)", "#14224d", 5, under=offset(od, 5, 5, "#14224d")),
          badge(9, b_circle, "#14224d", "#ffd966")]

    # 10 Retro Arcade: pixel-stepped corners
    qd, od = pixel(QW, QH, 12, 8), pixel(OW, OH, 8, 6)
    t += [question(10, qd, "url(#gArcFill)", "#ffd400", 5, shadow="none",
                   under=offset(qd, 8, 8, "#ff2e93"),
                   over='<path d="M60 36H100M60 48H80" stroke="#ffd400" stroke-width="5"/><path d="M1140 224H1180M1160 212H1180" stroke="#ff2e93" stroke-width="5"/>'),
          option(10, od, "url(#gArcFill)", "#ffd400", 4, under=offset(od, 5, 5, "#ff2e93")),
          badge(10, b_pixel, "#07071a", "#ffd400", 4)]

    # 11 Mint Fresh: light ticket shape with dashed inner line
    t += [question(11, ticket(QW, QH, 40), "url(#gMint)", "url(#gMintEdge)", 4,
                   over=f'<path d="{ticket(QW, QH, 28, 20)}" fill="none" stroke="#0f9d8a" stroke-opacity="0.5" stroke-width="2" stroke-dasharray="12 9"/>'),
          option(11, ticket(OW, OH, 26), "url(#gMint)", "url(#gMintEdge)", 3.5),
          badge(11, b_circle, "#0f9d8a", "#ffffff")]

    # 12 Hexa Midnight: hexagon-ended banners, gold and silver
    t += [question(12, hexend(QW, QH, 70), "url(#gHexFill)", "url(#gGold)", 4,
                   over=f'<path d="{hexend(QW, QH, 56, 18)}" fill="none" stroke="url(#gSilver)" stroke-opacity="0.7" stroke-width="2"/>'),
          option(12, hexend(OW, OH, 34), "url(#gHexFill)", "url(#gGold)", 3),
          badge(12, b_hex, "#070a26", "url(#gGold)")]
    return "".join(t)


def layout_symbols() -> str:
    body = []
    # chat panel 520 x 490 (the space above it holds the "Yesterday's winner" card)
    body.append('<symbol id="frame-chat" viewBox="0 0 520 490"><rect x="3" y="8" width="514" height="478" rx="36" fill="#000" opacity="0.32" filter="url(#fSoft)"/>'
                '<rect x="3" y="3" width="514" height="480" rx="36" fill="url(#gPanelSoft)"/><rect x="3" y="3" width="514" height="86" rx="36" fill="url(#gShine)"/>'
                '<rect x="3" y="3" width="514" height="480" rx="36" fill="none" stroke="url(#gEdge)" stroke-width="2.5"/><path d="M30 92H490" stroke="#fff" stroke-opacity="0.1" stroke-width="2"/></symbol>')
    for name, w in (("full", 1240), ("half", 590)):
        body.append(f'<symbol id="frame-banner-{name}" viewBox="0 0 {w} 130"><rect x="3" y="3" width="{w - 6}" height="124" rx="32" fill="url(#gPanelSoft)"/>'
                    f'<rect x="3" y="3" width="{w - 6}" height="52" rx="32" fill="url(#gShine)"/>'
                    f'<rect x="3" y="3" width="{w - 6}" height="124" rx="32" fill="none" stroke="url(#gEdge)" stroke-width="2.5" stroke-opacity="0.8"/></symbol>')
    # compact winner card 640 x 130
    body.append('<symbol id="frame-winner" viewBox="0 0 640 130"><rect x="3" y="3" width="634" height="124" rx="32" fill="url(#gGoldPanel)"/>'
                '<rect x="3" y="3" width="634" height="54" rx="32" fill="url(#gShine)"/>'
                '<rect x="3" y="3" width="634" height="124" rx="32" fill="none" stroke="url(#gGold)" stroke-width="4.5" filter="url(#fGlow)"/>'
                '<path d="M604 22l4 11 11 4-11 4-4 11-4-11-11-4 11-4z" fill="url(#gGold)" opacity="0.9"/></symbol>')
    # big pop-out winner card 1240 x 320 (ribbon on top)
    star = lambda x, y, s: f'<path d="M{x} {y - s}l{s * .28} {s * .72} {s * .72} {s * .28}-{s * .72} {s * .28}-{s * .28} {s * .72}-{s * .28}-{s * .72}-{s * .72}-{s * .28} {s * .72}-{s * .28}z" fill="url(#gGold)"/>'
    def bracket(x, y, dx, dy, c="#ffe08a"):
        return f'<path d="M{x} {y + dy * 46}V{y + dy * 14}A14 14 0 0 {1 if dx * dy > 0 else 0} {x + dx * 14} {y}H{x + dx * 46}" fill="none" stroke="{c}" stroke-width="5" stroke-linecap="round"/>'
    body.append('<symbol id="frame-winner-pop" viewBox="0 0 1300 600">'
                '<rect x="8" y="58" width="1284" height="536" rx="24" fill="#000" opacity="0.5" filter="url(#fSoft)"/>'
                '<rect x="8" y="48" width="1284" height="540" rx="24" fill="url(#gPopGlow)"/>'
                '<rect x="8" y="48" width="1284" height="540" rx="24" fill="url(#pBrush)"/>'
                '<rect x="8" y="48" width="1284" height="170" rx="24" fill="url(#gShine)"/>'
                '<rect x="8" y="48" width="1284" height="540" rx="24" fill="none" stroke="url(#gGold)" stroke-width="8" filter="url(#fGlow)"/>'
                '<rect x="26" y="66" width="1248" height="504" rx="12" fill="none" stroke="#ffe08a" stroke-opacity="0.38" stroke-width="2.5" stroke-dasharray="3 10" stroke-linecap="round"/>'
                + bracket(24, 64, 1, 1) + bracket(1276, 64, -1, 1) + bracket(24, 572, 1, -1) + bracket(1276, 572, -1, -1) +
                '<path d="M380 6H920L952 48L920 90H380L348 48Z" fill="url(#gGold)" stroke="#fff3b8" stroke-width="3" stroke-linejoin="round"/>'
                + star(70, 130, 24) + star(1230, 130, 24) + star(60, 540, 16) + star(1240, 540, 16) + '</symbol>')
    # ticker 1800 x 64 with golden cap on the left
    body.append('<symbol id="frame-ticker" viewBox="0 0 1800 64"><rect x="3" y="6" width="1794" height="56" rx="28" fill="#000" opacity="0.35" filter="url(#fSoft)"/>'
                '<rect x="3" y="3" width="1794" height="58" rx="29" fill="url(#gTickerFill)"/><rect x="3" y="3" width="1794" height="26" rx="29" fill="url(#gShine)"/>'
                '<rect x="3" y="3" width="1794" height="58" rx="29" fill="none" stroke="url(#gEdge)" stroke-width="2.5"/>'
                '<path d="M32 3H218L244 32L218 61H32A29 29 0 0 1 32 3Z" fill="url(#gGold)"/>'
                '<path d="M244 32L218 3M244 32L218 61" stroke="#fff3b8" stroke-width="1.5" opacity="0.7"/></symbol>')

    # ---- Daily Winner Bonus card 1500 x 620: festive plum + gold, ribbon on top, confetti dots, corner stars
    dots = "".join(
        f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}" opacity="0.55"/>'
        for x, y, r, c in [(120, 150, 5, "#ff9bd5"), (210, 90, 4, "#7be9ff"), (1330, 140, 6, "#ffe08a"), (1400, 230, 4, "#ff9bd5"),
                           (90, 330, 4, "#34d399"), (1420, 400, 5, "#7be9ff"), (160, 520, 5, "#ffe08a"), (1290, 540, 4, "#ff9bd5"),
                           (760, 560, 3, "#7be9ff"), (640, 120, 3, "#ffe08a"), (980, 100, 4, "#34d399")]
    )
    rays = "".join(
        f'<path d="M750 330L{750 + 900 * __import__("math").cos(a):.0f} {330 + 900 * __import__("math").sin(a):.0f}L{750 + 900 * __import__("math").cos(a + .1):.0f} {330 + 900 * __import__("math").sin(a + .1):.0f}Z" fill="#ffe08a" opacity="0.045"/>'
        for a in [i * 0.5236 for i in range(12)]
    )
    body.append('<symbol id="frame-daily" viewBox="0 0 1500 620">'
                '<rect x="8" y="58" width="1484" height="556" rx="22" fill="#000" opacity="0.45" filter="url(#fSoft)"/>'
                '<rect x="8" y="48" width="1484" height="562" rx="22" fill="url(#gDailyFill)"/>'
                '<g clip-path="url(#clipDaily)">' + rays + '</g>'
                '<clipPath id="clipDaily"><rect x="8" y="48" width="1484" height="562" rx="22"/></clipPath>'
                '<rect x="8" y="48" width="1484" height="150" rx="22" fill="url(#gShine)"/>'
                + dots +
                '<rect x="8" y="48" width="1484" height="562" rx="22" fill="none" stroke="url(#gGold)" stroke-width="8" filter="url(#fGlow)"/>'
                '<rect x="28" y="68" width="1444" height="522" rx="14" fill="none" stroke="#ffe08a" stroke-opacity="0.38" stroke-width="2.5" stroke-dasharray="3 10" stroke-linecap="round"/>'
                '<path d="M360 8H1140L1180 48L1140 90H360L320 48Z" fill="url(#gDailyRibbon)" stroke="#fff3b8" stroke-width="3" stroke-linejoin="round"/>'
                '<path d="M360 8H1140L1180 48" fill="none" stroke="#fff" stroke-opacity="0.35" stroke-width="2"/>'
                + star(78, 130, 26) + star(1422, 130, 26) + star(70, 548, 18) + star(1430, 548, 18) + star(1380, 70, 12) + star(120, 70, 12) +
                '</symbol>')
    # ---- "Yesterday's winner" card 520 x 190
    body.append('<symbol id="frame-yesterday" viewBox="0 0 520 190">'
                '<rect x="4" y="30" width="512" height="156" rx="16" fill="#000" opacity="0.38" filter="url(#fSoft)"/>'
                '<rect x="4" y="24" width="512" height="158" rx="16" fill="url(#gYesFill)"/>'
                '<rect x="4" y="24" width="512" height="64" rx="16" fill="url(#gShine)"/>'
                '<rect x="4" y="24" width="512" height="158" rx="16" fill="none" stroke="url(#gGold)" stroke-width="3.5"/>'
                '<path d="M110 2H410L430 24L410 46H110L90 24Z" fill="url(#gGold)" stroke="#fff3b8" stroke-width="1.5" stroke-linejoin="round"/>'
                + star(488, 60, 10) + star(34, 160, 8) + '</symbol>')
    body.append('<symbol id="icon-trophy" viewBox="0 0 40 40"><path d="M10 5h20v10a10 10 0 0 1-20 0z" fill="url(#gGold)" stroke="#fff3b8" stroke-width="1.5" stroke-linejoin="round"/>'
                '<path d="M10 8H4v3a7 7 0 0 0 7 7M30 8h6v3a7 7 0 0 1-7 7" fill="none" stroke="url(#gGold)" stroke-width="3" stroke-linecap="round"/>'
                '<path d="M20 25v6M13 35h14l-2-4H15z" fill="url(#gGold)" stroke="#fff3b8" stroke-width="1.2" stroke-linejoin="round"/></symbol>')
    body.append('<symbol id="icon-phone" viewBox="0 0 40 40"><rect x="11" y="3" width="18" height="34" rx="5" fill="url(#gGold)" stroke="#fff3b8" stroke-width="1.5"/>'
                '<rect x="14" y="8" width="12" height="20" rx="2" fill="#2a1a00"/><circle cx="20" cy="32.5" r="2" fill="#5a3b00"/><path d="M17 18h6M20 15v6" stroke="#ffe08a" stroke-width="2" stroke-linecap="round"/></symbol>')

    # ---- leaderboard cards 390 x 150 (same size as before; richer inside): brushed metal glass, double border, notches
    def podium(sid, panel, edge, accent, glow):
        halo = '<ellipse cx="195" cy="75" rx="200" ry="90" fill="url(#gHalo)" style="opacity:var(--glow,1)"/>' if glow else ""
        brackets = "".join(
            f'<path d="{d}" fill="none" stroke="{accent}" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round" opacity="0.9"/>'
            for d in ("M10 34V16A6 6 0 0 1 16 10H34", "M380 34V16A6 6 0 0 0 374 10H356", "M10 116V134A6 6 0 0 0 16 140H34", "M380 116V134A6 6 0 0 1 374 140H356")
        )
        body.append(
            f'<symbol id="{sid}" viewBox="0 0 390 150">{halo}'
            '<rect x="3" y="9" width="384" height="139" rx="16" fill="#000" opacity="0.4" filter="url(#fSoft)"/>'
            f'<rect x="3" y="3" width="384" height="144" rx="16" fill="url(#{panel})"/>'
            '<rect x="3" y="3" width="384" height="144" rx="16" fill="url(#pBrush)"/>'
            '<rect x="3" y="3" width="384" height="58" rx="16" fill="url(#gShine)"/>'
            f'<rect x="3" y="3" width="384" height="144" rx="16" fill="none" stroke="url(#{edge})" stroke-width="4.5"/>'
            f'<rect x="9" y="9" width="372" height="132" rx="11" fill="none" stroke="{accent}" stroke-opacity="0.32" stroke-width="1.5"/>'
            + brackets +
            f'<path d="M40 143H350" stroke="url(#{edge})" stroke-width="3" stroke-linecap="round" opacity="0.8"/>'
            f'<path d="M168 3H222L208 12H182Z" fill="url(#{edge})" opacity="0.9"/>'
            '</symbol>'
        )
    podium("frame-podium-gold", "gPodGold", "gGold", "#ffe08a", True)
    podium("frame-podium-silver", "gPodSilver", "gSilver", "#dfe6f5", False)
    podium("frame-podium-bronze", "gPodBronze", "gBronze", "#f0b27a", False)

    # ---- square avatar frames 200 x 200 (rounded-square bevelled metal + corner gems); the photo sits inside ~15 units
    def square(sid, grad, gem):
        gems = "".join(
            f'<rect x="{x - 7}" y="{y - 7}" width="14" height="14" rx="2" transform="rotate(45 {x} {y})" fill="{gem}" stroke="#fff" stroke-opacity="0.9" stroke-width="1"/>'
            for x, y in ((14, 14), (186, 14), (14, 186), (186, 186))
        ) + "".join(f'<circle cx="{x}" cy="{y}" r="3.2" fill="{gem}" stroke="#fff" stroke-opacity="0.8" stroke-width="0.8"/>' for x, y in ((100, 7), (100, 193), (7, 100), (193, 100)))
        body.append(
            f'<symbol id="{sid}" viewBox="0 0 200 200">'
            '<rect x="7" y="9" width="186" height="186" rx="38" fill="none" stroke="#000" stroke-opacity="0.45" stroke-width="14" filter="url(#fSoft)"/>'
            f'<rect x="7.5" y="7.5" width="185" height="185" rx="38" fill="none" stroke="url(#{grad})" stroke-width="14"/>'
            '<rect x="0.8" y="0.8" width="198.4" height="198.4" rx="44" fill="none" stroke="#fff" stroke-opacity="0.55" stroke-width="1.2"/>'
            '<rect x="14.5" y="14.5" width="171" height="171" rx="31" fill="none" stroke="#000" stroke-opacity="0.55" stroke-width="2.5"/>'
            '<path d="M24 60V44A20 20 0 0 1 44 24H62" fill="none" stroke="#fff" stroke-opacity="0.6" stroke-width="3.5" stroke-linecap="round"/>'
            + gems + '</symbol>'
        )
    square("sq-gold", "gGold", "#fff3b8")
    square("sq-silver", "gSilver", "#ffffff")
    square("sq-bronze", "gBronze", "#ffd9b0")
    square("sq-royal", "gRingRoyal", "#7be9ff")
    body.append('<symbol id="icon-lock" viewBox="0 0 40 40"><rect x="8" y="17" width="24" height="18" rx="5" fill="url(#gGold)"/>'
                '<path d="M13 17V12a7 7 0 0 1 14 0V17" fill="none" stroke="#fff3b8" stroke-width="4" stroke-linecap="round"/><circle cx="20" cy="26" r="3" fill="#5a3b00"/></symbol>')
    body.append('<symbol id="icon-star" viewBox="0 0 40 40"><path d="M20 3l5 11 12 1.5-9 8 2.6 12L20 29.5 9.4 35.5 12 23.5l-9-8L15 14z" fill="url(#gGold)" stroke="#fff3b8" stroke-width="1.5" stroke-linejoin="round"/></symbol>')
    body.append('<symbol id="icon-diamond" viewBox="0 0 24 24"><path d="M12 2L22 12L12 22L2 12Z" fill="url(#gGold)"/></symbol>')
    return "".join(body)


def main() -> None:
    text = SHEET.read_text(encoding="utf-8")
    text = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\s*", "", text, flags=re.S)
    for sid in REPLACED + ["icon-lock", "icon-star", "icon-diamond", "frame-winner-pop", "frame-ticker"]:
        text = re.sub(rf'<symbol id="{sid}".*?</symbol>\s*', "", text, flags=re.S)
    block = f"\n  {BEGIN}\n  <defs>{GRADS}</defs>\n  {layout_symbols()}\n  {build_templates()}\n  {END}\n"
    text = text.replace("</svg>", block + "</svg>") if text.rstrip().endswith("</svg>") else text + block
    # the replace above targets the first closing tag; the sheet has exactly one root closing tag at the end
    SHEET.write_text(text, encoding="utf-8")
    ids = re.findall(r'<symbol id="(tpl-\d+-[a-z]+)"', text)
    print(f"wrote {SHEET.name}: {len(ids)} template symbols ({len(ids) // 3} templates)")


if __name__ == "__main__":
    sys.exit(main())
