import pytest
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib.tables._g_l_y_f import Glyph
from fontTools.varLib.featureVars import addFeatureVariations
from fontTools.varLib.instancer import instantiateVariableFont

from tools.build.kerning import font_names, knuth_tfm
from tools.build.liga import (
    add_liga_off,
    font_ligatures,
    liga_fea,
    split_for_box,
    tfm_ligatures,
)
from tools.check.make_reference import MetafontError
from tools.space.axes import ANCHORS
from tools.space.generate import chars_at

NAMES = {0o13: "f_f", 0o14: "f_i", 0o15: "f_l", 0o16: "f_f_i", 0o17: "f_f_l",
         ord("f"): "f", ord("i"): "i", ord("l"): "l"}
FIVE = {("f", "f"): "f_f", ("f", "i"): "f_i", ("f", "l"): "f_l",
        ("f", "f", "i"): "f_f_i", ("f", "f", "l"): "f_f_l"}


def needs_tfm(font: str) -> None:
    """Skip without reference/<font> and METAFONT (knuth_tfm needs one)."""
    try:
        knuth_tfm(font)
    except MetafontError:
        pytest.skip(f"no reference TFM of {font}, no METAFONT")


@pytest.mark.parametrize("font", ["cmr10", "cmbx5"])
def test_tfm_ligatures_are_the_five(font):
    needs_tfm(font)
    assert tfm_ligatures(knuth_tfm(font), NAMES) == FIVE


def test_cmr5_has_none():
    needs_tfm("cmr5")
    assert tfm_ligatures(knuth_tfm("cmr5"), NAMES) == {}


@pytest.mark.tex
def test_cmr5_has_none_under_all_the_fonts_names():
    # its !` and ?` ligate to the codes the font names f_f_i and f_f_l
    needs_tfm("cmr5")
    names = font_names(chars_at(ANCHORS["cmr5"]))
    assert tfm_ligatures(knuth_tfm("cmr5"), names) == {}


def test_liga_fea_puts_three_letter_ligatures_first():
    lines = [l.strip() for l in liga_fea(FIVE).splitlines()]
    assert lines.index("sub f f i by f_f_i;") < lines.index("sub f f by f_f;")
    assert lines.index("sub f f l by f_f_l;") < lines.index("sub f f by f_f;")
    assert sum(l.startswith("sub ") for l in lines) == 5 and "feature liga {" in lines


def test_split_for_box():
    box = {"opsz": (-1.0, -0.9), "wght": (-1.0, 0.5)}
    r1, r2 = {"wght": (0.3, 1.0)}, {"wght": (0.6, 1.0), "opsz": (-1.0, -0.5)}
    assert split_for_box([(r1, "a"), (r2, "a7")], box) == [
        ({"wght": (0.3, 0.5), "opsz": (-1.0, -0.9)}, "a", True),
        (r1, "a", False), (r2, "a7", False), (box, None, True)]


GLYPHS = [".notdef", "a", "a.alt", "f", "i", "f_i"]


def _liga_font(rules: bool):
    """A font with the liga feature and, with `rules`, a -> a.alt under rvrn
    from wght 500 up (normalized 0.25)."""
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(GLYPHS)
    fb.setupCharacterMap({ord(g): g for g in ("a", "f", "i")})
    fb.setupGlyf({g: Glyph() for g in GLYPHS})
    fb.setupHorizontalMetrics({g: (500, 0) for g in GLYPHS})
    fb.setupHorizontalHeader()
    fb.setupNameTable({"familyName": "T", "styleName": "R"})
    fb.setupFvar([("wght", 300, 400, 800, "W"), ("opsz", 5, 10, 24, "O")], [])
    fb.setupPost()
    addOpenTypeFeaturesFromString(fb.font, liga_fea({("f", "i"): "f_i"}))
    if rules:
        addFeatureVariations(fb.font, [([{"wght": (0.25, 1.0)}], {"a": "a.alt"})])
    return fb.font


def _features(font, wght, opsz) -> tuple[dict, dict]:
    """(rvrn's single substitutions, the ligatures) at a location."""
    f = instantiateVariableFont(font, {"wght": wght, "opsz": opsz})
    gsub = f["GSUB"].table
    subs = {}
    for record in gsub.FeatureList.FeatureRecord:
        if record.FeatureTag == "rvrn":
            for i in record.Feature.LookupListIndex:
                for st in gsub.LookupList.Lookup[i].SubTable:
                    subs.update(st.mapping)
    return subs, font_ligatures(f)


@pytest.mark.parametrize("rules", [True, False])
@pytest.mark.parametrize("wght, opsz, formed", [
    (400, 5, False), (549, 5.49, False), (300, 5, False),
    (400, 5.5, True), (550, 5, True), (400, 5.6, True), (800, 5, True)])
def test_add_liga_off(rules, wght, opsz, formed):
    font = _liga_font(rules)
    add_liga_off(font)
    subs, ligatures = _features(font, wght, opsz)
    assert ligatures == ({("f", "i"): "f_i"} if formed else {})
    assert subs == ({"a": "a.alt"} if rules and wght >= 500 else {})


def test_add_liga_off_leaves_a_font_without_liga_alone():
    font = _liga_font(True)
    features = font["GSUB"].table.FeatureList
    features.FeatureRecord = [r for r in features.FeatureRecord if r.FeatureTag != "liga"]
    before = len(font["GSUB"].table.FeatureVariations.FeatureVariationRecord)
    add_liga_off(font)
    assert len(font["GSUB"].table.FeatureVariations.FeatureVariationRecord) == before


@pytest.mark.parametrize("wght, opsz, names", [
    (400, 5, ["f", "i"]), (400, 5.5, ["f_i"]), (550, 5, ["f_i"])])
def test_add_liga_off_in_harfbuzz(tmp_path, wght, opsz, names):
    hb = pytest.importorskip("uharfbuzz")
    font = _liga_font(True)
    add_liga_off(font)
    path = tmp_path / "t.ttf"
    font.save(path)
    hb_font = hb.Font(hb.Face(hb.Blob.from_file_path(str(path))))
    hb_font.set_variations({"wght": wght, "opsz": opsz})
    buf = hb.Buffer()
    buf.add_str("fi")
    buf.guess_segment_properties()
    hb.shape(hb_font, buf)
    assert [GLYPHS[g.codepoint] for g in buf.glyph_infos] == names
