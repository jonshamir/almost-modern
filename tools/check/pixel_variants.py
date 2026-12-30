"""What removing the pixel constants would do (notes/phase2-pixel-constants.md).

Builds patched copies of Knuth's sources in which every literal pixel
constant the audit marks "scale" (notes/phase1-floor-ceiling.md §2) is
multiplied by a factor F, and every floor or ceiling it marks "drop" is
removed. Two variants:

    zero   F = 0: the constant is gone (the ideal shape)
    scale  F = one reference pixel in MetaPost pixels, so the constant is
           one pixel of METAFONT at 2000 px/em (1 font unit)

"keep" rows are left alone. `change_width` becomes a no-op in both.

    python -m tools.check.pixel_variants cmr5 cmr10   # table + figures

Writes notes/evidence/pixel-constants/<font>.md and PNG figures there.
"""

from __future__ import annotations

import argparse
import pickle
import shutil
import tempfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tools.check.compare import (
    LOOSE_RES,
    TIGHT_RES,
    _cover_box,
    boundary_distance,
    check_glyph,
    reference_gf,
)
from tools.check.make_reference import KNUTH, ROOT
from tools.check.raster import UPM, winding
from tools.geom.engine import build_outline
from tools.mfrun.run import run_mp
from tools.mfrun.spy import parse_spy

EVIDENCE = ROOT / "notes" / "evidence" / "pixel-constants"

# (file, line, old, new): "F" in new stands for the factor. A row whose new
# text has no F is the same in both variants (a dropped floor or ceiling).
PATCHES: list[tuple[str, int, str, str]] = [
    # §1 floor/ceiling sites marked "drop"
    ("cmbase.mf", 303, "spread:=2ceiling(spread#*hppp/2)+eps;", "spread:=spread#*hppp+eps;"),
    ("cmbase.mf", 502, "w:=w+1; r:=r+1;", ""),
    ("cmbase.mf", 503, "w:=w-1; r:=r-1;", ""),
    ("cmbase.mf", 533, "ceiling(rule_thickness#*hppp)", "(rule_thickness#*hppp)"),
    ("romanu.mf", 612, "=floor(x4l", "=(x4l"),
    ("romanl.mf", 331, "floor .75u", ".75u"),
    ("romanl.mf", 683, "=floor(x4l", "=(x4l"),
    ("romspl.mf", 34, "floor .75u", ".75u"),
    ("punct.mf", 74, "floor(if monospace", "(if monospace"),
    ("punct.mf", 256, "ceiling(w-.4u)+eps", "(w-.4u)+eps"),
    ("punct.mf", 275, "floor .4u-eps", ".4u-eps"),
    # §2 literal constants marked "scale"
    ("cmbase.mf", 522, "if $<3: $:=3;", "if $<3*F: $:=3*F;"),
    ("romanu.mf", 47, "middle_weight=.6vair+.5;", "middle_weight=.6vair+.5*F;"),
    ("romanu.mf", 174, "x_height]+1)", "x_height]+1*F)"),
    ("romanu.mf", 510, "2/3h+1;", "2/3h+1*F;"),
    ("romanu.mf", 510, "1/3h-1;", "1/3h-1*F;"),
    ("romanl.mf", 20, "+2vair+2,", "+2vair+2*F,"),
    ("romanl.mf", 94, "+2vair'+2,", "+2vair'+2*F,"),
    ("romspl.mf", 113, "+2vair+2,", "+2vair+2*F,"),
    ("romanl.mf", 97, ".5bar_height-.9)", ".5bar_height-.9*F)"),
    ("romanl.mf", 158, ".5bar_height-.9)", ".5bar_height-.9*F)"),
    ("romspl.mf", 96, ".5bar_height-.9)", ".5bar_height-.9*F)"),
    ("romspl.mf", 150, ".5bar_height-.9)", ".5bar_height-.9*F)"),
    ("romanl.mf", 183, "hround(w-.75u+.5)", "hround(w-.75u+.5*F)"),
    ("romlig.mf", 24, "hround(w-.75u+.5)", "hround(w-.75u+.5*F)"),
    ("romanl.mf", 187, ".5u-1;", ".5u-1*F;"),
    *[("romlig.mf", n, ".5u-1;", ".5u-1*F;") for n in (32, 63, 89, 123, 157)],
    ("romanl.mf", 226, "-d-oo-1;", "-d-oo-1*F;"),
    ("romanl.mf", 306, "h+1;", "h+1*F;"),
    ("romanl.mf", 325, "h+1;", "h+1*F;"),
    ("romanl.mf", 519, "hround(w-.5u+.5)", "hround(w-.5u+.5*F)"),
    ("romspl.mf", 66, "stem_edge+.5u+1)", "stem_edge+.5u+1*F)"),
    ("greeku.mf", 59, "hround(x2l+u)+1;", "hround(x2l+u)+1*F;"),
    ("romand.mf", 121, "h-light_stem]+1", "h-light_stem]+1*F"),
    ("romanp.mf", 91, "bot y6=1+", "bot y6=1*F+"),
    ("romanp.mf", 112, "h-x_height]-1;", "h-x_height]-1*F;"),
    ("punct.mf", 20, "x_height]+1;", "x_height]+1*F;"),
    ("punct.mf", 36, "h-x_height]-1;", "h-x_height]-1*F;"),
    *[("punct.mf", n, a, b) for n in (58, 59, 60, 61)
      for a, b in (("+.5)", "+.5*F)"), ("-.5)", "-.5*F)"))],
    ("punct.mf", 226, "y8]-.5)", "y8]-.5*F)"),
    ("punct.mf", 252, ")-1-eps;", ")-1*F-eps;"),
    ("punct.mf", 271, ")+1+eps;", ")+1*F+eps;"),
    ("accent.mf", 88, "u+.5)", "u+.5*F)"),
    ("accent.mf", 88, "/6+.5)", "/6+.5*F)"),
    ("accent.mf", 154, "h+1;", "h+1*F;"),
    ("accent.mf", 209, "h+1;", "h+1*F;"),
]  # fmt: skip

