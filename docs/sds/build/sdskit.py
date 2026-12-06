"""Small SVG/HTML kit for the SDS diagrams.

Every diagram is a self-contained HTML page with one inline SVG, drawn in the
notation that UML tools (draw.io, Lucidchart, PlantUML) use: square boxes,
component icons, 3D deployment nodes, cylinders for databases, stick-figure
actors, crow's-foot ERD tables, participant boxes at both ends of sequence
lifelines, and black 1px connectors with filled arrowheads.

Text size: every label is at least FS (12px) and names are FN (13px bold).
Diagrams are sized to their content, so that in the SDS document (A4, figure
area 9.6 x 5.75 in landscape or 6.2 x 8.3 in portrait) the smallest text
prints at about 8pt. ``svg()`` warns about any font-size below FS.

Paint order: background -> zones -> connectors -> connector labels -> nodes
-> top -> legend.
"""

from __future__ import annotations

import html
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

# ----------------------------------------------------------------- tokens
PAPER = "#ffffff"
PAPER2 = "#f5f5f5"
INK = "#000000"
MUTED = "#333333"
SOFT = "#555555"
LINE = "#000000"
ACCENT = "#2f5597"  # kept for old imports; connectors are black
LINK = "#38761d"
WHITE = "#ffffff"
INK_RGB = (0, 0, 0)
ACCENT_RGB = (47, 85, 151)
MUTED_RGB = (51, 51, 51)
LINK_RGB = (56, 118, 29)

FS = 12  # smallest text
FN = 13  # names (bold)

SANS = "Arial, Helvetica, sans-serif"
MONO = SANS
SERIF = SANS
FONT_LINK = ""


def ink(a: float) -> str:
    return f"rgba({INK_RGB[0]},{INK_RGB[1]},{INK_RGB[2]},{a})"


def acc(a: float) -> str:
    return f"rgba({ACCENT_RGB[0]},{ACCENT_RGB[1]},{ACCENT_RGB[2]},{a})"


def mut(a: float) -> str:
    return f"rgba({MUTED_RGB[0]},{MUTED_RGB[1]},{MUTED_RGB[2]},{a})"


def lnk(a: float) -> str:
    return f"rgba({LINK_RGB[0]},{LINK_RGB[1]},{LINK_RGB[2]},{a})"


# node fills (draw.io palette): kind -> (fill, stroke, dash)
TREAT = {
    "focal": ("#dae8fc", "#6c8ebf", None),
    "backend": (WHITE, INK, None),
    "plain": (WHITE, INK, None),
    "store": ("#f5f5f5", "#666666", None),
    "external": ("#fff2cc", "#d6b656", None),
    "input": ("#d5e8d4", "#82b366", None),
    "optional": (WHITE, "#666666", "5,4"),
    "security": ("#e1d5e7", "#9673a6", "5,4"),
    "danger": ("#f8cecc", "#b85450", None),
}

# applied to the finished SVG body (see Diagram.svg)
STROKE_UP = {"0.6": "1", "0.8": "1.2", "1": "1.4", "1.2": "1.6", "1.5": "2"}
BORDER_DARK = {"#6c8ebf": "#3f6aa8", "#666666": "#4d4d4d", "#d6b656": "#a8862a", "#82b366": "#4f8a3a",
               "#9673a6": "#6f4c84", "#b85450": "#9a3a36"}

E = html.escape


def esc(s: str) -> str:
    return html.escape(s, quote=True)


def text_w(s: str, size: float, mono: bool = False, ls_em: float = 0.0, bold: bool = False) -> float:
    """Conservative Arial width estimate."""
    per = 0.62 if bold else 0.58
    return len(s) * size * (per + ls_em)


def mask_w(s: str, size: float) -> int:
    """Width of the white patch behind a label."""
    return int(len(s) * size * 0.56 + 8)


