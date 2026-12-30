"""Quadratic, integer master outlines (tools/build/quantize.py)."""

import math

import numpy as np
import pytest
import ufoLib2
from fontTools.cu2qu.ufo import fonts_to_quadratic
from fontTools.misc.roundTools import otRound
from fontTools.pens.areaPen import AreaPen
from ufoLib2.objects import Contour, Point

from tools.build.quantize import (
    QUANT_UNITS,
    RESOLUTIONS,
    PolygonInk,
    _contours,
    _count,
    _polys,
    _spots,
    defects,
    glyph_polygons,
    quantize_across,
    quantize_fonts,
    quantize_glyph,
    quantize_masters,
)
from tools.check.compare import LOOSE_RES, TIGHT_RES

# cmr10's Sigma, its first contour as the engine draws it (UPM 2000; the
# two-master font of Task 11, 2026-12-28). At the inner join of the middle
# vertex (620.74, 581.91) the outline turns back, tangent to itself; rounded
# to the nearest integers after cu2qu (0.25 units) the arc's first quadratic
# turns past the line it left, a speck of reversed winding: the pinhole.
SIGMA = [
    (111.11146361503575, 1344.4428425595213, "curve"),
    (111.11146361503575, 1327.7753057882308, "line"),
    (111.11146361503575, 1323.268611984081, None),
    (112.48166380119822, 1318.8684231377383, None),
    (115.04029129722774, 1315.1584751083283, "curve"),
    (620.7385247580168, 581.9082187241987, "line"),
    (614.9413965308673, 590.3139165444951, None),
    (615.6183088441236, 601.5883831139816, None),
    (622.3795139261522, 609.240086020322, "curve"),
    (116.68127926299265, 36.93796611234064, "line"),
    (104.00494818260734, 22.592074292248498, None),
    (114.19035830822175, 3.516701725360434e-15, None),
    (133.3343908451072, 0.0, "curve"),
    (155.57711630193222, 0.0, "line"),
    (161.94769071448573, 3.9008517815318484e-16, None),
    (168.01192394426437, 2.734000324848311, None),
    (172.23023429514546, 7.50789560329034, "curve"),
    (756.4002871826709, 668.617873545683, "line"),
    (763.1614604638888, 676.2695471528403, None),
    (763.8383938035182, 687.5439566186944, None),
    (758.0413299769772, 695.9496466034686, "curve"),
    (313.59547551683414, 1340.3920474175654, "line"),
    (316.1540640087462, 1336.6821173037795, None),
    (317.52424178413753, 1332.2819626999694, None),
    (317.52424178413753, 1327.7753057882308, "curve"),
    (317.52424178413753, 1344.4428425595213, "line"),
    (317.52424178413753, 1356.7162263652892, None),
    (307.57469835983403, 1366.6657697895928, None),
    (295.3013145540661, 1366.6657697895928, "curve"),
    (133.3343908451072, 1366.6657697895928, "line"),
    (121.06100703933926, 1366.6657697895928, None),
    (111.11146361503575, 1356.7162263652892, None),
]
CU2QU = 0.25  # units, as the build


def font_with(name, *contours) -> ufoLib2.Font:
    font = ufoLib2.Font()
    glyph = font.newGlyph(name)
    for pts in contours:
        glyph.contours.append(Contour(points=[Point(x, y, type=t) for x, y, t in pts]))
    return font


def scaled(pts, k, dx):
    """`pts` stretched by k in x and moved dx: the second master of the tests."""
    return [(x * k + dx, y * 1.01 - 3.6, t) for x, y, t in pts]


def font_with_two(pts) -> ufoLib2.Font:
    """One font, glyphs "Sigma" and "Sigma2", both drawn from `pts`."""
    font = font_with("Sigma", pts)
    font.newGlyph("Sigma2").contours.append(Contour(points=[Point(x, y, type=t) for x, y, t in pts]))
    return font


def points(glyph) -> int:
    return sum(len(c.points) for c in glyph.contours)


