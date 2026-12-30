"""Measuring a variable font against direct generation (tools/space/measure.py)."""

import dataclasses
import shutil

import numpy as np
import pytest
from fontTools.cu2qu import curve_to_quadratic
from fontTools.ttLib import TTFont

from tools.build.kerning import pair_subtables
from tools.check.compare import boundary_distance
from tools.check.raster import winding
from tools.geom.outline import Contour, Element, Outline, Piece
from tools.space.axes import ANCHORS, AXES, DEFAULT, Location
from tools.space import measure
from tools.space.branches import switch_rule
from tools.space.generate import chars_at
from tools.space.measure import (
    INTERP_UNITS,
    InstanceOutline,
    boundary_hausdorff,
    fvar_location,
    instance,
    interior_distance,
    measure_point,
    text_failures,
)

needs_tex = pytest.mark.skipif(shutil.which("mpost") is None, reason="needs MetaPost")


def tex(f):
    return pytest.mark.tex(needs_tex(f))


# --- no TeX ----------------------------------------------------------------


def test_interp_units():
    assert INTERP_UNITS == 80.0  # Jon, 2026-12-28 (was 20)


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
    loc = Location(*(max(AXES[t][0], min(AXES[t][1], getattr(loc, t))) for t in AXES))  # into the box
    assert box.contains(loc)
    glyphs = instance(two_master_font, loc)
    assert glyphs["a"].name == "a"
    assert all(np.array_equal(p, q) for p, q in zip(glyphs["a"].polygons(), glyphs["a.alt"].polygons()))
    plain = instance(two_master_font, DEFAULT)
    assert not all(
        p.shape == q.shape and np.array_equal(p, q)
        for p, q in zip(plain["a"].polygons(), plain["a.alt"].polygons())
    )


# At its own masters the font is exact: every check_glyph check passes. Before
# Task 10b it did not (the integer coordinates and cu2qu's 1 unit: a pinhole
# in cmr10's Sigma, a slit between its B's bowls, tight 2.06-2.55 on cmb10's
# # + 3 = m; notes/evidence/phase2/rounding.md).


@pytest.fixture(scope="module")
def at_masters(two_master_font):
    """measure_point at cmr10 and cmb10, by anchor."""
    return {a: measure_point(two_master_font, ANCHORS[a], anchor=a) for a in ("cmr10", "cmb10")}


@tex
def test_master_location_measures_zero(at_masters):
    r = at_masters["cmr10"]
    assert r.loc == DEFAULT
    assert r.failures == []


@tex
def test_second_master_measures_zero(at_masters):
    assert at_masters["cmb10"].failures == []


@tex
@pytest.mark.parametrize("anchor", ["cmr10", "cmb10"])
def test_anchor_advances_exact_at_fvar_coordinate(at_masters, anchor):
    """At the two masters (the font has no slant master, see below)."""
    r = at_masters[anchor]
    assert r.anchor == anchor and len(r.distances) > 120
    assert not any("advance" in f for f in r.failures)
    assert not any("not in" in f or "not generated" in f for f in r.failures)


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
    r = measure_point(two_master_font, loc, cache=False)
    assert r.anchor is None
    assert 0 < r.worst < float("inf") and r.worst_glyph
    assert r.failures == [f for f in r.failures if "units" in f]
    assert (r.worst > INTERP_UNITS) == bool(r.failures)
    s = measure_point(two_master_font, loc, workers=1, cache=False)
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


# --- running jobs (Task 12) -------------------------------------------------


def test_measure_points_with_one_worker_runs_in_this_process(monkeypatch):
    """workers=1 never starts a pool, so a caller can run measure_points in
    its own pool's workers."""
    import tools.space.measure as m

    def no_pool(*a, **k):
        raise AssertionError("a pool was started")

    calls = []

    def fake(ttf, loc, anchor=None, workers=None):
        calls.append(workers)
        return m.PointResult(loc, anchor, 0.0, "", [])

    monkeypatch.setattr(m, "run_parallel", no_pool)
    monkeypatch.setattr(m, "measure_point", fake)
    points = [(DEFAULT, "cmr10"), (Location(550, 100, 10, 0), None)]
    out = m.measure_points("font.ttf", points, workers=1)
    assert [r.loc for r in out] == [DEFAULT, Location(550, 100, 10, 0)]
    assert calls == [1, 1]


