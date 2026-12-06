"""Small SVG/HTML kit for the SDS diagrams (Diagram Design skill conventions).

Every diagram is a self-contained HTML page with one inline SVG.
Paint order follows the skill: background -> zones -> connectors ->
connector labels -> nodes -> legend. Geometry sits on a 4px grid. Connectors
are orthogonal with r=8 rounded corners. Labels are at most 14 uppercase
characters on an opaque paper mask, 8px clear of their stroke.

Print-friendly academic skin (chosen by the user on 2026-12-06): near-white
warm paper, dark ink, grey hierarchy, one deep-blue accent for 1-2 focal
elements, deep teal for external/HTTP calls.
"""

from __future__ import annotations

import html
from dataclasses import dataclass, field
from pathlib import Path

# ----------------------------------------------------------------- tokens
PAPER = "#fafaf7"
PAPER2 = "#f0f0eb"
INK = "#1f2430"
MUTED = "#4a5468"
SOFT = "#566074"
ACCENT = "#1d4e89"
LINK = "#2c6e63"
WHITE = "#ffffff"
INK_RGB = (31, 36, 48)
ACCENT_RGB = (29, 78, 137)
MUTED_RGB = (74, 84, 104)
LINK_RGB = (44, 110, 99)

SANS = "'Geist', system-ui, sans-serif"
MONO = "'Geist Mono', ui-monospace, monospace"
SERIF = "'Instrument Serif', 'Noto Serif', serif"

FONT_LINK = (
    '<link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:'
    "ital@0;1&family=Geist:wght@400;500;600&family=Geist+Mono:wght@400;500;600"
    '&display=swap" rel="stylesheet">'
)


def ink(a: float) -> str:
    return f"rgba({INK_RGB[0]},{INK_RGB[1]},{INK_RGB[2]},{a})"


def acc(a: float) -> str:
    return f"rgba({ACCENT_RGB[0]},{ACCENT_RGB[1]},{ACCENT_RGB[2]},{a})"


def mut(a: float) -> str:
    return f"rgba({MUTED_RGB[0]},{MUTED_RGB[1]},{MUTED_RGB[2]},{a})"


def lnk(a: float) -> str:
    return f"rgba({LINK_RGB[0]},{LINK_RGB[1]},{LINK_RGB[2]},{a})"


# node treatments (style-guide "Node type -> treatment")
TREAT = {
    "focal": (acc(0.07), ACCENT, None),
    "backend": (WHITE, INK, None),
    "store": (ink(0.05), MUTED, None),
    "external": (ink(0.03), ink(0.45), None),
    "input": (mut(0.10), SOFT, None),
    "optional": (ink(0.02), ink(0.35), "4,3"),
    "security": (acc(0.05), acc(0.5), "4,4"),
}

E = html.escape


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def text_w(s: str, size: float, mono: bool = False, ls_em: float = 0.0) -> float:
    per = 0.62 if mono else 0.60
    return len(s) * size * (per + ls_em)