def square(x0, y0, size, ccw=True):
    pts = [(x0, y0), (x0 + size, y0), (x0 + size, y0 + size), (x0, y0 + size)]
    return [(x, y, "line") for x, y in (pts if ccw else pts[::-1])]


def sigma_quadratic():
    """(the cubic outline as polylines, the cu2qu contours, on-curve flags)."""
    font = font_with("Sigma", SIGMA)
    ref = glyph_polygons(font["Sigma"])
    fonts_to_quadratic([font], max_err=CU2QU, reverse_direction=True, remember_curve_type=False)
    floats, on = _contours(font["Sigma"])
    return ref, floats, on


def plain(floats):
    return [[(otRound(x), otRound(y)) for x, y in pts] for pts in floats]


def test_resolutions_are_the_checks():
    assert RESOLUTIONS == (TIGHT_RES, LOOSE_RES)
    assert QUANT_UNITS == 1.5


def test_no_defects_for_the_same_outline():
    ref = glyph_polygons(font_with("x", square(0, 0, 100))["x"])
    assert _count(defects(ref, ref)) == 0


def test_an_edge_moved_by_rounding_is_no_defect():
    ref = glyph_polygons(font_with("x", square(0.4, 0.4, 100.2))["x"])
    moved = glyph_polygons(font_with("x", square(0, 0, 101))["x"])
    assert _count(defects(ref, moved)) == 0


def test_a_hole_away_from_the_edges_is_a_defect():
    ref = glyph_polygons(font_with("x", square(0, 0, 100))["x"])
    holed = glyph_polygons(font_with("x", square(0, 0, 100), square(49, 49, 2, ccw=False))["x"])
    found = defects(ref, holed)
    assert [res for res, _, _ in found] == list(RESOLUTIONS)
    assert all(mask.sum() > 0 for _, mask, _ in found)


def test_quadratic_polylines_follow_implied_on_curves():
    """Four off-curve points and no on-curve one: TrueType's circle, the
    on-curve points implied midway."""
    offs = [(100, 100), (-100, 100), (-100, -100), (100, -100)]
    (poly,) = _polys([offs], [[False] * 4])
    area = 0.5 * float(poly[:-1, 0] @ poly[1:, 1] - poly[:-1, 1] @ poly[1:, 0])
    glyph = ufoLib2.Font().newGlyph("o")
    glyph.contours.append(Contour(points=[Point(x, y) for x, y in offs]))
    pen = AreaPen()
    glyph.draw(pen)
    assert area == pytest.approx(pen.value, rel=1e-3)
    assert np.allclose(poly[0], poly[-1])


def test_plain_rounding_pierces_the_sigma():
    ref, floats, on = sigma_quadratic()
    assert _count(defects(ref, _polys(plain(floats), on))) > 0


def test_quantized_sigma_has_no_defect_and_stays_within_a_unit():
    ref, floats, on = sigma_quadratic()
    q, left = quantize_glyph(ref, floats, on)
    assert left == 0
    assert _count(defects(ref, _polys(q, on))) == 0
    for qs, fs in zip(q, floats):
        for (x, y), (fx, fy) in zip(qs, fs):
            assert isinstance(x, int) and isinstance(y, int)
            assert x in (math.floor(fx), math.ceil(fx)) and y in (math.floor(fy), math.ceil(fy))
    moved = sum(p != r for qs, rs in zip(q, plain(floats)) for p, r in zip(qs, rs))
    assert 1 <= moved <= 3


def test_quantize_masters_interpolatable_integers_truetype_direction():
    a = font_with("Sigma", SIGMA)
    b = font_with("Sigma", scaled(SIGMA, 1.2, 7.3))
    areas = []
    for f in (a, b):
        pen = AreaPen()
        f["Sigma"].draw(pen)
        areas.append(pen.value)
    left = quantize_masters([a, b], CU2QU, workers=1)
    assert left == {}
    (ca,), (cb,) = a["Sigma"].contours, b["Sigma"].contours
    assert [p.type for p in ca.points] == [p.type for p in cb.points]
    assert "curve" not in {p.type for p in ca.points}
    for c in (ca, cb):
        assert all(isinstance(p.x, int) and isinstance(p.y, int) for p in c.points)
    for f, before in zip((a, b), areas):
        pen = AreaPen()
        f["Sigma"].draw(pen)
        assert pen.value * before < 0  # turned round: TrueType's direction
        assert abs(pen.value) == pytest.approx(abs(before), rel=5e-3)


