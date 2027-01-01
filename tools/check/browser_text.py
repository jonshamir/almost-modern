"""The variable font set by a browser at Knuth's locations, next to TeX's own
setting of the same text (Goal 5, visual).

    python -m tools.check.browser_text [--woff2 PATH] [--out DIR]

writes specimen.html, the TeX PNGs tex-<font>.png and specimen.png (headless
Chrome's picture of the page) into DIR (default
notes/evidence/phase3/browser-text). The font is the committed font's WOFF2
unless --woff2 names another. Exits 2 without a font, 1 without Chrome, if
TeX fails, or if the page's web font does not load in Chrome (a screenshot in
a fallback face is no evidence).

Each block is one of SPECIMEN_FONTS: `TEXT` in the variable font at that
Knuth font's location, with TeX's setting of it in Knuth's font beside it
(under it where the window is too narrow for both). One em is EM_PX CSS px on
both sides.

    python -m tools.check.browser_text --closeup [--woff2 PATH] [--out DIR]

writes instead straight-quotes-after-f.png and .md. The note tabulates the
room between f or ff and the quote after it for the words of CLOSEUP_WORDS at
all 21 anchors, with typed straight quotes and with TeX's curly ones, from the
font's kerning and outlines (the TTF beside the WOFF2, shaped and drawn by
HarfBuzz). The picture sets the words at CLOSEUP_EM_PX CSS px per em, in the
browser beside TeX, at CLOSEUP_FONTS and at every other anchor where a
straight quote overlaps.
"""

from __future__ import annotations

import argparse
import html
import math
from html import unescape
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import numpy as np

