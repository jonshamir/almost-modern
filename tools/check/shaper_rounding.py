"""HarfBuzz against fontTools: the advances at the 21 anchors.

A browser shapes with HarfBuzz, which instances the variable font itself.
The build makes each anchor's advances exact in fontTools' arithmetic
(tools/build/variable.py, exact_variations). This measures whether
HarfBuzz gets the same whole numbers, before the kerns are built on the
same rounding (browser-text spec, ruling 5).

Per anchor, at the location as fvar holds it (16.16):

- HarfBuzz: `get_glyph_h_advance` of the glyph HarfBuzz shapes for the
  character (rvrn applied), the font at its UPM scale;
- fontTools: `tools.space.measure.instance`'s advance (rvrn applied);
- the TFM width: `generate.reference_at` at the anchor, METAFONT running
  the shipped design, as `test_named_instance_advances_are_the_tfm_widths`
  compares (not Knuth's own TFM: at cmr5, ligs=1, codes 0o13-0o17, 0o74
  and 0o76 are other glyphs there).

A glyph is a mismatch when HarfBuzz's advance is not round(TFM width).
Each mismatch is explained from HVAR's deltas (`Explanation`): the delta
sum at HarfBuzz's coordinates and at fontTools', and the two roundings, so
that the cause is read from the numbers, not assumed (and the arithmetic is
checked on every glyph at every anchor against both engines' advances):

- normalization: OpenType (and HarfBuzz) normalize a user coordinate in
  16.16 fixed point and convert to F2Dot14 as (n + 2) >> 2
  (`spec_normalized`); fontTools normalizes in floating point and rounds
  to F2Dot14 (`instancer.normalize`). The two can be one F2Dot14 unit
  apart, which moves the delta sum;
- tie: HarfBuzz adds roundf(delta sum) (half away from zero) to the
  default advance; fontTools rounds default + sum with otRound (half up).
  A delta sum exactly on a negative half rounds a unit apart.

Writes notes/evidence/phase3/browser-text/shaper-rounding.md and exits 0
either way: this is a measurement.

    python -m tools.check.shaper_rounding [--ttf PATH] [--workers N]
"""

from __future__ import annotations

import argparse
import json
import math
import shlex
import sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from fontTools.misc.roundTools import otRound
from fontTools.ttLib import TTFont
from fontTools.varLib.models import normalizeValue

from tools.space.axes import ANCHORS

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "notes" / "evidence" / "phase3" / "browser-text" / "shaper-rounding.md"
COMMAND = "python -m tools.check.shaper_rounding"

Coords = tuple[tuple[int, ...], tuple[float, ...]]


def committed_ttf() -> Path | None:
    """The built TTF whose sha256 is the one masters.json records, if one is
    here (`python -m tools.space.place --build-only` or --from-committed
    leaves it under build/place/), else None."""
    from tools.space.place import BUILD, MASTERS, file_sha256

    want = json.loads(MASTERS.read_text())["font"]["ttf_sha256"]
    for d in ("committed-font", "current"):
        for ttf in sorted((BUILD / d).glob("*.ttf")):
            if file_sha256(ttf) == want:
                return ttf
    return None


def round_half_away(x: float) -> int:
    """C's roundf: to the nearest whole number, halves away from zero."""
    return int(math.copysign(math.floor(abs(x) + 0.5), x))


def _fixed(v: float) -> int:
    """`v` in 16.16 fixed point, as fvar stores it."""
    return otRound(v * 65536)


