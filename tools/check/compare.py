"""How far an engine outline is from the logged paint it was built from."""

from __future__ import annotations

import numpy as np
from scipy.ndimage import binary_erosion, distance_transform_edt

from tools.check.raster import Box, glyph_box, paint, winding
from tools.geom.outline import Outline
from tools.mfrun.spy import Char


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


def tight_distance(ch: Char, out: Outline, res: float = 2.0) -> float:
    """Boundary distance, in units, between the logged paint and the outline."""
    polys = out.polygons()
    box = _cover_box(glyph_box(ch, res), polys, res)
    return boundary_distance(paint(ch, res, box).ink, winding(polys, res, box) != 0, res)
