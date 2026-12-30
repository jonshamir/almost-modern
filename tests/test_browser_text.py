"""The browser specimen (tools/check/browser_text.py)."""

import pytest

from tools.check.browser_text import QUOTES_TEXT, SPECIMEN_FONTS, specimen_html, tex_png, tex_source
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