def r4(v: float) -> int:
    """Round up to the 4px grid."""
    v = int(-(-v // 1))
    return v + (-v % 4)


WARN: list[str] = []


def _t(x, y, s, size=FS, anchor="start", bold=False, italic=False, color=INK, extra=""):
    fw = ' font-weight="bold"' if bold else ""
    it = ' font-style="italic"' if italic else ""
    return (f'<text x="{x:g}" y="{y:g}" fill="{color}" font-size="{size}" font-family="{SANS}" '
            f'text-anchor="{anchor}"{fw}{it}{extra}>{esc(s)}</text>')


# ----------------------------------------------------------------- paths
def orth(points: list[tuple[float, float]], r: float = 0) -> str:
    """Orthogonal polyline through ``points`` (square corners unless r > 0)."""
    if len(points) < 2:
        raise ValueError("need two points")
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        if x1 != x2 and y1 != y2:
            raise ValueError(f"diagonal segment {points}")
    d = [f"M {points[0][0]:g},{points[0][1]:g}"]
    for i in range(1, len(points) - 1):
        (px, py), (cx, cy), (nx, ny) = points[i - 1], points[i], points[i + 1]
        if r <= 0:
            d.append(f"L {cx:g},{cy:g}")
            continue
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


# ----------------------------------------------------------------- shapes
def shape_svg(shape, x, y, w, h, fill, stroke, sw="1", dash=None):
    """Outline of a node. Returns (svg, text_top_offset, text_bottom_offset)."""
    d = f' stroke-dasharray="{dash}"' if dash else ""
    st = f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}'
    if shape == "rect":
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" {st}/>', 0, 0
    if shape == "rounded":
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" {st}/>', 0, 0
    if shape == "component":
        ix, iy = x + w - 24, y + 8
        icon = (f'<rect x="{ix}" y="{iy}" width="16" height="18" fill="{fill}" stroke="{stroke}" stroke-width="1"/>'
                f'<rect x="{ix - 4}" y="{iy + 3}" width="8" height="4" fill="{fill}" stroke="{stroke}" stroke-width="1"/>'
                f'<rect x="{ix - 4}" y="{iy + 11}" width="8" height="4" fill="{fill}" stroke="{stroke}" stroke-width="1"/>')
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" {st}/>' + icon, 0, 0
    if shape == "node3d":
        k = 12
        return (f'<path d="M {x},{y + k} L {x + k},{y} L {x + w},{y} L {x + w},{y + h - k} L {x + w - k},{y + h} '
                f'L {x},{y + h} Z" {st}/>'
                f'<path d="M {x},{y + k} L {x + w - k},{y + k} L {x + w},{y} M {x + w - k},{y + k} '
                f'L {x + w - k},{y + h}" fill="none" stroke="{stroke}" stroke-width="{sw}"/>'), k, 0
    if shape == "database":
        ry = 9
        return (f'<path d="M {x},{y + ry} A {w / 2:g},{ry} 0 0 1 {x + w},{y + ry} L {x + w},{y + h - ry} '
                f'A {w / 2:g},{ry} 0 0 1 {x},{y + h - ry} Z" {st}/>'
                f'<path d="M {x},{y + ry} A {w / 2:g},{ry} 0 0 0 {x + w},{y + ry}" fill="none" '
                f'stroke="{stroke}" stroke-width="{sw}"/>'), 2 * ry, 0
    if shape == "folder":
        tw, th = min(max(60, w * 0.35), w - 20), 14
        return (f'<path d="M {x},{y} L {x + tw},{y} L {x + tw},{y + th} L {x + w},{y + th} L {x + w},{y + h} '
                f'L {x},{y + h} Z" {st}/>'
                f'<line x1="{x}" y1="{y + th}" x2="{x + tw}" y2="{y + th}" stroke="{stroke}" stroke-width="{sw}"/>'), th, 0
    if shape in ("note", "document"):
        f = 12
        return (f'<path d="M {x},{y} L {x + w - f},{y} L {x + w},{y + f} L {x + w},{y + h} L {x},{y + h} Z" {st}/>'
                f'<path d="M {x + w - f},{y} L {x + w - f},{y + f} L {x + w},{y + f}" fill="none" '
                f'stroke="{stroke}" stroke-width="{sw}"/>'), 0, 0
    if shape == "external":  # DFD external entity: plain square-cornered box with a heavier edge
        heavy = f'fill="{fill}" stroke="{stroke}" stroke-width="1.5"{d}'
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" {heavy}/>', 0, 0
    raise ValueError(shape)


def actor_svg(cx, top, color=INK):
    """Stick figure 40px tall whose head starts at ``top``."""
    return (f'<circle cx="{cx}" cy="{top + 7}" r="7" fill="{WHITE}" stroke="{color}" stroke-width="1.2"/>'
            f'<path d="M {cx},{top + 14} L {cx},{top + 28} M {cx - 11},{top + 19} L {cx + 11},{top + 19} '
            f'M {cx},{top + 28} L {cx - 9},{top + 40} M {cx},{top + 28} L {cx + 9},{top + 40}" '
            f'fill="none" stroke="{color}" stroke-width="1.2"/>')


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
    status: str = ""  # implemented / partial / proposed note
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
    def zone(self, x, y, w, h, label, dashed=False, fill=None, label_right=False, shape="rect", bold=True):
        """Boundary / frame / environment. shape: rect | node3d | folder | rounded."""
        svg, top, _ = shape_svg(shape, x, y, w, h, fill or "none", "#666666", "1", "5,4" if dashed else None)
        self.zones.append(svg)
        lx, anchor = (x + w - 10, "end") if label_right else (x + 10, "start")
        if shape == "node3d":
            lx = x + w - 22 if label_right else x + 10
        self.zones.append(_t(lx, y + top + 17, label, FS, anchor, bold=bold))

    # ------------------------------------------------------------ nodes
    def node(self, x, y, w, h, name, sub=None, tag=None, kind="backend",
             sub2=None, name_size=FN, badge=None, align="center", shape="rect"):
        """Box with a bold name; optional «tag» line above and up to two plain lines below.
        shape: rect | rounded | component | node3d | database | folder | note | external | actor.
        ``name`` may contain "\\n" for a second line."""
        fill, stroke, dash = TREAT[kind]
        if shape == "actor":
            return self.actor(x + w / 2, y, name, sub)
        svg, top, bot = shape_svg(shape, x, y, w, h, fill, stroke, "1", dash)
        out = [svg]
        lines: list[tuple[str, int, bool, str]] = []
        if tag:
            lines.append((f"«{tag.lower()}»", FS, False, MUTED))
        for part in name.split("\n"):
            lines.append((part, name_size, True, INK))
        for s in (sub, sub2):
            if s:
                lines.append((s, FS, False, MUTED))
        lh = [sz + 4 for (_, sz, _, _) in lines]
        block = sum(lh) - 4
        icon_pad = 0
        if shape == "component":
            icon_pad = 4
        y0 = y + top + icon_pad
        avail = h - top - bot - icon_pad
        ty = y0 + (avail - block) / 2 if align == "center" else y0 + 10
        cx = x + w / 2 - (6 if shape == "component" and w < 170 else 0)
        for (s, sz, b, col), step in zip(lines, lh):
            ty += sz - 1
            out.append(_t(cx, ty, s, sz, "middle", bold=b, color=col))
            ty += step - sz + 1
            room = w - (44 if shape == "component" else 16)
            if text_w(s, sz, bold=b) > room:
                WARN.append(f"[{self.slug}] node '{name}': '{s}' needs {text_w(s, sz, bold=b):.0f}px > {room}px")
        if badge:
            bx = x + w - 8 - (12 if shape == "node3d" else 0)  # clear of the 3D node's side face
            out.append(_t(bx, y + top + 16, f"«{badge}»", FS, "end", color=MUTED))
        if ty > y + h - bot + 2:
            WARN.append(f"[{self.slug}] node '{name}': text block overflows height {h}")
        self.nodes.append("".join(out))
        return (x, y, w, h)

    def actor(self, cx, top, name, sub=None, layer="nodes"):
        """UML actor: stick figure (40px) with its name underneath. Returns bottom y."""
        out = [actor_svg(cx, top)]
        out.append(_t(cx, top + 56, name, FN, "middle", bold=True))
        if sub:
            out.append(_t(cx, top + 72, sub, FS, "middle", color=MUTED))
        getattr(self, layer).append("".join(out))
        return top + (76 if sub else 60)

    def chip(self, x, y, w, name, ver=None, h=24, layer="nodes", accent=False, icon=True):
        """Artifact inside a deployment node or module inside a layer: small box with a document icon."""
        out = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{WHITE}" stroke="{INK}" stroke-width="1"/>'
        tx = x + 8
        if icon:
            ix, iy = x + 7, y + h / 2 - 6
            out += (f'<path d="M {ix},{iy} L {ix + 6},{iy} L {ix + 9},{iy + 3} L {ix + 9},{iy + 12} L {ix},{iy + 12} Z '
                    f'M {ix + 6},{iy} L {ix + 6},{iy + 3} L {ix + 9},{iy + 3}" fill="none" stroke="{INK}" '
                    f'stroke-width="0.8"/>')
            tx = x + 22
        out += _t(tx, y + h / 2 + 4, name, FS)
        need = text_w(name, FS) + (tx - x) + 8
        if ver:
            out += _t(x + w - 8, y + h / 2 + 4, ver, FS, "end", color=MUTED)
            need += text_w(ver, FS) + 10
        if need > w:
            WARN.append(f"[{self.slug}] chip '{name}' needs {need:.0f}px > {w}px")
        getattr(self, layer).append(out)

    def _fit(self, s, size, mono, w, what, bold=False):
        need = text_w(s, size, bold=bold) + 12
        if need > w:
            WARN.append(f"[{self.slug}] {what}: '{s}' needs {need:.0f}px > box {w}px")

    def raw(self, svg: str, layer: str = "nodes"):
        getattr(self, layer).append(svg)

    # ------------------------------------------------------------ arrows
    def arrow(self, pts, kind="muted", dashed=False, label=None, at=None,
              side="above", seg=None, marker=True, width=None, dash="6,4", head="filled", start=None):
        """Black orthogonal connector. head: filled | open | none. ``kind`` is kept for old calls."""
        sw = width or "1"
        da = f' stroke-dasharray="{dash}"' if dashed else ""
        mk = {"filled": "arrow", "open": "arrow-open", "none": None}[head if marker else "none"]
        m = f' marker-end="url(#{mk})"' if mk else ""
        if start:
            m += f' marker-start="url(#{start})"'
        self.arrows.append(f'<path d="{orth(pts)}" fill="none" stroke="{LINE}" stroke-width="{sw}"{da}{m}/>')
        if label:
            self.label_on(pts, label, side=side, seg=seg, at=at)

    def label_on(self, pts, text, side="above", seg=None, at=None, size=FS):
        """Masked label beside (side=above/below/left/right) or on (side=on) segment ``seg``."""
        if len(text) > 22:
            WARN.append(f"[{self.slug}] connector label >22 chars: {text}")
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
        w = mask_w(text, size)
        h = size + 4
        if side == "on":
            rx, ry = mx - w / 2, my - h / 2
        elif y1 == y2:  # horizontal
            rx = mx - w / 2
            ry = my - 4 - h if side == "above" else my + 4
        else:  # vertical
            ry = my - h / 2
            rx = mx + 6 if side == "right" else mx - 6 - w
        self.labels.append(
            f'<rect x="{rx:g}" y="{ry:g}" width="{w}" height="{h}" fill="{PAPER}"/>'
            + _t(rx + w / 2, ry + size, text, size, "middle")
        )

    def tag_text(self, x, y, text, color=None, anchor="start", size=FS, ls="0", mono=True, weight=None,
                 layer="labels", italic=False):
        getattr(self, layer).append(_t(x, y, text, size, anchor, bold=bool(weight), italic=italic,
                                       color=color or INK))

    def callout(self, x, y, lines, anchor="start", layer="top"):
        for i, s in enumerate(lines):
            getattr(self, layer).append(_t(x, y + 16 * i, s, FS, anchor, italic=True, color=MUTED))

    # ------------------------------------------------------------ legend (avoid: tools rarely draw one)
    def legend(self, items: list[tuple[str, str]], y=None):
        self.legend_items = items
        self._legend_y = y

    def _legend_svg(self) -> str:
        if not self.legend_items:
            return ""
        ly = self._legend_y if getattr(self, "_legend_y", None) else self.height - 24
        out = [_t(24, ly + 4, "Legend:", FS, bold=True)]
        x = 84
        for kind, lab in self.legend_items:
            out.append(self._swatch(kind, x, ly - 4))
            out.append(_t(x + 30, ly + 4, lab, FS))
            x += 30 + r4(text_w(lab, FS)) + 16
        if x > self.width - 12:
            WARN.append(f"[{self.slug}] legend overflows ({x} > {self.width})")
        return "".join(out)

    def _swatch(self, kind, x, y):
        if kind in TREAT:
            fill, stroke, dash = TREAT[kind]
            d = f' stroke-dasharray="{dash}"' if dash else ""
            return (f'<rect x="{x}" y="{y - 4}" width="22" height="14" fill="{fill}" '
                    f'stroke="{stroke}" stroke-width="1"{d}/>')
        if kind.startswith("line-"):
            dashed = kind.endswith("-dashed")
            da = ' stroke-dasharray="6,4"' if dashed else ""
            return (f'<line x1="{x}" y1="{y + 3}" x2="{x + 22}" y2="{y + 3}" stroke="{LINE}" '
                    f'stroke-width="1"{da} marker-end="url(#arrow)"/>')
        if kind.startswith("svg:"):
            return (kind[4:].replace("{x2}", str(x + 22)).replace("{x}", str(x))
                    .replace("{y}", str(y + 2)))
        raise ValueError(kind)

    # ------------------------------------------------------------ output
    def svg(self) -> str:
        defs = (
            '<marker id="arrow" markerUnits="userSpaceOnUse" markerWidth="12" markerHeight="10" refX="11" refY="5" '
            f'orient="auto"><path d="M 0,0 L 12,5 L 0,10 L 3,5 Z" fill="{LINE}"/></marker>'
            '<marker id="arrow-open" markerUnits="userSpaceOnUse" markerWidth="12" markerHeight="12" refX="11" '
            f'refY="6" orient="auto"><polyline points="1 1, 11 6, 1 11" fill="none" stroke="{LINE}" '
            'stroke-width="1.2"/></marker>'
            + UML_DEFS
            + "".join(self.extra_defs)
        )
        body = "\n".join(
            [f'<rect width="100%" height="100%" fill="{PAPER}"/>']
            + self.zones + self.arrows + self.labels + self.nodes + self.top
            + [self._legend_svg()]
        )
        body = re.sub(r' letter-spacing="[^"]*"', "", body).replace(" · ", ", ").replace("·", ",")
        # print weight: figures are reduced to about 0.7x on the page, so 1px lines come out as faint
        # hairlines. Thicken every stroke and darken the light draw.io border colours (fills unchanged).
        body = re.sub(r'stroke-width="([0-9.]+)"',
                      lambda m: f'stroke-width="{STROKE_UP.get(m.group(1), m.group(1))}"', body)
        for light, dark in BORDER_DARK.items():
            body = body.replace(f'stroke="{light}"', f'stroke="{dark}"')
        small = sorted({float(v) for v in re.findall(r'font-size="([0-9.]+)"', body) if float(v) < FS})
        if small:
            WARN.append(f"[{self.slug}] font sizes below {FS}px: {small}")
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
.eyebrow {{ font-size: 0.8rem; color: var(--muted); margin-bottom: 0.5rem; }}
h1 {{ font-size: 1.5rem; font-weight: bold; line-height: 1.2; color: var(--ink); margin-bottom: 0.4rem; }}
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


# ===================================================================== ER (crow's foot)
ROW = 20


def entity(d: Diagram, x, y, w, name, fields, tag=None, focal=False, note=None, dashed=False):
    """Crow's-foot entity table. fields: list of (name, type). '#' prefix = PK, '→' prefix = FK
    (both may be combined, '#→'). Returns (x, y, w, h)."""
    head_lines = (1 if tag else 0) + 1 + (1 if note else 0)
    hh = 10 + 16 * head_lines
    h = hh + ROW * len(fields) + 4
    hfill = "#dae8fc" if focal else "#f5f5f5"
    dash = ' stroke-dasharray="5,4"' if dashed else ""
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{WHITE}" stroke="{INK}" stroke-width="1"{dash}/>',
           f'<rect x="{x}" y="{y}" width="{w}" height="{hh}" fill="{hfill}" stroke="{INK}" stroke-width="1"{dash}/>']
    ty = y + 18
    if tag:
        out.append(_t(x + w / 2, ty, f"«{tag.lower()}»", FS, "middle", color=MUTED)); ty += 16
    out.append(_t(x + w / 2, ty, name, FN, "middle", bold=True)); ty += 16
    if text_w(name, FN, bold=True) + 16 > w:
        WARN.append(f"[{d.slug}] entity name '{name}' too wide for {w}")
    if note:
        out.append(_t(x + w / 2, ty, note, FS, "middle", italic=True, color=MUTED))
        if text_w(note, FS) + 16 > w:
            WARN.append(f"[{d.slug}] entity note '{note}' too wide for {w}")
    kw = 34
    out.append(f'<line x1="{x + kw}" y1="{y + hh}" x2="{x + kw}" y2="{y + h}" stroke="{INK}" stroke-width="0.6"/>')
    for i, (fname, ftype) in enumerate(fields):
        fy = y + hh + 15 + ROW * i
        pk = fname.startswith("#")
        nm = fname.lstrip("#").strip()
        fk = nm.startswith("→")
        nm = nm.lstrip("→").strip()
        key = "PK,FK" if pk and fk else ("PK" if pk else ("FK" if fk else ""))
        if key:
            out.append(_t(x + kw / 2, fy, key, 10 if key == "PK,FK" else FS, "middle", bold=pk))
        out.append(_t(x + kw + 8, fy, nm, FS, bold=pk,
                      extra=' text-decoration="underline"' if pk else ""))
        out.append(_t(x + w - 8, fy, ftype, FS, "end", color=MUTED))
        need = kw + 8 + text_w(nm, FS, bold=pk) + text_w(ftype, FS) + 20
        if need > w:
            WARN.append(f"[{d.slug}] {name}.{nm} row needs {need:.0f} > {w}")
    d.nodes.append("".join(out))
    return (x, y, w, h)


