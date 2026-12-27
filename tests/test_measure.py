"""Measuring a variable font against direct generation (tools/space/measure.py)."""

import shutil

import numpy as np
import pytest
from fontTools.cu2qu import curve_to_quadratic
from fontTools.ttLib import TTFont

from tools.check.compare import boundary_distance
from tools.check.raster import winding
from tools.geom.outline import Contour, Element, Outline, Piece
from tools.space.axes import ANCHORS, DEFAULT, Location
from tools.space.branches import switch_rule
from tools.space.measure import (
    INTERP_UNITS,
    InstanceOutline,
    boundary_hausdorff,
    fvar_location,
    instance,
    interior_distance,
    measure_point,
)

needs_tex = pytest.mark.skipif(shutil.which("mpost") is None, reason="needs MetaPost")


def tex(f):
    return pytest.mark.tex(needs_tex(f))


# --- no TeX ----------------------------------------------------------------


def test_interp_units():
    assert INTERP_UNITS == 20.0


def test_fvar_location_rounds_to_16_16():
    loc = fvar_location(ANCHORS["cmsl10"])
    assert loc.slnt != ANCHORS["cmsl10"].slnt
    assert loc.slnt * 65536 == round(loc.slnt * 65536)
    assert abs(loc.slnt - ANCHORS["cmsl10"].slnt) <= 2**-17
    assert fvar_location(DEFAULT) == DEFAULT


def _circle(r: float, cx: float, cy: float) -> np.ndarray:
    """Four cubics, counter-clockwise."""
    k = 0.5523 * r
    pts = [(cx + r, cy), (cx, cy + r), (cx - r, cy), (cx, cy - r)]
    segs = []
    for i in range(4):
        (x0, y0), (x3, y3) = pts[i], pts[(i + 1) % 4]
        d0 = np.array([-(y0 - cy), x0 - cx]) / r * k
        d3 = np.array([-(y3 - cy), x3 - cx]) / r * k
        segs.append([(x0, y0), np.add((x0, y0), d0), np.subtract((x3, y3), d3), (x3, y3)])
    return np.array(segs, dtype=float)


def _box(polys):
    pts = np.vstack(polys)
    lo, hi = np.floor(pts.min(0)) - 4, np.ceil(pts.max(0)) + 4
    return (int(lo[0]), int(lo[1]), int(hi[0]), int(hi[1]))


def test_quadratic_polygons_match_the_cubics():
    """A cubic outline and its quadratic conversion flatten to the same
    shape (both at the default steps), and a quadratic contour is closed."""
    segs = np.vstack([_circle(400, 500, 500), _circle(150, 500, 500)[::-1, ::-1]])
    outer, inner = segs[:4], segs[4:]
    cubic = Outline(
        0, "o", 1000.0,
        [Piece(1, "fill", [Contour([Element("seg", i, s[None]) for i, s in enumerate(c)])
                           for c in (outer, inner)])],
    )
    contours = []
    for c in (outer, inner):
        quads = []
        for s in c:
            q = curve_to_quadratic([tuple(p) for p in s], 0.5)
            # q: on, off..., on; split at the implied on-curve points
            for j in range(1, len(q) - 1):
                p0 = q[0] if j == 1 else tuple((np.add(q[j - 1], q[j])) / 2)
                p2 = q[-1] if j == len(q) - 2 else tuple((np.add(q[j], q[j + 1])) / 2)
                quads.append(np.array([p0, q[j], p2], dtype=float))
        contours.append(quads)
    quad = InstanceOutline("o", 111, 1000, contours)
    assert quad.unresolved == []
    polys = quad.polygons()
    for p in polys:
        assert np.allclose(p[0], p[-1])
    assert len(polys[0]) - 1 >= 4 * 64  # at least `steps` chords per cubic's worth
    res = 2.0
    box = _box(cubic.polygons())
    a = winding(cubic.polygons(), res, box) != 0
    b = winding(polys, res, box) != 0
    assert boundary_distance(a, b, res) <= 1.0


def test_lines_are_one_chord():
    sq = [np.array([(0, 0), (100, 0)], float), np.array([(100, 0), (100, 100)], float),
          np.array([(100, 100), (0, 0)], float)]
    o = InstanceOutline("t", -1, 100, [sq])
    (p,) = o.polygons()
    assert len(p) == 4 and np.allclose(p[0], p[-1])


def test_boundary_hausdorff_is_boundary_distance():
    rng = np.random.default_rng(1)
    yy, xx = np.mgrid[:200, :300]
    for _ in range(5):
        cx, cy, r = rng.uniform(80, 220), rng.uniform(60, 140), rng.uniform(20, 60)
        a = (xx - cx) ** 2 + (yy - cy) ** 2 < r**2
        b = (abs(xx - cx - rng.uniform(-9, 9)) < r) & (abs(yy - cy) < r * 0.7)
        b[5:9, 5:9] = True  # a speck far away
        assert boundary_hausdorff(a, b, 2.0) == boundary_distance(a, b, 2.0)
    empty = np.zeros_like(a)
    assert boundary_hausdorff(empty, empty, 2.0) == 0.0
    assert boundary_hausdorff(a, empty, 2.0) == float("inf")


