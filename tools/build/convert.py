"""One glyph's quantize job, in every master at once, and its cache.

    convert_glyph(name, cubic, model, upm, paints, err, refit)

takes one glyph's cubic contours in every master (glyph_points, in the
variation model's sources order), refits runs of cubics (refit_glyphs,
within `refit` units, if set), converts them to quadratics together
(fontTools.cu2qu, within `err` units, in TrueType's direction) and rounds
them (quantize_across), holding the rounding to the engine's own outline:
the cubics as they came, before the refit. tools.build.quantize's
quantize_fonts runs one such job per glyph, in a pool.

    cached_convert(..., cache)

keeps each result in `<cache>/<key>.pkl`, the key (glyph_key) a digest of
everything the job reads: the glyph's name and points, the model, upm, the
two tolerances, the paint, and quantize_code_digest(), the code. That digest
covers this file's own bytes, tools.build.quantize and tools.build.refit
with what they import (quantize_code_files), and the installed fontTools,
numpy, scipy and ufoLib2. It leaves out what this file imports
(tools.space.masters, for write_atomic and code_closure, and through it the
engine and generate), which no result depends on: a change there, or in
the browser-text work, does not re-quantize the font. Never import
tools.build.variable here.
"""

from __future__ import annotations

import hashlib
import pickle
import time
from dataclasses import dataclass
from functools import cache as memo
from importlib.metadata import version
from pathlib import Path

import ufoLib2
from fontTools.cu2qu.ufo import glyphs_to_quadratic
from ufoLib2.objects import Contour, Point

from tools.build.quantize import Model, _contours, _tidy, glyph_polygons, quantize_across
from tools.build.refit import refit_glyphs
from tools.space.masters import module_file, tools_imports, write_atomic

PointData = tuple[float, float, str | None, bool]  # x, y, UFO point type, smooth
GlyphPoints = list[list[PointData]]  # a glyph's contours

# the code a result depends on: these and what they import, and this file
QUANTIZE_MODULES = ["tools.build.quantize", "tools.build.refit"]
THIS_MODULE = "tools.build.convert"
PACKAGES = ("fontTools", "numpy", "scipy", "ufoLib2")


def glyph_points(glyph) -> GlyphPoints:
    """A ufoLib2 glyph's contours as plain values."""
    return [[(p.x, p.y, p.type, p.smooth) for p in c.points] for c in glyph.contours]


def apply_points(glyph, points: GlyphPoints) -> None:
    """Replace a ufoLib2 glyph's contours with `points`, whole floats as ints."""
    glyph.clearContours()
    for c in points:
        glyph.contours.append(Contour(points=[Point(_tidy(x), _tidy(y), type=t, smooth=s) for x, y, t, s in c]))


def _glyph(name: str, points: GlyphPoints) -> ufoLib2.objects.Glyph:
    g = ufoLib2.objects.Glyph(name)
    for c in points:
        g.contours.append(Contour(points=[Point(x, y, type=t, smooth=s) for x, y, t, s in c]))
    return g


@dataclass
class GlyphResult:
    masters: list[GlyphPoints]  # the quantized contours, by master
    left: list[int]  # defect pixels rounding left, by master
    merged_knots: int  # the refit's (once, not per master)
    seconds: float  # the job's time, when it was computed