_CROW = {"1": ("one", "one"), "0..1": ("one", "zero"), "1..*": ("many", "one"), "0..*": ("many", "zero"),
         "*": ("many", "zero"), "N": ("many", "zero"), "M": ("many", "zero"), "n": ("many", "zero")}


def _crow_end(d: Diagram, p, q, card):
    """Crow's-foot symbol at end point p of a line whose next point is q."""
    (x, y), (nx, ny) = p, q
    L = math.hypot(nx - x, ny - y) or 1
    ux, uy = (nx - x) / L, (ny - y) / L
    px, py = -uy, ux
    near, far = _CROW.get(card, ("many", "one"))
    parts = []

    def bar(t):
        cx, cy = x + ux * t, y + uy * t
        parts.append(f"M {cx - px * 7:g},{cy - py * 7:g} L {cx + px * 7:g},{cy + py * 7:g}")

    if near == "one":
        bar(8)
        t_far = 14
    else:
        tip = 14
        parts.append(f"M {x + px * 8:g},{y + py * 8:g} L {x + ux * tip:g},{y + uy * tip:g} "
                     f"L {x - px * 8:g},{y - py * 8:g}")
        t_far = 20
    svg = f'<path d="{" ".join(parts)}" fill="none" stroke="{INK}" stroke-width="1"/>'
    if far == "one":
        cx, cy = x + ux * t_far, y + uy * t_far
        svg += (f'<path d="M {cx - px * 7:g},{cy - py * 7:g} L {cx + px * 7:g},{cy + py * 7:g}" '
                f'stroke="{INK}" stroke-width="1"/>')
    else:
        cx, cy = x + ux * (t_far + 4), y + uy * (t_far + 4)
        svg += f'<circle cx="{cx:g}" cy="{cy:g}" r="5" fill="{WHITE}" stroke="{INK}" stroke-width="1"/>'
    d.nodes.append(svg)
    if card not in _CROW:  # an exact count such as "5": crow's foot plus the number
        lx, ly = x + ux * 30 + px * 12, y + uy * 30 + py * 12
        d.labels.append(_t(lx, ly + 4, card, FS, "middle", bold=True))


