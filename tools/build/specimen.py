"""A specimen of the built variable font: one line of text per location.

    python -m tools.build.specimen [TTF] [--out PNG] [--text Hamburgefonstiv]
                                   [--wght 400 500 550 600 700]

shapes the text with HarfBuzz (uharfbuzz) at each wght (the other axes at
DEFAULT), so the designspace rules (GSUB FeatureVariations, `rvrn`) apply as
in a browser, draws the shaped glyphs' outlines from the font itself and
fills them with matplotlib (nonzero winding: the overlapping pieces fill as
one). Each line is labelled with its location and the a's and the 7's glyph
names as shaped. Default TTF: build/variable/ComputerPostmodern[wght,wdth,opsz,slnt].ttf
(python -m tools.build.variable); default PNG:
notes/evidence/phase2/variable-specimen.png.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import uharfbuzz as hb  # noqa: E402
from fontTools.pens.recordingPen import RecordingPen  # noqa: E402
from matplotlib.patches import PathPatch  # noqa: E402
from matplotlib.path import Path as MPath  # noqa: E402

from tools.build.variable import ROOT, TAGS, VF_NAME  # noqa: E402
from tools.space.axes import DEFAULT  # noqa: E402

TTF = ROOT / "build" / "variable" / f"{VF_NAME}.ttf"
OUT = ROOT / "notes" / "evidence" / "phase2" / "variable-specimen.png"
COMMAND = "python -m tools.build.specimen"
BRANCH_GLYPHS = {"a", "a.alt", "seven", "seven.alt"}  # named in each line's label


def _path(rec: RecordingPen, dx: float) -> tuple[list, list]:
    kind = {"moveTo": MPath.MOVETO, "lineTo": MPath.LINETO, "qCurveTo": MPath.CURVE3, "curveTo": MPath.CURVE4}
    verts, codes = [], []
    start = None
    for op, pts in rec.value:
        pts = [(x + dx, y) for x, y in pts]
        if op == "closePath":
            verts.append(start)
            codes.append(MPath.CLOSEPOLY)
            continue
        if op == "moveTo":
            start = pts[0]
        if op == "qCurveTo" and len(pts) != 2:
            raise ValueError("expected one quadratic per qCurveTo (HarfBuzz's pen)")
        verts += pts
        codes += [kind[op]] * len(pts)
    return verts, codes


def shaped_line(font: hb.Font, text: str, gap: float) -> tuple[list, list, list[str], float]:
    """The line's outline (vertices, codes), its glyph names and its advance.
    The font has no space glyph (Knuth's fonts have none: TeX sets glue), so
    each word is shaped alone and the words are `gap` apart."""
    verts, codes, names, x = [], [], [], 0.0
    for word in text.split():
        buf = hb.Buffer()
        buf.add_str(word)
        buf.guess_segment_properties()
        hb.shape(font, buf)
        x = _draw(font, buf, x, verts, codes, names) + gap
    return verts, codes, names, x - gap


def _draw(font: hb.Font, buf: hb.Buffer, x: float, verts: list, codes: list, names: list) -> float:
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        rec = RecordingPen()
        font.draw_glyph_with_pen(info.codepoint, rec)
        v, c = _path(rec, x + pos.x_offset)
        verts += v
        codes += c
        names.append(font.glyph_to_string(info.codepoint))
        x += pos.x_advance
    return x


def render(ttf: Path, out: Path, text: str, wghts: list[float]) -> None:
    face = hb.Face(hb.Blob.from_file_path(str(ttf)))
    font = hb.Font(face)
    upm = face.upem
    line = 1.25 * upm
    fig, ax = plt.subplots(figsize=(11, 0.95 * len(wghts) + 0.6))
    width = 0.0
    for i, w in enumerate(wghts):
        loc = {t: getattr(DEFAULT, t) for t in TAGS} | {"wght": w}
        font.set_variations(loc)
        verts, codes, names, adv = shaped_line(font, text + " a7", upm / 3)
        y = -i * line
        verts = [(vx, vy + y) for vx, vy in verts]
        ax.add_patch(PathPatch(MPath(verts, codes), facecolor="black", edgecolor="none"))
        alts = [n for n in names if n in BRANCH_GLYPHS]
        label = " ".join(f"{t}={v:g}" for t, v in loc.items()) + "\n" + " ".join(dict.fromkeys(alts))
        ax.text(-0.3 * upm, y + 0.25 * upm, label, ha="right", va="center", fontsize=8, family="monospace")
        width = max(width, adv)
    ax.set_xlim(-0.3 * upm, width + 0.2 * upm)
    ax.set_ylim(-(len(wghts) - 1) * line - 0.35 * upm, 0.85 * upm)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(f"{ttf.name}  (shaped by HarfBuzz; {COMMAND})", fontsize=9)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=110, bbox_inches="tight")
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("ttf", nargs="?", type=Path, default=TTF)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--text", default="Hamburgefonstiv")
    ap.add_argument("--wght", type=float, nargs="+", default=[400, 500, 550, 600, 700])
    args = ap.parse_args(argv)
    render(args.ttf, args.out, args.text, args.wght)
    print(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
