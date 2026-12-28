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
- Reproducible: head.created is SOURCE_DATE_EPOCH if set, else FIXED_EPOCH,
  and head.modified the same, so equal sources give equal bytes.
- A shipping build needs a master at every axis end: between the masters
  and the axis' end, varLib's regions fall back to the default (with masters
  at wght 400 and 700 only, wght 800 draws the 400). build_variable warns
  naming each axis end that no master reaches.

    python -m tools.build.variable [--out build/variable] [--anchors cmr10 cmb10 ...]

builds the font from masters at the named anchors (the first cmr10, the
default) and prints the report.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
import warnings
from dataclasses import dataclass
from datetime import datetime, timezone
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
FIXED_EPOCH = 1767225600  # 2026-01-01 00:00:00 UTC, without SOURCE_DATE_EPOCH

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


def head_created() -> str:
    """The UFO's openTypeHeadCreated: SOURCE_DATE_EPOCH if set, else FIXED_EPOCH."""
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", FIXED_EPOCH))
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y/%m/%d %H:%M:%S")


def uncovered_axis_ends(masters: list[Master]) -> list[str]:
    """Each axis end (min, max) no master sits at, as "wght=300 (min)"."""
    out = []
    for t in TAGS:
        for end, value in zip(("min", "max"), AXES[t]):
            if not any(getattr(m.loc, t) == value for m in masters):
                out.append(f"{t}={value + 0:g} ({end})")
    return out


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


def compile_designspace(path: Path, ttf: Path, woff2: Path, upm: int = UPM) -> float:
    """Compile the designspace at `path` (UFOs beside it) to `ttf` and
    `woff2`, with fixed timestamps and the overlap flags. Returns the
    seconds ufo2ft.compileVariableTTF took."""
    import ufo2ft

    doc = DesignSpaceDocument.fromfile(path)
    for s in doc.sources:
        s.font = ufoLib2.Font.open(s.path)
        s.font.info.openTypeHeadCreated = head_created()
    start = time.perf_counter()
    vf = ufo2ft.compileVariableTTF(doc, cubicConversionError=CUBIC_ERROR_UNITS / upm)
    seconds = time.perf_counter() - start
    set_overlap_flags(vf)
    vf.recalcTimestamp = False
    vf["head"].modified = vf["head"].created
    vf.save(ttf)
    vf.flavor = "woff2"
    vf.save(woff2)
    return seconds


def build_variable(
    masters: list[Master],
    out_dir: Path,
    upm: int = UPM,
    plans: dict[str, GlyphPlan] | None = None,
    workers: int | None = None,
    outline_cache: Path | None = None,
) -> BuildReport:
    """Write the masters' UFOs and AlmostModern.designspace to `out_dir`, then
    the variable TTF and WOFF2 (compile_designspace). `plans` defaults to
    font_plan(masters). `outline_cache`: a directory where master_outlines
    keeps outlines by Char, plan and engine code (default: none).

    A shipping build needs masters at the axis ends: past the outermost
    master on an axis the font falls back toward the default. A UserWarning
    names each axis end no master reaches.

    ValueError if masters[0] is not at DEFAULT, two masters share a location,
    a master lies outside AXES, or the masters' glyph sets differ (naming the
    glyph and the location of the master that lacks it)."""
    _check_masters(masters)
    ends = uncovered_axis_ends(masters)
    if ends:
        warnings.warn(
            "no master at " + ", ".join(ends) + ": there the font falls back toward the default",
            UserWarning,
            stacklevel=2,
        )
    check_glyph_sets(masters)
    if plans is None:
        plans = font_plan(masters, workers)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    sources = []
    for m in masters:
        outlines, alternates = master_outlines(m, plans, workers, cache=outline_cache)
        path = out_dir / _ufo_name(m.loc)
        write_ufo(_master_style(m.loc), outlines, path, upm=upm, alternates=alternates)
        sources.append((m, path))
    doc = designspace(sources)
    path = out_dir / f"{FILE_STEM}.designspace"
    doc.write(path)
    ttf = out_dir / f"{VF_NAME}.ttf"
    woff2 = out_dir / f"{VF_NAME}.woff2"
    seconds = compile_designspace(path, ttf, woff2, upm)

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
