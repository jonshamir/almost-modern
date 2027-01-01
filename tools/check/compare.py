"""The verdict on an engine outline, against two references.

The tight reference is the logged MetaPost paint it was built from; the loose
one is METAFONT's own bitmap (GF) at 2000 px/em, one pixel per font unit.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from fontTools.tfmLib import TFM
from scipy.ndimage import binary_erosion, distance_transform_edt, label

from tools.check.gf import GFChar, GFFont, read_gf
from tools.check.make_reference import REFERENCE, run_mf
from tools.check.raster import UPM, Box, glyph_box, paint, winding
from tools.geom.outline import Outline
from tools.mfrun.spy import Char

# tolerances in font units: 1 and 3 units per 1000 em (spec §4)
TIGHT_UNITS = 2.0
LOOSE_UNITS = 6.0
# pixels per font unit; at LOOSE_RES a pixel is a METAFONT pixel at 2000 px/em
TIGHT_RES = 2.0
LOOSE_RES = 1.0


def _boundary(a: np.ndarray) -> np.ndarray:
    """Set pixels with a 4-neighbour that is not set (or is off the image)."""
    return a & ~binary_erosion(a)


def boundary_distance(a: np.ndarray, b: np.ndarray, res: float) -> float:
    """Hausdorff distance between the boundary pixels of two images, in units.

    Infinite if only one image is empty.
    """
    ea, eb = _boundary(a), _boundary(b)
    if not ea.any() or not eb.any():
        return 0.0 if ea.any() == eb.any() else float("inf")
    to_a = distance_transform_edt(~ea)
    to_b = distance_transform_edt(~eb)
    return float(max(to_b[ea].max(), to_a[eb].max())) / res


def _cover_box(box: Box, polys: list[np.ndarray], res: float) -> Box:
    """`box` grown to hold the polygons, so that no stray ink is clipped off."""
    if not polys:
        return box
    pts = np.vstack(polys) * res
    lo = np.floor(pts.min(axis=0)).astype(int) - 2
    hi = np.ceil(pts.max(axis=0)).astype(int) + 2
    return (
        min(box[0], int(lo[0])),
        min(box[1], int(lo[1])),
        max(box[2], int(hi[0])),
        max(box[3], int(hi[1])),
    )


def _tight_images(ch: Char, out: Outline, res: float) -> tuple[np.ndarray, np.ndarray]:
    """(logged paint, outline) on one box that holds both."""
    polys = out.polygons()
    box = _cover_box(glyph_box(ch, res), polys, res)
    return paint(ch, res, box).ink, winding(polys, res, box) != 0


def _loose_box(ch: Char, polys: list[np.ndarray], gf: GFChar) -> Box:
    """The box at LOOSE_RES that holds the GF bitmap, the logged paint and
    the outline."""
    margin = 2
    gf_box = (
        gf.min_m - margin,
        gf.min_n - margin,
        gf.max_m + 1 + margin,
        gf.max_n + 1 + margin,
    )
    logged = glyph_box(ch, LOOSE_RES)
    both = (
        min(gf_box[0], logged[0]),
        min(gf_box[1], logged[1]),
        max(gf_box[2], logged[2]),
        max(gf_box[3], logged[3]),
    )
    return _cover_box(both, polys, LOOSE_RES)


def _loose_images(
    ch: Char, out: Outline, gf: GFChar
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(METAFONT bitmap, logged paint, outline) at LOOSE_RES, on one box that
    holds all three.

    GF pixel (m, n) is the unit square with lower-left corner (m, n) from the
    reference point, which is also the outline's origin, so a raster `Box` at
    1 px per unit is in the GF's own pixel coordinates.
    """
    polys = out.polygons()
    box = _loose_box(ch, polys, gf)
    return _loose_raster(ch, polys, gf, box)


