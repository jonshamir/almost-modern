"""Check logged MetaPost geometry against METAFONT's own bitmaps.

Each glyph's logged items are rasterised in paint order (negatives clear)
at METAFONT's pixel centres, at the same scale, and compared with the GF
bitmap. METAFONT rounds to pixels and mfplain does not, so pixels next to an
edge may differ; differences away from edges point to real errors.

    python -m tools.mfrun.raster_check notes/phase0-raster-data.md cmr10 cmti10
    python -m tools.mfrun.raster_check --two-res notes/phase1-resolution-data.md cmr10

`--two-res` compares at the native scale and at 2000 px/em, each against
METAFONT as is and against METAFONT with cmbase's `shrink_fit` set to
MetaPost's value (0, which the overlay sets; see notes/phase1-resolution.md).
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tools.check.gf import GFChar, read_gf
from tools.check.make_reference import run_mf
from tools.check.raster import UPM, paint
from tools.mfrun.run import run_mp
from tools.mfrun.spy import Char, parse_spy

HIGH_PPE = 2000  # the reference resolution (tools/check/make_reference.py)

# cmbase's shrink_fit as MetaPost draws with it: sources/overlay/almspy.mp
# sets it to 0 after every font_setup (Ruling 5, cmbase.mf:595).
MP_SHRINK_FIT = 0.0

DEFAULT_FONTS = ["cmr5", "cmr10", "cmbx12", "cmsl10", "cmti10", "cmss10", "cmtt10", "cmcsc10", "cmssq8"]


@dataclass
class GlyphDiff:
    code: int
    name: str
    ink: int  # METAFONT's black pixels
    flipped: int  # pixels that differ
    far: int  # differing pixels not next to a METAFONT edge


def rasterize(
    ch: Char, g: GFChar, res: float | None = None, margin: int = 2
) -> tuple[np.ndarray, np.ndarray]:
    """(logged geometry, METAFONT bitmap) on the GF box plus a margin.

    `res` is METAFONT's pixels per font unit (ppe / UPM); `None` means the
    logged native scale. GF pixel (m, n) is the unit square with lower-left
    corner (m, n), so the GF box is a raster `Box` at that resolution.
    """
    if res is None:
        res = ch.px_per_em / UPM
    box = (g.min_m - margin, g.min_n - margin, g.max_m + 1 + margin, g.max_n + 1 + margin)
    img = paint(ch, res, box).ink
    ref = np.zeros_like(img)
    h, w = g.bitmap.shape
    ref[margin : margin + h, margin : margin + w] = g.bitmap
    return img, ref


def compare(ch: Char, g: GFChar, res: float | None = None) -> GlyphDiff:
    """Pixel difference between the logged geometry and METAFONT's bitmap.

    `res` = ppe / UPM of the METAFONT run; `None` is the native scale.
    """
    img, ref = rasterize(ch, g, res)
    edge = np.zeros_like(ref)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            edge |= np.roll(np.roll(ref, dy, 0), dx, 1) != ref
    xor = img ^ ref
    return GlyphDiff(ch.code, ch.name, int(ref.sum()), int(xor.sum()), int((xor & ~edge).sum()))


def shrink_fit_prelude(px: float) -> str:
    """METAFONT code that makes cmbase's `shrink_fit` equal `px` pixels.

    cmbase sets `shrink_fit := 1 + hround(2letter_fit#*hppp) - 2letter_fit`
    (cmbase.mf:594): one pixel of the run, plus a rounding term. Every
    glyph is drawn `shrink_fit` narrower (`w`), so a comparison needs the
    same value on both sides. MetaPost draws with `MP_SHRINK_FIT`, which
    the overlay sets.
    """
    return (
        "input cmbase; let alm_font_setup_ = font_setup; "
        f"def font_setup = alm_font_setup_; shrink_fit := {px:.5f}; enddef;"
    )


def check_font(
    font: str, tmp: Path, ppe: float | None = None, match_shrink_fit: bool = False
) -> list[GlyphDiff]:
    """Compare every glyph of `font` with METAFONT at `ppe` pixels per em.

    `None` keeps Phase 0's native scale (MetaPost's own pixels per em).
    With `match_shrink_fit`, METAFONT draws with MetaPost's `shrink_fit`
    (`MP_SHRINK_FIT`).
    """
    mp = tmp / "mp"
    spy = mp / f"{font}.spy"
    if not spy.exists():  # one MetaPost run serves every METAFONT run
        spy = run_mp(font, mp).spy
    chars = parse_spy(spy.read_text())
    native = chars[0].px_per_em
    ppe = native if ppe is None else ppe
    prelude = shrink_fit_prelude(MP_SHRINK_FIT) if match_shrink_fit else ""
    sub = f"mf{ppe:g}" + ("fit" if match_shrink_fit else "")
    gf = read_gf(run_mf(font, tmp / sub, ppe=ppe, prelude=prelude).gf)
    return [
        compare(ch, gf.chars[ch.code], ppe / UPM)
        for ch in chars
        if gf.chars[ch.code].bitmap.size
    ]


def classify_persistence(far_lo: int, ink_lo: int, far_hi: int, ink_hi: int) -> str:
    """Whether a difference away from edges shrinks with resolution.

    Rounding stays about a pixel wide, so its share of the ink falls with
    resolution; an error in the geometry keeps its share.
    """
    if far_lo == 0:
        return "none"
    if far_hi / max(ink_hi, 1) <= 0.5 * far_lo / ink_lo:
        return "rounding"
    return "persistent"


def render(results: dict[str, list[GlyphDiff]]) -> str:
    L = [
        "# Phase 0: logged geometry against METAFONT",
        "",
        "Generated by `python -m tools.mfrun.raster_check`. Logged MetaPost items",
        "rasterised at METAFONT's pixel centres (same scale, about 500 px/em at",
        "10 pt) and compared with METAFONT's bitmap. \"Away from edges\" counts",
        "differing pixels with no METAFONT edge among their eight neighbours.",
        "",
        "| Font | Glyphs differing away from edges | Worst glyph (px away from edges / its ink) | Ink flipped, all glyphs |",
        "|---|---|---|---|",
    ]
    for font, diffs in results.items():
        bad = [d for d in diffs if d.far]
        worst = max(diffs, key=lambda d: d.far)
        flipped = sum(d.flipped for d in diffs) / sum(d.ink for d in diffs)
        w = f"{worst.name or worst.code}: {worst.far} / {worst.ink}" if worst.far else "none"
        L.append(f"| {font} | {len(bad)}/{len(diffs)} | {w} | {flipped:.1%} |")
    return "\n".join(L) + "\n"


def _ratio(d: GlyphDiff) -> str:
    return f"{d.far} / {d.ink}"


def _share(d: GlyphDiff) -> float:
    return d.far / max(d.ink, 1)


def _cls(lo: GlyphDiff, hi: GlyphDiff) -> str:
    return classify_persistence(lo.far, lo.ink, hi.far, hi.ink)


TwoRes = dict[str, list[GlyphDiff]]  # "native", "high", "native_fit", "high_fit"


def check_two_res(font: str, tmp: Path) -> TwoRes:
    return {
        "native": check_font(font, tmp),
        "high": check_font(font, tmp, HIGH_PPE),
        "native_fit": check_font(font, tmp, match_shrink_fit=True),
        "high_fit": check_font(font, tmp, HIGH_PPE, match_shrink_fit=True),
    }


def render_two_res(results: dict[str, TwoRes]) -> str:
    L = [
        "# Phase 1: logged geometry against METAFONT at two resolutions",
        "",
        "Generated by `python -m tools.mfrun.raster_check --two-res`. Each cell",
        "is pixels away from METAFONT's edges / METAFONT's ink, at the native",
        f"scale (MetaPost's ~498 px/em at 10 pt) and at {HIGH_PPE} px/em. \"as is\":",
        "METAFONT as the reference runs it. \"MP fit\": METAFONT with cmbase's",
        "`shrink_fit` set to MetaPost's (0, set by the overlay; cmbase.mf:594).",
        "Class: `none` if nothing differs at native scale, `rounding` if the",
        "share of the ink at least halves at the higher resolution, otherwise",
        "`persistent` (`classify_persistence`). Glyphs listed: those differing",
        "at either resolution, most differing (MP fit, high) first.",
        "",
    ]
    for font, r in results.items():
        n, h, nf, hf = r["native"], r["high"], r["native_fit"], r["high_fit"]
        codes = [d.code for d in n]
        assert all([d.code for d in x] == codes for x in (h, nf, hf))
        rows = [q for q in zip(n, h, nf, hf) if any(d.far for d in q)]
        rows.sort(key=lambda q: (-_share(q[3]), -_share(q[0]), q[0].code))
        L += [f"## {font}", ""]
        for label, lo, hi in (("as is", n, h), ("MP fit", nf, hf)):
            classes = [_cls(a, b) for a, b in zip(lo, hi)]
            counts = ", ".join(f"{c} {classes.count(c)}" for c in ("none", "rounding", "persistent"))
            far_lo = sum(d.far for d in lo) / sum(d.ink for d in lo)
            far_hi = sum(d.far for d in hi) / sum(d.ink for d in hi)
            only_hi = sum(1 for a, b in zip(lo, hi) if a.far == 0 and b.far > 0)
            L.append(
                f"- {label}: away from edges, all glyphs, {far_lo:.3%} native, "
                f"{far_hi:.3%} at {HIGH_PPE}; classes: {counts} "
                f"(of the `none`, {only_hi} differ at {HIGH_PPE} only)."
            )
        L += [
            "",
            f"| Code | Glyph | Native, as is | {HIGH_PPE}, as is | Class | Native, MP fit | {HIGH_PPE}, MP fit | Class |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for a, b, c, d in rows:
            L.append(
                f"| {a.code} | {a.name or '?'} | {_ratio(a)} | {_ratio(b)} | {_cls(a, b)} "
                f"| {_ratio(c)} | {_ratio(d)} | {_cls(c, d)} |"
            )
        L.append("")
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--two-res", action="store_true", help="native scale and 2000 px/em")
    ap.add_argument("out", type=Path)
    ap.add_argument("fonts", nargs="*", default=DEFAULT_FONTS)
    args = ap.parse_args(argv)
    results = {}
    with tempfile.TemporaryDirectory(prefix="almraster-") as tmp:
        for font in args.fonts:
            if args.two_res:
                results[font] = check_two_res(font, Path(tmp) / font)
            else:
                results[font] = check_font(font, Path(tmp) / font)
            print(font, file=sys.stderr)
    args.out.write_text(render_two_res(results) if args.two_res else render(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
