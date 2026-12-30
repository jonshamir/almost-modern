"""Runs of cubics refitted as one cubic (tools/build/refit.py)."""

import numpy as np
import pytest
import ufoLib2

from tools.build.refit import fit_run, refit_glyphs


def _cut(c: np.ndarray, u: float) -> tuple[np.ndarray, np.ndarray]:
    """Cubic c split at u (de Casteljau)."""
    a = c[:-1] + u * (c[1:] - c[:-1])
    b = a[:-1] + u * (a[1:] - a[:-1])
    m = b[0] + u * (b[1] - b[0])
    return np.array([c[0], a[0], b[0], m]), np.array([m, b[1], a[2], c[3]])


def split(c, ts) -> list[np.ndarray]:
    """The pieces of cubic c between its parameters ts (increasing, in (0, 1))."""
    rest, done, pieces = np.asarray(c, dtype=float), 0.0, []
    for t in ts:
        head, rest = _cut(rest, (t - done) / (1 - done))
        pieces.append(head)
        done = t
    return pieces + [rest]


def line(p, q) -> np.ndarray:
    return np.array([p, q], dtype=float)


def glyph_from(segments) -> ufoLib2.objects.Glyph:
    """One closed contour of lines and cubics, drawn by pen, identifier p1c0."""
    g = ufoLib2.objects.Glyph("g")
    pen = g.getPen()
    pen.moveTo(tuple(segments[0][0]))
    for s in segments:
        if len(s) == 2:
            pen.lineTo(tuple(s[1]))
        else:
            pen.curveTo(tuple(s[1]), tuple(s[2]), tuple(s[3]))
    pen.closePath()
    g.contours[0].identifier = "p1c0"
    return g


def square_with_split_arc(scale: float, bend: float = 0.0) -> list[np.ndarray]:
    """Three sides of a square and an arc split in three; the middle piece's
    handles lengthened `bend` units along their own tangents (0: exact)."""
    k = scale
    arc = np.array([(0, 500), (-200, 400), (-200, 100), (0, 0)], float) * k
    pieces = split(arc, (0.3, 0.6))
    mid = pieces[1].copy()
    for h, o in ((1, 0), (2, 3)):
        v = mid[h] - mid[o]
        mid[h] = mid[h] + bend * v / np.hypot(*v)
    pieces[1] = mid
    corners = np.array([(0, 0), (500, 0), (500, 500), (0, 500)], float) * k
    sides = [line(corners[i], corners[i + 1]) for i in range(3)]
    return sides + pieces


def two_cubics_at_a_corner() -> list[np.ndarray]:
    """Two short flat cubics meeting at a 3° corner (past KNOT_ANGLE_DEG):
    one cubic fits them within 0.25 units, but the tangents differ at the
    knot."""
    a = np.deg2rad(3.0)
    d = np.array((np.cos(a), np.sin(a)))
    p0, p1 = np.array((0.0, 0.0)), np.array((10.0, 0.0))
    p2 = p1 + 10 * d
    first = np.array([p0, (3, 0), (7, 0), p1])
    second = np.array([p1, p1 + 3 * d, p1 + 7 * d, p2])
    return [first, second, line(p2, (20, -10)), line((20, -10), p0)]


def cubic_run_with_zero_handle() -> list[np.ndarray]:
    """A split arc whose first handle sits on its start point."""
    arc = np.array([(0, 0), (0, 0), (400, 300), (500, 0)], float)
    return split(arc, (0.5,)) + [line((500, 0), (0, 0))]


def split_run_with_a_line_between() -> list[np.ndarray]:
    """Two arcs, two pieces each, joined by a line."""
    a = split(np.array([(0, 0), (50, 150), (150, 150), (200, 0)], float), (0.4,))
    b = split(np.array([(400, 0), (450, 150), (550, 150), (600, 0)], float), (0.6,))
    closing = [line((600, 0), (600, -300)), line((600, -300), (0, -300)), line((0, -300), (0, 0))]
    return a + [line((200, 0), (400, 0))] + b + closing