def rel(d: Diagram, pts, card_a, card_b, label=None, dashed=False, label_seg=None, side="above",
        card_side_a=None, card_side_b=None, label_at=None):
    """Relationship line with crow's-foot ends. card: 1 | 0..1 | 1..* | 0..* | N | M | a number."""
    da = ' stroke-dasharray="6,4"' if dashed else ""
    d.arrows.append(f'<path d="{orth(pts)}" fill="none" stroke="{INK}" stroke-width="1"{da}/>')
    _crow_end(d, pts[0], pts[1], card_a)
    _crow_end(d, pts[-1], pts[-2], card_b)
    if label:
        d.label_on(pts, label, side=side, seg=label_seg, at=label_at)


def _card(d, p, q, text, side=None):
    """Multiplicity text near end point p (class diagrams)."""
    (x, y), (nx, ny) = p, q
    w = mask_w(text, FS)
    if y == ny:
        sx = 1 if nx > x else -1
        cx = x + sx * (10 + w / 2)
        ry = y - 18 if side != "below" else y + 4
        rx = cx - w / 2
    else:
        sy = 1 if ny > y else -1
        ry = y + sy * 10 + (0 if sy > 0 else -16)
        rx = x + 4 if side != "left" else x - 4 - w
    d.labels.append(f'<rect x="{rx:g}" y="{ry:g}" width="{w}" height="16" fill="{PAPER}"/>'
                    + _t(rx + w / 2, ry + 12, text, FS, "middle"))