def test_quantize_fonts_per_glyph_tolerance_and_cache(tmp_path):
    """Each glyph at its own tolerance (the rest at max_err); a second run
    reads every glyph from the cache, its CPU seconds the first run's."""

    def fresh():
        return [font_with_two(SIGMA), font_with_two(scaled(SIGMA, 1.2, 7.3))]

    a = quantize_fonts(fresh(), 0.25, workers=1, tolerances={"Sigma": 1.0}, cache=tmp_path)
    assert a.tolerances == {"Sigma": 1.0, "Sigma2": 0.25}
    assert (a.computed, a.cached) == (2, 0)
    fs = fresh()
    b = quantize_fonts(fs, 0.25, workers=1, tolerances={"Sigma": 1.0}, cache=tmp_path)
    assert (b.computed, b.cached) == (0, 2) and b.cpu_seconds == a.cpu_seconds
    assert points(fs[0]["Sigma"]) < points(fs[0]["Sigma2"])  # looser: fewer points
    assert b.left == a.left == {} and b.merged_knots == 0


def test_quantize_fonts_refuses_masters_with_other_glyphs():
    """A glyph missing from some master: an error naming it, not the glyph
    left cubic in the others."""
    a, b = font_with_two(SIGMA), font_with("Sigma", scaled(SIGMA, 1.2, 7.3))
    b.newGlyph("extra")
    with pytest.raises(ValueError, match="Sigma2.*extra|extra.*Sigma2"):
        quantize_fonts([a, b], CU2QU, workers=1)
    assert any(p.type == "curve" for p in a["Sigma"].contours[0].points)  # nothing converted


def test_quantize_masters_is_quantize_fonts_left():
    """The old entry point: the same coordinates, its defects as before."""
    a, b = font_with_two(SIGMA), font_with_two(scaled(SIGMA, 1.2, 7.3))
    c, d = font_with_two(SIGMA), font_with_two(scaled(SIGMA, 1.2, 7.3))
    assert quantize_masters([a, b], CU2QU, workers=1) == quantize_fonts([c, d], CU2QU, workers=1).left
    for x, y in ((a, c), (b, d)):
        for name in ("Sigma", "Sigma2"):
            assert [[(p.x, p.y, p.type) for p in k.points] for k in x[name].contours] == [
                [(p.x, p.y, p.type) for p in k.points] for k in y[name].contours
            ]


def test_quantize_across_a_fractional_weight():
    """Three masters, the third taking half the second's delta: its
    coordinates are the first's plus half the second's delta plus whole
    numbers, and the first two are integers."""
    fonts = [
        font_with("Sigma", [(x * f + 7.3 * f, y * f, t) for x, y, t in SIGMA]) for f in (1.0, 1.13, 1.071)
    ]
    refs = [glyph_polygons(f["Sigma"]) for f in fonts]
    fonts_to_quadratic(fonts, max_err=CU2QU, reverse_direction=True, remember_curve_type=False)
    floats, on = zip(*(_contours(f["Sigma"]) for f in fonts))
    model = ([0, 1, 2], [{}, {0: 1.0}, {0: 1.0, 1: 0.5}])
    coords, left = quantize_across(refs, list(floats), on[0], model)
    assert left == [0, 0, 0]
    a, b, c = (np.array([p for ct in q for p in ct], dtype=float) for q in coords)
    assert np.all(a == np.round(a)) and np.all(b == np.round(b))
    whole = c - (a + 0.5 * (b - a))
    assert np.allclose(whole, np.round(whole))
    assert not np.all(c == np.round(c))  # the base has halves
    f = np.array([p for ct in floats[2] for p in ct])
    assert np.abs(c - f).max() <= 1.0


