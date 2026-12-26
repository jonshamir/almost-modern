"""Phase 1's check: the outline engine at cmr10, cmb10, cmr5 and cmr17.

Each font runs under MetaPost through the zero overlay (sources/overlay/:
Knuth's parameters, the pixel constants at 0, Ruling 26). Every character goes
into a UFO, gets every check of tools.check.compare against METAFONT running
the shipped design (Knuth's sources with the registered bulb deviations,
notes/deviations.md; tools.space.generate.reference_of, cached), and has its
structure compared with cmr10's. There is no
scope and there are no exceptions.

    python -m tools.check.phase1                    # four-font check and report
    python -m tools.check.phase1 --sweep            # also choose k and m
    python -m tools.check.phase1 --out notes/phase1-data.md --ufo-dir build/phase1

It exits 1 if a glyph is not ok or cannot be built, if METAFONT has a code
the MetaPost run lacks, if a glyph's advance does not round to its TFM width,
if a structure or direction flip remains (other than ALLOWED_FLIPS), or, with
--sweep, if no (k, m) meets TIGHT_UNITS.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import statistics
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from tools.build.ufo import write_ufo
from tools.check.compare import (
    LOOSE_UNITS,
    TIGHT_UNITS,
    GlyphCheck,
    check_glyph,
    reference_gap_spot,
    tight_distance,
)
from tools.check.gf import GFChar, GFFont
from tools.check.make_reference import ROOT
from tools.check.raster import winding
from tools.geom.bezier import TINY, flatten
from tools.geom.engine import EngineConfig, build_outline
from tools.geom.outline import Outline
from tools.mfrun.run import run_mp
from tools.mfrun.spy import Char, parse_spy
from tools.space.generate import reference_of
from tools.space.params import driver_text, read_params

FONTS = ["cmr10", "cmb10", "cmr5", "cmr17"]
# cmb10's a takes another branch (a hook, 10 knots instead of 7); its second
# construction arrives in Phase 2. cmb10's fl and ffl: a knot snap at a cut
# crossing (notes/phase1-carryover.md §4; the erase that cuts the f ends just
# before knot 0, leaving a join cmr10 lacks), to be made compatible by the
# Phase 2 structure plan. ALLOWED_FLIPS is deleted once masters are planned.
ALLOWED_FLIPS = {
    ("cmb10", "The letter a"),
    ("cmb10", "The ligature fl"),
    ("cmb10", "The ligature ffl"),
}
BASE_FONT = "cmr10"

SWEEP_FONTS = FONTS  # Ruling 21
SWEEP_KS = [1, 2, 3, 4]
SWEEP_MS = [1, 2, 3]

# Task 5 added no remedy for concave corners (joins at a concave knot run
# backwards, inside the shape), so none is ever applied
CONCAVE_REMEDIES = 0

OVERLAP_RES = 1.0  # pixels per unit for the overlapping-contour count


@dataclass
class OutlineStats:
    points: int  # on- and off-curve points, as written to the UFO
    zero_length: int  # cubics with all four points within TINY of each other
    overlapping_contours: int  # pieces whose ink overlaps another piece's


@dataclass
class FontReport:
    font: str
    checks: dict[str, GlyphCheck]  # by cmchar name, every character
    # by cmchar name: (Outline.signature(), each piece's contours' reversed flags)
    signatures: dict[str, tuple]
    zero_length: int
    overlapping_contours: int
    ufo: Path
    points: int = 0  # every glyph built
    glyphs: int = 0  # written to the UFO
    points_all: int = 0  # every glyph in the UFO
    errors: dict[str, str] = field(default_factory=dict)  # build failures, by name
    # by name: Outline.crossing_strokes where there are any
    crossing: dict[str, list] = field(default_factory=dict)
    # by name, where ref_loose > LOOSE_UNITS: reference_gap_spot()
    gap_spots: dict[str, tuple] = field(default_factory=dict)
    codes: dict[str, int] = field(default_factory=dict)  # by name
    # every glyph in the UFO, by name: (advance, METAFONT's TFM width), units
    widths: dict[str, tuple[float, float]] = field(default_factory=dict)
    stats: dict[str, OutlineStats] = field(default_factory=dict)  # by name
    # codes METAFONT's bitmaps have and the MetaPost run did not log
    missing: list[int] = field(default_factory=list)


def outline_stats(out: Outline) -> OutlineStats:
    """Point, zero-length cubic and overlapping-piece counts of one outline.

    Two pieces overlap if some pixel centre at OVERLAP_RES is inked by both
    (non-zero winding of each piece's own contours); pieces that only touch
    do not. Every contour of an overlapping piece counts.
    """
    segs = [c.segs() for p in out.pieces for c in p.contours]
    points = 3 * sum(len(s) for s in segs)
    zero = sum(
        int((np.hypot(*(s - s[:, :1]).transpose(2, 0, 1)).max(axis=1) <= TINY).sum())
        for s in segs
    )
    overlapping = 0
    if len(out.pieces) > 1:
        flat = [[flatten(c.segs()) for c in p.contours] for p in out.pieces]
        pts = np.vstack([q for piece in flat for q in piece]) * OVERLAP_RES
        lo = np.floor(pts.min(axis=0)).astype(int) - 2
        hi = np.ceil(pts.max(axis=0)).astype(int) + 2
        box = (int(lo[0]), int(lo[1]), int(hi[0]), int(hi[1]))
        inks = [winding(piece, OVERLAP_RES, box) != 0 for piece in flat]
        total = np.sum(inks, axis=0)
        for piece, ink in zip(out.pieces, inks):
            if (ink & (total > 1)).any():
                overlapping += len(piece.contours)
    return OutlineStats(points, zero, overlapping)


def metrics_mismatches(rep: FontReport) -> list[tuple[str, int, int]]:
    """(name, advance, TFM width), both rounded to whole units, for every
    glyph whose advance does not round to its TFM width (spec §4)."""
    return [
        (name, round(advance), round(width))
        for name, (advance, width) in sorted(rep.widths.items())
        if not (np.isfinite(width) and round(advance) == round(width))
    ]


def signature_hash(signature: tuple) -> str:
    """8 hex digits of a stored signature (FontReport.signatures: structure,
    with each element's src, and direction): equal hashes in two fonts mean
    no flip between them."""
    text = json.dumps(signature, default=lambda v: v.item())  # numpy scalars
    return hashlib.sha1(text.encode()).hexdigest()[:8]


def _signature(out: Outline) -> tuple:
    return (
        out.signature(),
        tuple(tuple(c.reversed for c in p.contours) for p in out.pieces),
    )


def flip_kinds(reports: list[FontReport]) -> dict[tuple[str, str], str]:
    """(font, name) -> "structure" or "direction", for every flip against cmr10.

    Every name present in both fonts counts; ALLOWED_FLIPS never do. A
    structure flip changes Outline.signature(), which includes the source
    segment or knot each element follows (Element.src); a direction
    flip keeps it but turns some contour round relative to cmr10's.
    """
    base = next((r for r in reports if r.font == BASE_FONT), reports[0])
    flips: dict[tuple[str, str], str] = {}
    for r in reports:
        if r is base:
            continue
        for name in sorted(r.signatures.keys() & base.signatures.keys()):
            if (r.font, name) in ALLOWED_FLIPS:
                continue
            ours, theirs = r.signatures[name], base.signatures[name]
            if ours[0] != theirs[0]:
                flips[(r.font, name)] = "structure"
            elif ours != theirs:
                flips[(r.font, name)] = "direction"
    return flips


def signature_flips(reports: list[FontReport]) -> list[tuple[str, str]]:
    """(font, name) pairs whose structure or direction differs from cmr10's."""
    return list(flip_kinds(reports))


def load_chars(font: str, tmp: Path) -> list[Char]:
    """`font`'s characters, run under MetaPost through the zero overlay:
    the overlay driver of Knuth's parameters (read_params), written as
    alm<font without cm>.mf so that no Knuth name is shadowed."""
    outdir = tmp / f"mp-{font}"
    outdir.mkdir(parents=True, exist_ok=True)
    job = "alm" + font.removeprefix("cm")
    text = driver_text(read_params(font), "overlay")
    (outdir / f"{job}.mf").write_text(text, encoding="latin-1")
    res = run_mp(job, outdir, search=[outdir])
    if res.errors:
        raise RuntimeError(f"{font}: MetaPost errors: {res.errors[:3]}")
    return parse_spy(res.spy.read_text())


def shipped_reference(font: str) -> tuple[GFFont, dict[int, float]]:
    """METAFONT's bitmaps (2000 px/em) and TFM widths (units) of `font`:
    Knuth's driver parameters and sources, with the overlay's bulb redefined
    after cmbase loads (the registered deviations, notes/deviations.md)."""
    return reference_of(read_params(font), label=font)


def _workers() -> int:
    return os.cpu_count() or 1


def _glyph_job(
    args: tuple[Char, GFChar | None, EngineConfig],
) -> tuple[Outline | None, GlyphCheck, OutlineStats | None, str, tuple | None]:
    ch, gf, cfg = args
    try:
        out = build_outline(ch, cfg)
    except Exception as e:  # noqa: BLE001 — reported per glyph, and fails it
        nan = float("nan")
        check = GlyphCheck(ch.name, float("inf"), nan, nan, False, False, [], [], False)
        return None, check, None, f"{type(e).__name__}: {e}", None
    check = check_glyph(ch, out, gf)
    spot = None
    if gf is not None and not check.ref_loose <= LOOSE_UNITS:
        spot = reference_gap_spot(ch, out, gf)
    return out, check, outline_stats(out), "", spot


def check_font(
    font: str,
    cfg: EngineConfig,
    tmp: Path,
    out_dir: Path,
    pool: ProcessPoolExecutor | None = None,
) -> FontReport:
    """Build every character of `font` (through the overlay), write
    `out_dir/<font>.ufo`, and check every one against both references:
    MetaPost's paint and METAFONT's bitmaps of the shipped design."""
    chars = load_chars(font, tmp)
    gf, tfm = shipped_reference(font)
    jobs = [(ch, gf.chars.get(ch.code), cfg) for ch in chars]
    if pool is None:
        with ProcessPoolExecutor(_workers()) as own:
            results = list(own.map(_glyph_job, jobs))
    else:
        results = list(pool.map(_glyph_job, jobs))
    outlines, checks, signatures, errors = [], {}, {}, {}
    zero = overlapping = points = 0
    crossing, spots, codes, widths, per_glyph = {}, {}, {}, {}, {}
    for ch, (out, check, stats, error, spot) in zip(chars, results):
        if error:
            errors[ch.name] = error
        if spot is not None:
            spots[ch.name] = spot
        if out is not None:
            outlines.append(out)
            widths[ch.name] = (out.advance, tfm.get(ch.code, float("nan")))
            signatures[ch.name] = _signature(out)
            if out.crossing_strokes:
                crossing[ch.name] = out.crossing_strokes
        checks[ch.name] = check
        codes[ch.name] = ch.code
        if stats is not None:
            per_glyph[ch.name] = stats
            zero += stats.zero_length
            overlapping += stats.overlapping_contours
            points += stats.points
    out_dir.mkdir(parents=True, exist_ok=True)
    ufo = out_dir / f"{font}.ufo"
    write_ufo(font, outlines, ufo)
    points_all = sum(
        3 * len(c.segs()) for o in outlines for p in o.pieces for c in p.contours
    )
    return FontReport(
        font,
        checks,
        signatures,
        zero,
        overlapping,
        ufo,
        points=points,
        glyphs=len(outlines),
        points_all=points_all,
        errors=errors,
        crossing=crossing,
        gap_spots=spots,
        codes=codes,
        widths=widths,
        stats=per_glyph,
        missing=sorted(gf.chars.keys() - {ch.code for ch in chars}),
    )


def _sweep_job(args: tuple[str, Char, EngineConfig]) -> tuple[float, int]:
    font, ch, cfg = args
    try:
        out = build_outline(ch, cfg)
    except Exception:  # noqa: BLE001 — a glyph that cannot be built fails
        return float("inf"), 0
    points = 3 * sum(len(c.segs()) for p in out.pieces for c in p.contours)
    return tight_distance(ch, out), points


def sweep_table(
    fonts: list[str],
    ks: list[int],
    ms: list[int],
    tmp: Path,
    pool: ProcessPoolExecutor | None = None,
) -> dict[tuple[int, int], dict[tuple[str, str], tuple[float, int]]]:
    """(k, m) -> (font, name) -> (tight distance, points), every glyph.

    Only the tight reference is used: no GF, no UFO.
    """
    chars = {font: load_chars(font, tmp) for font in fonts}
    keys, jobs = [], []
    for k in ks:
        for m in ms:
            cfg = EngineConfig(k=k, m=m)
            for font in fonts:
                for ch in chars[font]:
                    keys.append((k, m, font, ch.name))
                    jobs.append((font, ch, cfg))
    if pool is None:
        with ProcessPoolExecutor(_workers()) as own:
            results = list(own.map(_sweep_job, jobs, chunksize=4))
    else:
        results = list(pool.map(_sweep_job, jobs, chunksize=4))
    table: dict[tuple[int, int], dict[tuple[str, str], tuple[float, int]]] = {}
    for (k, m, font, name), result in zip(keys, results):
        table.setdefault((k, m), {})[(font, name)] = result
    return table


def sweep_rows(
    table: dict[tuple[int, int], dict[tuple[str, str], tuple[float, int]]],
) -> list[tuple[int, int, float, int]]:
    return [
        (k, m, max(t for t, _ in glyphs.values()), sum(p for _, p in glyphs.values()))
        for (k, m), glyphs in sorted(table.items())
    ]


def sweep(
    fonts: list[str], ks: list[int], ms: list[int], tmp: Path
) -> list[tuple[int, int, float, int]]:
    """(k, m, worst tight distance, total point count), by (k, m)."""
    return sweep_rows(sweep_table(fonts, ks, ms, tmp))


def choose_defaults(rows: list[tuple[int, int, float, int]]) -> tuple[int, int] | None:
    """The (k, m) with the fewest points whose worst tight distance meets
    TIGHT_UNITS; None if none does."""
    meeting = [r for r in rows if r[2] <= TIGHT_UNITS]
    if not meeting:
        return None
    k, m, _, _ = min(meeting, key=lambda r: (r[3], r[2], r[0], r[1]))
    return k, m


# -- report -------------------------------------------------------------------


def _why(c: GlyphCheck, error: str = "") -> str:
    if error:
        return f"build failed: {error}"
    reasons = []
    if not c.tight <= TIGHT_UNITS:
        reasons.append(f"tight {c.tight:.2f}")
    if not c.loose_ok:
        reasons.append(f"loose {c.loose:.2f} (ref_loose {c.ref_loose:.2f})")
    if not c.topo_ok:
        reasons.append("topology")
    if c.vanished:
        reasons.append(f"vanished {c.vanished}")
    if c.unresolved:
        reasons.append(f"unresolved {c.unresolved}")
    return "; ".join(reasons) or "build failed"


def _loose_only(c: GlyphCheck) -> bool:
    """Failing on the loose distance alone, the outline exactly as far from
    METAFONT's bitmap as the logged paint: a reference gap
    (notes/phase1-floor-ceiling.md §4)."""
    return (
        not c.ok
        and not c.loose_ok
        and bool(np.isfinite(c.loose))
        and c.loose == c.ref_loose
        and c.tight <= TIGHT_UNITS
        and c.topo_ok
        and not c.vanished
        and not c.unresolved
    )


def _stat(values: list[float], f) -> str:
    finite = [v for v in values if np.isfinite(v)]
    return f"{f(finite):.2f}" if finite else "–"


def _worst(checks: dict[str, GlyphCheck], attr: str) -> str:
    vals = [(getattr(c, attr), n) for n, c in checks.items()]
    vals = [(v, n) for v, n in vals if not np.isnan(v)]
    if not vals:
        return "–"
    v, n = max(vals)
    return f"{v:.2f} ({n})"


def sweep_markdown(
    rows: list[tuple[int, int, float, int]],
    chosen: tuple[int, int] | None,
    failures: dict[tuple[int, int], list[tuple[str, str, float]]] | None = None,
) -> str:
    """The sweep section: the table, and the chosen (k, m) or why none."""
    lines = [
        "## Segment-count sweep",
        "",
        "Tight distance only, over every glyph of "
        + ", ".join(SWEEP_FONTS)
        + "; points are the on- and off-curve points of those glyphs, all "
        "fonts together. Written by `--sweep` to notes/phase1-sweep.md; a run "
        "without it repeats that record.",
        "",
        "| k | m | worst tight | points | over tight |",
        "|---|---|---|---|---|",
    ]
    for k, m, worst, points in rows:
        over = (failures or {}).get((k, m), [])
        over_text = ", ".join(f"{f} {n} {d:.2f}" for f, n, d in over) or "–"
        mark = " **(chosen)**" if chosen == (k, m) else ""
        lines.append(f"| {k} | {m}{mark} | {worst:.2f} | {points} | {over_text} |")
    lines.append("")
    if chosen is None:
        lines.append(
            f"No (k, m) meets the tight tolerance ({TIGHT_UNITS} units) for "
            "every glyph; the defaults are unchanged and the "
            "tolerance is the maintainer's call (spec §4)."
        )
    else:
        lines.append(
            f"Chosen: k = {chosen[0]}, m = {chosen[1]}, the fewest points that "
            f"meet {TIGHT_UNITS} units."
        )
    return "\n".join(lines) + "\n"


def sweep_chosen(text: str) -> tuple[int, int] | None:
    """The (k, m) a sweep section chose, None if it chose none."""
    found = re.search(r"^Chosen: k = (\d+), m = (\d+)", text, re.M)
    return (int(found[1]), int(found[2])) if found else None


def report_markdown(
    reports: list[FontReport],
    sweep_rows: list[tuple[int, int, float, int]] | None = None,
    chosen: tuple[int, int] | None = None,
    sweep_failures: dict[tuple[int, int], list[tuple[str, str, float]]] | None = None,
    cfg: EngineConfig | None = None,
    sweep_text: str | None = None,
) -> str:
    """The report. The sweep comes from `sweep_rows` (and `chosen`,
    `sweep_failures`), else from `sweep_text`, a recorded sweep section."""
    cfg = cfg or EngineConfig()
    kinds = flip_kinds(reports) if reports else {}
    lines = [
        "# Phase 1 data: the outline engine at four fonts",
        "",
        "Generated by `python -m tools.check.phase1`; do not edit by hand.",
        "",
        f"Engine: k = {cfg.k}, m = {cfg.m}, n_cut = {cfg.n_cut}, "
        f"n_dish = {cfg.n_dish}. Tolerances: tight {TIGHT_UNITS} units, "
        f"loose {LOOSE_UNITS} units (UPM 2000). Every glyph, run through the "
        "zero overlay (sources/overlay/, Ruling 26), against METAFONT running the "
        "shipped design (Knuth's sources plus the registered bulb deviations, "
        "notes/deviations.md); no exceptions.",
        "",
    ]
    if sweep_rows is not None:
        sweep_text = sweep_markdown(sweep_rows, chosen, sweep_failures)
    if sweep_text is None:
        lines += [
            "## Segment-count sweep",
            "",
            "No sweep record: run `python -m tools.check.phase1 --sweep`.",
            "",
        ]
    else:
        lines += [sweep_text.rstrip("\n"), ""]
        recorded = sweep_chosen(sweep_text)
        if recorded != (cfg.k, cfg.m):
            lines += [
                f"**The sweep record's choice {recorded} does not match the "
                f"engine's defaults (k = {cfg.k}, m = {cfg.m}).** Rerun with --sweep.",
                "",
            ]
    if reports:
        lines += [
            "## Per font",
            "",
            "| font | ok | worst tight | median tight | worst loose | median loose "
            "| zero-length cubics | overlapping contours | concave remedies "
            "| points (checked) | glyphs / points (UFO) |",
            "|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for r in reports:
            ok = sum(c.ok for c in r.checks.values())
            tights = [c.tight for c in r.checks.values()]
            looses = [c.loose for c in r.checks.values()]
            lines.append(
                f"| {r.font} | {ok}/{len(r.checks)} | {_worst(r.checks, 'tight')} "
                f"| {_stat(tights, statistics.median)} | {_worst(r.checks, 'loose')} "
                f"| {_stat(looses, statistics.median)} | {r.zero_length} "
                f"| {r.overlapping_contours} | {CONCAVE_REMEDIES} | {r.points} "
                f"| {r.glyphs} / {r.points_all} |"
            )
        failing = [
            (r, n, c) for r in reports for n, c in sorted(r.checks.items()) if not c.ok
        ]
        loose_only = [(r, n, c) for r, n, c in failing if _loose_only(c)]
        lines += ["", "### Failing glyphs: tight, topology, vanished, unresolved", ""]
        lines += [
            f"- {r.font}: Missing from the font: "
            + ", ".join(f"code {code}" for code in r.missing)
            for r in reports
            if r.missing
        ] + [
            f"- {r.font} {n}: {_why(c, r.errors.get(n, ''))}"
            for r, n, c in failing
            if not _loose_only(c)
        ] or ["None."]
        lines += [
            "",
            "### Failing glyphs: loose only",
            "",
            "Every other check passes. `engine = ref_loose` means the outline is as "
            "far from METAFONT's bitmap as the logged MetaPost paint it follows; "
            "the spot is where paint and GF disagree most (glyph coordinates, units).",
            "",
        ]
        if loose_only:
            lines += [
                "| font | glyph | loose | ref_loose | engine | worst spot | side |",
                "|---|---|---|---|---|---|---|",
            ]
            for r, n, c in loose_only:
                same = "= ref_loose" if abs(c.loose - c.ref_loose) < 1e-9 else "differs"
                d, (x, y), side = r.gap_spots.get(n, (float("nan"), (0, 0), "–"))
                lines.append(
                    f"| {r.font} | {n} | {c.loose:.2f} | {c.ref_loose:.2f} | {same} "
                    f"| ({x}, {y}) | {side} |"
                )
        else:
            lines.append("None.")
        lines += ["", "### Crossing strokes (filldraw paths that cross themselves)", ""]
        lines += [
            f"- {r.font} {n}: " + "; ".join(
                f"filldraw {o}, segments {segs}" for o, segs in strokes
            )
            for r in reports
            for n, strokes in sorted(r.crossing.items())
        ] or ["None."]
        lines += ["", "### Unresolved negative paint", ""]
        for r in reports:
            reasons = Counter(
                reason for c in r.checks.values() for _, _, reason in c.unresolved
            )
            dish = reasons.get("dish→cut", 0)
            others = ", ".join(f"{k} {v}" for k, v in sorted(reasons.items()))
            lines.append(f"- {r.font}: dish→cut {dish}; all reasons: {others or 'none'}")
        lines += [
            "",
            "### Metrics: advance against TFM width",
            "",
            "Every glyph in the UFO: its advance rounded to a whole unit against "
            "METAFONT's TFM width (the shipped design's run) times 2000, "
            "rounded (spec §4).",
            "",
            "| font | equal | mismatches |",
            "|---|---|---|",
        ]
        for r in reports:
            bad = metrics_mismatches(r)
            lines.append(f"| {r.font} | {len(r.widths) - len(bad)}/{len(r.widths)} | {len(bad)} |")
        lines.append("")
        lines += [
            f"- {r.font} {n}: advance {a}, TFM width {w}"
            for r in reports
            for n, a, w in metrics_mismatches(r)
        ] or ["No mismatches."]
        lines += ["", "### Flips against cmr10", ""]
        allowed = [
            f"{f} {n}" for f, n in sorted(ALLOWED_FLIPS) if f in {r.font for r in reports}
        ]
        lines.append(f"Allowed: {', '.join(allowed) or 'none'}.")
        lines.append("")
        lines += [f"- {f} {n}: {kind}" for (f, n), kind in kinds.items()] or [
            "No other flips."
        ]
        build_errors = [(r.font, n, e) for r in reports for n, e in sorted(r.errors.items())]
        if build_errors:
            lines += ["", "### Build failures", ""]
            lines += [f"- {f} {n}: {e}" for f, n, e in build_errors]
        lines += [
            "",
            f"### Reference gaps (ref_loose > {LOOSE_UNITS})",
            "",
            "The logged MetaPost paint against METAFONT's bitmap; each one fails "
            "its glyph (notes/phase1-floor-ceiling.md §4).",
            "",
        ]
        gaps = [
            (r, n, c)
            for r in reports
            for n, c in sorted(r.checks.items(), key=lambda nc: r.codes.get(nc[0], -1))
            if not c.ref_loose <= LOOSE_UNITS and np.isfinite(c.ref_loose)
        ]
        if gaps:
            lines += [
                "| font | code | glyph | ref_loose | loose |",
                "|---|---|---|---|---|",
            ]
            for r, n, c in gaps:
                lines.append(
                    f"| {r.font} | {r.codes.get(n, '–')} | {n} | {c.ref_loose:.2f} "
                    f"| {c.loose:.2f} |"
                )
        else:
            lines.append("None.")
        lines.append("")
        lines += _per_glyph_markdown(reports)
    return "\n".join(lines)


def _per_glyph_markdown(reports: list[FontReport]) -> list[str]:
    """One table per font: every checked glyph, by code (spec §5, §6)."""
    lines = [
        "## Per glyph",
        "",
        "Distances in units (UPM 2000): tight against the logged MetaPost paint, "
        "loose against METAFONT's GF, ref_loose the paint against the GF. "
        "Signature: `signature_hash`, 8 hex digits of the structure (pieces, "
        "contours, each element's kind, source segment or knot and cubic count) "
        "and direction; equal in two fonts means no flip. Zero-length cubics, "
        "overlapping contours and points (on- and off-curve) are as written to "
        "the UFO. Advance / TFM: the advance and METAFONT's TFM width, rounded.",
        "",
    ]
    for r in reports:
        lines += [
            f"### Per glyph: {r.font}",
            "",
            "| code | glyph | tight | loose | ref_loose | signature | zero-length "
            "| overlapping | points | advance / TFM |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for name, c in sorted(r.checks.items(), key=lambda nc: r.codes.get(nc[0], -1)):
            s = r.stats.get(name)
            sig = signature_hash(r.signatures[name]) if name in r.signatures else "–"
            advance, width = r.widths.get(name, (float("nan"), float("nan")))
            metrics = (
                f"{round(advance)} / {round(width)}"
                if np.isfinite(advance) and np.isfinite(width)
                else "–"
            )
            counts = (
                f"{s.zero_length} | {s.overlapping_contours} | {s.points}"
                if s
                else "– | – | –"
            )
            lines.append(
                f"| {r.codes.get(name, '–')} | {name} | {c.tight:.2f} | {c.loose:.2f} "
                f"| {c.ref_loose:.2f} | {sig} | {counts} | {metrics} |"
            )
        lines.append("")
    return lines


def _failures(
    table: dict[tuple[int, int], dict[tuple[str, str], tuple[float, int]]],
) -> dict[tuple[int, int], list[tuple[str, str, float]]]:
    return {
        km: sorted(
            (f, n, t) for (f, n), (t, _) in glyphs.items() if not t <= TIGHT_UNITS
        )
        for km, glyphs in table.items()
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sweep", action="store_true", help="sweep k and m first")
    ap.add_argument("--out", type=Path, default=ROOT / "notes" / "phase1-data.md")
    ap.add_argument("--ufo-dir", type=Path, default=ROOT / "build" / "phase1")
    ap.add_argument("--fonts", nargs="*", default=FONTS)
    ap.add_argument(
        "--sweep-file",
        type=Path,
        default=ROOT / "notes" / "phase1-sweep.md",
        help="the sweep record: written by --sweep, repeated otherwise",
    )
    args = ap.parse_args(argv)
    status = 0
    sweep_text = None
    cfg = EngineConfig()
    with tempfile.TemporaryDirectory(prefix="phase1-") as tmp, ProcessPoolExecutor(
        _workers()
    ) as pool:
        tmp = Path(tmp)
        if args.sweep:
            table = sweep_table(SWEEP_FONTS, SWEEP_KS, SWEEP_MS, tmp, pool)
            rows, failures = sweep_rows(table), _failures(table)
            chosen = choose_defaults(rows)
            sweep_text = sweep_markdown(rows, chosen, failures)
            args.sweep_file.parent.mkdir(parents=True, exist_ok=True)
            args.sweep_file.write_text(sweep_text)
            for k, m, worst, points in rows:
                print(f"sweep k={k} m={m}: worst tight {worst:.2f}, {points} points")
            if chosen is None:
                print("no (k, m) meets the tight tolerance", file=sys.stderr)
                status = 1
            elif chosen != (cfg.k, cfg.m):
                print(
                    f"chosen k={chosen[0]} m={chosen[1]} differs from the "
                    f"defaults k={cfg.k} m={cfg.m}",
                    file=sys.stderr,
                )
                status = 1
        elif args.sweep_file.exists():
            sweep_text = args.sweep_file.read_text()
            if sweep_chosen(sweep_text) != (cfg.k, cfg.m):
                print(
                    f"{args.sweep_file}: its choice {sweep_chosen(sweep_text)} is not "
                    f"the defaults k={cfg.k} m={cfg.m}",
                    file=sys.stderr,
                )
                status = 1
        reports = []
        for font in args.fonts:
            rep = check_font(font, cfg, tmp, args.ufo_dir, pool)
            bad = [c for c in rep.checks.values() if not c.ok]
            loose = sum(_loose_only(c) for c in bad)
            print(
                f"{font}: {len(rep.checks) - len(bad)}/{len(rep.checks)} ok; "
                f"{len(bad) - loose} other failures, {loose} loose only"
            )
            reports.append(rep)
            if bad:
                status = 1
            if rep.errors:
                print(f"{font}: build failures: {sorted(rep.errors)}", file=sys.stderr)
                status = 1
            if rep.missing:
                print(f"{font}: codes not built: {rep.missing}", file=sys.stderr)
                status = 1
            metrics = metrics_mismatches(rep)
            print(
                f"{font}: metrics {len(rep.widths) - len(metrics)}/{len(rep.widths)} "
                "advances equal the TFM width"
            )
            if metrics:
                print(f"{font}: advance off the TFM width: {metrics}", file=sys.stderr)
                status = 1
    flips = signature_flips(reports)
    if flips:
        status = 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report_markdown(reports, cfg=cfg, sweep_text=sweep_text))
    print(f"report: {args.out}; flips: {len(flips)}; exit {status}")
    return status


if __name__ == "__main__":
    sys.exit(main())
