import numpy as np
import pytest
import ufoLib2
from fontTools.pens.areaPen import AreaPen
from fontTools.pens.pointPen import PointToSegmentPen

from tools.build.glyphs import PHASE1_SCOPE, glyph_identity
from tools.build.ufo import AREA_NOISE, write_ufo
from tools.geom.engine import build_outline
from tools.geom.outline import Contour, Element, Outline, Piece
from tools.space.axes import ANCHORS, DEFAULT

tex = pytest.mark.tex


def signed_area(contour) -> float:
    """Positive when counter-clockwise."""
    pen = AreaPen()
    segments = PointToSegmentPen(pen)
    contour.drawPoints(segments)
    return pen.value


def square(x0, size, ccw=True) -> Contour:
    """A square of four line cubics, one element each, starting at (x0, 0)."""
    pts = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], dtype=float) * size + (x0, 0)
    if not ccw:
        pts = pts[[0, 3, 2, 1]]
    elements = []
    for i in range(4):
        a, b = pts[i], pts[(i + 1) % 4]
        cubic = np.array([a, a + (b - a) / 3, b - (b - a) / 3, b])
        elements.append(Element("seg", i, cubic[None]))
    return Contour(elements)


def outline(name, *contours, advance=1000.0) -> Outline:
    return Outline(0, name, advance, [Piece(3, "fill", list(contours))])


def on_points(contour) -> list[tuple[float, float]]:
    return [(p.x, p.y) for p in contour.points if p.segmentType]


def test_identities():
    assert glyph_identity("The letter a") == ("a", 0x61)
    assert glyph_identity("Uppercase Greek Delta") == ("Delta", 0x394)  # AGL name
    assert glyph_identity("Cross for Polish l and L") == ("polishcross", None)
    assert len(PHASE1_SCOPE) == 91


def test_names_uv2agl_lacks():
    assert glyph_identity("Uppercase Greek Omega") == ("Omega", 0x3A9)
    assert glyph_identity("Dotless letter j") == ("dotlessj", 0x237)
    assert glyph_identity("The ligature ff") == ("f_f", 0xFB00)
    assert glyph_identity("The ligature fi") == ("f_i", 0xFB01)
    assert glyph_identity("The ligature fl") == ("f_l", 0xFB02)
    assert glyph_identity("The ligature ffi") == ("f_f_i", 0xFB03)
    assert glyph_identity("The ligature ffl") == ("f_f_l", 0xFB04)


def test_unknown_name_is_a_key_error():
    for name in ["The letter ab", "The numeral 10", "Nonsense"]:
        with pytest.raises(KeyError):
            glyph_identity(name)


def test_write_keeps_the_engines_direction_and_start(tmp_path):
    # the engine's direction is PostScript's: outer counter-clockwise, hole
    # clockwise; the UFO gets the contours as they are, from the same point
    o = outline("The letter o", square(0, 100, ccw=True), square(25, 50, ccw=False))
    write_ufo("cmr10", [o], tmp_path / "t.ufo")
    outer, hole = ufoLib2.Font.open(tmp_path / "t.ufo")["o"]
    assert signed_area(outer) == pytest.approx(10000)
    assert signed_area(hole) == pytest.approx(-2500)
    assert on_points(outer) == [(0, 0), (100, 0), (100, 100), (0, 100)]
    assert on_points(hole) == [(25, 0), (25, 50), (75, 50), (75, 0)]


@pytest.mark.parametrize("outer_ccw, hole_ccw", [(False, False), (True, True)])
def test_a_contour_against_postscript_direction_raises(tmp_path, outer_ccw, hole_ccw):
    # write_ufo never turns a contour round: the engine decides direction
    o = outline("The letter o", square(0, 100, outer_ccw), square(25, 50, hole_ccw))
    with pytest.raises(ValueError, match="direction"):
        write_ufo("cmr10", [o], tmp_path / "t.ufo")


@pytest.mark.parametrize("hole", [False, True])
def test_a_zero_area_contour_is_never_turned_round(tmp_path, hole):
    # a null-pen stroke out and back along one line: its area's sign is noise
    flat = Contour(
        [
            Element("seg", 0, np.array([[(0, 0), (10, 1e-9), (20, 0), (30, 0)]])),
            Element("seg", 1, np.array([[(30, 0), (20, 0), (10, 0), (0, 0)]])),
        ]
    )
    assert abs(flat.area()) < AREA_NOISE
    contours = [square(0, 100), flat] if hole else [flat]
    write_ufo("cmr10", [outline("The letter o", *contours)], tmp_path / "t.ufo")
    written = ufoLib2.Font.open(tmp_path / "t.ufo")["o"][-1]
    assert on_points(written) == [(0, 0), (30, 0)]
    assert (written.points[1].x, written.points[1].y) == pytest.approx((10, 1e-9))


