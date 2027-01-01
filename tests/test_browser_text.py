"""The browser specimen (tools/check/browser_text.py)."""

import hashlib

import pytest

from tools.check import browser_text
from tools.check.browser_text import QUOTES_TEXT, SPECIMEN_FONTS, specimen_html, tex_png, tex_source

needs_chrome = pytest.mark.skipif(browser_text._chrome() is None, reason="needs Chrome or Chromium")
from tools.check.shaping import TEXT
from tools.space.axes import ANCHORS


def test_specimen_html():
    html = specimen_html("font.woff2")
    assert html.count("font-variation-settings") == len(SPECIMEN_FONTS)
    assert "'opsz' 5" in html and "'wght' 700" in html and "'wdth' 115" in html
    assert all(line in html for line in TEXT) and "1/4 em" in html and "1/3 em" in html
    assert "font-optical-sizing: none" in html and "font-kerning: normal" in html
    assert all(f'src="tex-{f}.png"' in html for f in SPECIMEN_FONTS)


def test_specimen_shows_f_before_straight_quotes():
    assert "Chief's" in QUOTES_TEXT and '"off"' in QUOTES_TEXT and QUOTES_TEXT in specimen_html("font.woff2")


@pytest.mark.tex
def test_tex_png(tmp_path):
    png = tex_png("cmr10", tmp_path / "t.png")
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_tex_source_keeps_the_space_after_a_char_code():
    # TeX reads two spaces as one, and \char's number would take it
    source = tex_source("cmr10")
    assert "\\char34{} offer" in source
    assert "\\char123 19" in source  # nothing between them to stop a kern