def test_fit_run_rebuilds_a_split_cubic():
    c = np.array([(0, 0), (100, 300), (400, 300), (500, 0)], float)
    fit, d = fit_run(split(c, (0.3, 0.6)))
    assert d < 1e-6 and np.abs(fit - c).max() < 1e-6


def test_fit_run_needs_both_end_tangents():
    c = np.array([(0, 0), (0, 0), (400, 300), (500, 0)], float)
    assert fit_run(split(c, (0.5,))) is None
    assert fit_run(split(c[::-1], (0.5,))) is None


def test_refit_merges_a_split_run_in_every_master():
    gs = [glyph_from(square_with_split_arc(scale)) for scale in (1.0, 1.3)]
    first = [(g.contours[0].points[0].x, g.contours[0].points[0].y) for g in gs]
    assert refit_glyphs(gs, 0.25) == 2  # three pieces -> one
    for g, f in zip(gs, first):
        assert (g.contours[0].points[0].x, g.contours[0].points[0].y) == f
        assert sum(p.type == "curve" for p in g.contours[0].points) == 1
        assert sum(p.type == "line" for p in g.contours[0].points) == 3
    assert [p.type for p in gs[0].contours[0].points] == [p.type for p in gs[1].contours[0].points]


def test_refit_needs_every_master():
    gs = [glyph_from(square_with_split_arc(1.0)), glyph_from(square_with_split_arc(1.0, bend=3.0))]
    before = [[(p.x, p.y, p.type) for p in g.contours[0].points] for g in gs]
    assert refit_glyphs(gs, 0.25) == 0
    assert [[(p.x, p.y, p.type) for p in g.contours[0].points] for g in gs] == before
    assert gs[0].contours[0].identifier == "p1c0"  # untouched, not redrawn


def test_refit_leaves_corners_lines_and_degenerate_ends():
    corner = glyph_from(two_cubics_at_a_corner())  # tangents differ at the knot
    degenerate = glyph_from(cubic_run_with_zero_handle())
    split_by_line = glyph_from(split_run_with_a_line_between())
    assert refit_glyphs([corner], 0.25) == 0
    assert refit_glyphs([degenerate], 0.25) == 0
    assert refit_glyphs([split_by_line], 0.25) == 2  # each side of the line merges alone


def test_refit_refuses_masters_that_differ_in_shape():
    """Masters with other numbers of contours, or of segments in a contour,
    are not compatible: ValueError naming the glyph, before anything moves."""
    one = glyph_from(square_with_split_arc(1.0))
    two = glyph_from(square_with_split_arc(1.0))
    two.appendContour(glyph_from(two_cubics_at_a_corner()).contours[0])
    with pytest.raises(ValueError, match="'g'.*contours"):
        refit_glyphs([one, two], 0.25)
    arc = np.array([(0, 500), (-200, 400), (-200, 100), (0, 0)], float)
    fewer = glyph_from(square_with_split_arc(1.0)[:3] + [arc])  # the arc in one piece
    with pytest.raises(ValueError, match="'g'.*segments"):
        refit_glyphs([glyph_from(square_with_split_arc(1.0)), fewer], 0.25)


def test_refit_refuses_masters_whose_segment_kinds_differ():
    """The same counts, but a line in one master where the other has a
    cubic: ValueError naming the glyph, the master and the contour."""
    arc = np.array([(0, 500), (-200, 400), (-200, 100), (0, 0)], float)
    curved = glyph_from(square_with_split_arc(1.0)[:3] + [arc])
    straight = glyph_from(square_with_split_arc(1.0)[:3] + [line((0, 500), (0, 0))])
    with pytest.raises(ValueError, match="'g'.*contour 0.*master 1"):
        refit_glyphs([curved, straight], 0.25)