def _notch(tip_y):
    """A square with a narrow V cut up into it from below, its tip at (50, tip_y)."""
    return [np.array([(0, 0), (40, 0), (50, tip_y), (60, 0), (100, 0), (100, 100), (0, 100), (0, 0)], dtype=float)]


def test_a_retracted_wedge_tip_is_a_defect():
    """Every changed pixel lies within half a unit of the reference's edge,
    but the tip of the cut has moved 6 units: the check's distance (between
    the two boundaries, both ways) sees it, and so must quantize."""
    ref, moved = _notch(80), _notch(74)
    found = defects(ref, moved)
    assert [res for res, mask, _ in found if mask.any()] == list(RESOLUTIONS)
    assert _count(defects(ref, _notch(79.5))) == 0


# A stem and a diagonal stroke that leaves it at a shallow angle (1 in 4),
# as in an M: a white wedge between them above their crossing, at about
# (20.45, 39.6). Rounded, the edges move by half a unit and the crossing by
# 3; the points that place it are 40 units and more away.
CROTCH = [
    [(0.0, 0.0), (20.45, 0.0), (20.45, 400.0), (0.0, 400.0)],
    [(10.55, 0.0), (30.55, 0.0), (130.45, 400.0), (110.45, 400.0)],
]


def _tight_count(found) -> int:
    return sum(int(mask.sum()) for res, mask, _ in found if res == TIGHT_RES)


def test_repair_reaches_the_ends_of_long_edges():
    """The tight check's pixels are all repaired. At LOOSE_RES a pixel stays:
    a unit-wide pixel row samples the 1-in-4 wedge's tip 4 units at a time,
    and no lattice choice puts it within 1.5 (6 units are allowed there)."""
    on = [[True] * 4, [True] * 4]
    ref = _polys(CROTCH, on)
    plain = [[(otRound(x), otRound(y)) for x, y in c] for c in CROTCH]
    found = defects(ref, _polys(plain, on))
    assert _tight_count(found) > 0
    spot = np.vstack(_spots(found)).mean(axis=0)
    assert min(math.dist(spot, p) for c in CROTCH for p in c) > 30
    q, left = quantize_glyph(ref, CROTCH, on)
    assert _tight_count(defects(ref, _polys(q, on))) == 0
    assert left <= 1
    for c, qc in zip(CROTCH, q):
        for (fx, fy), (x, y) in zip(c, qc):
            assert x in (math.floor(fx), math.ceil(fx)) and y in (math.floor(fy), math.ceil(fy))


def sigma_1000():
    """The Sigma at UPM 1000 (halved, shifted 0.27 units), after cu2qu at
    the same error in 2000-unit terms: rounded to UPM 1000's integers, its
    cusp pierces the ink (four specks; cmb10's at Task 13's UPM 1000 build
    measured 28.66 units, its stroke's half width)."""
    font = font_with("Sigma", [(x / 2 + 0.27, y / 2, t) for x, y, t in SIGMA])
    ref = glyph_polygons(font["Sigma"])
    fonts_to_quadratic([font], max_err=CU2QU / 2, reverse_direction=True, remember_curve_type=False)
    floats, on = _contours(font["Sigma"])
    return ref, floats, on


def test_defects_and_repair_follow_the_upm():
    """Pixels and distances are the check's, in 2000-unit terms: at UPM 1000
    a font unit is two of them, twice the pixels (with UPM 2000's, cmb10's
    speck was a quarter of a pixel and went unseen)."""
    ref, floats, on = sigma_1000()
    assert _count(defects(ref, _polys(plain(floats), on), upm=1000)) > _count(
        defects(ref, _polys(plain(floats), on))
    )
    assert _count(defects(ref, _polys(plain(floats), on), upm=1000)) > 0
    q, left = quantize_glyph(ref, floats, on, upm=1000)
    assert left == 0
    assert _count(defects(ref, _polys(q, on), upm=1000)) == 0


