"""The browser specimen (tools/check/browser_text.py)."""

import pytest

from tools.check import browser_text
from tools.check.browser_text import QUOTES_TEXT, SPECIMEN_FONTS, specimen_html, tex_png, tex_source

needs_chrome = pytest.mark.skipif(browser_text._chrome() is None, reason="needs Chrome or Chromium")
from tools.check.shaping import TEXT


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