def r4(v: float) -> int:
    """Round up to the 4px grid."""
    v = int(-(-v // 1))
    return v + (-v % 4)


WARN: list[str] = []


# ----------------------------------------------------------------- paths
def orth(points: list[tuple[float, float]], r: float = 8) -> str:
    """Orthogonal polyline through ``points`` with quarter-curve corners."""
    if len(points) < 2:
        raise ValueError("need two points")
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        if x1 != x2 and y1 != y2:
            raise ValueError(f"diagonal segment {points}")
    d = [f"M {points[0][0]},{points[0][1]}"]
    for i in range(1, len(points) - 1):
        (px, py), (cx, cy), (nx, ny) = points[i - 1], points[i], points[i + 1]
        l1 = abs(cx - px) + abs(cy - py)
        l2 = abs(nx - cx) + abs(ny - cy)
        rr = min(r, l1 / 2, l2 / 2)
        sx = (cx - px) / l1 if l1 else 0
        sy = (cy - py) / l1 if l1 else 0
        ex = (nx - cx) / l2 if l2 else 0
        ey = (ny - cy) / l2 if l2 else 0
        a = (cx - sx * rr, cy - sy * rr)
        b = (cx + ex * rr, cy + ey * rr)
        d.append(f"L {a[0]:g},{a[1]:g} Q {cx:g},{cy:g} {b[0]:g},{b[1]:g}")
    d.append(f"L {points[-1][0]:g},{points[-1][1]:g}")
    return " ".join(d)


# ----------------------------------------------------------------- doc
@dataclass
class Diagram:
    slug: str
    width: int
    height: int
    title: str  # svg <title> / h1
    desc: str  # one sentence
    eyebrow: str  # e.g. "SDS §3.1 · ARCHITECTURE"
    subtitle: str = ""
    caption: str = ""  # figure caption under the diagram (HTML page only)
    status: str = ""  # implemented / partial / proposed note in svg footer
    evidence: list[str] = field(default_factory=list)  # source paths
    notes: list[str] = field(default_factory=list)
    zones: list[str] = field(default_factory=list)
    arrows: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    nodes: list[str] = field(default_factory=list)
    top: list[str] = field(default_factory=list)
    legend_items: list[tuple[str, str]] = field(default_factory=list)
    extra_defs: list[str] = field(default_factory=list)

    # ------------------------------------------------------------ zones
    def zone(self, x, y, w, h, label, dashed=False, fill=None, label_right=False):
        dash = ' stroke-dasharray="4,4"' if dashed else ""
        f = fill or ink(0.02)
        st = ink(0.22) if dashed else ink(0.12)
        self.zones.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{f}" '
            f'stroke="{st}" stroke-width="0.8"{dash}/>'
        )
        lab = label.upper()
        lw = r4(text_w(lab, 7, True, 0.14) + 12)
        lx = x + w - 12 - lw if label_right else x + 12
        self.zones.append(
            f'<rect x="{lx}" y="{y + 4}" width="{lw}" height="12" rx="2" fill="{PAPER}"/>'
            f'<text x="{lx + lw / 2:g}" y="{y + 13}" fill="{SOFT}" font-size="7" '
            f'font-family="{MONO}" text-anchor="middle" letter-spacing="0.14em">{esc(lab)}</text>'
        )

    # ------------------------------------------------------------ nodes
    def node(self, x, y, w, h, name, sub=None, tag=None, kind="backend",
             sub2=None, name_size=12, badge=None, align="center"):
        fill, stroke, dash = TREAT[kind]
        d = f' stroke-dasharray="{dash}"' if dash else ""
        sw = "1.2" if kind == "focal" else "1"
        out = [
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{PAPER}"/>',
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{sw}"{d}/>',
        ]
        tagc = ACCENT if kind == "focal" else (LINK if kind == "external" else SOFT)
        if tag:
            tw = r4(text_w(tag, 7, True, 0.08) + 8)
            out.append(
                f'<rect x="{x + 8}" y="{y + 6}" width="{tw}" height="12" rx="2" fill="none" '
                f'stroke="{tagc}" stroke-opacity="0.55" stroke-width="0.8"/>'
                f'<text x="{x + 8 + tw / 2:g}" y="{y + 15}" fill="{tagc}" font-size="7" '
                f'font-family="{MONO}" text-anchor="middle" letter-spacing="0.08em">{esc(tag)}</text>'
            )
        if badge:
            bw = r4(text_w(badge, 7, True, 0.08) + 8)
            out.append(
                f'<rect x="{x + w - 8 - bw}" y="{y + 6}" width="{bw}" height="12" rx="2" '
                f'fill="{PAPER}" stroke="{ink(0.3)}" stroke-width="0.8"/>'
                f'<text x="{x + w - 8 - bw / 2:g}" y="{y + 15}" fill="{MUTED}" font-size="7" '
                f'font-family="{MONO}" text-anchor="middle" letter-spacing="0.08em">{esc(badge)}</text>'
            )
        cx = x + w / 2
        lines = [s for s in (sub, sub2) if s]
        top_pad = 20 if (tag or badge) else 0
        body_h = h - top_pad
        block = name_size + 4 + 13 * len(lines)
        ny = y + top_pad + (body_h - block) / 2 + name_size - 1
        if align == "top":
            ny = y + top_pad + 8 + name_size
        out.append(
            f'<text x="{cx:g}" y="{ny:g}" fill="{INK}" font-size="{name_size}" font-weight="600" '
            f'font-family="{SANS}" text-anchor="middle">{esc(name)}</text>'
        )
        self._fit(name, name_size, False, w, f"node {name}")
        for i, s in enumerate(lines):
            out.append(
                f'<text x="{cx:g}" y="{ny + 15 + 13 * i:g}" fill="{MUTED}" font-size="9" '
                f'font-family="{MONO}" text-anchor="middle">{esc(s)}</text>'
            )
            self._fit(s, 9, True, w, f"sublabel of {name}")
        self.nodes.append("".join(out))
        return (x, y, w, h)

    def chip(self, x, y, w, name, ver=None, h=24, layer="nodes", accent=False):
        """Artifact chip (deployment) or module chip (layer stack)."""
        stroke = ACCENT if accent else MUTED
        fill = acc(0.07) if accent else ink(0.05)
        out = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="{fill}" '
               f'stroke="{stroke}" stroke-width="0.8"/>'
               f'<text x="{x + 8}" y="{y + h / 2 + 4:g}" fill="{INK}" font-size="11" '
               f'font-family="{SANS}" font-weight="500">{esc(name)}</text>')
        need = text_w(name, 11) + 16
        if ver:
            out += (f'<text x="{x + w - 8}" y="{y + h / 2 + 3:g}" fill="{MUTED}" font-size="9" '
                    f'font-family="{MONO}" text-anchor="end">{esc(ver)}</text>')
            need += text_w(ver, 9, True) + 8
        if need > w:
            WARN.append(f"[{self.slug}] chip '{name}' needs {need:.0f}px > {w}px")
        getattr(self, layer).append(out)

    def _fit(self, s, size, mono, w, what):
        need = text_w(s, size, mono) + 12
        if need > w:
            WARN.append(f"[{self.slug}] {what}: '{s}' needs {need:.0f}px > box {w}px")

    def raw(self, svg: str, layer: str = "nodes"):
        getattr(self, layer).append(svg)

    # ------------------------------------------------------------ arrows
    def arrow(self, pts, kind="muted", dashed=False, label=None, at=None,
              side="above", seg=None, marker=True, width=None, dash="5,4"):
        color = {"muted": MUTED, "accent": ACCENT, "link": LINK, "ink": INK}[kind]
        mk = {"muted": "arrow", "accent": "arrow-accent", "link": "arrow-link", "ink": "arrow-ink"}[kind]
        sw = width or ("1.2" if kind in ("accent",) else "1")
        da = f' stroke-dasharray="{dash}"' if dashed else ""
        m = f' marker-end="url(#{mk})"' if marker else ""
        self.arrows.append(
            f'<path d="{orth(pts)}" fill="none" stroke="{color}" stroke-width="{sw}"{da}{m}/>'
        )
        if label:
            self.label_on(pts, label, side=side, seg=seg, at=at)

    def label_on(self, pts, text, side="above", seg=None, at=None):
        """Place a masked label beside segment ``seg`` (default: longest)."""
        text = text.upper()
        if len(text) > 14:
            WARN.append(f"[{self.slug}] arrow label >14 chars: {text}")
        if seg is None:
            lens = [abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in zip(pts, pts[1:])]
            seg = lens.index(max(lens))
        (x1, y1), (x2, y2) = pts[seg], pts[seg + 1]
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        if at is not None:
            if y1 == y2:
                mx = at
            else:
                my = at
        w = r4(text_w(text, 8, True, 0.06) + 8)
        h = 12
        if y1 == y2:  # horizontal
            rx = mx - w / 2
            ry = my - 8 - h if side == "above" else my + 8
        else:  # vertical
            ry = my - h / 2
            rx = mx + 8 if side == "right" else mx - 8 - w
        self.labels.append(
            f'<rect x="{rx:g}" y="{ry:g}" width="{w}" height="{h}" rx="2" fill="{PAPER}"/>'
            f'<text x="{rx + w / 2:g}" y="{ry + 9:g}" fill="{SOFT}" font-size="8" '
            f'font-family="{MONO}" text-anchor="middle" letter-spacing="0.06em">{esc(text)}</text>'
        )

    def tag_text(self, x, y, text, color=None, anchor="start", size=8, ls="0.06em",
                 mono=True, weight=None, layer="labels", italic=False):
        fam = MONO if mono else SANS
        fw = f' font-weight="{weight}"' if weight else ""
        it = ' font-style="italic"' if italic else ""
        getattr(self, layer).append(
            f'<text x="{x:g}" y="{y:g}" fill="{color or SOFT}" font-size="{size}" '
            f'font-family="{fam}" text-anchor="{anchor}" letter-spacing="{ls}"{fw}{it}>{esc(text)}</text>'
        )

    def callout(self, x, y, lines, anchor="start", layer="top"):
        for i, s in enumerate(lines):
            getattr(self, layer).append(
                f'<text x="{x:g}" y="{y + 18 * i:g}" fill="{MUTED}" font-size="14" '
                f'font-family="{SERIF}" font-style="italic" text-anchor="{anchor}">{esc(s)}</text>'
            )

    # ------------------------------------------------------------ legend
    def legend(self, items: list[tuple[str, str]], y=None):
        self.legend_items = items
        self._legend_y = y

    def _legend_svg(self) -> str:
        if not self.legend_items and not self.status:
            return ""
        ly = self._legend_y if getattr(self, "_legend_y", None) else self.height - 44
        out = [
            f'<line x1="32" y1="{ly - 12}" x2="{self.width - 32}" y2="{ly - 12}" '
            f'stroke="{ink(0.12)}" stroke-width="0.8"/>',
            f'<text x="32" y="{ly + 4}" fill="{MUTED}" font-size="8" font-family="{MONO}" '
            f'letter-spacing="0.14em">LEGEND</text>',
        ]
        x = 100
        for kind, lab in self.legend_items:
            out.append(self._swatch(kind, x, ly - 4))
            out.append(
                f'<text x="{x + 30}" y="{ly + 4}" fill="{SOFT}" font-size="8" '
                f'font-family="{MONO}" letter-spacing="0.04em">{esc(lab)}</text>'
            )
            x += 30 + r4(text_w(lab, 8, True, 0.04)) + 24
        if x > self.width - 20:
            WARN.append(f"[{self.slug}] legend overflows ({x} > {self.width})")
        if self.status:
            out.append(
                f'<text x="32" y="{ly + 24}" fill="{SOFT}" font-size="8" font-family="{MONO}" '
                f'letter-spacing="0.04em">{esc(self.status)}</text>'
            )
        return "".join(out)

    def _swatch(self, kind, x, y):
        if kind in TREAT:
            fill, stroke, dash = TREAT[kind]
            d = f' stroke-dasharray="{dash}"' if dash else ""
            return (f'<rect x="{x}" y="{y - 4}" width="20" height="12" rx="2" fill="{fill}" '
                    f'stroke="{stroke}" stroke-width="1"{d}/>')
        if kind.startswith("line-"):
            spec = kind[5:]
            dashed = spec.endswith("-dashed")
            base = spec.replace("-dashed", "")
            color = {"muted": MUTED, "accent": ACCENT, "link": LINK, "ink": INK}[base]
            mk = {"muted": "arrow", "accent": "arrow-accent", "link": "arrow-link", "ink": "arrow-ink"}[base]
            da = ' stroke-dasharray="5,4"' if dashed else ""
            return (f'<line x1="{x}" y1="{y + 2}" x2="{x + 20}" y2="{y + 2}" stroke="{color}" '
                    f'stroke-width="1"{da} marker-end="url(#{mk})"/>')
        if kind.startswith("svg:"):
            return (kind[4:].replace("{x2}", str(x + 22)).replace("{x}", str(x))
                    .replace("{y}", str(y + 2)))
        raise ValueError(kind)

    # ------------------------------------------------------------ output
    def svg(self) -> str:
        defs = (
            f'<marker id="arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">'
            f'<polygon points="0 0, 8 3, 0 6" fill="{MUTED}"/></marker>'
            f'<marker id="arrow-accent" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">'
            f'<polygon points="0 0, 8 3, 0 6" fill="{ACCENT}"/></marker>'
            f'<marker id="arrow-link" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">'
            f'<polygon points="0 0, 8 3, 0 6" fill="{LINK}"/></marker>'
            f'<marker id="arrow-ink" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">'
            f'<polygon points="0 0, 8 3, 0 6" fill="{INK}"/></marker>'
            + "".join(self.extra_defs)
        )
        body = "\n".join(
            [f'<rect width="100%" height="100%" fill="{PAPER}"/>']
            + self.zones + self.arrows + self.labels + self.nodes + self.top
            + [self._legend_svg()]
        )
        return (
            f'<svg viewBox="0 0 {self.width} {self.height}" xmlns="http://www.w3.org/2000/svg" '
            f'role="img" aria-labelledby="{self.slug}-title {self.slug}-desc">\n'
            f'<title id="{self.slug}-title">{esc(self.title)}</title>\n'
            f'<desc id="{self.slug}-desc">{esc(self.desc)}</desc>\n'
            f"<defs>{defs}</defs>\n{body}\n</svg>"
        )

    def page(self) -> str:
        ev = ""
        if self.evidence:
            ev = ('<p class="ev"><b>Evidence:</b> '
                  + ", ".join(f"<code>{esc(e)}</code>" for e in self.evidence) + "</p>")
        notes = ""
        if self.notes:
            notes = "<ul class=\"notes\">" + "".join(f"<li>{esc(n)}</li>" for n in self.notes) + "</ul>"
        sub = f'<p class="sub">{esc(self.subtitle)}</p>' if self.subtitle else ""
        cap = f'<p class="cap">{esc(self.caption)}</p>' if self.caption else ""
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(self.title)}</title>
{FONT_LINK}
<style>
*, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
:root {{ --paper: {PAPER}; --ink: {INK}; --muted: {MUTED}; --soft: {SOFT}; --accent: {ACCENT};
  --sans: {SANS}; --serif: {SERIF}; --mono: {MONO}; }}
