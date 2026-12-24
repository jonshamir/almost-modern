import numpy as np
import pytest

from shapes import line, quarter_circle
from tools.geom import bezier
from tools.geom.bezier import (
    arc,
    deriv,
    fit_offset,
    fit_points,
    flatten,
    intersect,
    knots_to_segs,
    point,
    split,
    subseg,
    unit_tangent,
)

S = np.array([(0, 0), (10, 40), (60, -20), (90, 30)], float)


def circle_segs(r, c=(0.0, 0.0)):
    return arc(np.array(c, float), r, 0.0, 2 * np.pi, 4)


def test_knots_to_segs_open_and_cyclic():
    knots = [
        ((0, 0), (-1, 0), (1, 0)),
        ((3, 0), (2, 0), (3, 1)),
        ((3, 3), (3, 2), (2, 3)),
    ]
    o = knots_to_segs(knots, False, 2.0)
    assert o.shape == (2, 4, 2)
    assert np.allclose(o[0], [(0, 0), (2, 0), (4, 0), (6, 0)])
    c = knots_to_segs(knots, True, 2.0)
    assert c.shape == (3, 4, 2)
    assert np.allclose(c[2], [(6, 6), (4, 6), (-2, 0), (0, 0)])


def test_point_split_subseg_deriv_agree():
    t = np.linspace(0, 1, 7)
    a, b = split(S, 0.3)
    assert np.allclose(point(a, t), point(S, 0.3 * t))
    assert np.allclose(point(b, t), point(S, 0.3 + 0.7 * t))
    assert np.allclose(point(subseg(S, 0.2, 0.7), t), point(S, 0.2 + 0.5 * t))
    assert np.allclose(point(subseg(S, 0.7, 0.2), t), point(S, 0.7 - 0.5 * t))
    h = 1e-6
    assert np.allclose(deriv(S, 0.4), (point(S, 0.4 + h) - point(S, 0.4 - h)) / (2 * h))
    assert point(S, 0.5).shape == (2,) and point(S, t).shape == (7, 2)


def test_flatten_closes_when_ends_meet():
    p = flatten(circle_segs(5.0), 8)
    assert p.shape == (33, 2) and np.allclose(p[0], p[-1])
    q = flatten(line(0, 0, 9, 0)[None], 3)
    assert np.allclose(q, [(0, 0), (3, 0), (6, 0), (9, 0)])


def test_offset_of_line_is_exact():
    s = line(0, 0, 100, 0)
    o = fit_offset(s, 5.0, 2)
    assert o.shape == (2, 4, 2) and np.allclose(o[..., 1], -5.0)  # right of +x is -y


def test_offset_of_quarter_circle_within_1e3_r():
    s = quarter_circle(100.0)
    o = fit_offset(s, 10.0, 2)
    p = flatten(o, 64)
    assert np.abs(np.hypot(*p.T) - 90.0).max() < 0.05  # inner side, radius 90


def test_offset_fit_is_close_to_the_exact_offset_with_one_cubic():
    s = quarter_circle(100.0)
    t = np.linspace(0, 1, 20001)
    d = deriv(s, t) / np.linalg.norm(deriv(s, t), axis=1)[:, None]
    exact = point(s, t) + 10.0 * np.column_stack([d[:, 1], -d[:, 0]])
    p = flatten(fit_offset(s, 10.0, 1), 256)
    assert np.linalg.norm(p[:, None] - exact, axis=2).min(axis=1).max() <= 0.05


@pytest.mark.parametrize("k", [1, 2, 3])
def test_offset_has_k_cubics_and_exact_ends(k):
    o = fit_offset(S, 7.0, k)
    assert o.shape == (k, 4, 2)
    assert np.allclose(o[1:, 0], o[:-1, 3])
    for t, got in ((0.0, o[0, 0]), (1.0, o[-1, 3])):
        d = unit_tangent(S, t)
        assert np.allclose(got, point(S, t) + 7.0 * np.array([d[1], -d[0]]))


