"""Glyph names and code points for Computer Modern's characters.

Characters are identified by their METAFONT `cmchar` name, as logged, never by
slot: the same name sits in different slots in different fonts.
"""

from __future__ import annotations

import string

from fontTools.agl import UV2AGL

# UV2AGL has no entry for these: AGL gives "Delta" and "Omega" to U+2206 and
# U+2126, and lists neither dotless j nor the f-ligatures.
_NAME_OVERRIDES = {
    0x0394: "Delta",
    0x03A9: "Omega",
    0x0237: "dotlessj",
    0xFB00: "f_f",
    0xFB01: "f_i",
    0xFB02: "f_l",
    0xFB03: "f_f_i",
    0xFB04: "f_f_l",
}

_GREEK = {
    "Gamma": 0x0393,
    "Delta": 0x0394,
    "Theta": 0x0398,
    "Lambda": 0x039B,
    "Xi": 0x039E,
    "Pi": 0x03A0,
    "Sigma": 0x03A3,
    "Upsilon": 0x03A5,
    "Phi": 0x03A6,
    "Psi": 0x03A8,
    "Omega": 0x03A9,
}

# punct.mf
_PUNCT = {
    "Exclamation point": 0x0021,
    "Spanish open exclamation point": 0x00A1,
    "Hash mark (number sign)": 0x0023,
    "Per cent sign": 0x0025,
    "Apostrophe": 0x2019,
    "Left parenthesis": 0x0028,
    "Right parenthesis": 0x0029,
    "Asterisk": 0x002A,
    "Plus sign": 0x002B,
    "Comma": 0x002C,
    "Period": 0x002E,
    "Virgule (slash)": 0x002F,
    "Colon": 0x003A,
    "Semicolon": 0x003B,
    "Equals sign": 0x003D,
    "At sign": 0x0040,
    "Left bracket": 0x005B,
    "Right bracket": 0x005D,
    "Reverse apostrophe": 0x2018,
}

# romanp.mf
_ROMANP = {
    "Dollar sign": 0x0024,
    "Ampersand": 0x0026,
    "Question mark": 0x003F,
    "Spanish open question mark": 0x00BF,
}

# comlig.mf
_COMLIG = {
    "Closing quotes": 0x201D,
    "Hyphen": 0x002D,
    "Opening quotes": 0x201C,
    "En dash": 0x2013,
    "Em dash": 0x2014,
}

_OTHERS = {
    # romlig.mf
    "The ligature ff": 0xFB00,
    "The ligature fi": 0xFB01,
    "The ligature fl": 0xFB02,
    "The ligature ffi": 0xFB03,
    "The ligature ffl": 0xFB04,
    # romspl.mf, romspu.mf
    "Dotless letter i": 0x0131,
    "Dotless letter j": 0x0237,
    "German letter es-zet (sharp s)": 0x00DF,
    "The ligature ae": 0x00E6,
    "The ligature oe": 0x0153,
    "Scandinavian letter o/slash": 0x00F8,
    "The ligature AE": 0x00C6,
    "The ligature OE": 0x0152,
    "Scandinavian letter O/slash": 0x00D8,
    # accent.mf
    "Grave accent": 0x0060,
    "Acute accent": 0x00B4,
    "Hachek (check) accent": 0x02C7,
    "Breve accent": 0x02D8,
    "Macron (bar) accent": 0x00AF,
    "Scandinavian circle accent": 0x02DA,
    "Cedilla accent": 0x00B8,
    "Circumflex (hat) accent": 0x02C6,
    "Dot accent": 0x02D9,
    "Long Hungarian umlaut accent": 0x02DD,
    "Tilde (squiggle) accent": 0x02DC,
    "Umlaut (double dot) accent": 0x00A8,
    # romsub.mf, sym.mf (cmr5 has these in place of the f-ligatures)
    "Upward arrow": 0x2191,
    "Downward arrow": 0x2193,
    "Straight single quote": 0x0027,
    "Less than sign": 0x003C,
    "Greater than sign": 0x003E,
    # sym.mf, drawn by Knuth only when ligs=0; the overlay's cpmquote.mf
    # adds both quotes to every ligs>1 run (tools/space/overlay.py)
    "Straight double quotes": 0x0022,
}

_LETTERS = {f"The letter {c}": ord(c) for c in string.ascii_letters}
_NUMERALS = {f"The numeral {c}": ord(c) for c in string.digits}

_CODE_POINTS: dict[str, int | None] = {
    **_LETTERS,
    **_NUMERALS,
    **{f"Uppercase Greek {name}": u for name, u in _GREEK.items()},
    **_PUNCT,
    **_ROMANP,
    **_COMLIG,
    **_OTHERS,
    # a stroke overprinted on l and L, not a character of its own
    "Cross for Polish l and L": None,
}

PHASE1_SCOPE: frozenset[str] = frozenset(
    [*_LETTERS, *_NUMERALS, *_PUNCT, *_ROMANP, *_COMLIG, "Uppercase Greek Delta"]
)


def glyph_identity(cmchar: str) -> tuple[str, int | None]:
    """(glyph name, code point) for a `cmchar` name; KeyError if unknown."""
    u = _CODE_POINTS[cmchar]
    if u is None:
        return "polishcross", None
    return _NAME_OVERRIDES.get(u) or UV2AGL.get(u) or f"uni{u:04X}", u


# Added to the glyph set: Knuth's fonts have no space (TeX sets glue). Empty
# glyphs, the same at every location (tools/space/deviations.py, `space`).
SPACES: dict[str, int] = {"space": 0x0020, "uni00A0": 0x00A0}


def alternate_name(name: str) -> str:
    """The glyph name of `name`'s other branch, which has no code point."""
    return f"{name}.alt"
