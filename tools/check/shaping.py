"""Text as HarfBuzz sets it in the variable font, as a browser would, against
TeX's setting of the same text with Knuth's TFM (Goal 5, exact).

    hb_setting(ttf, loc, text)

shapes `text` with HarfBuzz's default features (among them `liga` and
`kern`) at `loc` as fvar holds it (16.16, measure.fvar_location), the font
at its own scale (units per em): the glyphs set, by name, each with its
x advance (the kerns included) in font units.

    tex_setting(text, tfm, names)

is TeX's lig/kern program on the same line: per glyph round(width) +
round(kern to the next glyph), as the font's advances and kerns are built.
`compare_anchor` holds one against the other, glyph by glyph, for every
line of `TEXT` at an anchor.

    python -m tools.check.shaping [--ttf PATH] [--workers N]

compares at all 21 anchors (one per job in the pool) and writes
notes/evidence/phase3/browser-text/shaping.md. Each mismatch is labeled
with its cause: "known (normalization, Task 2)" when it is only an advance
that tools.check.shaper_rounding lists for that anchor with the cause
normalization (Jon's decision (a), ruling 5), "tie" when shaper_rounding
puts it down to a half-unit tie (not covered by (a)), else "other". Exits
1 on any mismatch not labeled known, 2 without a font, else 0.

The same run holds every kern pair of Knuth's TFM that the font maps, at all
21 anchors, against HarfBuzz's (`compare_kerns`): the pair shaped, less the
first glyph's advance alone, must be round(TFM kern). The kern is measured on
its own, so the advances Jon accepted do not enter it, and no pair is exempt.
A pair that differs, or that cannot be shaped, also makes the exit 1.

uharfbuzz is imported where it is used, so that this module imports
without it (it is in the `evidence` extra).
"""

from __future__ import annotations

import argparse
import shlex
import string
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from fontTools.tfmLib import TFM

from tools.build.glyphs import glyph_identity
from tools.build.kerning import LigKern, font_names, kern_units, knuth_kerning, knuth_tfm, lig_kern
from tools.build.ufo import SPACE_ADVANCE
from tools.check.raster import UPM
from tools.check.shaper_rounding import committed_ttf
from tools.space.axes import ANCHORS, Location
from tools.space.measure import fvar_location

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "notes" / "evidence" / "phase3" / "browser-text" / "shaping.md"
COMMAND = "python -m tools.check.shaping"


def hb_setting(ttf: Path, loc: Location, text: str) -> list[tuple[str, int]]:
    """(glyph name, x advance) of each glyph HarfBuzz sets for `text`."""
    import uharfbuzz as hb

    font = hb.Font(hb.Face(hb.Blob.from_file_path(str(ttf))))  # scale: upem
    font.set_variations(vars(fvar_location(loc)))
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {})
    return [
        (font.glyph_to_string(info.codepoint), pos.x_advance)
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions)
    ]


# --- TeX's setting ------------------------------------------------------------

TEXT = (
    "The office staff fled; fifty affluent firms shuffled off the cliff.",
    "AWAY TO VALLEY: Tokyo, Wavy Yachts, Paris. Toy boats? Fly!",
    "\u201cChief\u2019s\u201d offer (off) [if] was half-baked\u2014pages 12\u201319.",
)

# each character of TEXT to its code in Knuth's text fonts (OT1)
OT1: dict[str, int] = {
    **{c: ord(c) for c in string.ascii_letters + string.digits + ".,;:?!()[]-"},
    "\u2019": 39,
    "\u2018": 96,
    "\u201c": 92,
    "\u201d": 34,
    "\u2013": 123,
    "\u2014": 124,
}

Setting = list[tuple[str, int, float]]  # (glyph name, advance, unrounded), units


@dataclass(frozen=True)
class _Font:
    widths: dict[int, float]  # em
    program: LigKern


@lru_cache(maxsize=None)
def _tfm(path: str) -> _Font:
    program = lig_kern(Path(path))
    if program.right_boundary is not None or program.left_boundary:
        raise ValueError(f"{path}: a boundary character (Knuth's text fonts have none)")
    return _Font({c: info["width"] for c, info in TFM(path).chars.items()}, program)


def _tex_word(word: str, tfm: _Font) -> list[tuple[int, float, float | None]]:
    """TeX's lig/kern program on one word: (code, width, kern to the next
    glyph or None), in em, by the program's first instruction for each
    pair (kerning.lig_kern). A =: ligature replaces the pair and is examined
    again with the next character; otherwise the kern between the two."""
    codes = [OT1[c] for c in word]
    out: list[tuple[int, float, float | None]] = []
    i = 0
    while i < len(codes):
        cur, nxt = codes[i], codes[i + 1] if i + 1 < len(codes) else None
        lig = tfm.program.ligatures.get(cur, {}).get(nxt)
        kern = tfm.program.kerns.get(cur, {}).get(nxt)  # lig_kern: at most one of them
        if lig is not None:
            op, code = lig
            if op != "LIG":
                raise ValueError(f"code {cur:#o} with {nxt:#o}: {op} (only =: is handled)")
            codes[i : i + 2] = [code]
            continue
        out.append((cur, tfm.widths[cur], kern))
        i += 1
    return out