# The engine's outline 1.9 units inside the paint's (x 100.4 against 102.3):
# within the tight check, but plain rounding (to 100) takes it to 2.3 units,
# though it moves the edge less than half a unit from the engine's.
ENGINE_EDGE = [[(0.0, 0.0), (100.4, 0.0), (100.4, 100.0), (0.0, 100.0)]]
PAINT_EDGE = [np.array([(0.0, 0.0), (102.3, 0.0), (102.3, 100.0), (0.0, 100.0)])]


def test_with_the_paint_rounding_keeps_within_the_tight_check():
    on = [[True] * 4]
    ref = _polys(ENGINE_EDGE, on)
    paint = PolygonInk(PAINT_EDGE)
    rounded = _polys(plain(ENGINE_EDGE), on)
    assert _count(defects(ref, rounded)) == 0
    assert _count(defects(ref, rounded, reference=paint)) > 0
    q, left = quantize_glyph(ref, ENGINE_EDGE, on, reference=paint)
    assert left == 0
    assert q == [[(0, 0), (101, 0), (101, 100), (0, 100)]]


def test_a_reference_the_engine_misses_too_is_left_as_it_is():
    """Where the engine's own outline is past the check, no rounding helps:
    quantize counts the pixels left and keeps to the floor or ceiling."""
    on = [[True] * 4]
    far = [np.array([(0.0, 0.0), (106.0, 0.0), (106.0, 100.0), (0.0, 100.0)])]
    ref = _polys(ENGINE_EDGE, on)
    q, left = quantize_glyph(ref, ENGINE_EDGE, on, reference=PolygonInk(far))
    assert left > 0
    for (fx, fy), (x, y) in zip(ENGINE_EDGE[0], q[0]):
        assert x in (math.floor(fx), math.ceil(fx)) and y in (math.floor(fy), math.ceil(fy))


def slanted_b():
    """The B of the slanted anchor at 10 pt (the engine's cubics; cu2qu's
    quadratics, 0.25 units), 2026-12-28: its bowls cross at a shallow angle
    near (1021, 713.5), a white sliver under a pixel thick between them."""
    import json
    from pathlib import Path

    data = json.loads((Path(__file__).parent / "data" / "B-slanted-crotch.json").read_text())
    font = font_with("B", *[[(x, y, t) for x, y, t in c] for c in data["cubic"]])
    ref = glyph_polygons(font["B"])
    floats = [[(x, y) for x, y, _ in c] for c in data["quadratic"]]
    on = [[o for _, _, o in c] for c in data["quadratic"]]
    return ref, floats, on


def _loose_distance(ref, polys):
    from tools.check.compare import boundary_distance
    from tools.check.raster import winding

    box = (800, 600, 1200, 800)
    return boundary_distance(winding(ref, LOOSE_RES, box) != 0, winding(polys, LOOSE_RES, box) != 0, LOOSE_RES)


def test_the_slit_of_a_slanted_crotch_is_repaired():
    """Plainly rounded, the sliver at the crotch grows two pixels along its
    row at LOOSE_RES (METAFONT's pixels, which fill it): the loose check
    went from 4.12 to 6.08. No single point's move undoes it; a pair does."""
    ref, floats, on = slanted_b()
    assert _loose_distance(ref, _polys(plain(floats), on)) == 2.0
    assert [res for res, mask, _ in defects(ref, _polys(plain(floats), on)) if mask.any()] == [LOOSE_RES]
    q, left = quantize_glyph(ref, floats, on)
    assert left == 0
    assert _loose_distance(ref, _polys(q, on)) <= QUANT_UNITS


def _half_model():
    """The model order and weights (master_model's Model) of DEFAULT, a
    wght master, an opsz master and a master inside both regions (the
    HALF_LOCS of test_variable): the wght master's delta weighs 0.5 at the
    interior master, the opsz master's 0.2747."""
    return [0, 1, 2, 3], [{}, {0: 1.0}, {0: 1.0}, {0: 1.0, 1: 0.5, 2: 0.2747}]