def _loose_raster(
    ch: Char, polys: list[np.ndarray], gf: GFChar, box: Box
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    ref = np.zeros((box[3] - box[1], box[2] - box[0]), dtype=bool)
    rows, cols = gf.bitmap.shape
    top, left = box[3] - (gf.max_n + 1), gf.min_m - box[0]
    ref[top : top + rows, left : left + cols] = gf.bitmap
    img = winding(polys, LOOSE_RES, box) != 0
    return ref, paint(ch, LOOSE_RES, box).ink, img


def reference_gap_spot(
    ch: Char, out: Outline, gf: GFChar
) -> tuple[float, tuple[float, float], str]:
    """Where the logged paint and METAFONT's bitmap disagree most, at LOOSE_RES:
    (ref_loose in units, (x, y) of that pixel's centre in glyph coordinates,
    "GF edge far from paint" or "paint edge far from GF")."""
    polys = out.polygons()
    box = _loose_box(ch, polys, gf)
    mf, logged, _ = _loose_raster(ch, polys, gf, box)
    em, el = _boundary(mf), _boundary(logged)
    worst = (0.0, (0.0, 0.0), "")
    for side, edge, other in (
        ("GF edge far from paint", em, el),
        ("paint edge far from GF", el, em),
    ):
        if not edge.any() or not other.any():
            continue
        d = np.where(edge, distance_transform_edt(~other), 0)
        j, i = np.unravel_index(int(d.argmax()), d.shape)
        if d[j, i] / LOOSE_RES > worst[0]:
            x = (box[0] + i + 0.5) / LOOSE_RES
            y = (box[3] - j - 0.5) / LOOSE_RES
            worst = (float(d[j, i]) / LOOSE_RES, (x, y), side)
    return worst


def tight_distance(ch: Char, out: Outline, res: float = TIGHT_RES) -> float:
    """Boundary distance, in units, between the logged paint and the outline."""
    ref, img = _tight_images(ch, out, res)
    return boundary_distance(ref, img, res)


def topology(
    img: np.ndarray, res: float = TIGHT_RES, min_area: int | None = None
) -> tuple[int, int]:
    """(components, holes) of a bitmap at `res` pixels per unit.

    Ink components are 8-connected; holes are the 4-connected background
    components that do not touch the image border. Either is ignored if it
    has fewer than `min_area` pixels, by default a square TIGHT_UNITS on a
    side: ceil(TIGHT_UNITS * res) ** 2, so specks within tolerance do not
    count.
    """
    if min_area is None:
        min_area = int(np.ceil(TIGHT_UNITS * res)) ** 2
    ink, _ = label(img, structure=np.ones((3, 3)))
    components = np.bincount(ink.ravel())[1:]
    background, _ = label(~img)
    areas = np.bincount(background.ravel())
    areas[0] = 0  # the ink
    border = np.concatenate(
        [background[0], background[-1], background[:, 0], background[:, -1]]
    )
    areas[border] = 0
    return (
        int((components >= min_area).sum()),
        int(((areas >= min_area) & (areas > 0)).sum()),
    )


def vanished(ch: Char, out: Outline, res: float = TIGHT_RES) -> list[int]:
    """Ordinals of the negative items whose removal is missing from `out`.

    Each negative's removed ink (paint().removed) is judged two ways, so that
    a removal of any thickness is checked:

    - its far part, the pixels more than TIGHT_UNITS from the reference's
      final ink: outline ink there is past any tolerated edge difference, so
      any of it flags the item. The removal is not eroded from its other side
      (the original edge of the piece it cut): a missing removal inks the
      whole of it, right up to that edge.
    - all of it, for a removal too thin to have a far part (a dish of under
      TIGHT_UNITS): the item is flagged if the outline inks more than half of
      it. Removals smaller than topology()'s speck, a square TIGHT_UNITS on a
      side, are left to the far-part rule.

    Measured on the Phase 1 scope at four fonts (k = 3, m = 1): the engine's
    outlines ink none of any far part and at most 0.08% of any removal; with
    the negative paint dropped they ink 99.9% or more of every removal.
    """
    polys = out.polygons()
    box = _cover_box(glyph_box(ch, res), polys, res)
    img = winding(polys, res, box) != 0
    painted = paint(ch, res, box)
    if painted.ink.any():
        far = distance_transform_edt(~painted.ink) > TIGHT_UNITS * res
    else:
        far = np.ones_like(painted.ink)
    speck = int(np.ceil(TIGHT_UNITS * res)) ** 2
    gone = []
    for key, mask in painted.removed.items():
        inked = mask & img
        area = int(mask.sum())
        if (inked & far).any() or (area >= speck and 2 * int(inked.sum()) > area):
            gone.append(key)
    return gone


@dataclass
class GlyphCheck:
    name: str
    tight: float  # units
    loose: float  # units; nan without a GF character
    ref_loose: float  # the logged paint's own distance from the GF; likewise
    loose_ok: bool
    topo_ok: bool
    vanished: list[int]
    unresolved: list
    ok: bool


def loose_limit(ref_loose: float) -> float:
    """How far an outline may be from METAFONT's bitmap, in units, when the
    logged paint is `ref_loose` from it.

    LOOSE_UNITS; past that the two references disagree and no outline near the
    paint can be nearer METAFONT, so the limit is ref_loose + TIGHT_UNITS
    (Ruling 26, notes/phase1-floor-ceiling.md §4). An infinite gap (one image
    empty) excuses nothing, and nan (no GF) stays nan, which no distance is
    within.
    """
    if np.isnan(ref_loose):
        return ref_loose
    if LOOSE_UNITS < ref_loose < float("inf"):
        return ref_loose + TIGHT_UNITS
    return LOOSE_UNITS


def check_glyph(ch: Char, out: Outline, gf: GFChar | None) -> GlyphCheck:
    """Every check on one glyph.

    The outline's topology must equal the logged paint's (both at TIGHT_RES)
    and METAFONT's (both at LOOSE_RES).

    The loose distance may be loose_limit(ref_loose): LOOSE_UNITS, or more
    where the logged paint is itself farther than that from the GF. The limit
    is computed from the measured gap; no glyph is listed as an exception.
    Without `gf` both loose distances are nan, only the tight topology is
    compared, and the glyph is not ok.
    """
    ref, img = _tight_images(ch, out, TIGHT_RES)
    tight = boundary_distance(ref, img, TIGHT_RES)
    topo_ok = topology(img, TIGHT_RES) == topology(ref, TIGHT_RES)
    loose = ref_loose = float("nan")
    if gf is not None:
        mf, logged, img = _loose_images(ch, out, gf)
        loose = boundary_distance(mf, img, LOOSE_RES)
        ref_loose = boundary_distance(mf, logged, LOOSE_RES)
        topo_ok = topo_ok and topology(img, LOOSE_RES) == topology(mf, LOOSE_RES)
    gone = vanished(ch, out)
    # nan (no GF) fails these comparisons
    loose_ok = bool(loose <= loose_limit(ref_loose))
    ok = bool(
        tight <= TIGHT_UNITS
        and loose_ok
        and topo_ok
        and not gone
        and not out.unresolved
    )
    return GlyphCheck(
        name=ch.name,
        tight=tight,
        loose=loose,
        ref_loose=ref_loose,
        loose_ok=loose_ok,
        topo_ok=topo_ok,
        vanished=gone,
        unresolved=list(out.unresolved),
        ok=ok,
    )


def reference_gf(font: str, tmp: Path) -> GFFont:
    """METAFONT's bitmaps of `font` at 2000 px/em.

    `reference/<font>/<font>.gf` if it has that resolution, else a METAFONT
    run in `tmp`.
    """
    stored = REFERENCE / font / f"{font}.gf"
    if stored.exists():
        gf = read_gf(stored)
        # hppp: pixels per point * 2**16; design_size: points * 2**20
        if abs(gf.hppp / 2**16 * gf.design_size / 2**20 - UPM) < 0.5:
            return gf
    return read_gf(run_mf(font, tmp, ppe=UPM).gf)


def reference_tfm(font: str, tmp: Path) -> Path:
    """METAFONT's TFM of `font`: `reference/<font>/<font>.tfm` if it exists
    (reference/ is generated, not committed), else a METAFONT run's in `tmp`."""
    stored = REFERENCE / font / f"{font}.tfm"
    return stored if stored.exists() else run_mf(font, tmp / f"tfm-{font}", ppe=UPM).tfm


def reference_widths(font: str, tmp: Path) -> dict[int, float]:
    """METAFONT's TFM widths of `font` by code, in font units at UPM, from
    reference_tfm."""
    path = reference_tfm(font, tmp)
    # fontTools gives TFM widths in em (one em = the design size)
    return {code: c["width"] * UPM for code, c in TFM(str(path)).chars.items()}
