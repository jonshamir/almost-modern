"""tools.check.same_glyphs on the two-master font and edited copies of it."""

import pytest
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

from tools.check import same_glyphs
from tools.check.same_glyphs import GlyphChanges, glyph_changes

tex = pytest.mark.tex


def _edited(path, out, edit):
    """A copy of the font at `path`, `edit`ed, saved at `out`."""
    f = TTFont(path)
    edit(f)
    f.save(out)
    return out


def _without(font: TTFont, name: str) -> None:
    """Drops the glyph `name` from the glyph order and the tables."""
    options = Options(glyph_names=True, notdef_outline=True, layout_features="*")
    subsetter = Subsetter(options)
    subsetter.populate(glyphs=[g for g in font.getGlyphOrder() if g != name])
    subsetter.subset(font)


@tex
def test_a_font_against_itself(two_master_font):
    assert glyph_changes(two_master_font, two_master_font) == GlyphChanges([], [], [])


@tex
def test_a_moved_point_is_a_change(two_master_font, tmp_path):
    def edit(f):
        x, y = f["glyf"]["A"].coordinates[0]
        f["glyf"]["A"].coordinates[0] = (x + 1, y)

    copy = _edited(two_master_font, tmp_path / "moved.ttf", edit)
    assert glyph_changes(two_master_font, copy).changed == ["A"]


@tex
def test_a_moved_delta_is_a_change(two_master_font, tmp_path):
    def edit(f):
        coords = f["gvar"].variations["B"][0].coordinates
        i = next(i for i, c in enumerate(coords) if c is not None)
        coords[i] = (coords[i][0] + 1, coords[i][1])

    copy = _edited(two_master_font, tmp_path / "delta.ttf", edit)
    assert glyph_changes(two_master_font, copy).changed == ["B"]


@tex
def test_a_side_bearing_is_a_change(two_master_font, tmp_path):
    def edit(f):
        f.recalcBBoxes = False  # else compiling glyf sets lsb back from the outline
        advance, lsb = f["hmtx"]["C"]
        f["hmtx"]["C"] = (advance, lsb + 1)

    copy = _edited(two_master_font, tmp_path / "lsb.ttf", edit)
    assert glyph_changes(two_master_font, copy).changed == ["C"]


@tex
def test_a_moved_advance_delta_is_a_change(two_master_font, tmp_path):
    """HVAR alone: every glyph that shares the edited row changes."""
    shared: list[str] = []

    def edit(f):
        hvar = f["HVAR"].table
        order = f.getGlyphOrder()
        rows = hvar.AdvWidthMap.mapping if hvar.AdvWidthMap else {g: i for i, g in enumerate(order)}
        row = rows["D"]
        shared.extend(g for g in order if rows[g] == row)
        data = hvar.VarStore.VarData[row >> 16]
        data.Item[row & 0xFFFF][0] += 1
        data.calculateNumShorts(optimize=False)

    copy = _edited(two_master_font, tmp_path / "hvar.ttf", edit)
    assert glyph_changes(two_master_font, copy) == GlyphChanges(sorted(shared), [], [])


@tex
def test_added_and_removed(two_master_font, tmp_path):
    copy = _edited(two_master_font, tmp_path / "no_q.ttf", lambda f: _without(f, "Q"))
    assert glyph_changes(two_master_font, copy) == GlyphChanges([], [], ["Q"])
    assert glyph_changes(copy, two_master_font).added == ["Q"]


@tex
def test_cli_writes_the_note_and_exits(two_master_font, tmp_path, monkeypatch):
    monkeypatch.setattr(same_glyphs, "EVIDENCE", tmp_path / "same-glyphs.md")
    copy = _edited(two_master_font, tmp_path / "no_q.ttf", lambda f: _without(f, "Q"))
    # an added glyph passes, a removed one does not
    assert same_glyphs.main([str(copy), str(two_master_font)]) == 0
    assert "- Q" in same_glyphs.EVIDENCE.read_text()
    assert same_glyphs.main([str(two_master_font), str(copy)]) == 1
    assert "1 removed" in same_glyphs.EVIDENCE.read_text()
