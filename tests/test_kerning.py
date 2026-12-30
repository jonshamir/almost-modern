import pytest

from tools.build import kerning
from tools.build.kerning import (
    font_names,
    kerning_union,
    knuth_kerning,
    knuth_tfm,
    ligs1,
    master_kerning,
    tfm_kerning,
    with_alternates,
)
from tools.space.axes import ANCHORS
from tools.space.generate import chars_at, tfm_at


def needs_tfm(font: str) -> None:
    if not knuth_tfm(font).exists():
        pytest.skip(f"no {knuth_tfm(font)}")


def test_ligs1_drops_the_romlig_rows():
    k = {("f", "parenright"): 176, ("f_f", "exclam"): 176, ("A", "V"): -111}
    assert ligs1(k) == {("A", "V"): -111}


def test_with_alternates():
    k = {("a", "v"): -28, ("y", "a"): -28, ("A", "V"): -111}
    assert with_alternates(k) == {**k, ("a.alt", "v"): -28, ("y", "a.alt"): -28}


def test_with_alternates_on_both_sides():
    assert set(with_alternates({("seven", "a"): 1})) == {
        ("seven", "a"), ("seven.alt", "a"), ("seven", "a.alt"), ("seven.alt", "a.alt")}


def test_kerning_union_fills_zeros():
    assert kerning_union([{("A", "V"): -1}, {("f", "parenright"): 3}]) == [
        {("A", "V"): -1, ("f", "parenright"): 0}, {("A", "V"): 0, ("f", "parenright"): 3}]


def test_tfm_kerning_leaves_out_unnamed_codes():
    needs_tfm("cmr10")
    names = {c: chr(c) for c in range(65, 91)}  # A-Z only
    k = tfm_kerning(knuth_tfm("cmr10"), names)
    assert ("A", "V") in k and all(len(a) == len(b) == 1 for a, b in k)


def test_knuth_kerning_refuses_a_romsub_code_in_a_ligs1_font(monkeypatch):
    needs_tfm("cmr10")
    path = knuth_tfm("cmr10")  # kerns ff (0o13), which cmr5 reuses
    monkeypatch.setattr(kerning, "knuth_tfm", lambda font: path)
    with pytest.raises(ValueError):
        knuth_kerning("cmr5", {})


@pytest.mark.tex
@pytest.mark.parametrize("font", list(ANCHORS))
def test_master_kerning_at_each_anchor_is_knuths(font):
    needs_tfm(font)
    loc = ANCHORS[font]
    chars = chars_at(loc)
    want = knuth_kerning(font, font_names(chars))
    assert master_kerning(loc, chars, tfm_at(loc)) == with_alternates(want)
    assert len(want) == (169 if font == "cmr5" else 179)  # the TFM's 171/181 less the Polish cross's 2
    assert (("f", "parenright") in want) == (font != "cmr5")