@pytest.mark.parametrize(
    "s",
    [
        [(1, 1)] * 4,  # zero length
        [(0, 0), (0, 0), (30, 0), (30, 0)],  # both handles retracted
        [(0, 0), (30, 30), (0, 30), (30, 0)],  # cusp at t = 0.5
        [(0, 0), (40, 0), (-10, 0), (30, 0)],  # doubles back on a line
    ],
)
@pytest.mark.parametrize("k", [1, 2, 3])
def test_offset_of_degenerate_source_is_finite(s, k):
    o = fit_offset(np.array(s, float), 5.0, k)
    assert o.shape == (k, 4, 2) and np.isfinite(o).all()


def test_arc_on_circle_and_zero_radius():
    a = arc(np.zeros(2), 7.0, 0.0, np.pi, 2)
    assert np.abs(np.hypot(*flatten(a, 32).T) - 7.0).max() < 7e-3
    z = arc(np.array([3.0, 4.0]), 0.0, 0.0, 1.0, 2)
    assert z.shape == (2, 4, 2) and np.allclose(z, [3, 4])


def test_arc_direction_and_zero_sweep():
    a = arc(np.zeros(2), 2.0, np.pi / 2, -np.pi / 2, 1)
    assert np.allclose(a[0, 0], (0, 2)) and np.allclose(a[0, 3], (2, 0))
    assert point(a[0], 0.5)[0] > 0 and point(a[0], 0.5)[1] > 0
    z = arc(np.zeros(2), 2.0, 0.0, 0.0, 3)
    assert z.shape == (3, 4, 2) and np.allclose(z, (2, 0))


def test_unit_tangent_of_zero_length_segment_uses_fallback():
    s = np.array([[1, 1]] * 4, float)
    assert np.allclose(unit_tangent(s, 0.0, fallback=np.array([0.0, 1.0])), [0, 1])
    assert np.isfinite(unit_tangent(s, 0.5)).all()


def test_unit_tangent_uses_control_polygon():
    s = np.array([(0, 0), (0, 0), (0, 5), (9, 5)], float)
    assert np.allclose(unit_tangent(s, 0.0), [0, 1])
    assert np.allclose(unit_tangent(s[::-1], 1.0), [0, -1])


@pytest.mark.parametrize("n", [1, 2, 4])
def test_fit_points_follows_curve_with_exact_ends(n):
    pts = point(S, np.linspace(0, 1, 32))
    f = fit_points(pts, n)
    assert f.shape == (n, 4, 2)
    assert np.array_equal(f[0, 0], pts[0]) and np.array_equal(f[-1, 3], pts[-1])
    assert np.allclose(f[1:, 0], f[:-1, 3])
    d = np.linalg.norm(flatten(f, 64)[:, None] - point(S, np.linspace(0, 1, 2000)), axis=2)
    assert d.min(axis=1).max() < 0.2


def test_fit_points_keeps_a_corner_at_a_joint():
    leg = np.linspace(0, 20, 16)[:, None]
    pts = np.vstack([(20, 0) - leg * (1, 0), leg[1:] * (0, 1)])
    f = fit_points(pts, 2)
    assert np.allclose(f, [line(20, 0, 0, 0), line(0, 0, 0, 20)])


@pytest.mark.parametrize("pts", [[(1, 2)] * 5, [(0, 0), (9, 0)], [(3, 4)]])
def test_fit_points_degenerate_input_keeps_count(pts):
    f = fit_points(np.array(pts, float), 3)
    assert f.shape == (3, 4, 2) and np.isfinite(f).all()
    assert np.allclose(f[0, 0], pts[0]) and np.allclose(f[-1, 3], pts[-1])


def test_intersect_two_lines():
    ((i, ta, j, tb),) = intersect(line(0, 0, 10, 10)[None], line(0, 10, 10, 0)[None])
    assert ta == pytest.approx(0.5) and tb == pytest.approx(0.5)


def test_intersect_two_circles_sorted():
    a, b = circle_segs(10.0), circle_segs(10.0, (12.0, 0.0))
    hits = intersect(a, b)
    assert len(hits) == 2 and hits == sorted(hits)
    for i, ta, j, tb in hits:
        assert np.allclose(point(a[i], ta), point(b[j], tb), atol=1e-6)