def convert_glyph(
    name: str,
    cubic: list[GlyphPoints],
    model: Model,
    upm: int,
    paints: list | None,
    err: float,
    refit: float | None,
) -> GlyphResult:
    """One glyph in every master (`cubic`, in the sources' order): refit
    within `refit` units (if set), converted to quadratic together within
    `err` units in TrueType's direction, and rounded by quantize_across with
    `model` (master_model), `upm` and `paints` (each master's reference
    ink, PaintInk, or None), against the cubics before the refit."""
    start = time.perf_counter()
    glyphs = [_glyph(name, pts) for pts in cubic]
    refs = [glyph_polygons(g) for g in glyphs]
    merged = refit_glyphs(glyphs, refit) if refit else 0
    glyphs_to_quadratic(glyphs, max_err=err, reverse_direction=True)
    floats, on = zip(*(_contours(g) for g in glyphs))
    coords, left = quantize_across(refs, list(floats), on[0], model, upm, paints)
    masters = [
        [[(x, y, p.type, p.smooth) for (x, y), p in zip(qc, c.points)] for qc, c in zip(q, g.contours)]
        for q, g in zip(coords, glyphs)
    ]
    return GlyphResult(masters, list(left), merged, time.perf_counter() - start)


def quantize_code_files() -> list[Path]:
    """This file, and the files of QUANTIZE_MODULES and of every tools.*
    module they import, and so on (tools.space.masters.code_closure), but
    for what this file imports: quantize.py imports this file (quantize_fonts
    runs its jobs), and the walk stops here."""
    seen: dict[str, Path] = {THIS_MODULE: Path(__file__).resolve()}
    todo = list(QUANTIZE_MODULES)
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        path = module_file(name)
        if path is None:
            continue
        seen[name] = path
        todo.extend(tools_imports(path))
    return sorted(set(seen.values()))


@memo
def quantize_code_digest() -> str:
    """A digest of quantize_code_files() and the PACKAGES' installed versions."""
    h = hashlib.sha256()
    for path in quantize_code_files():
        data = path.read_bytes()
        h.update(f"\0{path.name}\0{len(data)}\0".encode())
        h.update(data)
    for pkg in PACKAGES:
        h.update(f"\0{pkg} {version(pkg)}".encode())
    return h.hexdigest()


def _paint_digest(paint) -> str:
    return "none" if paint is None else hashlib.sha256(pickle.dumps(paint, protocol=4)).hexdigest()


def glyph_key(
    name: str,
    cubic: list[GlyphPoints],
    model: Model,
    upm: int,
    paints: list | None,
    err: float,
    refit: float | None,
) -> str:
    """24 hex digits naming convert_glyph's result for these arguments, and
    the code (quantize_code_digest)."""
    paint = "none" if paints is None else [_paint_digest(p) for p in paints]
    text = "\0".join(map(repr, (name, cubic, model, upm, err, refit, paint, quantize_code_digest())))
    return hashlib.sha256(text.encode()).hexdigest()[:24]


def read_cached(cache: Path, key: str) -> GlyphResult | None:
    """The result kept under `key`, or None (missing, unreadable, or not a
    GlyphResult): a miss is always safe, the job is computed again."""
    try:
        found = pickle.loads((cache / f"{key}.pkl").read_bytes())
    except Exception:
        return None
    return found if isinstance(found, GlyphResult) else None


def cached_convert(
    name: str,
    cubic: list[GlyphPoints],
    model: Model,
    upm: int,
    paints: list | None,
    err: float,
    refit: float | None,
    cache: Path | None,
) -> tuple[GlyphResult, bool]:
    """convert_glyph's result, read from `cache` (a directory) if it is
    there, else computed and written there (atomically); and whether it was
    read. With no cache, always computed."""
    args = (name, cubic, model, upm, paints, err, refit)
    if cache is None:
        return convert_glyph(*args), False
    key = glyph_key(*args)
    found = read_cached(Path(cache), key)
    if found is not None:
        return found, True
    return convert_and_keep(cache, key, *args), False


def convert_and_keep(cache: Path | None, key: str | None, *args) -> GlyphResult:
    """convert_glyph(*args), written to `<cache>/<key>.pkl` (atomically) if
    `cache` is given: a pool's job, under the key its caller computed
    (glyph_key(*args))."""
    result = convert_glyph(*args)
    if cache is not None:
        write_atomic(Path(cache) / f"{key}.pkl", pickle.dumps(result, protocol=4))
    return result
