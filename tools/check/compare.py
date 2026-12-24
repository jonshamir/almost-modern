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

# Glyphs allowed to be further than LOOSE_UNITS from METAFONT's bitmap:
# font -> code -> (allowed units, reason). allowed = the logged paint's
# measured distance from the GF (ref_loose, 64 chords) + TIGHT_UNITS. Each gap
# is a literal pixel constant or a floor/ceiling worked on MetaPost's grid
# (1 MetaPost px = 4.02 units at 10 pt, 8.03 at 5 pt), traced and patched in
# notes/phase1-floor-ceiling.md §4. Phase 1 accepts them as documented
# deviations; Phase 2 removes the constants and these entries (Ruling 26). Any
# other glyph with ref_loose > LOOSE_UNITS fails.
_R26 = "Phase 2 removes (Ruling 26)"
LOOSE_EXCEPTIONS: dict[str, dict[int, tuple[float, str]]] = {
    "cmr10": {
        26: (10.0, f"romspl.mf:113 bulb +2 px; gap 8.00 at (232.5, 755.5); MetaPost px 4.02 units; {_R26}"),
        66: (12.0, f"romanu.mf:47 middle_weight +.5 px, in the lobe wedge; gap 10.00 at (908.5, 714.5); MetaPost px 4.02 units; {_R26}"),
        97: (10.0, f"romanl.mf:20 bulb +2 px; gap 8.00 at (232.5, 755.5); MetaPost px 4.02 units; {_R26}"),
        99: (9.62, f"romanl.mf:94 bulb +2 px; gap 7.62 at (722.5, 767.5); MetaPost px 4.02 units; {_R26}"),
    },
    "cmb10": {
        66: (12.0, f"romanu.mf:47 middle_weight +.5 px, in the lobe wedge; gap 10.00 at (953.5, 717.5); MetaPost px 4.02 units; {_R26}"),
    },
    "cmr5": {
        14: (9.62, f"punct.mf:36 stem end -1 px; gap 7.62 at (385.5, 604.5); MetaPost px 8.03 units; {_R26}"),
        15: (9.62, f"romanp.mf:112 stem end -1 px; gap 7.62 at (593.5, 604.5); MetaPost px 8.03 units; {_R26}"),
        33: (9.62, f"punct.mf:20 stem end +1 px; gap 7.62 at (385.5, 395.5); MetaPost px 8.03 units; {_R26}"),
        35: (8.4, f"punct.mf:58-61 +-.5 px jogs, cmbase.mf:303 2ceiling spread; gap 6.40 at (971.5, 793.5); MetaPost px 8.03 units; {_R26}"),
        52: (9.07, f"romand.mf:121 bar +1 px; gap 7.07 at (220.5, 414.5); MetaPost px 8.03 units; {_R26}"),
        63: (9.62, f"romanp.mf:91 stem end +1 px; gap 7.62 at (593.5, 395.5); MetaPost px 8.03 units; {_R26}"),
        66: (26.02, f"romanu.mf:47 middle_weight +.5 px, in the lobe wedge; gap 24.02 at (1200.5, 714.5); MetaPost px 8.03 units; {_R26}"),
        71: (9.0, f"romanu.mf:174 serif height +1 px; gap 7.00 at (1212.5, 554.5); MetaPost px 8.03 units; {_R26}"),
        83: (10.0, f"romanu.mf:510 barb -1 px; gap 8.00 at (254.5, 454.5); MetaPost px 8.03 units; {_R26}"),
        87: (12.0, f"romanu.mf:612 floor on MetaPost's grid; gap 10.00 at (1327.5, 1034.5); MetaPost px 8.03 units; {_R26}"),
        91: (9.0, f"punct.mf:252 stem -1 px, :256 ceiling; gap 7.00 at (346.5, 1492.5); MetaPost px 8.03 units; {_R26}"),
        93: (9.0, f"punct.mf:271 stem +1 px, :275 floor; gap 7.00 at (111.5, 1492.5); MetaPost px 8.03 units; {_R26}"),
        99: (9.0, f"romanl.mf:97 terminal -.9 px; gap 7.00 at (1036.5, 268.5); MetaPost px 8.03 units; {_R26}"),
        101: (8.32, f"romanl.mf:158 terminal -.9 px; gap 6.32 at (1041.5, 273.5); MetaPost px 8.03 units; {_R26}"),
        102: (9.0, f"romanl.mf:187 bar end -1 px; gap 7.00 at (140.5, 853.5); MetaPost px 8.03 units; {_R26}"),
        103: (10.0, f"romanl.mf:226 loop bottom -1 px; gap 8.00 at (587.5, -340.5); MetaPost px 8.03 units; {_R26}"),
        105: (11.22, f"romanl.mf:306 dot top +1 px; gap 9.22 at (312.5, 1327.5); MetaPost px 8.03 units; {_R26}"),
        106: (11.0, f"romanl.mf:331 floor .75u on MetaPost's grid; gap 9.00 at (135.5, -325.5); MetaPost px 8.03 units; {_R26}"),
    },
}  # fmt: skip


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


def check_glyph(
    ch: Char, out: Outline, gf: GFChar | None, font: str | None = None
) -> GlyphCheck:
    """Every check on one glyph.

    The outline's topology must equal the logged paint's (both at TIGHT_RES)
    and METAFONT's (both at LOOSE_RES).

    The loose distance may be LOOSE_UNITS, and `ref_loose` (the logged paint
    against the GF) may be no more either: a gap between the two references is
    a failure until someone lists it. A glyph in LOOSE_EXCEPTIONS[font] is
    instead allowed its entry's distance. Without `gf` both loose distances are
    nan, only the tight topology is compared, and the glyph is not ok.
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
    entry = LOOSE_EXCEPTIONS.get(font, {}).get(ch.code)
    # nan (no GF) fails these comparisons
    if entry is None:
        loose_ok = bool(loose <= LOOSE_UNITS and ref_loose <= LOOSE_UNITS)
    else:
        loose_ok = bool(loose <= entry[0])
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


def reference_widths(font: str, tmp: Path) -> dict[int, float]:
    """METAFONT's TFM widths of `font` by code, in font units at UPM.

    `reference/<font>/<font>.tfm` if it exists, else a METAFONT run in `tmp`.
    """
    stored = REFERENCE / font / f"{font}.tfm"
    path = stored if stored.exists() else run_mf(font, tmp / f"tfm-{font}", ppe=UPM).tfm
    # fontTools gives TFM widths in em (one em = the design size)
    return {code: c["width"] * UPM for code, c in TFM(str(path)).chars.items()}