def _named(code: int, names: dict[int, str]) -> str:
    if code not in names:
        raise KeyError(f"no glyph name for code {code:#o}")
    return names[code]


def _tex_words(text: str, tfm: Path, names: dict[int, str]) -> list[tuple[Setting, int]]:
    """Per word of `text` (split at spaces): its setting, and how many
    rounded parts (widths and kerns) its advances add up."""
    t = _tfm(str(tfm))
    words = []
    for word in text.split(" "):
        glyphs = _tex_word(word, t)
        setting = [
            (
                _named(code, names),
                kern_units(width) + (kern_units(kern) if kern is not None else 0),
                (width + (kern or 0.0)) * UPM,
            )
            for code, width, kern in glyphs
        ]
        words.append((setting, len(glyphs) + sum(k is not None for *_, k in glyphs)))
    return words


def tex_setting(text: str, tfm: Path, names: dict[int, str]) -> Setting:
    """TeX's lig/kern program on one line, by Knuth's TFM `tfm` and the
    glyph names `names` (by code): per glyph (name, round(width) +
    round(kern to the next glyph), the same unrounded), in units; spaces
    ("space", SPACE_ADVANCE, SPACE_ADVANCE). There is no boundary
    character, so nothing happens across a space."""
    out: Setting = []
    for j, (setting, _) in enumerate(_tex_words(text, tfm, names)):
        if j:
            out.append(("space", SPACE_ADVANCE, float(SPACE_ADVANCE)))
        out += setting
    return out


# --- the comparison -----------------------------------------------------------


@dataclass
class AnchorSetting:
    anchor: str
    glyphs: int  # glyphs HarfBuzz set over TEXT, spaces included
    mismatches: list[str]
    worst_word: float  # max over words of |sum ours - sum TeX unrounded|, units
    bound: float = 0.0  # the worst word's bound: 0.5 x its rounded parts


@dataclass
class GlyphMismatch:
    """One glyph whose name or advance is not TeX's; index -1 is a word
    whose glyphs differ (ours and tex then list the names)."""

    line: int  # from 1
    word: int  # from 1
    chars: str  # the word
    index: int  # the glyph in the word, from 0
    ours: str  # HarfBuzz's glyph name, ".alt" stripped
    tex: str
    advance: int  # HarfBuzz's, the kern included
    tex_advance: int
    tex_exact: float

    def describe(self, anchor: str) -> str:
        where = f"{anchor} line {self.line} word {self.word} {self.chars!r}"
        if self.index < 0:
            return f"{where}: glyphs {self.ours}, TeX's {self.tex}"
        return (
            f"{where} glyph {self.index + 1} {self.ours}: {self.advance} units, "
            f"TeX's {self.tex_advance} ({self.tex_exact:.3f})"
        )


def _split(glyphs: list) -> list[list]:
    """`glyphs` (name first) as words, at the glyphs named space."""
    words: list[list] = [[]]
    for g in glyphs:
        if g[0] == "space":
            words.append([])
        else:
            words[-1].append(g)
    return words


def _compare(ttf: Path, anchor: str) -> tuple[AnchorSetting, list[GlyphMismatch]]:
    from tools.space.generate import chars_at

    loc = ANCHORS[anchor]
    tfm = knuth_tfm(anchor)
    names = font_names(chars_at(loc))
    found: list[GlyphMismatch] = []
    glyphs, worst, bound = 0, 0.0, 0.0
    for n, line in enumerate(TEXT, 1):
        ours = [(name.removesuffix(".alt"), adv) for name, adv in hb_setting(ttf, loc, line)]
        glyphs += len(ours)
        for name, adv in ours:
            if name == "space" and adv != SPACE_ADVANCE:
                found.append(GlyphMismatch(n, 0, " ", 0, name, name, adv, SPACE_ADVANCE, SPACE_ADVANCE))
        tex = _tex_words(line, tfm, names)
        words = _split(ours)
        if len(words) != len(tex):
            found.append(GlyphMismatch(n, 0, line, -1, f"{len(words)} words", f"{len(tex)}", 0, 0, 0.0))
            continue
        for w, (chars, mine, (theirs, parts)) in enumerate(zip(line.split(" "), words, tex), 1):
            diff = abs(sum(a for _, a in mine) - sum(x for *_, x in theirs))
            if diff > worst:
                worst, bound = diff, 0.5 * parts
            if [g for g, _ in mine] != [g for g, *_ in theirs]:
                found.append(
                    GlyphMismatch(
                        n, w, chars, -1, " ".join(g for g, _ in mine), " ".join(g for g, *_ in theirs), 0, 0, 0.0
                    )
                )
                continue
            for i, ((g, a), (_, t, x)) in enumerate(zip(mine, theirs)):
                if a != t:
                    found.append(GlyphMismatch(n, w, chars, i, g, g, a, t, x))
    return AnchorSetting(anchor, glyphs, [m.describe(anchor) for m in found], worst, bound), found