# --- the two-master font ---------------------------------------------------


@tex
def test_named_instance_coordinates_round_trip(two_master_font):
    f = TTFont(two_master_font)
    for inst in f["fvar"].instances:
        loc = Location(**{t: inst.coordinates[t] for t in ("wght", "wdth", "opsz", "slnt")})
        assert any(
            abs(loc.slnt - a.slnt) < 2**-16 and abs(loc.opsz - a.opsz) < 2**-16
            for a in ANCHORS.values()
        )


@tex
def test_instance_applies_the_switch_rule(two_master_font):
    box = switch_rule("a")[0]
    loc = Location(*((getattr(box.lo, t) + getattr(box.hi, t)) / 2 for t in ("wght", "wdth", "opsz", "slnt")))
    loc = Location(max(300, min(800, loc.wght)), max(90, min(125, loc.wdth)),
                   max(5, min(24, loc.opsz)), max(-12, min(0, loc.slnt)))
    assert box.contains(loc)
    glyphs = instance(two_master_font, loc)
    assert glyphs["a"].name == "a"
    assert all(np.array_equal(p, q) for p, q in zip(glyphs["a"].polygons(), glyphs["a.alt"].polygons()))
    plain = instance(two_master_font, DEFAULT)
    assert not all(
        p.shape == q.shape and np.array_equal(p, q)
        for p, q in zip(plain["a"].polygons(), plain["a.alt"].polygons())
    )


# The TTF's integer coordinates (and cu2qu's 1 unit) break check_glyph at the
# masters themselves (measured 2026-12-28, Task 11 report): at cmr10 a
# 1-pixel hole in the Sigma's inner join (tight 14.9) and a 1-unit slit
# between the B's bowls (loose 7.07); at cmb10 tight 2.06-2.55 on # + 3 = m.
# The engine's outlines pass. Strict, so a fixed build shows up here.
QUANTIZED = "the TTF's rounding fails check_glyph at a master (see the Task 11 report)"


@pytest.fixture(scope="module")
def at_masters(two_master_font):
    """measure_point at cmr10 and cmb10, by anchor."""
    return {a: measure_point(two_master_font, ANCHORS[a], anchor=a) for a in ("cmr10", "cmb10")}


@tex
@pytest.mark.xfail(strict=True, reason=QUANTIZED)
def test_master_location_measures_zero(at_masters):
    r = at_masters["cmr10"]
    assert r.loc == DEFAULT
    assert r.failures == []


@tex
@pytest.mark.xfail(strict=True, reason=QUANTIZED)
def test_second_master_measures_zero(at_masters):
    assert at_masters["cmb10"].failures == []


@tex
@pytest.mark.parametrize("anchor", ["cmr10", "cmb10"])
def test_anchor_advances_exact_at_fvar_coordinate(at_masters, anchor):
    """At the two masters (the font has no slant master, see below). The
    other failures there are the TTF's rounding (QUANTIZED): a few."""
    r = at_masters[anchor]
    assert r.anchor == anchor and len(r.distances) > 120
    assert not any("advance" in f for f in r.failures)
    assert not any("not in" in f or "not generated" in f for f in r.failures)
    assert len(r.failures) <= 6


@tex
def test_slanted_anchor_differs_only_in_the_ring(two_master_font):
    """cmsl10 at its fvar coordinate: Knuth's ring accent (code 23) is wider
    when slanted (TFM 1617.29 units against cmr10's 1500), which a font with
    no slant master cannot follow; every other advance is exact."""
    r = measure_point(two_master_font, ANCHORS["cmsl10"], anchor="cmsl10")
    advances = [f for f in r.failures if "advance" in f]
    assert advances == ["ring: advance 1500 != 1617 (TFM 1617.290)"]


@tex
def test_anchor_must_be_its_location(two_master_font):
    with pytest.raises(ValueError):
        measure_point(two_master_font, DEFAULT, anchor="cmb10")


@tex
def test_interior_point_serial_equals_pool(two_master_font):
    loc = Location(550, 100, 10, 0)
    r = measure_point(two_master_font, loc)
    assert r.anchor is None
    assert 0 < r.worst < float("inf") and r.worst_glyph
    assert r.failures == [f for f in r.failures if "units" in f]
    assert (r.worst > INTERP_UNITS) == bool(r.failures)
    s = measure_point(two_master_font, loc, workers=1)
    assert (s.worst, s.worst_glyph, s.failures) == (r.worst, r.worst_glyph, r.failures)


@tex
def test_interior_distance_is_tight_distance(two_master_font):
    from tools.build.glyphs import glyph_identity
    from tools.check.compare import tight_distance
    from tools.space.branches import forced_for
    from tools.space.generate import chars_at

    loc = Location(550, 100, 10, 0)
    glyphs = instance(two_master_font, loc)
    chars = chars_at(loc, forced=forced_for(loc))
    for code in (ord("c"), ord("i"), 25):  # 25: germandbls
        ch = chars[code]
        out = glyphs[glyph_identity(ch.name)[0]]
        assert interior_distance(ch, out) == tight_distance(ch, out)