def test_intersect_at_a_shared_knot_is_reported_once():
    a = np.array([line(0, 0, 5, 0), line(5, 0, 10, 0)])
    assert len(intersect(a, line(5, -5, 5, 5)[None])) == 1
    # across the closing knot of a cyclic path
    assert len(intersect(circle_segs(10.0), line(5, 0, 15, 0)[None])) == 1


def test_intersect_finds_close_pair_and_ignores_overlap():
    arch = np.array([(0, 0), (100, 200), (200, 200), (300, 0)], float)[None]
    assert len(intersect(arch, line(0, 149.99, 300, 149.99)[None])) == 2
    assert intersect(arch, arch) == []
    assert intersect(line(0, 0, 10, 0)[None], line(2, 0, 20, 0)[None]) == []


ARCH = np.array([(0, 0), (100, 200), (200, 200), (300, 0)], float)


@pytest.mark.parametrize("t0, t1", [(0.0, 0.71), (0.1, 1.0), (0.0, 1.0)])
@pytest.mark.parametrize("eps", [0.001, 0.01, 0.03, 0.05])
def test_intersect_close_pair_away_from_split_points(eps, t0, t1):
    s = subseg(ARCH, t0, t1)
    cut = line(0, 150 - eps, 300, 150 - eps)
    hits = intersect(s[None], cut[None])
    assert len(hits) == 2
    # the arch has y = 600 t (1 - t)
    for (_, ta, _, tb), t in zip(hits, 0.5 + np.array([-1, 1]) * np.sqrt(eps / 600)):
        assert np.linalg.norm(point(s, ta) - point(ARCH, t)) < 1e-5
        assert np.linalg.norm(point(cut, tb) - point(ARCH, t)) < 1e-5


def test_intersect_close_pair_of_two_curves():
    a = subseg(ARCH, 0.0, 0.71)
    b = (ARCH * (1, -1) + (0, 299.99))  # mirrored: the apexes overlap by 0.01
    assert len(intersect(a[None], b[None])) == 2


def test_intersect_shifted_overlap_reports_nothing():
    a, b = subseg(ARCH, 0.0, 0.71), subseg(ARCH, 0.13, 0.94)
    assert intersect(a[None], b[None]) == []
    assert intersect(line(0, 0, 700, 700)[None], line(33, 33, 900, 900)[None]) == []
    assert intersect(line(0, 0, 700, 700)[None], line(0, 0.01, 700, 700.01)[None]) == []


def hausdorff_to_offset(s, r, k):
    """Largest distance either way between fit_offset and the exact offset."""
    t = np.linspace(0, 1, 2001)
    d = deriv(s, t) / np.linalg.norm(deriv(s, t), axis=1)[:, None]
    exact = point(s, t) + r * np.column_stack([d[:, 1], -d[:, 0]])
    p = flatten(fit_offset(s, r, k), 1000)
    gap = np.linalg.norm(p[:, None] - exact[None], axis=2)
    return max(gap.min(axis=0).max(), gap.min(axis=1).max())


def test_offset_reparameterising_never_makes_a_fit_worse(monkeypatch):
    s = np.array(
        [(23.85, 45.88), (77.61, 57.43), (75.44, 73.88), (37.72, 42.45)], float
    )
    got = hausdorff_to_offset(s, 10.0, 2)
    monkeypatch.setattr(bezier, "OFFSET_SOLVES", 1)
    assert got <= hausdorff_to_offset(s, 10.0, 2) + 0.05


def test_intersect_both_sides_of_a_sharp_turn():
    # the tangent swings through horizontal by more than a right angle here
    s = np.array(
        [
            (1.137755, 131.354958),
            (465.387872, 24.770694),
            (276.572552, 454.838127),
            (350.30147, 140.487297),
        ]
    )
    y = 257.5753145246524  # 0.01 under the curve's local maximum
    cut = line(-500, y, 1000, y)
    hits = intersect(s[None], cut[None])
    assert [round(ta, 3) for _, ta, _, _ in hits] == [0.72, 0.726]


def test_intersect_coincident_but_for_noise_reports_nothing():
    assert intersect(ARCH[None], (ARCH + (0, 1e-5))[None]) == []


def test_intersect_tangential_touch_at_a_knot_is_not_doubled():
    top = line(-600, 500, 600, 500)[None]
    assert len(intersect(circle_segs(500.0), top)) <= 1