from tools.build.variable import INSTANCE_NAMES, TAGS, VF_NAME, location_text
from tools.check.raster import UPM
from tools.check.shaper_rounding import _hb_version, _sha256, _shown, committed_ttf
from tools.check.shaping import OT1, TEXT
from tools.space.axes import ANCHORS
from tools.space.measure import fvar_location
from tools.space.pool import run_parallel

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "notes" / "evidence" / "phase3" / "browser-text"
SPECIMEN_FONTS = ("cmr5", "cmr10", "cmr17", "cmbx5", "cmbx12", "cmsl10")
# straight quotes: the browser only, TeX's text fonts have none
QUOTES_TEXT = 'Chief\'s office: don\'t say "off" or "if."'
EM_PX = 32  # the em in CSS px; TeX's `at 16pt` at TEX_DPI is the same
TEX_DPI = 144.54  # 2 px per TeX point
LINE_PX = 40  # the lines' pitch on both sides (20pt)
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Computer Postmodern beside TeX</title>
<style>
@font-face {{ font-family: "cpm-specimen"; src: url("{url}") format("woff2"); }}
body {{ margin: 24px; background: white; color: black; font-family: Helvetica, Arial, sans-serif; }}
h2 {{ font-size: 16px; margin: 28px 0 8px; border-top: 1px solid #ccc; padding-top: 8px; }}
p {{ font-size: 14px; max-width: 70em; }}
.pair {{ display: flex; flex-wrap: wrap; align-items: flex-start; column-gap: 48px; row-gap: 12px; }}
.pair span {{ display: block; font-size: 11px; color: #888; }}
.set {{
  font-family: "cpm-specimen"; font-size: {em}px; line-height: {line}px; white-space: nowrap;
  font-optical-sizing: none; font-kerning: normal; font-synthesis: none;
}}
img {{ display: block; }}
</style>
</head>
<body>
<p>In each block: the variable font set by the browser, and TeX's own setting of the same
text in Knuth's font (beside it, or under it in a narrow window). One em is {em} px in both.
Word spaces differ by design: the font's is 1/4 em (500 units), TeX's about 1/3 em (wider
after a sentence). The last line of the browser's setting, with straight quotes, has no TeX
counterpart: TeX's text fonts have none.</p>
{blocks}
</body>
</html>
"""

BLOCK = """<h2>{font}: {style} ({location})</h2>
<div class="pair">
<div><span>browser</span>
<div class="set" style="font-variation-settings: {settings}">
{lines}
</div></div>
<div><span>TeX</span><img src="tex-{font}.png" alt="TeX's setting in {font}"></div>
</div>"""


def _escape(text: str) -> str:
    return html.escape(text, quote=False)


def specimen_html(woff2_url: str, fonts: tuple[str, ...] = SPECIMEN_FONTS) -> str:
    """The specimen page, with the font at `woff2_url` and TeX's PNGs beside
    the page."""
    blocks = []
    for font in fonts:
        loc = fvar_location(ANCHORS[font])
        blocks.append(
            BLOCK.format(
                font=font,
                style=INSTANCE_NAMES[font],
                location=location_text(ANCHORS[font]),
                settings=", ".join(f"'{t}' {getattr(loc, t) + 0:.12g}" for t in TAGS),
                lines="\n".join(f"<div>{_escape(t)}</div>" for t in (*TEXT, QUOTES_TEXT)),
            )
        )
    return PAGE.format(url=woff2_url, em=EM_PX, line=LINE_PX, blocks="\n".join(blocks))


def _tex_line(line: str) -> str:
    """`line` with each non-ASCII character as \\char<OT1 code>. A space ends
    the number and is gobbled, so nothing stops a kern; before a word space
    (TeX reads two spaces as one) an empty group ends it."""
    out = ""
    for c, after in zip(line, line[1:] + "\n"):
        out += c if c.isascii() else f"\\char{OT1[c]}" + ("{}" if after == " " else " ")
    return out


def tex_source(font: str, lines: tuple[str, ...] = TEXT, em: int = EM_PX, line_px: int = LINE_PX) -> str:
    """Plain TeX setting `lines` in `font`, one paragraph per line, at `em`
    px per em and `line_px` between the lines."""
    body = "\n".join(f"{_tex_line(t)}\\par" for t in lines)
    # \raggedright after \x: its word space is .3333em of the current font
    return (
        f"\\nopagenumbers \\parindent=0pt \\hsize=100cm\n"
        f"\\font\\x={font} at {em // 2}pt\n"
        f"\\x \\raggedright \\baselineskip={line_px // 2}pt\n"
        f"{body}\n\\bye\n"
    )


def _run(cmd: list[str], cwd: Path) -> None:
    done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace")
    if done.returncode:
        raise RuntimeError(f"{cmd[0]} exited {done.returncode}:\n{done.stdout[-2000:]}{done.stderr[-2000:]}")


def tex_png(font: str, out: Path, **setting) -> Path:
    """TeX's setting of TEXT in `font` as a PNG at `out`; `setting` is
    tex_source's lines, em and line_px."""
    out = Path(out).resolve()
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        (work / "specimen.tex").write_text(tex_source(font, **setting))
        _run(["tex", "-interaction=nonstopmode", "-halt-on-error", "specimen.tex"], work)
        _run(
            ["dvipng", "-D", str(TEX_DPI), "-T", "tight", "-bg", "White", "-o", str(out), "specimen.dvi"],
            work,
        )
    return out


def _chrome() -> str | None:
    if CHROME.exists():
        return str(CHROME)
    return shutil.which("google-chrome") or shutil.which("chromium")


class FontNotLoaded(RuntimeError):
    """A web font of the page did not load in Chrome."""


def screenshot(html: Path, png: Path, width: int = 1600) -> bool:
    """Headless Chrome's picture of the whole page `html`, `width` px wide,
    into `png`. False, saying so, without Chrome. Raises FontNotLoaded, with
    no picture, if any of the page's @font-face fonts did not load."""
    chrome = _chrome()
    if chrome is None:
        print("no Chrome or Chromium: no screenshot", file=sys.stderr)
        return False
    html, png = Path(html).resolve(), Path(png).resolve()

    def run(page: Path, height: int, *extra: str) -> str:
        cmd = [
            chrome,
            "--headless=new",
            "--hide-scrollbars",
            "--allow-file-access-from-files",
            "--virtual-time-budget=10000",
            f"--window-size={width},{height}",
            *extra,
            page.as_uri(),
        ]
        return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=120).stdout

    # --screenshot takes the window, so first ask the page how tall it is: a
    # copy of it beside it (same relative URLs) that writes its height down,
    # and each web font's status ("loaded", or "error" for a bad file)
    probe = html.with_name(f".probe-{html.name}")
    probe.write_text(
        html.read_text(encoding="utf-8")
        + "<script>onload = () => document.fonts.ready.then(() => {"
        "document.body.dataset.fonts = [...document.fonts].map(f => f.family + ' ' + f.status).join(';');"
        "document.body.dataset.height = document.documentElement.getBoundingClientRect().height})</script>\n",
        encoding="utf-8",
    )
    try:
        dom = run(probe, 1000, "--dump-dom")
    finally:
        probe.unlink()
    png.unlink(missing_ok=True)
    fonts = re.search(r'data-fonts="([^"]*)"', dom)
    found = re.search(r'data-height="([\d.]+)"', dom)
    if fonts is None or found is None:
        raise RuntimeError(f"Chrome did not give the height and fonts of {html}")
    faces = [f for f in unescape(fonts.group(1)).split(";") if f]
    bad = [f for f in faces if not f.endswith(" loaded")]
    if bad or not faces:
        raise FontNotLoaded(f"the web font did not load in Chrome ({', '.join(bad) or 'no @font-face'}): {html}")
    run(html, int(float(found.group(1))) + 1, f"--screenshot={png}")
    if not png.exists():
        raise RuntimeError(f"Chrome wrote no {png}")
    return True


# --- f and ff before typed straight quotes, close up --------------------------

# pictured whatever the figures say: cmr10, the bold (cmb10 at the default
# width, cmbx12 extended), the slanted and the bold slanted
CLOSEUP_FONTS = ("cmr10", "cmb10", "cmbx12", "cmsl10", "cmbxsl10")
# (typed, as TeX sets it: its text fonts have only the curly quotes)
CLOSEUP_WORDS = (
    ("Chief's", "Chief\u2019s"),
    ('"off"', "\u201coff\u201d"),
    ("staff's", "staff\u2019s"),
    ('"if"', "\u201cif\u201d"),
)
CLOSEUP_EM_PX = 96
CLOSEUP_LINE_PX = 120
CLOSEUP_WIDTH = 1100
QUOTES = "'\"\u2019\u201d"

CLOSEUP_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>f before straight quotes</title>
<style>
@font-face {{ font-family: "cpm-specimen"; src: url("{url}") format("woff2"); }}
body {{ margin: 24px; background: white; color: black; font-family: Helvetica, Arial, sans-serif; }}
h2 {{ font-size: 16px; margin: 20px 0 4px; border-top: 1px solid #ccc; padding-top: 8px; }}
p, span {{ font-size: 13px; color: #666; }}
.row {{ display: grid; grid-template-columns: 500px 500px; align-items: baseline; }}
.set {{
  font-family: "cpm-specimen"; font-size: {em}px; line-height: {line}px; white-space: nowrap;
  font-optical-sizing: none; font-kerning: normal; font-synthesis: none;
}}
</style>
</head>
<body>
<p>Left: the browser, typed straight quotes (U+0027, U+0022). Right: TeX's setting of the
same word in Knuth's font, with its curly quotes. {em} px per em.</p>
{blocks}
</body>
</html>
"""


def closeup_html(woff2_url: str, fonts: tuple[str, ...] = CLOSEUP_FONTS) -> str:
    """The close-up page, with the font at `woff2_url` and TeX's PNGs
    tex-<font>-<word number>.png beside the page."""
    blocks = []
    for font in fonts:
        loc = fvar_location(ANCHORS[font])
        settings = ", ".join(f"'{t}' {getattr(loc, t) + 0:.12g}" for t in TAGS)
        rows = "\n".join(
            f'<div class="row"><div class="set">{_escape(typed)}</div>'
            f'<div><img src="tex-{font}-{i}.png" alt="TeX\'s setting"></div></div>'
            for i, (typed, _) in enumerate(CLOSEUP_WORDS)
        )
        blocks.append(
            f"<h2>{font}: {INSTANCE_NAMES[font]} ({location_text(ANCHORS[font])})</h2>\n"
            f'<div style="font-variation-settings: {settings}">\n{rows}\n</div>'
        )
    return CLOSEUP_PAGE.format(url=woff2_url, em=CLOSEUP_EM_PX, line=CLOSEUP_LINE_PX, blocks="\n".join(blocks))


@dataclass
class Gap:
    """The room between the quote after an f and the glyph before it, in
    font units, as HarfBuzz sets and draws the two."""

    pair: tuple[str, str]  # glyph names
    kern: int
    horizontal: float | None  # least (quote's leftmost ink - f's rightmost) over the heights both have
    distance: float  # least distance between the two inks, any direction; 0 if they meet


Segment = tuple[float, float, float, float]  # x0, y0, x1, y1


def _segments(hb_font, gid: int, dx: float, steps: int = 16) -> list[Segment]:
    """The outline of glyph `gid` moved right by `dx`, as line segments
    (each curve cut into `steps`)."""
    from fontTools.pens.basePen import BasePen

    segments: list[Segment] = []

    class Flatten(BasePen):
        def _moveTo(self, p):
            self.start = p

        def _lineTo(self, p):
            q = self._getCurrentPoint()
            segments.append((q[0] + dx, q[1], p[0] + dx, p[1]))

        def _qCurveToOne(self, p1, p2):
            p0 = self._getCurrentPoint()
            last = p0
            for i in range(1, steps + 1):
                t = i / steps
                u = 1 - t
                p = tuple(u * u * a + 2 * u * t * b + t * t * c for a, b, c in zip(p0, p1, p2))
                segments.append((last[0] + dx, last[1], p[0] + dx, p[1]))
                last = p

        def _closePath(self):
            if self._getCurrentPoint() != self.start:
                self._lineTo(self.start)

    hb_font.draw_glyph_with_pen(gid, Flatten())
    return segments


def _ink(segments: list[Segment], y: float) -> list[tuple[float, float]]:
    """The inked intervals of the line at height `y` (nonzero winding)."""
    crossings = sorted(
        (x0 + (x1 - x0) * (y - y0) / (y1 - y0), 1 if y1 > y0 else -1)
        for x0, y0, x1, y1 in segments
        if min(y0, y1) <= y < max(y0, y1)
    )
    intervals, winding, start = [], 0, 0.0
    for x, turn in crossings:
        if not winding:
            start = x
        winding += turn
        if not winding:
            intervals.append((start, x))
    return intervals


def _ends_to_segments(these: list[Segment], those: list[Segment]) -> float:
    """The least distance from a start point of `these` to a segment of `those`."""
    p = np.asarray(these)[:, None, :2]
    s = np.asarray(those)
    d = s[:, 2:] - s[:, :2]
    rel = p - s[:, :2]
    length = (d * d).sum(axis=1)
    t = np.clip((rel * d).sum(axis=2) / np.where(length, length, 1.0), 0.0, 1.0)
    return float(np.linalg.norm(rel - t[:, :, None] * d, axis=2).min())


def _room(left: list[Segment], right: list[Segment]) -> tuple[float | None, float]:
    """Gap.horizontal (at every whole unit of height + 1/2) and Gap.distance
    of the outlines `left` and `right`."""
    horizontal, meet = None, False
    ys = [y for s in (*left, *right) for y in (s[1], s[3])]
    for n in range(math.floor(min(ys)), math.ceil(max(ys))):
        a, b = _ink(left, n + 0.5), _ink(right, n + 0.5)
        if not a or not b:
            continue
        here = b[0][0] - a[-1][1]
        horizontal = here if horizontal is None else min(horizontal, here)
        meet = meet or any(min(q, s) >= max(p, r) for p, q in a for r, s in b)
    if meet:
        return horizontal, 0.0
    # outlines that do not cross are nearest at an end of one of the segments
    return horizontal, min(_ends_to_segments(left, right), _ends_to_segments(right, left))


def pair_gap(ttf: Path, loc, word: str) -> Gap:
    """The room at the first quote in `word` that follows an f, shaped by
    HarfBuzz with its default features at `loc` (a static font: None)."""
    import uharfbuzz as hb

    font = hb.Font(hb.Face(hb.Blob.from_file_path(str(ttf))))
    if loc is not None:
        font.set_variations(vars(fvar_location(loc)))
    buf = hb.Buffer()
    buf.add_str(word)
    buf.guess_segment_properties()
    hb.shape(font, buf, {})
    at = next(i for i in range(1, len(word)) if word[i] in QUOTES and word[i - 1] == "f")
    q = next(i for i, info in enumerate(buf.glyph_infos) if info.cluster == at)
    left, right = buf.glyph_infos[q - 1].codepoint, buf.glyph_infos[q].codepoint
    before, after = buf.glyph_positions[q - 1], buf.glyph_positions[q]
    dx = before.x_advance - before.x_offset + after.x_offset
    horizontal, distance = _room(_segments(font, left, 0), _segments(font, right, dx))
    return Gap(
        (font.glyph_to_string(left), font.glyph_to_string(right)),
        before.x_advance - font.get_glyph_h_advance(left),
        None if horizontal is None else round(horizontal, 1),
        round(distance, 1),
    )


def overlap(gap: Gap) -> str:
    """"CROSS" where the two inks meet, "OVERHANG" where one only reaches
    over the other side by side (a negative horizontal room, inks clear),
    else ""."""
    if gap.distance == 0:
        return "CROSS"
    return "OVERHANG" if gap.horizontal is not None and gap.horizontal < 0 else ""


def closeup_fonts(gaps: dict) -> tuple[str, ...]:
    """The anchors to picture: CLOSEUP_FONTS, and any other where a straight
    quote of `gaps` (closeup_report's) overlaps."""
    over = {font for (font, *_), (typed, _) in gaps.items() if overlap(typed)}
    return tuple(a for a in ANCHORS if a in CLOSEUP_FONTS or a in over)


def _overlaps(gaps: dict, which: int) -> str:
    """Every anchor and word whose quote (0: straight, 1: curly) overlaps,
    one entry per word: its anchors, each with the horizontal room."""
    words: dict[str, list[str]] = {}
    for (font, *names), pair in gaps.items():
        g = pair[which]
        if overlap(g):
            room = "no shared height" if g.horizontal is None else f"{g.horizontal:+.1f}"
            clear = ", inks clear" if overlap(g) == "OVERHANG" else ""
            words.setdefault(names[which], []).append(f"{font} {room}{clear}")
    return "; ".join(f"`{w}` at {', '.join(at)}" for w, at in words.items()) or "none"


def closeup_report(woff2: str, ttf: Path, woff2_sha256: str, hb_version: str, gaps: dict) -> str:
    """The close-up's note: `gaps` is {(font, typed, as TeX sets it):
    (Gap, Gap)}, typed's and curly's."""

    def room(g: Gap) -> str:
        horizontal = "none" if g.horizontal is None else f"{g.horizontal:+.1f}"
        mark = overlap(g)
        return f"{g.kern:+d} | {horizontal} | {g.distance:.1f} | {f'**{mark}**' if mark else ''}"

    shared = [(g.horizontal, font, typed) for (font, typed, _), (g, _) in gaps.items() if g.horizontal is not None]
    tightest = min(shared, default=None)
    lines = [
        f"`python -m tools.check.browser_text --closeup --woff2 {shlex.quote(woff2)}`",
        "",
        "# f and ff before typed straight quotes",
        "",
        f"Font: `{ttf.name}`, sha256 `{_sha256(ttf)}` (measured). The picture,",
        f"`straight-quotes-after-f.png`, uses the WOFF2 beside it, sha256 `{woff2_sha256}`.",
        f"uharfbuzz {hb_version}. It shows the browser's setting at {CLOSEUP_EM_PX} px per em",
        f"(1 px = {UPM / CLOSEUP_EM_PX:.1f} units) with TeX's curly setting beside each word, at",
        f"{', '.join(closeup_fonts(gaps))}. No kerning was changed for this note.",
        "",
        f"Font units ({UPM} per em), from the font's kerns and outlines as HarfBuzz sets",
        "and draws them. `gap` is the least horizontal room, at any height both glyphs",
        "ink, from the rightmost ink of f or ff to the leftmost ink of the quote",
        "(negative: they overlap by that much side by side). `nearest` is the shortest",
        "distance between the two inks in any direction. **CROSS**: the two inks touch",
        "or cross. **OVERHANG**: a negative gap, the inks still clear of each other.",
        "",
        "The curly columns are the same word with TeX's quotes: Knuth's setting, his",
        "kerns included (the font's kerns are his at every anchor, `shaping.md`),",
        "measured on the same outlines of this font, not on Knuth's bitmaps. cmr5 has",
        'no ff ligature, so the pair there is the second f of "off" and "staff".',
        "",
        f"Straight quotes overlapping f or ff: {_overlaps(gaps, 0)}.",
        "",
        f"Curly quotes (TeX's setting) overlapping f or ff: {_overlaps(gaps, 1)}.",
        "",
    ]
    if tightest:
        lines += [f"Tightest straight-quote gap: {tightest[0]:+.1f}, `{tightest[2]}` at {tightest[1]}.", ""]
    lines += [
        "| anchor | word | straight pair | kern | gap | nearest | overlap | curly pair | kern | gap | nearest | overlap |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for (font, typed, _), (g, c) in gaps.items():
        lines.append(f"| {font} | `{typed}` | {' '.join(g.pair)} | {room(g)} | {' '.join(c.pair)} | {room(c)} |")
    return "\n".join(lines) + "\n"


def closeup(woff2: Path, out: Path) -> int:
    """Writes straight-quotes-after-f.png and .md into `out`, from the font
    at `woff2` and the TTF beside it."""
    ttf = woff2.with_suffix(".ttf")
    if not ttf.is_file():
        print(f"no font at {ttf} (the gaps are measured on the TTF beside the WOFF2)", file=sys.stderr)
        return 2
    gaps = {
        (font, typed, curly): tuple(pair_gap(ttf, ANCHORS[font], w) for w in (typed, curly))
        for font in ANCHORS
        for typed, curly in CLOSEUP_WORDS
    }
    fonts = closeup_fonts(gaps)
    png = out / "straight-quotes-after-f.png"
    # the page and TeX's PNGs are only the picture's parts: not kept
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        page = work / "straight-quotes-after-f.html"
        page.write_text(closeup_html(woff2.resolve().as_uri(), fonts), encoding="utf-8")
        words = [(font, i, curly) for font in fonts for i, (_, curly) in enumerate(CLOSEUP_WORDS)]
        jobs = [
            (tex_png, (f, work / f"tex-{f}-{i}.png"), {"lines": (w,), "em": CLOSEUP_EM_PX, "line_px": CLOSEUP_LINE_PX})
            for f, i, w in words
        ]
        errors = [f"{f} {w}: {r.error}" for (f, _, w), r in zip(words, run_parallel(jobs)) if not r.ok]
        if errors:
            print("\n".join(errors), file=sys.stderr)
            return 1
        try:
            if not screenshot(page, png, width=CLOSEUP_WIDTH):
                return 1
        except FontNotLoaded as e:
            print(e, file=sys.stderr)
            return 1
    note = closeup_report(_shown(woff2), ttf, _sha256(woff2), _hb_version(), gaps)
    (out / "straight-quotes-after-f.md").write_text(note, encoding="utf-8")
    print(f"wrote {png} and {out / 'straight-quotes-after-f.md'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--woff2", type=Path, help="the variable font (default: the committed font's, under build/place)")
    ap.add_argument("--out", type=Path, default=EVIDENCE, help="where to write (default: %(default)s)")
    ap.add_argument("--closeup", action="store_true", help="f and ff before typed straight quotes, close up")
    args = ap.parse_args(argv)
    woff2 = args.woff2
    if woff2 is None:
        ttf = committed_ttf()
        woff2 = ttf.with_name(f"{VF_NAME}.woff2") if ttf else None
    if woff2 is None or not woff2.is_file():
        what = f"no font at {woff2}" if woff2 else "no committed font"
        print(f"{what}: python -m tools.space.place --build-only, or pass --woff2", file=sys.stderr)
        return 2

    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.closeup:
        return closeup(woff2, out)
    page = out / "specimen.html"
    page.write_text(specimen_html(quote(os.path.relpath(woff2.resolve(), out))), encoding="utf-8")
    jobs = [(tex_png, (f, out / f"tex-{f}.png"), {}) for f in SPECIMEN_FONTS]
    errors = [f"{f}: {r.error}" for f, r in zip(SPECIMEN_FONTS, run_parallel(jobs)) if not r.ok]
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    try:
        if not screenshot(page, out / "specimen.png"):
            return 1
    except FontNotLoaded as e:
        print(e, file=sys.stderr)
        return 1
    print(f"wrote {page} and {out / 'specimen.png'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