# ===================================================================== UML
UML_DEFS = (
    '<marker id="u-tri" markerUnits="userSpaceOnUse" markerWidth="16" markerHeight="14" refX="15" refY="7" '
    f'orient="auto"><polygon points="1 1, 15 7, 1 13" fill="{WHITE}" stroke="{INK}" stroke-width="1"/></marker>'
    '<marker id="u-dia-f" markerUnits="userSpaceOnUse" markerWidth="20" markerHeight="12" refX="1" refY="6" '
    f'orient="auto"><polygon points="1 6, 10 1, 19 6, 10 11" fill="{INK}" stroke="{INK}" stroke-width="1"/></marker>'
    '<marker id="u-dia-h" markerUnits="userSpaceOnUse" markerWidth="20" markerHeight="12" refX="1" refY="6" '
    f'orient="auto"><polygon points="1 6, 10 1, 19 6, 10 11" fill="{WHITE}" stroke="{INK}" stroke-width="1"/></marker>'
    '<marker id="u-open" markerUnits="userSpaceOnUse" markerWidth="12" markerHeight="12" refX="11" refY="6" '
    f'orient="auto"><polyline points="1 1, 11 6, 1 11" fill="none" stroke="{INK}" stroke-width="1.2"/></marker>'
)


def uclass(d: Diagram, x, y, w, name, attrs=(), ops=(), stereo=None, abstract=False, focal=False, kind=None):
    """UML class box with name, attribute and operation compartments."""
    lh = 17
    name_h = 28 + (15 if stereo else 0)
    a_h = (len(attrs) * lh + 8) if attrs else 8
    o_h = (len(ops) * lh + 8) if ops else 0
    h = name_h + a_h + o_h
    fill, stroke, _ = TREAT[kind or ("focal" if focal else "plain")]
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{INK}" stroke-width="1"/>']
    cx = x + w / 2
    ty = y + 19
    if stereo:
        out.append(_t(cx, ty, f"«{stereo}»", FS, "middle", color=MUTED))
        ty += 15
    out.append(_t(cx, ty, name, FN, "middle", bold=True, italic=abstract))
    if text_w(name, FN, bold=True) + 16 > w:
        WARN.append(f"[{d.slug}] class name {name} too wide for {w}")
    yy = y + name_h
    for comp, ch in ((attrs, a_h), (ops, o_h)):
        if not ch:
            continue
        out.append(f'<line x1="{x}" y1="{yy}" x2="{x + w}" y2="{yy}" stroke="{INK}" stroke-width="1"/>')
        for i, line in enumerate(comp):
            out.append(_t(x + 8, yy + 16 + lh * i, line, FS, extra=' xml:space="preserve"'))
            if text_w(line, FS) + 16 > w:
                WARN.append(f"[{d.slug}] {name}: '{line}' too wide for {w}")
        yy += ch
    d.nodes.append("".join(out))
    return (x, y, w, h)


