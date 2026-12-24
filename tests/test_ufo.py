import numpy as np
import pytest
import ufoLib2
from fontTools.pens.areaPen import AreaPen
from fontTools.pens.pointPen import PointToSegmentPen

from tools.build.glyphs import PHASE1_SCOPE, glyph_identity
from tools.build.ufo import write_ufo
from tools.geom.engine import build_outline
from tools.geom.outline import Contour, Element, Outline, Piece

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


def test_write_turns_contours_to_postscript_keeping_the_start(tmp_path):
    # both wrong: the outer clockwise, the hole counter-clockwise
    o = outline("The letter o", square(0, 100, ccw=False), square(25, 50, ccw=True))
    write_ufo("cmr10", [o], tmp_path / "t.ufo")
    outer, hole = ufoLib2.Font.open(tmp_path / "t.ufo")["o"]
    assert signed_area(outer) == pytest.approx(10000)
    assert signed_area(hole) == pytest.approx(-2500)
    assert on_points(outer) == [(0, 0), (100, 0), (100, 100), (0, 100)]
    assert on_points(hole) == [(25, 0), (25, 50), (75, 50), (75, 0)]


def test_round_trip_keeps_cubics_identifiers_and_info(tmp_path):
    o = outline("The letter o", square(0, 100), square(25, 50, ccw=False), advance=555.6)
    cross = outline("Cross for Polish l and L", square(0, 10))
    write_ufo("cmr10", [o, cross], tmp_path / "t.ufo")
    font = ufoLib2.Font.open(tmp_path / "t.ufo")
    assert font.info.unitsPerEm == 2000
    assert font.info.familyName == "Almost Modern"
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
    assert len(font) == 91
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
            assert (signed_area(got) > 0) == (j == 0) or abs(c.area()) < 1e-6
            assert on_points(got)[0] == pytest.approx(tuple(c.segs()[0, 0]))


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