def test_round_trip_keeps_cubics_identifiers_and_info(tmp_path):
    o = outline("The letter o", square(0, 100), square(25, 50, ccw=False), advance=555.6)
    cross = outline("Cross for Polish l and L", square(0, 10))
    write_ufo("cmr10", [o, cross], tmp_path / "t.ufo")
    font = ufoLib2.Font.open(tmp_path / "t.ufo")
    assert font.info.unitsPerEm == 2000
    assert font.info.familyName == "Computer Postmodern"
    assert font.info.styleName == "cmr10"
    assert font["o"].width == 556
    assert font["o"].unicodes == [0x6F]
    assert font["polishcross"].unicodes == []
    assert [c.identifier for c in font["o"]] == ["p3c0", "p3c1"]
    for c in font["o"]:
        assert [p.segmentType for p in c.points] == ["curve", None, None] * 4


def test_two_names_for_one_glyph_raise(tmp_path):
    a = outline("The letter a", square(0, 10))
    with pytest.raises(ValueError, match="'a'"):
        write_ufo("cmr10", [a, a], tmp_path / "t.ufo")
    assert not (tmp_path / "t.ufo").exists()


def test_a_gap_in_a_contour_raises(tmp_path):
    broken = square(0, 10)
    broken.elements[1].segs[0, 0] += 1
    with pytest.raises(ValueError, match="open"):
        write_ufo("cmr10", [outline("The letter a", broken)], tmp_path / "t.ufo")


@tex
def test_every_cmr10_and_cmr5_name_has_an_identity(cmr10, cmr5):
    for font in (cmr10, cmr5):
        names = [glyph_identity(ch.name)[0] for ch in font.values()]
        assert len(names) == len(set(names))
        assert PHASE1_SCOPE <= {ch.name for ch in font.values()}


@tex
def test_ufo_round_trip_delta_orientation(tmp_path, cmr10):
    write_ufo("cmr10", [build_outline(cmr10[1])], tmp_path / "t.ufo")
    g = ufoLib2.Font.open(tmp_path / "t.ufo")["Delta"]
    areas = [signed_area(c) for c in g]  # fontTools AreaPen per contour
    assert len(areas) == 2 and max(areas) > 0 > min(areas)
    assert g.width == round(build_outline(cmr10[1]).advance)


@tex
def test_scope_round_trip_matches_the_outlines(tmp_path, cmr10):
    outlines = [build_outline(c) for c in cmr10.values() if c.name in PHASE1_SCOPE]
    write_ufo("cmr10", outlines, tmp_path / "t.ufo")
    font = ufoLib2.Font.open(tmp_path / "t.ufo")
    assert len(font) == 91 + 2  # and the two spaces
    for o in outlines:
        glyph = font[glyph_identity(o.name)[0]]
        want = [
            (f"p{p.ordinal}c{j}", j, c)
            for p in o.pieces
            for j, c in enumerate(p.contours)
        ]
        assert len(glyph) == len(want)
        for got, (identifier, j, c) in zip(glyph, want):
            assert got.identifier == identifier
            types = [p.segmentType for p in got.points]
            assert types == ["curve", None, None] * len(c.segs())
            assert (signed_area(got) > 0) == (j == 0) or abs(c.area()) < AREA_NOISE
            # as the engine made it: same points, same order, same start
            xy = np.array([(p.x, p.y) for p in got.points])
            np.testing.assert_allclose(xy, c.segs()[:, :3].reshape(-1, 2))


def test_crossing_stroke_pieces_have_their_ordinal_in_the_identifier(tmp_path):
    o = Outline(
        0,
        "The letter o",
        1000.0,
        [Piece(3, "filldraw", [square(0, 10)]), Piece(3.007, "draw", [square(5, 10)])],
    )
    write_ufo("cmr10", [o], tmp_path / "t.ufo")
    font = ufoLib2.Font.open(tmp_path / "t.ufo")
    assert [c.identifier for c in font["o"]] == ["p3c0", "p3.007c0"]


@pytest.mark.parametrize("straight", [0, 1, 3])  # 3: the closing segment
def test_line_element_written_as_line(tmp_path, straight):
    contour = square(0, 100)
    contour.elements[straight].line = True
    write_ufo("cmr10", [outline("The letter o", contour)], tmp_path / "t.ufo")
    (got,) = ufoLib2.Font.open(tmp_path / "t.ufo")["o"]
    # a point's type is that of the segment ending on it
    want = []
    for i in range(4):
        want.append("line" if (i - 1) % 4 == straight else "curve")
        if i != straight:
            want += [None, None]
    assert [p.segmentType for p in got.points] == want
    assert on_points(got) == [(0, 0), (100, 0), (100, 100), (0, 100)]
    assert signed_area(got) == pytest.approx(10000)