VARIANTS = ("base", "zero", "scale")


def apply_patches(
    lines_by_file: dict[str, list[str]], factor: float, patches=PATCHES
) -> dict[str, list[str]]:
    """Apply `patches` at `factor` in place to the files' lines (Knuth's
    lines, keyed by file name; a file not yet present is read from KNUTH)."""
    for name, line, old, new in patches:
        lines = lines_by_file.setdefault(
            name, (KNUTH / name).read_text(encoding="latin-1").split("\n")
        )
        text = lines[line - 1]
        if old not in text:
            raise ValueError(f"{name}:{line}: {old!r} not in {text!r}")
        lines[line - 1] = text.replace(old, new.replace("F", f"{factor:.6f}"), 1)
    return lines_by_file


def make_sources(dest: Path, factor: float, patches=PATCHES) -> Path:
    """A copy of Knuth's sources at `dest` with `patches` applied at `factor`."""
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(KNUTH, dest)
    files = apply_patches({}, factor, patches)
    for name, lines in files.items():
        (dest / name).write_text("\n".join(lines), encoding="latin-1")
    return dest


@dataclass
class Row:
    code: int
    name: str
    ref: dict[str, float]  # variant -> logged paint vs METAFONT (units)
    shift: float  # base outline vs zero outline (units)
    zero_scale: float  # zero outline vs scale outline (units)
    zero_ok: bool  # the zero outline passes check_glyph with no exception


def outline_distance(a, b, res: float = TIGHT_RES) -> float:
    pa, pb = a.polygons(), b.polygons()
    box = _cover_box(_cover_box((0, 0, 1, 1), pa, res), pb, res)
    return boundary_distance(
        winding(pa, res, box) != 0, winding(pb, res, box) != 0, res
    )