def _woff2(path):
    """A one-glyph WOFF2 Chrome accepts."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    pen = TTGlyphPen(None)
    pen.moveTo((0, 0)), pen.lineTo((0, 500)), pen.lineTo((500, 500)), pen.closePath()
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder([".notdef", "a"])
    fb.setupCharacterMap({ord("a"): "a"})
    fb.setupGlyf({".notdef": TTGlyphPen(None).glyph(), "a": pen.glyph()})
    fb.setupHorizontalMetrics({".notdef": (500, 0), "a": (500, 0)})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Probe", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    fb.font.flavor = "woff2"
    fb.save(str(path))
    return path


def _page(tmp_path, font_bytes=None):
    font = tmp_path / "font.woff2"
    if font_bytes is None:
        _woff2(font)
    else:
        font.write_bytes(font_bytes)
    page = tmp_path / "specimen.html"
    page.write_text(specimen_html("font.woff2", ("cmr10",)), encoding="utf-8")
    return page


@needs_chrome
def test_screenshot_with_the_web_font(tmp_path):
    assert browser_text.screenshot(_page(tmp_path), tmp_path / "s.png")
    assert (tmp_path / "s.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


@needs_chrome
def test_screenshot_fails_when_the_web_font_does_not_load(tmp_path):
    # a fallback face must not pass for the font
    with pytest.raises(browser_text.FontNotLoaded, match="cpm-specimen.*error"):
        browser_text.screenshot(_page(tmp_path, b"not a font"), tmp_path / "s.png")
    assert not (tmp_path / "s.png").exists()


def test_cli_exits_1_when_the_web_font_does_not_load(tmp_path, monkeypatch, capsys):
    font = tmp_path / "font.woff2"
    font.write_bytes(b"not a font")

    def screenshot(page, png):
        raise browser_text.FontNotLoaded("the web font did not load: cpm-specimen error")

    monkeypatch.setattr(browser_text, "run_parallel", lambda jobs: [])
    monkeypatch.setattr(browser_text, "screenshot", screenshot)
    assert browser_text.main(["--woff2", str(font), "--out", str(tmp_path / "out")]) == 1
    assert "the web font did not load" in capsys.readouterr().err


# --- the close-up of f and ff before typed straight quotes ----------------------


def test_closeup_html_sets_straight_quotes_beside_texs_curly_ones():
    html = browser_text.closeup_html("font.woff2")
    assert browser_text.CLOSEUP_FONTS == ("cmr10", "cmb10", "cmbx12", "cmsl10", "cmbxsl10")
    assert html.count("font-variation-settings") == len(browser_text.CLOSEUP_FONTS)
    assert f"font-size: {browser_text.CLOSEUP_EM_PX}px" in html
    for word in ("Chief's", '"off"', "staff's", '"if"'):
        assert f'<div class="set">{word}</div>' in html
    assert all(f'src="tex-{f}-{i}.png"' in html for f in browser_text.CLOSEUP_FONTS for i in range(4))
    assert "cmr5" not in html and "tex-cmr5-0.png" in browser_text.closeup_html("font.woff2", ("cmr5",))


def _gap(horizontal, distance):
    return browser_text.Gap(("f", "quotesingle"), 0, horizontal, distance)


@pytest.mark.parametrize(
    "gap, mark",
    [((12.0, 11.5), ""), ((-26.2, 0.0), "CROSS"), ((-3.0, 40.0), "OVERHANG"), ((None, 0.0), "CROSS")],
)
def test_overlap_mark(gap, mark):
    assert browser_text.overlap(_gap(*gap)) == mark


def test_closeup_fonts_take_in_every_anchor_whose_straight_quote_overlaps():
    clear, over = _gap(12.0, 11.5), _gap(-1.0, 0.0)
    gaps = {("cmbx8", "staff's", "c"): (over, clear), ("cmr5", "staff's", "c"): (clear, over)}
    # in the anchors' order; a curly overlap alone adds no anchor
    assert browser_text.closeup_fonts(gaps) == ("cmr10", "cmb10", "cmbx8", "cmbx12", "cmsl10", "cmbxsl10")


def test_tex_source_takes_other_lines_and_sizes():
    source = tex_source("cmr10", lines=("\u201coff\u201d",), em=96, line_px=120)
    assert "at 48pt" in source and "\\char92 off\\char34" in source and "office" not in source


def _box_font(path, boxes, advance=600, kern=None):
    """A static TTF of rectangles: {character: (x0, y0, x1, y1)}."""
    from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    names = {c: f"g{i}" for i, c in enumerate(boxes)}
    glyphs = {".notdef": TTGlyphPen(None).glyph()}
    for c, (x0, y0, x1, y1) in boxes.items():
        pen = TTGlyphPen(None)
        pen.moveTo((x0, y0)), pen.lineTo((x0, y1)), pen.lineTo((x1, y1)), pen.lineTo((x1, y0)), pen.closePath()
        glyphs[names[c]] = pen.glyph()
    fb = FontBuilder(2000, isTTF=True)
    fb.setupGlyphOrder(list(glyphs))
    fb.setupCharacterMap({ord(c): n for c, n in names.items()})
    fb.setupGlyf(glyphs)
    lsb = {names[c]: box[0] for c, box in boxes.items()}
    fb.setupHorizontalMetrics({n: (advance, lsb.get(n, 0)) for n in glyphs})
    fb.setupHorizontalHeader(ascent=1600, descent=-400)
    fb.setupNameTable({"familyName": "Boxes", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    if kern is not None:
        (a, b), value = kern
        addOpenTypeFeaturesFromString(fb.font, f"feature kern {{ pos {names[a]} {names[b]} {value}; }} kern;")
    fb.save(str(path))
    return path


@pytest.mark.parametrize(
    "f_right, kern, horizontal, distance",
    [(500, None, 150.0, 150.0), (500, -100, 50.0, 50.0), (700, None, -50.0, 0.0)],
)
def test_pair_gap(tmp_path, f_right, kern, horizontal, distance):
    # f from 0 to f_right; the quote 50 in from its origin at the advance, 600
    pytest.importorskip("uharfbuzz")
    ttf = _box_font(
        tmp_path / "f.ttf",
        {"f": (0, 0, f_right, 1400), "'": (50, 1000, 150, 1400)},
        kern=None if kern is None else (("f", "'"), kern),
    )
    gap = browser_text.pair_gap(ttf, None, "f'")
    assert gap.pair == ("g0", "g1") and gap.kern == (kern or 0)
    assert gap.horizontal == horizontal and gap.distance == distance


def test_pair_gap_without_a_shared_height(tmp_path):
    pytest.importorskip("uharfbuzz")
    ttf = _box_font(tmp_path / "f.ttf", {"f": (0, 0, 500, 400), "'": (50, 1000, 150, 1400)})
    gap = browser_text.pair_gap(ttf, None, "f'")
    assert gap.horizontal is None and gap.distance == pytest.approx(618.47, abs=0.05)


def test_cli_closeup_writes_the_note_and_the_picture(tmp_path, monkeypatch):
    (tmp_path / "font.ttf").write_bytes(b"ttf")
    (tmp_path / "font.woff2").write_bytes(b"woff2")
    pages = []

    def screenshot(page, png, width=1600):
        pages.append(page.read_text())
        png.write_bytes(b"png")
        return True

    gap = browser_text.Gap(("f", "quotesingle"), 0, 12.0, 11.5)
    monkeypatch.setattr(browser_text, "run_parallel", lambda jobs: [])
    monkeypatch.setattr(browser_text, "screenshot", screenshot)
    monkeypatch.setattr(browser_text, "pair_gap", lambda ttf, loc, word: gap)
    assert browser_text.main(["--closeup", "--woff2", str(tmp_path / "font.woff2"), "--out", str(tmp_path / "out")]) == 0
    assert (tmp_path / "out" / "straight-quotes-after-f.png").read_bytes() == b"png"
    note = (tmp_path / "out" / "straight-quotes-after-f.md").read_text()
    assert note.startswith("`python -m tools.check.browser_text --closeup") and "+12.0" in note
    assert "Chief's" in pages[0]
    # every anchor is in the table, and the overlaps are said, or that there are none
    assert all(f"| {a} | `staff's` |" in note for a in ANCHORS)
    assert "Straight quotes overlapping f or ff: none." in note
    assert f"sha256 `{hashlib.sha256(b'woff2').hexdigest()}`" in note