def compare_anchor(ttf: Path, anchor: str) -> AnchorSetting:
    """HarfBuzz's setting of every line of TEXT at the anchor against
    TeX's with Knuth's TFM, glyph by glyph (name and advance)."""
    return _compare(ttf, anchor)[0]


# --- causes -------------------------------------------------------------------

KNOWN = "known (normalization, Task 2)"


def cause_of(m: GlyphMismatch, listed: dict[str, tuple[int, str]]) -> str:
    """The cause of `m`, from shaper_rounding's mismatches at its anchor
    (`listed`: glyph -> (HarfBuzz's advance - round(TFM width), cause)):
    known when the glyph is listed with the cause normalization and `m` is
    off by exactly that advance, one unit (the kern TeX's); tie when it is listed
    with a tie among the causes; else other (a kern, a name, anything
    shaper_rounding does not explain)."""
    if m.index < 0 or m.ours != m.tex or m.ours not in listed:
        return "other"
    off, cause = listed[m.ours]
    if m.advance - m.tex_advance != off or abs(off) != 1:
        return "other"  # (a) covers a one-unit advance, as Task 2 measured it
    if cause == "normalization":
        return KNOWN
    return "tie" if "tie" in cause else "other"


def _anchor_job(ttf: str, anchor: str) -> tuple[AnchorSetting, list[tuple[GlyphMismatch, str]]]:
    """compare_anchor at `anchor`, each mismatch with its cause."""
    from tools.check import shaper_rounding

    setting, found = _compare(Path(ttf), anchor)
    if not found:
        return setting, []
    listed_at, _, _, why, _ = shaper_rounding._anchor_job(ttf, anchor)
    listed = {x.glyph: (x.harfbuzz - x.tfm, why[x.glyph].cause()) for x in listed_at}
    return setting, [(m, cause_of(m, listed)) for m in found]


# --- every kern pair ------------------------------------------------------------

# the ligatures have no key of their own: typed, `liga` forms them
TYPED = {"f_f": "ff", "f_i": "fi", "f_l": "fl", "f_f_i": "ffi", "f_f_l": "ffl"}


@dataclass
class KernCheck:
    pairs: int  # pairs shaped and compared
    mismatches: list[str]  # those off, and those not shaped


def kern_pairs(ttf: Path, loc: Location, want: dict, texts: dict[str, str]) -> KernCheck:
    """HarfBuzz's kern at `loc` of every pair of `want` ({(glyph, glyph):
    units}), each glyph typed as `texts` gives it: the first glyph's advance
    in the pair less its advance alone. A glyph rvrn swaps counts as its
    ".alt"-less name."""
    import uharfbuzz as hb

    font = hb.Font(hb.Face(hb.Blob.from_file_path(str(ttf))))
    font.set_variations(vars(fvar_location(loc)))

    def shape(text: str) -> list[tuple[str, int]]:
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(font, buf, {})
        return [
            (font.glyph_to_string(info.codepoint).removesuffix(".alt"), pos.x_advance)
            for info, pos in zip(buf.glyph_infos, buf.glyph_positions)
        ]

    pairs, found = 0, []
    for (a, b), kern in sorted(want.items()):
        first, second = texts.get(a), texts.get(b)
        set_ = shape(first + second) if first and second else []
        if [g for g, _ in set_] != [a, b]:
            found.append(f"{a} {b}: not shaped")
            continue
        got = set_[0][1] - shape(first)[0][1]
        pairs += 1
        if got != kern:
            found.append(f"{a} {b}: HarfBuzz {got}, TFM {kern}")
    return KernCheck(pairs, found)


def compare_kerns(ttf: Path, anchor: str) -> KernCheck:
    """kern_pairs over every kern of Knuth's TFM at the anchor."""
    from tools.space.generate import chars_at

    chars = chars_at(ANCHORS[anchor])
    texts = dict(TYPED)
    for ch in chars.values():
        name, u = glyph_identity(ch.name)
        if u is not None:
            texts.setdefault(name, chr(u))
            if name in TYPED:
                texts[name] = TYPED[name]
    return kern_pairs(ttf, ANCHORS[anchor], knuth_kerning(anchor, font_names(chars)), texts)


def _kern_job(ttf: str, anchor: str) -> KernCheck:
    return compare_kerns(Path(ttf), anchor)