def urel(d: Diagram, pts, kind, label=None, mult_a=None, mult_b=None, label_seg=None, side="above",
         label_at=None):
    """kind: inherit | realize | compose | aggregate | assoc | depend. For compose/aggregate the
    path starts at the OWNER; for the others it ends at the target."""
    a, da = {
        "inherit": ('marker-end="url(#u-tri)"', ""),
        "realize": ('marker-end="url(#u-tri)"', ' stroke-dasharray="6,4"'),
        "compose": ('marker-start="url(#u-dia-f)"', ""),
        "aggregate": ('marker-start="url(#u-dia-h)"', ""),
        "assoc": ('marker-end="url(#u-open)"', ""),
        "depend": ('marker-end="url(#u-open)"', ' stroke-dasharray="6,4"'),
    }[kind]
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
        return ("svg:" + f'<line x1="{{x}}" y1="{{y}}" x2="{{x2}}" y2="{{y}}" stroke="{INK}" '
                f'stroke-width="1"{dash} {m}/>')
    return [
        (sw("u-tri"), "inheritance"),
        (sw("u-tri", ' stroke-dasharray="6,4"'), "realization"),
        (sw("u-dia-f", start=True), "composition"),
        (sw("u-dia-h", start=True), "aggregation"),
        (sw("u-open"), "association"),
        (sw("u-open", ' stroke-dasharray="6,4"'), "dependency"),
    ]


