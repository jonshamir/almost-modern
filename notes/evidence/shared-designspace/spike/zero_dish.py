"""THROWAWAY spike (2026-12-29): a zero-depth dish as the engine might take it.

At dish# = 0 the overlay (with the spike's `if dish>=0` patch) erases a lens
whose three knots all lie on the chord: a path of no area. The engine does
not see it (dish.as_dish wants the third knot off the chord, negative.overlap
finds no samples inside it), so the cut that cmr10's masters make is missing
at the sans end and make_plan refuses the glyph.

installed() monkeypatches, in this process only, tools.geom.engine's as_dish
and overlap: a flat lens is read as a lens of depth DEPTH0 (0.2 units, the
first spike's floor) bulging into the ink, so it cuts the same elements as
in every other master; optionally (hole_ok=False) never as a hole. Nothing on disk changes. A product version would
then lay the cut element back onto the chord (depth exactly 0).
"""

from __future__ import annotations

from contextlib import contextmanager

import numpy as np

DEPTH0 = 0.2  # units (UPM 2000): far below every tolerance
SAME_Y = 1e-6


def inflate(segs) -> np.ndarray | None:
    """A flat 3-segment cycle (a dish lens of no depth) as a lens of depth
    DEPTH0; None for anything else. The chord is the segment spanning the
    other two. A bottom lens is logged reversed (cmbase.mf:56, rev_), so its
    chord runs left to right and its curve bulges up, into the ink."""
    s = np.asarray(segs, dtype=float)
    if s.shape[0] != 3 or not np.allclose(s[-1, 3], s[0, 0]):
        return None
    if np.ptp(s[:, :, 1]) > SAME_Y:
        return None
    dx = s[:, 3, 0] - s[:, 0, 0]
    c = int(np.argmax(np.abs(dx)))
    if abs(dx[c]) <= SAME_Y:
        return None
    up = 1.0 if dx[c] > 0 else -1.0
    out = s.copy()
    a, b = (c + 1) % 3, (c + 2) % 3  # the curve: chord end -> middle -> chord start
    out[a, 2:, 1] += up * DEPTH0
    out[b, :2, 1] += up * DEPTH0
    return out


@contextmanager
def installed(on: bool = True, hole_ok: bool = True):
    """Within the block, the engine takes zero-depth lenses (this process
    only); with hole_ok False such a lens is never read as a hole."""
    import tools.geom.engine as engine
    from tools.geom.dish import as_dish
    from tools.geom.negative import overlap

    if not on:
        yield
        return

    def as_dish0(segs):
        z = inflate(segs)
        return as_dish(segs if z is None else z)

    def overlap0(piece, neg):
        z = inflate(neg)
        if z is None:
            return overlap(piece, neg)
        overlaps, contained = overlap(piece, z)
        # with jut = 0 the tips sit on the stem's own corners, so the whole
        # (inflated) lens samples as ink and would be read as a hole; a lens
        # on the base is a dish cut in every master
        return overlaps, contained and hole_ok

    engine.as_dish, engine.overlap = as_dish0, overlap0
    try:
        yield
    finally:
        engine.as_dish, engine.overlap = as_dish, overlap