def test_a_line_element_of_two_cubics_is_two_lines(tmp_path):
    contour = square(0, 100)
    a, mid, b = np.array([(0, 0), (50, 0), (100, 0)], dtype=float)
    halves = [[p, p + (q - p) / 3, q - (q - p) / 3, q] for p, q in [(a, mid), (mid, b)]]
    contour.elements[0] = Element("seg", 0, np.array(halves))
    contour.elements[0].line = True
    write_ufo("cmr10", [outline("The letter o", contour)], tmp_path / "t.ufo")
    (got,) = ufoLib2.Font.open(tmp_path / "t.ufo")["o"]
    assert [p.segmentType for p in got.points][:3] == ["curve", "line", "line"]
    assert on_points(got) == [(0, 0), (50, 0), (100, 0), (100, 100), (0, 100)]


def test_alternates_written(tmp_path):
    a = outline("The letter a", square(0, 100))
    seven = outline("The numeral 7", square(0, 100))
    alternates = {
        "a": outline("The letter a", square(0, 50), advance=555.6),
        "seven": outline("The numeral 7", square(0, 70)),
    }
    write_ufo("cmr10", [a, seven], tmp_path / "t.ufo", alternates=alternates)
    font = ufoLib2.Font.open(tmp_path / "t.ufo")
    assert sorted(font.keys()) == ["a", "a.alt", "seven", "seven.alt", "space", "uni00A0"]
    assert font["a"].unicodes == [0x61] and font["seven"].unicodes == [0x37]
    assert font["a.alt"].unicodes == [] and font["seven.alt"].unicodes == []
    assert font["a.alt"].width == 556
    assert on_points(font["a.alt"][0])[1] == (50, 0)
    assert on_points(font["a"][0])[1] == (100, 0)


def test_write_ufo_scales_outlines_to_the_upm(tmp_path):
    o = outline("The letter o", square(0, 100, ccw=True), advance=1001)
    write_ufo("cmr10", [o], tmp_path / "t.ufo", upm=1000)
    ufo = ufoLib2.Font.open(tmp_path / "t.ufo")
    assert ufo.info.unitsPerEm == 1000
    assert ufo["o"].width == 500
    assert on_points(ufo["o"][0]) == [(0, 0), (50, 0), (50, 50), (0, 50)]


@pytest.mark.parametrize("upm, advance", [(2000, 500), (1000, 250)])
def test_spaces_are_empty_and_a_quarter_em(tmp_path, upm, advance):
    write_ufo("cmr10", [outline("The letter o", square(0, 100))], tmp_path / "t.ufo", upm=upm)
    font = ufoLib2.Font.open(tmp_path / "t.ufo")
    for name, code_point in (("space", 0x20), ("uni00A0", 0xA0)):
        assert font[name].unicodes == [code_point]
        assert font[name].width == advance
        assert len(font[name].contours) == 0 and not font[name].components


@pytest.mark.parametrize("upm", [2000, 1000])
def test_vertical_metrics_are_texs_strut(tmp_path, upm):
    write_ufo("cmr10", [outline("The letter o", square(0, 100))], tmp_path / "t.ufo", upm=upm)
    info = ufoLib2.Font.open(tmp_path / "t.ufo").info
    up, down = 1700 * upm // 2000, 700 * upm // 2000
    assert (info.openTypeHheaAscender, info.openTypeHheaDescender, info.openTypeHheaLineGap) == (up, -down, 0)
    assert (info.openTypeOS2TypoAscender, info.openTypeOS2TypoDescender, info.openTypeOS2TypoLineGap) == (up, -down, 0)
    assert (info.openTypeOS2WinAscent, info.openTypeOS2WinDescent) == (up, down)
    assert info.openTypeOS2Selection == [7]  # USE_TYPO_METRICS


@pytest.mark.parametrize(
    "loc, x_height, cap_height",
    # Knuth's x_height# and cap_height# (in 36ths of a point, 10 pt) at UPM 2000
    [(DEFAULT, 155 / 36 * 200, 246 / 36 * 200), (ANCHORS["cmb10"], 160 / 36 * 200, 247 / 36 * 200)],
)
def test_x_and_cap_height_are_knuths(tmp_path, loc, x_height, cap_height):
    write_ufo("cmr10", [outline("The letter o", square(0, 100))], tmp_path / "t.ufo", loc=loc)
    info = ufoLib2.Font.open(tmp_path / "t.ufo").info
    assert (info.xHeight, info.capHeight) == (round(x_height), round(cap_height))


def test_kerning_and_features_written(tmp_path):
    write_ufo("t", [outline("The letter A", square(0, 10))], tmp_path / "t.ufo",
              kerning={("A", "A"): -56}, features="feature liga { } liga;")
    f = ufoLib2.Font.open(tmp_path / "t.ufo")
    assert dict(f.kerning) == {("A", "A"): -56} and "liga" in f.features.text


def test_kerning_scales_with_the_upm(tmp_path):
    write_ufo("t", [outline("The letter A", square(0, 10))], tmp_path / "t.ufo", upm=1000, kerning={("A", "A"): -55})
    assert dict(ufoLib2.Font.open(tmp_path / "t.ufo").kerning) == {("A", "A"): -28}