# ===================================================================== free labels
def mlabel(d: Diagram, x, y, text, anchor="middle", size=FS, color=None, mask=True, layer="labels",
           bold=False, italic=False):
    """Label on an opaque white patch. (x, y) is the text baseline anchor. Returns patch width."""
    w = mask_w(text, size)
    if anchor == "middle":
        rx = x - w / 2
    elif anchor == "start":
        rx = x - 4
    else:
        rx = x - w + 4
    out = ""
    if mask:
        out += f'<rect x="{rx:g}" y="{y - size:g}" width="{w}" height="{size + 5}" fill="{PAPER}"/>'
    out += _t(x, y, text, size, anchor, bold=bold, italic=italic, color=color or INK)
    getattr(d, layer).append(out)
    return w


# ===================================================================== DFD (Gane-Sarson)
def dfd_process(d: Diagram, x, y, w, h, num, name, sub=None, focal=False):
    fill = "#dae8fc" if focal else WHITE
    stroke = "#6c8ebf" if focal else INK
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{stroke}" '
           f'stroke-width="1"/>',
           f'<line x1="{x}" y1="{y + 22}" x2="{x + w}" y2="{y + 22}" stroke="{stroke}" stroke-width="1"/>',
           _t(x + w / 2, y + 16, num, FS, "middle")]
    lines = [s for s in ([sub] if isinstance(sub, str) else (sub or []))]
    names = name.split("\n")
    block = 17 * len(names) + 16 * len(lines) - 4
    ny = y + 22 + (h - 22 - block) / 2 + FN - 1
    for i, nm in enumerate(names):
        out.append(_t(x + w / 2, ny + 17 * i, nm, FN, "middle", bold=True))
        d._fit(nm, FN, False, w, f"process {nm}", bold=True)
    for i, s in enumerate(lines):
        out.append(_t(x + w / 2, ny + 17 * len(names) + 16 * i, s, FS, "middle", color=MUTED))
        d._fit(s, FS, False, w, f"process sub {s}")
    d.nodes.append("".join(out))


def dfd_store(d: Diagram, x, y, w, sid, name, h=32):
    """Open-ended data store: id cell on the left, no right edge."""
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{PAPER2}"/>',
           f'<path d="M {x + w},{y} L {x},{y} L {x},{y + h} L {x + w},{y + h}" fill="none" '
           f'stroke="{INK}" stroke-width="1"/>',
           f'<line x1="{x + 38}" y1="{y}" x2="{x + 38}" y2="{y + h}" stroke="{INK}" stroke-width="1"/>',
           _t(x + 19, y + h / 2 + 4, sid, FS, "middle", bold=True),
           _t(x + 48, y + h / 2 + 5, name, FN)]
    if text_w(name, FN) + 56 > w:
        WARN.append(f"[{d.slug}] store '{name}' too wide for {w}")
    d.nodes.append("".join(out))


# ===================================================================== sequence
SEQ_DEFS = ""  # markers live in Diagram.svg()


