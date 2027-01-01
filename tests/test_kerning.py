import shutil

import pytest

from tools.build import kerning
from tools.build.kerning import (
    font_names,
    kerning_union,
    knuth_kerning,
    knuth_tfm,
    lig_kern,
    ligs1,
    master_kerning,
    tfm_kerning,
    with_alternates,
)
from tools.check import compare
from tools.check.make_reference import MetafontError
from tools.space.axes import ANCHORS
from tools.space.generate import chars_at, tfm_at


def needs_tfm(font: str) -> None:
    """Skip without reference/<font> and METAFONT (knuth_tfm needs one)."""
    try:
        knuth_tfm(font)
    except MetafontError:
        pytest.skip(f"no reference TFM of {font}, no METAFONT")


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


def test_lig_kern_takes_the_first_instruction_for_a_pair():
    """TeX's lig/kern program: the first instruction for the next character
    wins. roman.mf:38 puts k and v before w's label, so k a and v a are -u#
    (-.0555 em at cmr10), w a -k#/... (-.0278)."""
    needs_tfm("cmr10")
    kerns = lig_kern(knuth_tfm("cmr10")).kerns
    a = ord("a")
    assert [kerning.kern_units(kerns[ord(c)][a]) for c in "kvw"] == [-111, -111, -56]


def test_tfm_kerning_is_first_match():
    needs_tfm("cmr10")
    k = tfm_kerning(knuth_tfm("cmr10"), {ord(c): c for c in "kvwa"})
    assert (k[("k", "a")], k[("v", "a")], k[("w", "a")]) == (-111, -111, -56)


@pytest.mark.parametrize("anchor", list(ANCHORS))
def test_first_match_differs_from_fonttools_dicts_only_at_k_and_v_before_a(anchor):
    """fontTools' TFM.kerning keeps a pair's last instruction; at every
    anchor only k a and v a have two (the list in task-9-report.md)."""
    from fontTools.tfmLib import TFM

    needs_tfm(anchor)
    t, lk = TFM(str(knuth_tfm(anchor))), lig_kern(knuth_tfm(anchor))
    pairs = lambda d: {(a, b): v for a, row in d.items() for b, v in row.items()}
    ft, ours = pairs(t.kerning), pairs(lk.kerns)
    assert set(ft) == set(ours) and pairs(t.ligatures) == pairs(lk.ligatures)
    assert {p for p in ft if ft[p] != ours[p]} == {(ord("k"), ord("a")), (ord("v"), ord("a"))}
    assert lk.right_boundary is None and not lk.left_boundary


def test_tfm_kerning_leaves_out_unnamed_codes():
    needs_tfm("cmr10")
    names = {c: chr(c) for c in range(65, 91)}  # A-Z only
    k = tfm_kerning(knuth_tfm("cmr10"), names)
    assert ("A", "V") in k and all(len(a) == len(b) == 1 for a, b in k)


@pytest.mark.tex
@pytest.mark.skipif(shutil.which("mf") is None, reason="needs METAFONT")
def test_knuth_tfm_without_the_reference_is_a_metafont_run(tmp_path, monkeypatch):
    """reference/ is generated and not committed: with none, Knuth's TFM
    comes from a METAFONT run (compare.reference_tfm, as reference_widths)."""
    real = compare.REFERENCE
    monkeypatch.setattr(compare, "REFERENCE", tmp_path / "empty")
    path = knuth_tfm("cmr10")
    assert path.exists() and not path.is_relative_to(real)
    names = {c: chr(c) for c in range(65, 91)}
    assert tfm_kerning(path, names)[("A", "V")] == -222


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