body {{ font-family: var(--sans); background: var(--paper); color: var(--ink);
  min-height: 100vh; display: flex; align-items: flex-start; justify-content: center; padding: 3rem 2rem; }}
.frame {{ max-width: {self.width + 48}px; width: 100%; min-width: 0; }}
.diagram-container {{ width: 100%; overflow-x: auto; }}
.eyebrow {{ font-family: var(--mono); font-size: 0.66rem; font-weight: 500; letter-spacing: 0.18em;
  text-transform: uppercase; color: var(--muted); margin-bottom: 0.5rem; }}
h1 {{ font-family: var(--serif); font-size: clamp(1.5rem, 2.4vw + 0.75rem, 2rem); font-weight: 400;
  letter-spacing: -0.02em; line-height: 1.15; color: var(--ink); margin-bottom: 0.4rem; }}
.sub {{ color: var(--muted); font-size: 0.9rem; margin-bottom: 1.25rem; max-width: 72ch; }}
svg {{ width: 100%; min-width: {self.width}px; display: block; }}
.cap {{ margin-top: 1rem; font-size: 0.85rem; color: var(--ink); max-width: 90ch; }}
.ev {{ margin-top: 0.5rem; font-size: 0.75rem; color: var(--muted); max-width: 110ch; line-height: 1.5; }}
.ev code {{ font-family: var(--mono); font-size: 0.7rem; }}
.notes {{ margin: 0.5rem 0 0 1.1rem; font-size: 0.75rem; color: var(--muted); max-width: 100ch; line-height: 1.5; }}
footer {{ margin-top: 1.25rem; padding-top: 0.6rem; border-top: 1px solid rgba(31,36,48,0.12);
  font-family: var(--mono); font-size: 0.65rem; color: var(--muted); }}