def lifeline(d: Diagram, cx, top, bottom, name, sub=None, kind="backend", w=160, h=40, actor=False):
    """Participant box (or stick-figure actor) at ``top`` and again at ``bottom``, dashed lifeline between.
    ``bottom`` is the top edge of the lower box, so the diagram needs bottom + h below it."""
    if actor:
        d.actor(cx, top, name, sub)
        head_bottom = top + (76 if sub else 60)
        d.actor(cx, bottom, name, sub)
    else:
        d.node(cx - w // 2, top, w, h, name, sub, kind=kind)
        d.node(cx - w // 2, bottom, w, h, name, sub, kind=kind)
        head_bottom = top + h
    d.zones.append(f'<line x1="{cx}" y1="{head_bottom}" x2="{cx}" y2="{bottom}" stroke="{INK}" '
                   f'stroke-width="1" stroke-dasharray="6,4"/>')


def activation(d: Diagram, cx, y1, y2):
    d.nodes.append(f'<rect x="{cx - 5}" y="{y1}" width="10" height="{y2 - y1}" fill="{WHITE}" '
                   f'stroke="{INK}" stroke-width="1"/>')


def msg(d: Diagram, x1, x2, y, label, kind="call", accent=False):
    """kind: call (solid, filled head) | return (dashed, open head) | async (solid, open head).
    x1/x2 are the edges of the activation bars."""
    da, mk = "", "arrow"
    if kind == "return":
        da, mk = ' stroke-dasharray="6,4"', "arrow-open"
    elif kind == "async":
        mk = "arrow-open"
    d.arrows.append(f'<path d="M {x1},{y} L {x2},{y}" fill="none" stroke="{LINE}" stroke-width="1"{da} '
                    f'marker-end="url(#{mk})"/>')
    if label:
        span = abs(x2 - x1)
        if text_w(label, FS) + 12 > span:
            WARN.append(f"[{d.slug}] message '{label}' wider than span {span}")
        # baseline 8px above the line: the label's white patch ends 3px above it, so it never hides the arrow
        mlabel(d, (x1 + x2) / 2, y - 8, label)


def self_msg(d: Diagram, cx, y, label, dy=22, reach=36):
    x = cx + 5
    d.arrows.append(f'<path d="M {x},{y} L {x + reach},{y} L {x + reach},{y + dy} L {x},{y + dy}" '
                    f'fill="none" stroke="{LINE}" stroke-width="1" marker-end="url(#arrow)"/>')
    mlabel(d, x + reach + 8, y + dy / 2 + 4, label, anchor="start")


def fragment(d: Diagram, x, y, w, h, op, guard, div_y=None, else_guard="[else]", guard_x=None, else_x=None):
    """Combined fragment: frame with a pentagon operator tag at the top-left."""
    tw = r4(text_w(op, FS, bold=True) + 22)
    th = 20
    d.zones.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="none" stroke="{INK}" stroke-width="1"/>'
                   f'<path d="M {x},{y + th} L {x + tw - 8},{y + th} L {x + tw},{y + th - 8} L {x + tw},{y}" '
                   f'fill="{WHITE}" stroke="{INK}" stroke-width="1"/>'
                   + _t(x + 8, y + 15, op, FS, bold=True))
    d.labels.append(_t(guard_x or x + tw + 8, y + 15, guard, FS))
    if div_y is not None:
        d.zones.append(f'<line x1="{x}" y1="{div_y}" x2="{x + w}" y2="{div_y}" stroke="{INK}" '
                       f'stroke-width="1" stroke-dasharray="6,4"/>')
        d.labels.append(_t(else_x or x + 8, div_y + 16, else_guard, FS))


def seq_note(d: Diagram, x, y, w, lines):
    """UML note (folded corner)."""
    h = 12 + 16 * len(lines)
    svg, _, _ = shape_svg("note", x, y, w, h, "#fff2cc", "#d6b656")
    out = [svg]
    for i, s in enumerate(lines):
        out.append(_t(x + 8, y + 19 + 16 * i, s, FS, extra=' xml:space="preserve"'))
        if text_w(s, FS) + 24 > w:
            WARN.append(f"[{d.slug}] note line too wide: {s}")
    d.top.append("".join(out))
    return h


# ===================================================================== state / activity
def start_dot(d: Diagram, cx, cy):
    d.nodes.append(f'<circle cx="{cx}" cy="{cy}" r="8" fill="{INK}"/>')


def end_dot(d: Diagram, cx, cy):
    d.nodes.append(f'<circle cx="{cx}" cy="{cy}" r="10" fill="{PAPER}" stroke="{INK}" stroke-width="1.2"/>'
                   f'<circle cx="{cx}" cy="{cy}" r="6" fill="{INK}"/>')


def decision(d: Diagram, cx, cy, label=None, r=16):
    d.nodes.append(f'<polygon points="{cx},{cy - r} {cx + r},{cy} {cx},{cy + r} {cx - r},{cy}" '
                   f'fill="{WHITE}" stroke="{INK}" stroke-width="1"/>')
    if label:
        mlabel(d, cx + r + 6, cy - r + 2, label, anchor="start", layer="top")


def bar(d: Diagram, x, y, w, h=6, vertical=False):
    if vertical:
        d.nodes.append(f'<rect x="{x}" y="{y}" width="{h}" height="{w}" fill="{INK}"/>')
    else:
        d.nodes.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{INK}"/>')


def lanes(d: Diagram, x, y, w, heights, names, head=120):
    """Horizontal swimlanes: name column on the left."""
    yy = y
    total = sum(heights)
    d.zones.append(f'<rect x="{x}" y="{y}" width="{w}" height="{total}" fill="none" stroke="{INK}" '
                   f'stroke-width="1"/>'
                   f'<line x1="{x + head}" y1="{y}" x2="{x + head}" y2="{y + total}" stroke="{INK}" '
                   f'stroke-width="1"/>')
    for i, (hh, nm) in enumerate(zip(heights, names)):
        if i:
            d.zones.append(f'<line x1="{x}" y1="{yy}" x2="{x + w}" y2="{yy}" stroke="{INK}" stroke-width="1"/>')
        parts = nm.split("\n")
        for j, p in enumerate(parts):
            d.zones.append(_t(x + 12, yy + hh / 2 + 5 - 8 * (len(parts) - 1) + 16 * j, p, FN, bold=True))
        yy += hh