@pytest.mark.parametrize("workers", [1, 2])
def test_a_failing_comparison_names_its_glyph(workers):
    """In this process or in the pool, an exception in one glyph's job is
    that glyph's failure, prefixed with its name; the other glyphs go on."""
    from tools.space.measure import _run

    jobs = [(int, ("x",), {}), (divmod, (7, 2), {})]
    out = _run(jobs, workers, ["Sigma", "B"])
    d, failures = out[0][:2]
    assert d == float("inf")
    assert failures == ["Sigma: ValueError: invalid literal for int() with base 10: 'x'"]
    assert out[1][:2] == (3, 1)


# --- the cache (Task 12) ---------------------------------------------------


def test_edge_distance_does_not_depend_on_the_box():
    """A boundary as absolute pixel rows (edge) gives boundary_hausdorff's
    number, also when the two images were rasterised on different boxes."""
    from tools.space.measure import edge, edge_distance

    yy, xx = np.mgrid[:120, :160]
    a = (xx - 70) ** 2 + (yy - 60) ** 2 < 30**2
    b = (abs(xx - 80) < 25) & (abs(yy - 55) < 20)
    box = (-10, -20, 150, 100)  # (x0, y0, x1, y1): 160 wide, 120 high
    want = boundary_hausdorff(a, b, 2.0)
    assert edge_distance(edge(a, box), edge(b, box), 2.0) == want
    # b again on a box 7 pixels wider left and 5 higher at the top
    big = np.zeros((125, 167), bool)
    big[5:, 7:] = b
    big_box = (box[0] - 7, box[1], box[2], box[3] + 5)
    assert np.array_equal(
        sorted(map(tuple, edge(big, big_box))), sorted(map(tuple, edge(b, box)))
    )
    assert edge_distance(edge(a, box), edge(big, big_box), 2.0) == want


def test_outline_digest_sees_every_coordinate():
    from tools.space.measure import outline_digest

    seg = [np.array([(0, 0), (100, 0)], float), np.array([(100, 0), (50, 80), (0, 0)], float)]
    a = InstanceOutline("t", 116, 500, [seg])
    assert outline_digest(a) == outline_digest(InstanceOutline("t", 116, 500, [[s.copy() for s in seg]]))
    moved = [seg[0], np.array([(100, 0), (50, 81), (0, 0)], float)]
    assert outline_digest(a) != outline_digest(InstanceOutline("t", 116, 500, [moved]))
    assert outline_digest(a) != outline_digest(InstanceOutline("t", 116, 501, [seg]))


def test_point_cache_round_trip(tmp_path, monkeypatch):
    import tools.space.measure as m

    monkeypatch.setattr(m, "MEASURE_CACHE", tmp_path)
    c = m.PointCache("k")
    assert c.results() == {} and c.refs() == {}
    c.new_results[("a", "d1")] = (3.5, [])
    c.new_refs["a.alt"] = np.array([[1, 2], [3, 4]], np.int32)
    c.save()
    d = m.PointCache("k")
    assert d.results() == {("a", "d1"): (3.5, [])}
    assert np.array_equal(d.refs()["a.alt"], [[1, 2], [3, 4]])
    d.new_results[("b", "d2")] = (30.0, ["b: far"])
    d.save()
    assert set(m.PointCache("k").results()) == {("a", "d1"), ("b", "d2")}


@tex
@pytest.mark.parametrize("anchor", [None, "cmb10"])
def test_cached_point_equals_uncached(two_master_font, tmp_path, monkeypatch, anchor):
    """The comparisons from the cached references (an interior point's
    paint edge, an anchor's anchor_ref), and a second measurement read from
    the cache, give the uncached result exactly."""
    import tools.space.measure as m

    monkeypatch.setattr(m, "MEASURE_CACHE", tmp_path)
    loc = ANCHORS[anchor] if anchor else Location(600, 100, 10, 0)
    plain = m.measure_point(two_master_font, loc, anchor, cache=False)
    first = m.measure_point(two_master_font, loc, anchor)
    (key,) = [p.name for p in tmp_path.iterdir()]
    assert (tmp_path / key / "refs.pkl.z").exists()
    # the paint edge from the cache, every comparison made again
    (tmp_path / key / "results.pkl").unlink()
    second = m.measure_point(two_master_font, loc, anchor, workers=1)
    third = m.measure_point(two_master_font, loc, anchor, workers=1)  # all from results.pkl
    for r in (first, second, third):
        assert (r.worst, r.worst_glyph, r.failures, r.distances) == (
            plain.worst, plain.worst_glyph, plain.failures, plain.distances)


