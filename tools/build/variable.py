"""The variable font: masters to UFOs, a designspace, and one TTF and WOFF2.

    build_variable(masters, out_dir)

writes one UFO per master (tools.build.ufo.write_ufo, the a's and the 7's
other branch as `a.alt` and `seven.alt`), `AlmostModern.designspace` and
`AlmostModern[wght,wdth,opsz,slnt].ttf` and `.woff2` into `out_dir`.

- Axes: wght, wdth, opsz, slnt, their ranges from tools.space.axes.AXES and
  their defaults from DEFAULT (cmr10's location).
- Rules: one designspace rule per branch glyph, one condition set per box of
  tools.space.branches.switch_rule (ORed), substituting `a` -> `a.alt` and
  `seven` -> `seven.alt`. varLib turns them into GSUB FeatureVariations; with
  `rulesProcessingLast` left off (the default) under the feature `rvrn`.
- Named instances: the 21 anchors, by INSTANCE_NAMES.
- Compile: ufo2ft.compileVariableTTF, which converts every master to
  quadratic together (interpolatable), within CUBIC_ERROR_UNITS.
- Overlaps stay: OVERLAP_SIMPLE (0x40) is set on every simple glyph's first
  flag.

    python -m tools.build.variable [--out build/variable] [--anchors cmr10 cmb10 ...]

builds the font from masters at the named anchors (the first cmr10, the
default) and prints the report.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import ufoLib2
from fontTools.designspaceLib import (
    AxisDescriptor,
    DesignSpaceDocument,
    InstanceDescriptor,
    RuleDescriptor,
    SourceDescriptor,
)
from fontTools.ttLib import TTFont

from tools.build.glyphs import alternate_name
from tools.build.ufo import write_ufo
from tools.check.raster import UPM
from tools.geom.plan import GlyphPlan
from tools.space.axes import ANCHORS, AXES, DEFAULT, Location
from tools.space.branches import BRANCHES, switch_rule
from tools.space.masters import Master, font_plan, master_glyphs, master_outlines

ROOT = Path(__file__).resolve().parents[2]
FAMILY = "Almost Modern"
FILE_STEM = "AlmostModern"
TAGS = ("wght", "wdth", "opsz", "slnt")
AXIS_NAMES = {"wght": "Weight", "wdth": "Width", "opsz": "Optical size", "slnt": "Slant"}
VF_NAME = f"{FILE_STEM}[{','.join(TAGS)}]"
CUBIC_ERROR_UNITS = 1.0  # font units, at any UPM
OVERLAP_SIMPLE = 0x40

_SERIES = {"r": "Regular", "b": "Bold", "bx": "Bold Extended", "sl": "Slanted", "bxsl": "Bold Extended Slanted"}


def _instance_name(font: str) -> str:
    series, size = re.fullmatch(r"cm([a-z]+)(\d+)", font).groups()
    return f"{_SERIES[series]} {size}"


# anchor -> style name, e.g. cmbx12 -> "Bold Extended 12"
INSTANCE_NAMES: dict[str, str] = {font: _instance_name(font) for font in ANCHORS}


@dataclass
class BuildReport:
    ttf: Path
    woff2: Path
    glyphs: int
    glyf: int  # bytes
    gvar: int  # bytes
    woff2_bytes: int
    masters: int
    compile_seconds: float = 0.0  # ufo2ft.compileVariableTTF alone


def location_text(loc: Location) -> str:
    """"wght=700 wdth=100 opsz=10 slnt=0"."""
    return " ".join(f"{t}={getattr(loc, t) + 0:g}" for t in TAGS)


def _anchor_at(loc: Location) -> str | None:
    return next((f for f, a in ANCHORS.items() if a == loc), None)


def _named(loc: Location) -> dict[str, float]:
    return {AXIS_NAMES[t]: getattr(loc, t) for t in TAGS}


def check_glyph_sets(masters: list[Master]) -> None:
    """ValueError naming each glyph that some master has and another lacks,
    with the location of the master that lacks it."""
    names = [set(master_glyphs(m)) for m in masters]
    every = set().union(*names)
    missing = [
        f"{g} missing at {location_text(m.loc)}"
        for m, have in zip(masters, names)
        for g in sorted(every - have)
    ]
    if missing:
        raise ValueError("masters have different glyphs: " + "; ".join(missing))


def designspace_rules() -> list[RuleDescriptor]:
    """One rule per branch glyph: its switch_rule boxes as condition sets
    (ORed), a box's edge at an axis' end written as that end, an axis a box
    spans whole left out."""
    rules = []
    for glyph in BRANCHES:
        sets = []
        for box in switch_rule(glyph):
            conditions = []
            for t in TAGS:
                lo, hi = AXES[t]
                bmin, bmax = max(getattr(box.lo, t), lo), min(getattr(box.hi, t), hi)
                if bmin > bmax:
                    raise ValueError(f"{glyph}: a box outside the {t} axis: {box}")
                if (bmin, bmax) != (lo, hi):
                    conditions.append({"name": AXIS_NAMES[t], "minimum": bmin, "maximum": bmax})
            if not conditions:
                raise ValueError(f"{glyph}: a box spans the whole design space: {box}")
            sets.append(conditions)
        rules.append(
            RuleDescriptor(
                name=f"{glyph} other branch",
                conditionSets=sets,
                subs=[(glyph, alternate_name(glyph))],
            )
        )
    return rules


def _master_style(loc: Location) -> str:
    if loc == DEFAULT:
        return "Regular"
    anchor = _anchor_at(loc)
    return INSTANCE_NAMES[anchor] if anchor else location_text(loc).replace("=", " ")


def _ufo_name(loc: Location) -> str:
    return f"{FILE_STEM}-" + "-".join(f"{t}{getattr(loc, t) + 0:g}" for t in TAGS) + ".ufo"


def _check_masters(masters: list[Master]) -> None:
    if not masters:
        raise ValueError("no masters")
    if masters[0].loc != DEFAULT:
        raise ValueError(f"masters[0] is at {location_text(masters[0].loc)}, not at DEFAULT")
    seen = set()
    for m in masters:
        if m.loc in seen:
            raise ValueError(f"two masters at {location_text(m.loc)}: a location twice")
        seen.add(m.loc)
        for t in TAGS:
            lo, hi = AXES[t]
            if not lo <= getattr(m.loc, t) <= hi:
                raise ValueError(f"master at {location_text(m.loc)}: {t} outside {lo}..{hi}")


def designspace(sources: list[tuple[Master, Path]]) -> DesignSpaceDocument:
    """The designspace over the UFOs at their paths (masters[0] the default)."""
    doc = DesignSpaceDocument()
    for t in TAGS:
        lo, hi = AXES[t]
        doc.addAxis(
            AxisDescriptor(
                tag=t,
                name=AXIS_NAMES[t],
                minimum=lo,
                default=getattr(DEFAULT, t),
                maximum=hi,
                labelNames={"en": AXIS_NAMES[t]},
            )
        )
    for m, path in sources:
        doc.addSource(
            SourceDescriptor(
                name=path.stem,
                filename=path.name,
                path=str(path),
                familyName=FAMILY,
                styleName=_master_style(m.loc),
                designLocation=_named(m.loc),
            )
        )
    doc.rules = designspace_rules()
    for font, loc in ANCHORS.items():
        style = INSTANCE_NAMES[font]
        doc.addInstance(
            InstanceDescriptor(
                familyName=FAMILY,
                styleName=style,
                postScriptFontName=f"{FILE_STEM}-{style.replace(' ', '')}",
                designLocation=_named(loc),
            )
        )
    return doc


def set_overlap_flags(font: TTFont) -> None:
    """OVERLAP_SIMPLE on the first flag of every simple glyph with contours."""
    glyf = font["glyf"]
    for name in font.getGlyphOrder():
        g = glyf[name]
        if g.numberOfContours > 0:
            g.flags[0] |= OVERLAP_SIMPLE


def build_variable(
    masters: list[Master],
    out_dir: Path,
    upm: int = UPM,
    plans: dict[str, GlyphPlan] | None = None,
    workers: int | None = None,
) -> BuildReport:
    """Write the masters' UFOs and AlmostModern.designspace to `out_dir`, then
    the variable TTF and WOFF2. `plans` defaults to font_plan(masters).

    ValueError if masters[0] is not at DEFAULT, two masters share a location,
    a master lies outside AXES, or the masters' glyph sets differ (naming the
    glyph and the location of the master that lacks it)."""
    import ufo2ft

    _check_masters(masters)
    check_glyph_sets(masters)
    if plans is None:
        plans = font_plan(masters, workers)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    sources = []
    for m in masters:
        outlines, alternates = master_outlines(m, plans, workers)
        path = out_dir / _ufo_name(m.loc)
        write_ufo(_master_style(m.loc), outlines, path, upm=upm, alternates=alternates)
        sources.append((m, path))
    doc = designspace(sources)
    doc.write(out_dir / f"{FILE_STEM}.designspace")
    for s in doc.sources:
        s.font = ufoLib2.Font.open(s.path)

    start = time.perf_counter()
    vf = ufo2ft.compileVariableTTF(doc, cubicConversionError=CUBIC_ERROR_UNITS / upm)
    seconds = time.perf_counter() - start
    set_overlap_flags(vf)

    ttf = out_dir / f"{VF_NAME}.ttf"
    woff2 = out_dir / f"{VF_NAME}.woff2"
    vf.save(ttf)
    vf.flavor = "woff2"
    vf.save(woff2)

    f = TTFont(ttf)
    return BuildReport(
        ttf=ttf,
        woff2=woff2,
        glyphs=len(f.getGlyphOrder()),
        glyf=len(f.getTableData("glyf")),
        gvar=len(f.getTableData("gvar")),
        woff2_bytes=woff2.stat().st_size,
        masters=len(masters),
        compile_seconds=seconds,
    )


def main(argv: list[str] | None = None) -> int:
    from tools.space.masters import masters_at

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=ROOT / "build" / "variable")
    ap.add_argument("--anchors", nargs="+", default=["cmr10", "cmb10"])
    args = ap.parse_args(argv)
    masters = masters_at([ANCHORS[a] for a in args.anchors])
    rep = build_variable(masters, args.out)
    print(
        f"{rep.ttf}\n{rep.woff2}\n"
        f"masters {rep.masters}  glyphs {rep.glyphs}  glyf {rep.glyf} B  gvar {rep.gvar} B  "
        f"woff2 {rep.woff2_bytes} B ({rep.woff2_bytes / rep.glyphs:.0f} B/glyph)  "
        f"compile {rep.compile_seconds:.1f} s"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