# --- the note -----------------------------------------------------------------


def _kern_lines(kerns: dict, failed: bool) -> list[str]:
    off = [(a, m) for a, k in kerns.items() for m in k.mismatches]
    lines = [
        "## Every kern pair",
        "",
        "Every kern pair of Knuth's TFM that the font maps, at each anchor: HarfBuzz's",
        "kern (the first glyph's advance in the pair, less its advance alone) against",
        "round(TFM kern). The advances above do not enter it, so no pair is exempt.",
        "",
        f"{sum(k.pairs for k in kerns.values())} pairs checked at {len(kerns)} anchors, "
        f"{len(off)} differ: exit {int(failed)}.",
        "",
    ]
    if off:
        lines += ["| anchor | pair |", "|---|---|", *(f"| {a} | {m} |" for a, m in off), ""]
    return lines


def report(shown: str, sha256: str, hb_version: str, results: dict, kerns: dict | None = None) -> str:
    """The evidence note: `results` is {anchor: (AnchorSetting, [(mismatch,
    cause)])}."""
    every = [(a, m, c) for a, (_, ms) in results.items() for m, c in ms]
    unknown = [x for x in every if x[2] != KNOWN]
    failed = bool(unknown or any(k.mismatches for k in (kerns or {}).values()))
    lines = [
        f"`{COMMAND} --ttf {shlex.quote(shown)}`",
        "",
        "# HarfBuzz's setting of English text against TeX's",
        "",
        f"Font: `{Path(shown).name}`, sha256 `{sha256}`. uharfbuzz {hb_version}.",
        "",
        "Each line below, shaped by HarfBuzz with its default features at each anchor,",
        "against TeX's lig/kern program on Knuth's TFM of that anchor: glyph by glyph,",
        "the name and the advance (round(width) + round(kern to the next glyph)).",
        "The worst word is the largest |sum of our advances - sum of TeX's unrounded|",
        "over words, against its bound, 0.5 x the widths and kerns it adds up.",
        "",
        *(f"- {t}" for t in TEXT),
        "",
        f"A mismatch is labeled `{KNOWN}` when it is only an advance that",
        "`tools.check.shaper_rounding` lists at that anchor with the cause",
        "normalization (Jon's decision (a)); `tie` when shaper_rounding puts it down",
        "to a half-unit tie (not covered by (a)); else `other`. The check exits 1 on",
        "any mismatch not labeled known.",
        "",
        "| anchor | glyphs | mismatches | worst word | bound |",
        "|---|---|---|---|---|",
    ]
    for a, (s, _) in results.items():
        lines.append(f"| {a} | {s.glyphs} | {len(s.mismatches)} | {s.worst_word:.3f} | {s.bound:.3f} |")
    lines += [
        "",
        f"{len(every)} mismatches, {len(unknown)} not known: exit {int(failed)}.",
        "",
    ]
    if every:
        lines += ["## The mismatches", "", "| mismatch | cause |", "|---|---|"]
        lines += [f"| {m.describe(a)} | {c} |" for a, m, c in every]
        lines.append("")
    if kerns is not None:
        lines += _kern_lines(kerns, failed)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    from tools.check.shaper_rounding import _hb_version, _sha256, _shown
    from tools.space.pool import run_parallel

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ttf", type=Path, help="the variable font (default: the committed font under build/place)")
    ap.add_argument("--workers", type=int)
    args = ap.parse_args(argv)
    ttf = args.ttf or committed_ttf()
    if ttf is None:
        print("no committed font: python -m tools.space.place --build-only, or pass --ttf", file=sys.stderr)
        return 2
    jobs = [(_anchor_job, (str(ttf), a), {}) for a in ANCHORS]
    results, errors = {}, []
    jobs += [(_kern_job, (str(ttf), a), {}) for a in ANCHORS]
    done = run_parallel(jobs, args.workers)
    kerns = {}
    for into, part in ((results, done[: len(ANCHORS)]), (kerns, done[len(ANCHORS) :])):
        for a, r in zip(ANCHORS, part):
            if r.ok:
                into[a] = r.value
            else:
                errors.append(f"{a}: {r.error}")
    if errors:
        print("; ".join(errors), file=sys.stderr)
        return 2
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(report(_shown(ttf), _sha256(ttf), _hb_version(), results, kerns))
    unknown = sum(c != KNOWN for _, ms in results.values() for _, c in ms)
    pairs = sum(k.pairs for k in kerns.values())
    off = sum(len(k.mismatches) for k in kerns.values())
    print(f"kern pairs: {pairs} checked at {len(kerns)} anchors, {off} differ")
    print(f"{unknown} mismatches not known; wrote {EVIDENCE.relative_to(ROOT)}")
    return 1 if unknown or off else 0


if __name__ == "__main__":
    sys.exit(main())