def spec_normalized(value: float, axis: tuple[float, float, float]) -> int:
    """OpenType's normalization of the user coordinate `value` on `axis` =
    (min, default, max), in F2Dot14 units (-16384..16384), as "Coordinate
    scales and normalization" gives it: the value and the axis in 16.16
    fixed, clamped; (value - default) / (default - min) or / (max - default)
    in 16.16, rounded to nearest (halves away from zero); then F2Dot14 as
    (n + 2) >> 2, an arithmetic shift. HarfBuzz agrees at every anchor of
    the committed font (test_spec_normalization_is_harfbuzzs)."""
    v, lo, d, hi = (_fixed(x) for x in (value, *axis))
    v = min(max(v, lo), hi)
    if v == d:
        return 0
    num, den = v - d, (d - lo if v < d else hi - d)
    n = int(math.copysign((abs(num) * 65536 + den // 2) // den, num))
    n = min(max(n, -65536), 65536)
    return (n + 2) >> 2


@dataclass
class Mismatch:
    anchor: str
    glyph: str
    harfbuzz: int
    fonttools: int
    tfm: int


# --- HarfBuzz ---------------------------------------------------------------


def _hb_font(ttf: Path, at):
    import uharfbuzz as hb

    font = hb.Font(hb.Face(hb.Blob.from_file_path(str(ttf))))
    font.set_variations(vars(at))
    return font


def _hb_glyph(hb_font, ttfont: TTFont, name: str, u: int | None) -> int:
    """The glyph id HarfBuzz sets for glyph `name` (code point `u`): the
    character shaped, so that rvrn applies; a glyph without a code point is
    its own."""
    if u is None:
        return ttfont.getGlyphID(name)
    import uharfbuzz as hb

    buf = hb.Buffer()
    buf.add_codepoints([u])
    buf.guess_segment_properties()
    hb.shape(hb_font, buf, {})
    (info,) = buf.glyph_infos
    return info.codepoint


def harfbuzz_coords(hb_font) -> tuple[int, ...]:
    return tuple(round(c * 16384) for c in hb_font.get_var_coords_normalized())


def fonttools_coords(ttfont: TTFont, at) -> tuple[float, ...]:
    """fontTools' normalized coordinates x 16384, before its F2Dot14
    rounding (instancer.normalize)."""
    return tuple(
        normalizeValue(getattr(at, a.axisTag), (a.minValue, a.defaultValue, a.maxValue)) * 16384
        for a in ttfont["fvar"].axes
    )


# --- why: HVAR's arithmetic, exactly -----------------------------------------


def _scalar(region, coords: dict[str, Fraction], tags: list[str]) -> Fraction:
    """A VarRegion's scalar at normalized `coords`, exactly (OpenType's
    tent; F2Dot14 region coordinates are binary fractions)."""
    s = Fraction(1)
    for tag, ax in zip(tags, region.VarRegionAxis):
        start, peak, end = (Fraction(x) for x in (ax.StartCoord, ax.PeakCoord, ax.EndCoord))
        v = coords[tag]
        if peak == 0 or start > peak or peak > end or (start < 0 < end) or v == peak:
            continue
        if v <= start or v >= end:
            return Fraction(0)
        s *= (v - start) / (peak - start) if v < peak else (end - v) / (end - peak)
    return s


def advance_terms(ttfont: TTFont, glyph: str, coords: dict[str, Fraction]) -> tuple[int, list[Fraction]]:
    """(the default advance, each HVAR region's scalar x delta at normalized
    `coords`, the zero ones left out) for `glyph`, exactly."""
    hvar = ttfont["HVAR"].table
    tags = [a.axisTag for a in ttfont["fvar"].axes]
    if hvar.AdvWidthMap:
        idx = hvar.AdvWidthMap.mapping[glyph]
        outer, inner = idx >> 16, idx & 0xFFFF
    else:
        outer, inner = 0, ttfont.getGlyphID(glyph)
    store = hvar.VarStore
    regions = store.VarRegionList.Region
    data = store.VarData[outer]
    terms = []
    for r, delta in zip(data.VarRegionIndex, data.Item[inner]):
        s = _scalar(regions[r], coords, tags)
        if s:
            terms.append(s * delta)
    return ttfont["hmtx"][glyph][0], terms


@dataclass
class Explanation:
    """One glyph's advance at an anchor, from HVAR."""

    shaped: str  # the glyph HarfBuzz sets (rvrn applied)
    default: int
    terms_hb: list[Fraction]  # scalar x delta at HarfBuzz's coordinates
    terms_ft: list[Fraction]  # at fontTools' (rounded to F2Dot14)

    @property
    def sum_hb(self) -> Fraction:
        return sum(self.terms_hb, Fraction(0))

    @property
    def sum_ft(self) -> Fraction:
        return sum(self.terms_ft, Fraction(0))

    @property
    def harfbuzz(self) -> int:
        """HarfBuzz's arithmetic: default + roundf(delta sum)."""
        return self.default + round_half_away(self.sum_hb)

    @property
    def harfbuzz_per_delta(self) -> int:
        """The other reading of HarfBuzz: each scalar x delta rounded."""
        return self.default + sum(round_half_away(t) for t in self.terms_hb)

    @property
    def fonttools(self) -> int:
        """fontTools' arithmetic: otRound(default + delta sum)."""
        return otRound(self.default + self.sum_ft)

    def cause(self) -> str:
        """Which one change turns fontTools' advance into HarfBuzz's: its
        coordinates (normalization), its rounding (tie), or neither alone
        (both)."""
        if self.harfbuzz == self.fonttools:
            return "none"
        coords = otRound(self.default + self.sum_hb) == self.harfbuzz
        rounding = self.default + round_half_away(self.sum_ft) == self.harfbuzz
        if coords and rounding:
            return "normalization or tie"
        return "normalization" if coords else "tie" if rounding else "both"


def _normalized(ttfont: TTFont, values) -> dict[str, Fraction]:
    """Coordinates x 16384 as F2Dot14 values (rounded to the unit)."""
    return {a.axisTag: Fraction(round(v), 16384) for a, v in zip(ttfont["fvar"].axes, values)}


def _half(x: Fraction) -> Fraction:
    """How far `x` is from the nearest half."""
    return abs(x - math.floor(x) - Fraction(1, 2))


NEAR_HALF = Fraction(1, 20)  # units: a delta sum this close to a half


@dataclass
class AnchorCheck:
    """At one anchor, over every glyph: how many advances each reading of
    the arithmetic reproduces, and the delta sums that sit on or near a
    half (where the two roundings, or a unit of coordinate, can split)."""

    anchor: str
    glyphs: int
    harfbuzz_model: int  # HarfBuzz == default + roundf(sum)
    harfbuzz_per_delta: int  # HarfBuzz == default + sum of roundf(term)
    fonttools_model: int  # fontTools == otRound(default + sum)
    fonttools_tfm: int  # fontTools == round(TFM)
    negative_halves: list[str]  # delta sum exactly k + 1/2, k < 0 (a tie)
    near_halves: list[tuple[str, float]]  # within NEAR_HALF of a half, not on it


# --- the anchors ------------------------------------------------------------


def _anchor_job(ttf: str, anchor: str):
    """(mismatches, HarfBuzz's coordinates, fontTools', {glyph:
    Explanation} for the mismatches, AnchorCheck) at `anchor`."""
    from tools.build.glyphs import glyph_identity
    from tools.space.generate import chars_at, reference_at
    from tools.space.measure import fvar_location, instance

    loc = ANCHORS[anchor]
    at = fvar_location(loc)
    ttfont = TTFont(ttf)
    hb_font = _hb_font(Path(ttf), at)
    hb_c, ft_c = harfbuzz_coords(hb_font), fonttools_coords(ttfont, at)
    hb_n, ft_n = _normalized(ttfont, hb_c), _normalized(ttfont, ft_c)
    glyphs = instance(Path(ttf), loc)
    _, widths = reference_at(loc)
    out, why = [], {}
    counts = [0, 0, 0, 0]
    ties, near = [], []
    chars = sorted(chars_at(loc).items())
    for code, ch in chars:
        name, u = glyph_identity(ch.name)
        gid = _hb_glyph(hb_font, ttfont, name, u)
        shaped = ttfont.getGlyphName(gid)
        hb = hb_font.get_glyph_h_advance(gid)
        ft = glyphs[name].advance
        tfm = round(widths[code])
        default, terms_hb = advance_terms(ttfont, shaped, hb_n)
        _, terms_ft = advance_terms(ttfont, shaped, ft_n)
        e = Explanation(shaped, default, terms_hb, terms_ft)
        counts[0] += e.harfbuzz == hb
        counts[1] += e.harfbuzz_per_delta == hb
        counts[2] += e.fonttools == ft
        counts[3] += ft == tfm
        for s in {e.sum_hb, e.sum_ft}:
            if _half(s) == 0 and s < 0:
                ties.append(name)
            elif _half(s) < NEAR_HALF:
                near.append((name, float(s)))
        if hb != tfm:
            out.append(Mismatch(anchor, name, hb, ft, tfm))
            why[name] = e
    check = AnchorCheck(anchor, len(chars), *counts, sorted(set(ties)), sorted(set(near)))
    return out, hb_c, ft_c, why, check


def _measure(ttf: Path, workers: int | None = None):
    from tools.space.pool import run_parallel

    jobs = [(_anchor_job, (str(ttf), a), {}) for a in ANCHORS]
    results, errors = {}, []
    for anchor, r in zip(ANCHORS, run_parallel(jobs, workers)):
        if r.ok:
            results[anchor] = r.value
        else:
            errors.append(f"{anchor}: {r.error}")
    if errors:
        raise RuntimeError("; ".join(errors))
    return results


def advance_mismatches(
    ttf: Path, workers: int | None = None
) -> tuple[list[Mismatch], dict[str, Coords]]:
    """The glyphs whose HarfBuzz advance is not round(TFM width), at every
    anchor, and per anchor (HarfBuzz's normalized coordinates x 16384,
    fontTools' unrounded normalized x 16384). One anchor per job in the
    pool."""
    results = _measure(ttf, workers)
    mismatches = [m for r in results.values() for m in r[0]]
    return mismatches, {a: (r[1], r[2]) for a, r in results.items()}


# --- the note ---------------------------------------------------------------


def _num(x: Fraction) -> str:
    return f"{float(x):.4f}"


def report(ttf: Path, results: dict) -> str:
    """The evidence note from _measure's results."""
    ttfont = TTFont(ttf)
    tags = [a.axisTag for a in ttfont["fvar"].axes]
    mismatches = [m for r in results.values() for m in r[0]]
    lines = [
        f"`{COMMAND} --ttf {shlex.quote(_shown(ttf))}`",
        "",
        "# HarfBuzz against fontTools: advances at the 21 anchors",
        "",
        f"Font: `{ttf.name}`, sha256 `{_sha256(ttf)}`. uharfbuzz {_hb_version()}.",
        "",
        "A mismatch: HarfBuzz's advance (the glyph it shapes for the character, rvrn",
        "applied) is not round(TFM width) of `generate.reference_at` at the anchor.",
        f"Coordinates in F2Dot14 units, axes {', '.join(tags)}: HarfBuzz's (OpenType's",
        "16.16 normalization, `spec_normalized`), and fontTools' normalized value",
        "x 16384 before it rounds to F2Dot14.",
        "",
        "| anchor | HarfBuzz | fontTools x 16384 | coordinates differ | mismatches |",
        "|---|---|---|---|---|",
    ]
    for a in ANCHORS:
        found, hb, ft, _, _ = results[a]
        differ = [t for t, h, f in zip(tags, hb, ft) if h != round(f)]
        lines.append(
            f"| {a} | {', '.join(map(str, hb))} | {', '.join(f'{x:.3f}' for x in ft)} | "
            f"{', '.join(differ) or '-'} | {len(found)} |"
        )
    lines += ["", f"{len(mismatches)} mismatches in all.", ""]
    causes: dict[str, int] = {}
    if mismatches:
        lines += [
            "## The mismatches",
            "",
            "Each from HVAR: the default advance and the delta sum at HarfBuzz's",
            "coordinates and at fontTools' (rounded to F2Dot14). HarfBuzz's arithmetic is",
            "default + roundf(sum), fontTools' otRound(default + sum); both reproduce the",
            "advances measured (checked below). The cause is the one change that turns",
            "fontTools' advance into HarfBuzz's: its coordinates (normalization) or its",
            "rounding (tie).",
            "",
            "| anchor | glyph | shaped | HarfBuzz | fontTools | TFM | default | sum, HarfBuzz coords | sum, fontTools coords | cause |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for m in mismatches:
            e = results[m.anchor][3][m.glyph]
            c = e.cause()
            causes[c] = causes.get(c, 0) + 1
            lines.append(
                f"| {m.anchor} | {m.glyph} | {e.shaped} | {m.harfbuzz} | {m.fonttools} | {m.tfm} | "
                f"{e.default} | {_num(e.sum_hb)} | {_num(e.sum_ft)} | {c} |"
            )
        lines += ["", "By cause: " + ", ".join(f"{k} {v}" for k, v in sorted(causes.items())) + ".", ""]
    checks = [r[4] for r in results.values()]
    total = sum(c.glyphs for c in checks)
    lines += [
        "## The arithmetic, checked on every glyph",
        "",
        f"Over all {total} glyph advances at the 21 anchors, how many each reading",
        "reproduces:",
        "",
        f"- HarfBuzz = default + roundf(delta sum at its coordinates): {sum(c.harfbuzz_model for c in checks)}",
        f"- HarfBuzz = default + each scalar x delta rounded on its own: {sum(c.harfbuzz_per_delta for c in checks)}",
        f"- fontTools = otRound(default + delta sum at its coordinates): {sum(c.fonttools_model for c in checks)}",
        f"- fontTools = round(TFM width): {sum(c.fonttools_tfm for c in checks)}",
        "",
        "Delta sums exactly on a negative half (a tie: roundf and otRound a unit",
        f"apart), and within {float(NEAR_HALF):g} units of a half (where a unit of coordinate can",
        "move the rounding), at either coordinates:",
        "",
        "| anchor | ties | sums near a half | the nearest |",
        "|---|---|---|---|",
    ]
    for c in checks:
        names = {n for n, _ in c.near_halves}
        best = min(c.near_halves, key=lambda ns: _half(Fraction(ns[1])), default=None)
        lines.append(
            f"| {c.anchor} | {', '.join(c.negative_halves) or '-'} | {len(names)} | "
            f"{f'{best[0]} {best[1]:.4f}' if best else '-'} |"
        )
    ties = sum(len(c.negative_halves) for c in checks)
    norm = causes.get("normalization", 0) + causes.get("normalization or tie", 0)
    tie = causes.get("tie", 0) + causes.get("normalization or tie", 0)
    lines += [
        "",
        "## The options",
        "",
        f"- (a) Keep fontTools' arithmetic: a browser is a unit off on the {len(mismatches)} "
        "advances above, and on any kern built the same way that falls the same way.",
        "- (b) Compute every delta at OpenType's normalized coordinates (`spec_normalized`",
        "  in `quantize.master_scalars`). It fixes the mismatches caused by normalization",
        f"  ({norm} here), not ties ({tie} mismatches here; {ties} delta sums on a negative half",
        "  at the anchors). It changes HVAR and gvar of existing glyphs, which the",
        "  anti-goal forbids. Where a sum straddles the half (cmbx8 above: no whole delta",
        "  rounds to the width at both coordinates), fontTools' instancer would then be",
        "  the one a unit off, so measure.instance and place --strict would have to",
        "  instance at OpenType's coordinates too.",
        "- A tie has no whole delta that both roundings take to the width: where the",
        "  earlier deltas leave a master's base on a half, the sum lands on w - 1/2. Fixing",
        "  one means moving the base off the half (another master or region).",
    ]
    return "\n".join(lines) + "\n"


def _shown(ttf: Path) -> str:
    """`ttf` from the checkout's root (build/... of whichever checkout)."""
    ttf = ttf.resolve()
    try:
        return str(ttf.relative_to(ROOT))
    except ValueError:
        parts = ttf.parts
        return str(Path(*parts[len(parts) - parts[::-1].index("build") - 1 :])) if "build" in parts else str(ttf)


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def _hb_version() -> str:
    import uharfbuzz as hb

    return hb.__version__


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ttf", type=Path, help="the variable font (default: the committed font under build/place)")
    ap.add_argument("--workers", type=int)
    args = ap.parse_args(argv)
    ttf = args.ttf or committed_ttf()
    if ttf is None:
        print("no committed font: python -m tools.space.place --build-only, or pass --ttf", file=sys.stderr)
        return 1
    results = _measure(ttf, args.workers)
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(report(ttf, results))
    n = sum(len(r[0]) for r in results.values())
    print(f"{n} mismatches; wrote {EVIDENCE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