@tex
def test_anchor_check_is_check_glyph(two_master_font):
    """anchor_check from anchor_ref gives check_glyph's GlyphCheck, field by
    field, at cmb10 and at cmr5 (not a master: other distances, failures
    and topologies), every third glyph (all 256 took 18 min and agreed)."""
    from tools.build.glyphs import glyph_identity
    from tools.check.compare import check_glyph
    from tools.space.generate import chars_at, reference_at
    from tools.space.measure import anchor_check, anchor_ref

    for a in ("cmb10", "cmr5"):
        loc = ANCHORS[a]
        glyphs = instance(two_master_font, loc)
        chars = chars_at(loc)
        gf, _ = reference_at(loc)
        differ = []
        for code, ch in sorted(chars.items())[::3]:
            out = glyphs[glyph_identity(ch.name)[0]]
            want = check_glyph(ch, out, gf.chars.get(code))
            got = anchor_check(ch, out, anchor_ref(ch, gf.chars.get(code)))
            if repr(got) != repr(want):
                differ.append((a, ch.name, want, got))
        assert differ == []


def test_blank_spaces_need_no_generation(monkeypatch):
    """The space glyphs have no character of Knuth's behind them: blank, they
    are not "not generated"; any other glyph, and a space with ink, is."""
    import tools.space.measure as m

    def font(*names, inked=()):
        square = [np.array([[(0, 0), (1, 0), (1, 1), (0, 0)]], float)]
        return {n: m.InstanceOutline(n, -1, 500, square if n in inked else []) for n in names}

    monkeypatch.setattr(m, "chars_at", lambda loc, **kwargs: {})
    for glyphs, want in (
        (font(".notdef", "space", "uni00A0", "stray"), ["stray: not generated"]),
        (font("space", "uni00A0", inked=("space",)), ["space: not generated"]),
    ):
        monkeypatch.setattr(m, "instance", lambda ttf, loc, glyphs=glyphs: glyphs)
        r = m.measure_point(None, Location(550, 100, 10, 0), workers=1, cache=False)
        assert r.failures == want


def test_every_accepted_interior_point_is_a_test_point():
    # an entry whose location no longer is one (the wdth widening, Jon
    # 2026-12-29, moved the edge midpoints) accepts nothing and goes
    from tools.space.measure import ACCEPTED_INTERIOR
    from tools.space.place import test_points

    interior = {p for p, a in test_points() if a is None}
    assert all(loc in interior for loc, _ in ACCEPTED_INTERIOR)


ACCEPTED = [  # Jon, 2026-12-29: (location, glyph, measured units, ceiling)
    ((550, 80, 5, -12), "percent", 81.51, 82.0),
    ((550, 80, 5, 0), "percent", 82.01, 83.0),
    ((800, 80, 5, -6), "g", 99.77, 100.0),
    ((722.45, 92.21, 5.81, -3.33), "two", 93.69, 94.0),
]


def test_accepted_interior_is_jons_four():
    from tools.space.measure import ACCEPTED_INTERIOR
    from tools.space.axes import Location

    assert ACCEPTED_INTERIOR == {(Location(*loc), name): c for loc, name, _, c in ACCEPTED}


@pytest.mark.parametrize("loc, name, d, ceiling", ACCEPTED)
def test_accepted_interior_is_capped(loc, name, d, ceiling):
    from tools.space.measure import _interp_failure, accept_interior
    from tools.space.axes import Location

    loc = Location(*loc)
    f = [_interp_failure(name, d)]
    kept, note = accept_interior(loc, name, d, f)
    assert kept == [] and note.startswith(f"{name}: {d:.2f}")
    # past the ceiling, another glyph, another point, or another failure: not accepted
    over = ceiling + 0.5
    assert accept_interior(loc, name, over, [_interp_failure(name, over)])[0]
    other = "y" if name != "y" else "g"
    assert accept_interior(loc, other, d, [_interp_failure(other, d)])[0]
    moved = dataclasses.replace(loc, opsz=loc.opsz + 1)
    assert accept_interior(moved, name, d, f)[0] == f
    assert accept_interior(loc, name, d, [f"{name}: not in the font"])[0]