def _run(font: str, outdir: Path, knuth: Path | None = None) -> dict:
    spy = outdir / f"{font}.spy"
    if not spy.exists():  # a kept run is reused
        res = run_mp(font, outdir, knuth=knuth)
        if res.errors:
            raise RuntimeError(f"{font} {outdir.name}: {res.errors[:3]}")
    return {c.code: c for c in parse_spy(spy.read_text())}


def study(font: str, tmp: Path):
    base = _run(font, tmp / "base")
    factor = next(iter(base.values())).px_per_em / UPM
    chars = {"base": base}
    for v, f in (("zero", 0.0), ("scale", factor)):
        src = tmp / f"knuth-{v}"
        if not (tmp / v / f"{font}.spy").exists():
            make_sources(src, f)
        chars[v] = _run(font, tmp / v, knuth=src)
    gf = reference_gf(font, tmp / "gf")
    outs = {v: {k: build_outline(c) for k, c in cs.items()} for v, cs in chars.items()}
    rows = []
    for code, ch in sorted(base.items()):
        g = gf.chars.get(code)
        shift = outline_distance(outs["base"][code], outs["zero"][code])
        zs = outline_distance(outs["zero"][code], outs["scale"][code])
        # an unmoved glyph has the base check's result in every variant
        moved = VARIANTS if max(shift, zs) > 0 else ("base",)
        checks = {v: check_glyph(chars[v][code], outs[v][code], g) for v in moved}
        ref = {v: checks.get(v, checks["base"]).ref_loose for v in VARIANTS}
        rows.append(Row(code, ch.name, ref, shift, zs, checks.get("zero", checks["base"]).ok))
    return factor, chars, outs, gf, rows


def report(font: str, factor: float, rows: list[Row]) -> str:
    moved = [r for r in rows if r.shift > 0.5]
    over = lambda v: [r for r in rows if r.ref[v] > 6.0]  # noqa: E731
    out = [
        f"# {font}: removing the pixel constants",
        "",
        "Generated by `python -m tools.check.pixel_variants "
        f"{font}`. One MetaPost pixel is {1 / factor:.2f} units; "
        f"scale multiplies each constant by {factor:.4f}.",
        "",
        f"- Glyphs: {len(rows)}. Outlines that move by more than 0.5 units "
        f"when the constants are removed: {len(moved)}.",
        f"- Glyphs further than 6 units from METAFONT (the loose tolerance): "
        f"base {len(over('base'))}, zero {len(over('zero'))}, "
        f"scale {len(over('scale'))}.",
        f"- Glyphs that pass every check with no exception, zero variant: "
        f"{sum(r.zero_ok for r in rows)} of {len(rows)}.",
        "",
        "Columns: distance from METAFONT's bitmap at 2000 px/em for each "
        "variant; how far the outline moves from base to zero; how far zero "
        "and scale are apart. All in font units (UPM 2000).",
        "",
        "| code | glyph | base vs MF | zero vs MF | scale vs MF | base→zero | zero↔scale |",
        "|---:|---|---:|---:|---:|---:|---:|",
    ]
    for r in sorted(moved, key=lambda r: -r.shift):
        out.append(
            f"| {r.code} | {r.name} | {r.ref['base']:.2f} | {r.ref['zero']:.2f} "
            f"| {r.ref['scale']:.2f} | {r.shift:.2f} | {r.zero_scale:.2f} |"
        )
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("fonts", nargs="+")
    ap.add_argument("--keep", type=Path, help="keep the runs in this directory")
    args = ap.parse_args(argv)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    keep = args.keep or Path(tempfile.mkdtemp())
    with ProcessPoolExecutor() as pool:
        for path in pool.map(_one, args.fonts, [keep] * len(args.fonts)):
            print(f"wrote {path}")
    return 0


def _one(font: str, keep: Path) -> Path:
    factor, chars, outs, gf, rows = study(font, keep / font)
    (EVIDENCE / f"{font}.md").write_text(report(font, factor, rows))
    with open(keep / font / "study.pkl", "wb") as fh:
        pickle.dump((factor, chars, outs, gf, rows), fh)
    return EVIDENCE / f"{font}.md"


if __name__ == "__main__":
    raise SystemExit(main())