def _advance_at(i, deltas, model):
    order, weights = model
    k = order.index(i)
    return otRound(deltas[k] + sum(w * deltas[j] for j, w in weights[k].items()))


def test_advance_deltas_round_to_the_widths_on_a_half():
    """200 + 0.5 * 1 at the interior master: varLib's delta, round(-0.5) =
    0, leaves 200.5 (rounds to 201); advance_deltas takes -1 (199.5, which
    rounds to 200)."""
    from tools.build.quantize import advance_deltas

    model = _half_model()
    widths = [200, 201, 200, 200]
    assert _advance_at(3, [200, 1, 0, round(200 - 200.5)], model) == 201
    d = advance_deltas(widths, model)
    assert d[3] == -1
    assert [_advance_at(i, d, model) for i in range(4)] == widths


def test_advance_deltas_follow_the_models_weights():
    """With the opsz master's share at 0.6 (as the font's arithmetic might
    have it), 200 + 0.5 * 2 + 0.6 * 1 = 201.6: the delta is taken with
    that weight, not with the 0.2747 that would leave 201.27."""
    from tools.build.quantize import advance_deltas

    order, weights = _half_model()
    model = (order, weights[:3] + [{0: 1.0, 1: 0.5, 2: 0.6}])
    widths = [200, 202, 201, 201]
    d = advance_deltas(widths, model)
    assert d[3] == -1
    assert [_advance_at(i, d, model) for i in range(4)] == widths


def test_master_model_is_the_fonts_arithmetic(tmp_path):
    """At wght 550 opsz 12 (opsz normalized 1/7, not a multiple of 2**-14)
    the font's weight of the opsz 17.28 master's delta is not
    VariationModel's: it is the scalar at the F2Dot14 location against the
    F2Dot14 region. The wght master's (0.375 of 0.75) is exactly 0.5 in both."""
    from fontTools.misc.fixedTools import floatToFixedToFloat as f2
    from tools.build.quantize import master_model, variation_model
    from tools.build.variable import designspace
    from tools.space.axes import Location
    from tools.space.masters import Master

    locs = [Location(400, 100, 10, 0), Location(700, 100, 10, 0), Location(400, 100, 17.28, 0), Location(550, 100, 12, 0)]
    sources = []
    for i, loc in enumerate(locs):
        font = ufoLib2.Font()
        path = tmp_path / f"m{i}.ufo"
        font.save(path)
        sources.append((Master(loc, {}, {}), path))
    doc = designspace(sources)
    order, weights = master_model(doc)
    vm = variation_model(doc)
    k, w, o = order.index(3), order.index(1), order.index(2)
    assert weights[k][w] == vm.deltaWeights[k][w] == pytest.approx(0.5)
    assert vm.deltaWeights[k][o] == pytest.approx(2 / 7.28)
    assert weights[k][o] == f2(2 / 14, 14) / f2(7.28 / 14, 14)
    assert weights[k][o] != vm.deltaWeights[k][o]


def test_master_scalars_refuse_an_axis_map(tmp_path):
    """The scalars normalize each location without avar: a designspace axis
    with a map would be read wrong, so it is refused."""
    from tools.build.quantize import master_scalars
    from tools.build.variable import designspace
    from tools.space.axes import Location
    from tools.space.masters import Master

    sources = []
    for i, loc in enumerate([Location(400, 100, 10, 0), Location(700, 100, 10, 0)]):
        path = tmp_path / f"m{i}.ufo"
        ufoLib2.Font().save(path)
        sources.append((Master(loc, {}, {}), path))
    doc = designspace(sources)
    assert master_scalars(doc)  # no map: fine
    doc.axes[0].map = [(300, 300), (400, 450), (800, 800)]
    with pytest.raises(ValueError, match="map"):
        master_scalars(doc)