@media print {{ .diagram-container {{ overflow-x: visible; }} svg {{ min-width: 0; }} }}
</style>
</head>
<body>
<div class="frame">
<p class="eyebrow">{esc(self.eyebrow)}</p>
<h1>{esc(self.title)}</h1>
{sub}
<div class="diagram-container">
{self.svg()}
</div>
{cap}
{ev}
{notes}
<footer>PSX Multi-Agent Financial Advisor · Software Design Specification · reverse-engineered from commit 8ff879c</footer>
</div>
</body>
</html>
"""

    def write(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.page(), encoding="utf-8")
        return path


# ===================================================================== ER
def entity(d: Diagram, x, y, w, name, fields, tag="ENTITY", focal=False, note=None, dashed=False):
    """ER entity box. fields: list of (name, type). '#' prefix = key, '→' = FK."""
    row = 18
    h = 40 + row * len(fields) + 10
    stroke = ACCENT if focal else INK
    fill = acc(0.04) if focal else WHITE
    head = acc(0.10) if focal else ink(0.04)
    dash = ' stroke-dasharray="4,3"' if dashed else ""
    out = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{PAPER}"/>',
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{fill}" stroke="{stroke}" '
        f'stroke-width="1"{dash}/>',
        f'<rect x="{x + 1}" y="{y + 1}" width="{w - 2}" height="38" rx="5" fill="{head}"/>',
        f'<line x1="{x}" y1="{y + 40}" x2="{x + w}" y2="{y + 40}" stroke="{acc(0.4) if focal else ink(0.22)}" '
        f'stroke-width="1"/>',
        f'<text x="{x + 12}" y="{y + 15}" fill="{ACCENT if focal else MUTED}" font-size="7" '
        f'font-family="{MONO}" letter-spacing="0.14em">{esc(tag)}</text>',
        f'<text x="{x + 12}" y="{y + 32}" fill="{INK}" font-size="14" font-weight="600" '
        f'font-family="{SANS}">{esc(name)}</text>',
    ]
    if text_w(name, 14) + 24 > w:
        WARN.append(f"[{d.slug}] entity name '{name}' too wide for {w}")
    if note:
        out.append(f'<text x="{x + w - 12}" y="{y + 15}" fill="{SOFT}" font-size="7" font-family="{MONO}" '
                   f'text-anchor="end" letter-spacing="0.08em">{esc(note)}</text>')
    for i, (fname, ftype) in enumerate(fields):
        fy = y + 40 + 16 + row * i
        key = fname.startswith("#")
        out.append(f'<text x="{x + 12}" y="{fy}" fill="{INK}" font-size="10" font-family="{MONO}"'
                   f'{" font-weight=\"600\"" if key else ""}>{esc(fname)}</text>')
        out.append(f'<text x="{x + w - 12}" y="{fy}" fill="{MUTED}" font-size="9" font-family="{MONO}" '
                   f'text-anchor="end">{esc(ftype)}</text>')
        need = text_w(fname, 10, True) + text_w(ftype, 9, True) + 32
        if need > w:
            WARN.append(f"[{d.slug}] {name}.{fname} row needs {need:.0f} > {w}")
    d.nodes.append("".join(out))
    return (x, y, w, h)


def rel(d: Diagram, pts, card_a, card_b, label=None, dashed=False, label_seg=None, side="above",
        card_side_a=None, card_side_b=None, label_at=None):
    """Relationship line (no arrowheads) with cardinalities at both ends."""
    da = ' stroke-dasharray="4,3"' if dashed else ""
    d.arrows.append(f'<path d="{orth(pts)}" fill="none" stroke="{MUTED}" stroke-width="1"{da}/>')
    _card(d, pts[0], pts[1], card_a, card_side_a)
    _card(d, pts[-1], pts[-2], card_b, card_side_b)
    if label:
        d.label_on(pts, label, side=side, seg=label_seg, at=label_at)


def _card(d, p, q, text, side=None):
    (x, y), (nx, ny) = p, q
    w = r4(text_w(text, 9, True) + 4)
    if y == ny:  # horizontal segment
        sx = 1 if nx > x else -1
        cx = x + sx * (14 + w / 2)
        ry = y - 16 if side != "below" else y + 4
        rx = cx - w / 2
    else:
        sy = 1 if ny > y else -1
        cy = y + sy * 16
        ry = cy - 6
        rx = x + 4 if side != "left" else x - 4 - w
    d.labels.append(
        f'<rect x="{rx:g}" y="{ry:g}" width="{w}" height="12" rx="2" fill="{PAPER}"/>'
        f'<text x="{rx + w / 2:g}" y="{ry + 9:g}" fill="{INK}" font-size="9" font-weight="600" '
        f'font-family="{MONO}" text-anchor="middle">{esc(text)}</text>')


# ===================================================================== UML
UML_DEFS = (
    f'<marker id="u-tri" markerWidth="14" markerHeight="12" refX="13" refY="6" orient="auto">'
    f'<polygon points="1 1, 13 6, 1 11" fill="{PAPER}" stroke="{INK}" stroke-width="1"/></marker>'
    f'<marker id="u-dia-f" markerWidth="16" markerHeight="10" refX="1" refY="5" orient="auto">'
    f'<polygon points="1 5, 8 1, 15 5, 8 9" fill="{INK}" stroke="{INK}" stroke-width="1"/></marker>'
    f'<marker id="u-dia-h" markerWidth="16" markerHeight="10" refX="1" refY="5" orient="auto">'
    f'<polygon points="1 5, 8 1, 15 5, 8 9" fill="{PAPER}" stroke="{INK}" stroke-width="1"/></marker>'
    f'<marker id="u-open" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto">'
    f'<polyline points="1 1, 9 5, 1 9" fill="none" stroke="{INK}" stroke-width="1.1"/></marker>'
)


def uclass(d: Diagram, x, y, w, name, attrs=(), ops=(), stereo=None, abstract=False, focal=False):
    lh = 14
    name_h = 32 + (12 if stereo else 0)
    a_h = (len(attrs) * lh + 12) if attrs else 0
    o_h = (len(ops) * lh + 12) if ops else 0
    h = name_h + a_h + o_h
    stroke = ACCENT if focal else INK
    fill = acc(0.05) if focal else WHITE
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{PAPER}"/>',
           f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{fill}" stroke="{stroke}" '
           f'stroke-width="{1.2 if focal else 1}"/>']
    cx = x + w / 2
    ty = y + 20
    if stereo:
        out.append(f'<text x="{cx:g}" y="{y + 16}" fill="{MUTED}" font-size="8" font-family="{MONO}" '
                   f'text-anchor="middle" letter-spacing="0.06em">«{esc(stereo)}»</text>')
        ty += 12
    it = ' font-style="italic"' if abstract else ""
    out.append(f'<text x="{cx:g}" y="{ty + 1}" fill="{INK}" font-size="12" font-weight="600" '
               f'font-family="{SANS}" text-anchor="middle"{it}>{esc(name)}</text>')
    yy = y + name_h
    for comp in (attrs, ops):
        if not comp:
            continue
        out.append(f'<line x1="{x}" y1="{yy}" x2="{x + w}" y2="{yy}" stroke="{ink(0.22)}" stroke-width="1"/>')
        for i, line in enumerate(comp):
            out.append(f'<text x="{x + 10}" y="{yy + 18 + lh * i}" fill="{INK}" font-size="9" '
                       f'font-family="{MONO}" xml:space="preserve">{esc(line)}</text>')
            if text_w(line, 9, True) + 20 > w:
                WARN.append(f"[{d.slug}] {name}: '{line}' too wide for {w}")
        yy += len(comp) * lh + 12
    d.nodes.append("".join(out))
    return (x, y, w, h)


def urel(d: Diagram, pts, kind, label=None, mult_a=None, mult_b=None, label_seg=None, side="above",
         label_at=None):
    """kind: inherit | realize | compose | aggregate | assoc | depend. For compose/aggregate the
    path starts at the OWNER; for the others it ends at the target."""
    if kind == "inherit":
        a = f'marker-end="url(#u-tri)"'; da = ""
    elif kind == "realize":
        a = f'marker-end="url(#u-tri)"'; da = ' stroke-dasharray="5,4"'
    elif kind == "compose":
        a = f'marker-start="url(#u-dia-f)"'; da = ""
    elif kind == "aggregate":
        a = f'marker-start="url(#u-dia-h)"'; da = ""
    elif kind == "assoc":
        a = f'marker-end="url(#u-open)"'; da = ""
    elif kind == "depend":
        a = f'marker-end="url(#u-open)"'; da = ' stroke-dasharray="4,3"'
    else:
        raise ValueError(kind)
    d.arrows.append(f'<path d="{orth(pts)}" fill="none" stroke="{INK}" stroke-width="1"{da} {a}/>')
    if mult_a:
        _card(d, pts[0], pts[1], mult_a)
    if mult_b:
        _card(d, pts[-1], pts[-2], mult_b)
    if label:
        d.label_on(pts, label, side=side, seg=label_seg, at=label_at)


def uml_legend_items():
    def sw(marker, dash="", start=False):
        m = f'marker-start="url(#{marker})"' if start else f'marker-end="url(#{marker})"'
        x1, x2 = ("{x}", "{x2}")
        return ("svg:" + f'<line x1="{{x}}" y1="{{y}}" x2="{{x2}}" y2="{{y}}" stroke="{INK}" '
                f'stroke-width="1"{dash} {m}/>')
    return [
        (sw("u-tri"), "inheritance"),
        (sw("u-tri", ' stroke-dasharray="5,4"'), "realization"),
        (sw("u-dia-f", start=True), "composition"),
        (sw("u-dia-h", start=True), "aggregation"),
        (sw("u-open"), "association"),
        (sw("u-open", ' stroke-dasharray="4,3"'), "dependency"),
    ]


# ===================================================================== free labels
def mlabel(d: Diagram, x, y, text, anchor="middle", size=9, color=None, mask=True, layer="labels"):
    """Mixed-case mono label on an opaque paper mask (sequence messages, guards, transitions).
    (x, y) is the text baseline anchor."""
    w = r4(text_w(text, size, True) + 8)
    if anchor == "middle":
        rx = x - w / 2
    elif anchor == "start":
        rx = x - 4
    else:
        rx = x - w + 4
    out = ""
    if mask:
        out += f'<rect x="{rx:g}" y="{y - size - 1:g}" width="{w}" height="{size + 5}" rx="2" fill="{PAPER}"/>'
    out += (f'<text x="{x:g}" y="{y:g}" fill="{color or MUTED}" font-size="{size}" font-family="{MONO}" '
            f'text-anchor="{anchor}">{esc(text)}</text>')
    getattr(d, layer).append(out)
    return w


# ===================================================================== DFD (Gane-Sarson)
def dfd_process(d: Diagram, x, y, w, h, num, name, sub=None, focal=False):
    stroke = ACCENT if focal else INK
    fill = acc(0.06) if focal else WHITE
    band = acc(0.10) if focal else ink(0.04)
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{PAPER}"/>',
           f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{stroke}" '
           f'stroke-width="{1.2 if focal else 1}"/>',
           f'<path d="M {x + 1},{y + 22} L {x + 1},{y + 10} Q {x + 1},{y + 1} {x + 10},{y + 1} '
           f'L {x + w - 10},{y + 1} Q {x + w - 1},{y + 1} {x + w - 1},{y + 10} L {x + w - 1},{y + 22} Z" '
           f'fill="{band}"/>',
           f'<line x1="{x}" y1="{y + 22}" x2="{x + w}" y2="{y + 22}" stroke="{acc(0.4) if focal else ink(0.25)}" '
           f'stroke-width="0.8"/>',
           f'<text x="{x + w / 2:g}" y="{y + 15}" fill="{ACCENT if focal else MUTED}" font-size="8" '
           f'font-family="{MONO}" text-anchor="middle" letter-spacing="0.12em">{esc(num)}</text>']
    body = h - 22
    lines = [s for s in ([sub] if isinstance(sub, str) else (sub or []))]
    block = 12 + 13 * len(lines)
    ny = y + 22 + (body - block) / 2 + 11
    out.append(f'<text x="{x + w / 2:g}" y="{ny:g}" fill="{INK}" font-size="12" font-weight="600" '
               f'font-family="{SANS}" text-anchor="middle">{esc(name)}</text>')
    d._fit(name, 12, False, w, f"process {name}")
    for i, s in enumerate(lines):
        out.append(f'<text x="{x + w / 2:g}" y="{ny + 15 + 13 * i:g}" fill="{MUTED}" font-size="9" '
                   f'font-family="{MONO}" text-anchor="middle">{esc(s)}</text>')
        d._fit(s, 9, True, w, f"process sub {s}")
    d.nodes.append("".join(out))


def dfd_store(d: Diagram, x, y, w, sid, name, h=36):
    """Open-ended data store: id cell on the left, no right edge."""
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{PAPER}"/>',
           f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{ink(0.05)}"/>',
           f'<path d="M {x + w},{y} L {x},{y} L {x},{y + h} L {x + w},{y + h}" fill="none" '
           f'stroke="{MUTED}" stroke-width="1"/>',
           f'<line x1="{x + 36}" y1="{y}" x2="{x + 36}" y2="{y + h}" stroke="{MUTED}" stroke-width="1"/>',
           f'<text x="{x + 18}" y="{y + h / 2 + 3:g}" fill="{MUTED}" font-size="9" font-weight="600" '
           f'font-family="{MONO}" text-anchor="middle">{esc(sid)}</text>',
           f'<text x="{x + 48}" y="{y + h / 2 + 4:g}" fill="{INK}" font-size="12" font-weight="500" '
           f'font-family="{SANS}">{esc(name)}</text>']
    if text_w(name, 12) + 60 > w:
        WARN.append(f"[{d.slug}] store '{name}' too wide for {w}")
    d.nodes.append("".join(out))


# ===================================================================== sequence
SEQ_DEFS = (f'<marker id="arrow-open" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">'
            f'<polyline points="0 0, 8 3, 0 6" fill="none" stroke="{MUTED}" stroke-width="1.2"/></marker>')


def lifeline(d: Diagram, cx, top, bottom, name, sub=None, kind="backend", w=160, h=48):
    d.node(cx - w // 2, top, w, h, name, sub, kind=kind)
    d.zones.append(f'<line x1="{cx}" y1="{top + h}" x2="{cx}" y2="{bottom}" stroke="{ink(0.2)}" '
                   f'stroke-width="1" stroke-dasharray="3,3"/>')


def activation(d: Diagram, cx, y1, y2):
    d.nodes.append(f'<rect x="{cx - 4}" y="{y1}" width="8" height="{y2 - y1}" fill="{PAPER}"/>'
                   f'<rect x="{cx - 4}" y="{y1}" width="8" height="{y2 - y1}" fill="{ink(0.06)}" '
                   f'stroke="{MUTED}" stroke-width="0.8"/>')


def msg(d: Diagram, x1, x2, y, label, kind="call", accent=False):
    """kind: call | return | async. x1/x2 are the edges of the activation bars."""
    color = ACCENT if accent else (LINK if kind == "link" else MUTED)
    mk = "arrow-accent" if accent else ("arrow-link" if kind == "link" else "arrow")
    da = ""
    if kind == "return":
        da = ' stroke-dasharray="5,4"'
    elif kind == "async":
        da = ' stroke-dasharray="5,4"'
        mk = "arrow-open"
    sw = "1.2" if accent else "1"
    d.arrows.append(f'<path d="M {x1},{y} L {x2},{y}" fill="none" stroke="{color}" stroke-width="{sw}"{da} '
                    f'marker-end="url(#{mk})"/>')
    if label:
        span = abs(x2 - x1)
        if text_w(label, 9, True) + 16 > span:
            WARN.append(f"[{d.slug}] message '{label}' wider than span {span}")
        mlabel(d, (x1 + x2) / 2, y - 6, label, color=INK if not accent else ACCENT)


def self_msg(d: Diagram, cx, y, label, dy=20, reach=36):
    x = cx + 4
    d.arrows.append(f'<path d="M {x},{y} L {x + reach - 6},{y} Q {x + reach},{y} {x + reach},{y + 6} '
                    f'L {x + reach},{y + dy - 6} Q {x + reach},{y + dy} {x + reach - 6},{y + dy} L {x},{y + dy}" '
                    f'fill="none" stroke="{MUTED}" stroke-width="1" marker-end="url(#arrow)"/>')
    mlabel(d, x + reach + 10, y + dy / 2 + 3, label, anchor="start", color=INK)


def fragment(d: Diagram, x, y, w, h, op, guard, div_y=None, else_guard="[else]", guard_x=None, else_x=None):
    tw = r4(text_w(op.upper(), 8, True, 0.12) + 16)
    d.zones.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="{ink(0.02)}" '
                   f'stroke="{ink(0.22)}" stroke-width="1"/>'
                   f'<rect x="{x}" y="{y}" width="{tw}" height="16" rx="2" fill="{PAPER}" stroke="{ink(0.22)}" '
                   f'stroke-width="1"/>'
                   f'<text x="{x + tw / 2:g}" y="{y + 12}" fill="{MUTED}" font-size="8" font-family="{MONO}" '
                   f'text-anchor="middle" letter-spacing="0.12em">{esc(op.upper())}</text>')
    d.labels.append(f'<text x="{guard_x or x + tw + 8}" y="{y + 12}" fill="{MUTED}" font-size="8" font-family="{MONO}" '
                    f'letter-spacing="0.04em">{esc(guard)}</text>')
    if div_y is not None:
        d.zones.append(f'<line x1="{x + 8}" y1="{div_y}" x2="{x + w - 8}" y2="{div_y}" stroke="{ink(0.2)}" '
                       f'stroke-width="1" stroke-dasharray="4,3"/>')
        d.labels.append(f'<text x="{else_x or x + 12}" y="{div_y + 14}" fill="{MUTED}" font-size="8" '
                        f'font-family="{MONO}" letter-spacing="0.04em">{esc(else_guard)}</text>')


def seq_note(d: Diagram, x, y, w, lines):
    """Small hairline note box (used sparingly for an invariant worth stating)."""
    h = 10 + 13 * len(lines)
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="3" fill="{PAPER}" stroke="{ink(0.3)}" '
           f'stroke-width="0.8"/>']
    for i, s in enumerate(lines):
        out.append(f'<text x="{x + 8}" y="{y + 16 + 13 * i}" fill="{MUTED}" font-size="9" '
                   f'font-family="{MONO}" xml:space="preserve">{esc(s)}</text>')
        if text_w(s, 9, True) + 16 > w:
            WARN.append(f"[{d.slug}] note line too wide: {s}")
    d.top.append("".join(out))


# ===================================================================== state / activity
def start_dot(d: Diagram, cx, cy):
    d.nodes.append(f'<circle cx="{cx}" cy="{cy}" r="6" fill="{INK}"/>')


def end_dot(d: Diagram, cx, cy):
    d.nodes.append(f'<circle cx="{cx}" cy="{cy}" r="8" fill="{PAPER}" stroke="{INK}" stroke-width="1.2"/>'
                   f'<circle cx="{cx}" cy="{cy}" r="5" fill="{INK}"/>')


def decision(d: Diagram, cx, cy, label=None, r=16):
    d.nodes.append(f'<polygon points="{cx},{cy - r} {cx + r},{cy} {cx},{cy + r} {cx - r},{cy}" '
                   f'fill="{WHITE}" stroke="{INK}" stroke-width="1"/>')
    if label:
        mlabel(d, cx + r + 6, cy - r + 2, label, anchor="start", size=8, layer="top")


def bar(d: Diagram, x, y, w, h=6, vertical=False):
    if vertical:
        d.nodes.append(f'<rect x="{x}" y="{y}" width="{h}" height="{w}" rx="2" fill="{INK}"/>')
    else:
        d.nodes.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="2" fill="{INK}"/>')


def lanes(d: Diagram, x, y, w, heights, names, head=120):
    """Horizontal swimlanes: label column on the left, hairline dividers."""
    yy = y
    total = sum(heights)
    d.zones.append(f'<rect x="{x}" y="{y}" width="{w}" height="{total}" rx="6" fill="{ink(0.015)}" '
                   f'stroke="{ink(0.2)}" stroke-width="0.8"/>'
                   f'<line x1="{x + head}" y1="{y}" x2="{x + head}" y2="{y + total}" stroke="{ink(0.2)}" '
                   f'stroke-width="0.8"/>')
    for i, (hh, nm) in enumerate(zip(heights, names)):
        if i:
            d.zones.append(f'<line x1="{x}" y1="{yy}" x2="{x + w}" y2="{yy}" stroke="{ink(0.2)}" '
                           f'stroke-width="0.8"/>')
        parts = nm.upper().split("\n")
        for j, p in enumerate(parts):
            d.zones.append(f'<text x="{x + 14}" y="{yy + hh / 2 + 3 - 6 * (len(parts) - 1) + 12 * j:g}" '
                           f'fill="{MUTED}" font-size="8" font-family="{MONO}" letter-spacing="0.12em">'
                           f'{esc(p)}</text>')
        yy += hh