def test_anchor_point_key_covers_the_quotes_reference(monkeypatch):
    """reference_at merges the straight quotes' own METAFONT run, keyed by
    quote_driver_text's output; an anchor's point key must change with it,
    even when the overlay and knuth runs' keys do not."""
    from tools.space import generate, measure
    from tools.space.axes import params_at

    loc, params = ANCHORS["cmr10"], params_at(ANCHORS["cmr10"])
    before = [measure.point_key(loc, "cmr10"), measure.point_key(loc)]
    keys = [generate.cache_key(params, b, {}) for b in ("overlay", "knuth", "quotes")]
    real = generate.quote_driver_text
    monkeypatch.setattr(generate, "quote_driver_text", lambda p, omit=frozenset(): real(p, omit) + "% changed\n")
    after = [generate.cache_key(params, b, {}) for b in ("overlay", "knuth", "quotes")]
    assert after[:2] == keys[:2] and after[2] != keys[2]
    assert measure.point_key(loc, "cmr10") != before[0]
    assert measure.point_key(loc) == before[1]  # an interior point reads no reference


# --- kerns and ligatures at the anchors -------------------------------------


def bump_kern(font: TTFont, pair: tuple[str, str], by: int) -> None:
    """Add `by` to Value1.XAdvance of the record of `pair` that font_kerning
    reads (the first lookup's)."""
    first, second = pair
    for _, st in pair_subtables(font["GPOS"].table):
        if st.Format == 1 and first in st.Coverage.glyphs:
            ps = st.PairSet[st.Coverage.glyphs.index(first)]
            for rec in ps.PairValueRecord:
                if rec.SecondGlyph == second:
                    rec.Value1.XAdvance += by
                    return
    raise KeyError(pair)


@tex
@pytest.mark.parametrize("anchor", ["cmr10", "cmb10"])
def test_anchor_kerns_and_ligatures_are_knuths(two_master_font, anchor):
    loc = ANCHORS[anchor]
    assert text_failures(two_master_font, loc, anchor, chars_at(loc)) == []


@tex
def test_no_ligatures_at_cmr5(two_master_font):
    """cmr5 (ligs=1) has no f-ligatures, and the font turns `liga` off there
    (add_liga_off's FeatureVariations, which instancing applies). Only the
    ligatures: a font with no master off opsz 10 has cmr10's kerns at cmr5."""
    loc = ANCHORS["cmr5"]
    out = text_failures(two_master_font, loc, "cmr5", chars_at(loc))
    assert [f for f in out if f.startswith("liga: ")] == []


@tex
def test_a_kern_off_by_one_is_a_failure(two_master_font, tmp_path):
    f = TTFont(two_master_font)
    bump_kern(f, ("A", "V"), +1)
    f.save(tmp_path / "bad.ttf")
    out = text_failures(tmp_path / "bad.ttf", DEFAULT, "cmr10", chars_at(DEFAULT))
    assert out == ["A V: kern -221 != -222 (TFM)"]


@tex
def test_missing_ligatures_are_a_failure(two_master_font, monkeypatch):
    monkeypatch.setattr(measure, "font_ligatures", lambda font: {})
    assert any(f.startswith("liga: ") for f in text_failures(two_master_font, DEFAULT, "cmr10", chars_at(DEFAULT)))


@tex
def test_measure_point_reports_text_failures(two_master_font, monkeypatch):
    monkeypatch.setattr(measure, "text_failures", lambda *a: ["X Y: kern 1 != 0 (TFM)"])
    assert "X Y: kern 1 != 0 (TFM)" in measure_point(two_master_font, DEFAULT, anchor="cmr10").failures


@tex
def test_text_failures_come_after_the_glyphs(two_master_font, monkeypatch):
    """Views that show the first few failures show the outlines' first."""
    monkeypatch.setattr(measure, "text_failures", lambda *a: ["X Y: kern 1 != 0 (TFM)"])
    r = measure_point(two_master_font, ANCHORS["cmsl10"], anchor="cmsl10")
    # cmsl10 has outline failures here: the font has no slant master
    assert "ring: advance 1500 != 1617 (TFM 1617.290)" in r.failures
    assert r.failures[-1] == "X Y: kern 1 != 0 (TFM)" and r.failures.count("X Y: kern 1 != 0 (TFM)") == 1


@tex
def test_an_interior_point_has_no_text_failures(two_master_font, monkeypatch):
    def called(*a):
        raise AssertionError("text_failures at an interior point")

    monkeypatch.setattr(measure, "text_failures", called)
    measure_point(two_master_font, Location(550, 100, 10, 0))
