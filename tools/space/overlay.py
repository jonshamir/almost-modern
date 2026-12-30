"""The zero overlay: Knuth's roman programs with the pixel constants at zero.

Every `PATCHES` row (tools/check/pixel_variants.py) is applied at factor 0
(Ruling 26: "scale" constants are gone, "drop" floors and ceilings are gone,
`change_width` is a no-op) to renamed copies of cmbase, roman and the roman
parts the rows touch: cmbase.mf becomes cpmbase.mf, roman.mf cpmroman.mf and
so on. Two hooks force the construction branches that flip inside the design
space; each is read only when known, so an unforced run takes Knuth's branch:

    cpm_a_foot    1 = the a's foot, 0 = its hook (the test at romanl.mf:38,
                  and the same test in adjust_fit at :16, where the foot
                  takes .25u off the right side bearing)
    cpm_arm_flip  1/0 for the test at cmbase.mf:110 in `arm`, for the 7's
                  second `arm` call only (romand.mf:230, the beak's upward
                  extension; the first, :227, keeps Knuth's test)

Two deliberate departures from Knuth's shapes go into cmbase's `bulb` macro
(cmbase.mf:123-130), a separate step from the hooks: they change shapes, the
hooks only select Knuth's own branches. Their register is
tools/space/deviations.py (notes/deviations.md):

    bulb-cut   where the link's inner edge misses the near-circle, cut it where
               that edge, extended backwards from z$l along the direction it
               starts in, meets it (the ball keeps its 3 knots)
    bulb-nick  fill the rest of the circle and its centre, over the lens that
               Knuth's straight chord leaves between the ball and the link

`render_overlay(omit)` leaves out any of them, for a faithful comparison;
`knuth_prelude(omit)` is the same `bulb` text for METAFONT, run after
Knuth's own cmbase loads (tools.space.params.driver_text).

The straight quotes are added: cpmquote.mf (`quote_text`) holds Knuth's
two programs, "Straight single quote" (romsub.mf:18-27) and "Straight
double quotes" (sym.mf:406-422), at codes 0o200 and 0o201. Knuth draws
them only when ligs<=1 (at 0o15) and ligs=0 (at 0o42), in place of the
ligatures; cpmroman.mf:25 inputs cpmquote when ligs>1, so the f-ligature
fonts have them too. They are an addition (tools/space/deviations.py,
`straight-quotes`), not a change to a shape of Knuth's.

Each line stays at Knuth's line number (hooks go on the line they hook, the
header replaces Knuth's two-line notice), so a site named as `romanl.mf:38`
is line 38 of cpmromanl.mf. The files are generated; rewrite them with

    python -m tools.space.overlay

Knuth's files in sources/knuth/ are only read.
"""

from __future__ import annotations

import re
from pathlib import Path

from tools.check.make_reference import KNUTH
from tools.check.pixel_variants import PATCHES, apply_patches
from tools.mfrun.run import OVERLAY

COMMAND = "python -m tools.space.overlay"

# Knuth file -> overlay file: cmbase, roman, the roman parts PATCHES touches,
# and romand (the 7's hook).
_PARTS = sorted({name for name, *_ in PATCHES} - {"cmbase.mf"} | {"romand.mf"})
OVERLAY_FILES: dict[str, str] = {
    "cmbase.mf": "cpmbase.mf",
    "roman.mf": "cpmroman.mf",
    **{name: f"cpm{name}" for name in _PARTS},
}

# The straight quotes: Knuth's two programs, copied into a file of their own.
QUOTES_FILE = "cpmquote.mf"
# Knuth's codes in a ligs=0 run (romsub.mf:18, sym.mf:406 with
# straight_quotes=oct"042", romsub.mf:11) -> ours
KNUTH_QUOTE_CODES: dict[int, int] = {0o15: 0o200, 0o42: 0o201}
_QUOTE_PROGRAMS = [  # (Knuth file, first line, last line, [(old, new)])
    ("romsub.mf", 18, 27, [('beginchar(oct"015",', 'beginchar(oct"200",')]),
    ("sym.mf", 406, 422, [
        ("iff known straight_quotes: ", ""),
        ("beginchar(straight_quotes,", 'beginchar(oct"201",'),
        # a pixel constant: zero, as in every PATCHES row (Ruling 26)
        ("x3-x1=spread+2;", "x3-x1=spread+0;"),
    ]),
]  # fmt: skip

# (Knuth file, line, old, new): the branch hooks.
_A_TEST = "if hair#+.5stem#>1.5u#:"  # the drawing (:38) and the advance (:16)
_A_HOOK = ("if if known cpm_a_foot: cpm_a_foot>0 else: "
           + _A_TEST.removeprefix("if ").removesuffix(":") + " fi:")  # fmt: skip
_ARM_TEST = "if (y$$>y$) <> (ypart precontrol 1 of p_ > ypart postcontrol 1 of p_):"
# Only the beak's upward extension: Knuth's tests for the 7's two arms are
# (romand.mf:227, :230) = (F, F) at cmr5, cmr10, cmb10, cmbx12 and (F, T) at
# cmbx5 and cmbx7, so the first arm keeps Knuth's own test.
_SEVEN_ARM = "arm(2',3,b,beak_darkness,x3r-x.a0);"
HOOKS: list[tuple[str, int, str, str]] = [
    ("romanl.mf", 16, _A_TEST, _A_HOOK),
    ("romanl.mf", 38, _A_TEST, _A_HOOK),
    ("cmbase.mf", 6, "cmbase:=1;", "cpmbase:=1; cpm_seven_:=0;"),
    ("cmbase.mf", 110, _ARM_TEST,
     "if if (known cpm_arm_flip) and (cpm_seven_=1): cpm_arm_flip>0 else: "
     + _ARM_TEST.removeprefix("if ").removesuffix(":") + " fi:"),
    ("romand.mf", 230, _SEVEN_ARM, "cpm_seven_:=1; " + _SEVEN_ARM + " cpm_seven_:=0;"),
    # the straight quotes (QUOTES_FILE) where Knuth has the f-ligatures
    ("roman.mf", 25, "if ligs<=1: input romsub; fi",
     "if ligs<=1: input romsub; fi if ligs>1: input cpmquote; fi"),
]  # fmt: skip

# cpmspy.mp loads cmbase and then hooks its cmchar and font_setup; cpmbase,
# loaded after it by an overlay driver, redefines both, so hook them again.
# (cmbase.mf:491 then appends to extra_endchar twice: r:=r+shrink_fit is
# r:=r+0 under cpmspy, so the second copy changes nothing.)
_BASE_TAIL = [
    "% Computer Postmodern: cpmspy.mp hooks cmchar and font_setup after loading",
    "% cmbase; this file has just redefined both, so hook them again.",
    "if known cpm_spy_: cpm_hook_base_; fi",
    "",
]


# The deviations in `bulb`, by id (tools/space/deviations.py has their register).
BULB_CUT = "bulb-cut"
BULB_NICK = "bulb-nick"
BULB_DEVIATIONS = (BULB_CUT, BULB_NICK)
BULB_LINES = (123, 130)  # cmbase.mf: `def bulb` to its `enddef`
# Knuth's lines 128-130: the ball, cut at the crossing, and the macro's end
_KNUTH_BALL = [
    " filldraw subpath(0,xpart(path_.r intersectiontimes path_.l)) of path_.r",
    "  --z$$r{0,y$$r-y$r}..cycle; % bulb",
    " enddef;",
]
_CUT_TIME = " cpm_t_:=xpart(path_.r intersectiontimes path_.l);"
# if the extension misses as well, stop with an error rather than draw
# Knuth's degenerate ball (no piece depends on the test)
_NO_CUT = ' if cpm_t_<0: errmessage "bulb: no cut"; fi'
_CUT_FALLBACK = (" if cpm_t_<0: cpm_t_:=xpart(path_.r intersectiontimes"
                 " ((z$l-(x$$r-x$r,0))--z$l));" + _NO_CUT + " fi")  # fmt: skip
_NICK = " filldraw subpath(cpm_t_,1) of path_.r--z$$$--cycle;"


def _check_omit(omit: frozenset[str]) -> None:
    unknown = set(omit) - set(BULB_DEVIATIONS)
    if unknown:
        raise ValueError(f"not an overlay deviation: {sorted(unknown)}")


def bulb_lines(omit: frozenset[str] = frozenset()) -> list[str]:
    """cmbase.mf:123-130, `def bulb` to `enddef`, with the bulb deviations
    other than `omit`; still 8 lines, so that Knuth's line numbers hold.

    bulb-cut: when `path_.l` misses `path_.r` (intersectiontimes gives -1,
    and the ball would degenerate to a 2-knot half disc), cut where the
    segment from z$l back along path_.l's starting direction {x$$r-x$r,0}
    meets it. bulb-nick: one more filldraw, the rest of the circle from the
    cut plus its centre, which overlaps the ball and the link rather than
    abutting them (abutting pieces leave antialiasing seams)."""
    _check_omit(omit)
    lines = (KNUTH / "cmbase.mf").read_text(encoding="latin-1").split("\n")
    lo, hi = BULB_LINES
    knuth = lines[lo - 1 : hi]
    if not knuth[0].startswith("def bulb(") or knuth[5:] != _KNUTH_BALL:
        raise ValueError(f"cmbase.mf:{lo}-{hi} is not Knuth's bulb")
    cut, nick = BULB_CUT not in omit, BULB_NICK not in omit
    if not (cut or nick):
        return knuth
    ball = _CUT_TIME + (_CUT_FALLBACK if cut else "")
    ball += " filldraw subpath(0,cpm_t_) of path_.r"
    ball += f" % Computer Postmodern: {BULB_CUT}" if cut else ""
    end = (_NICK if nick else "") + " enddef;"
    end += f" % Computer Postmodern: {BULB_NICK}" if nick else ""
    return knuth[:5] + [ball, knuth[6], end]


def knuth_prelude(omit: frozenset[str] = frozenset()) -> str:
    """METAFONT code that gives Knuth's own cmbase the overlay's `bulb`: the
    same lines, after `input cmbase`. Empty when every bulb deviation is
    omitted."""
    if set(BULB_DEVIATIONS) <= set(omit):
        _check_omit(omit)
        return ""
    return "\n".join(bulb_lines(omit)) + "\n"


def _header(knuth: str, ours: str, omit: frozenset[str]) -> list[str]:
    """Two lines, in place of Knuth's notice (which names his file)."""
    changes = "pixel constants at zero, cpm_* branch hooks"
    if knuth == "cmbase.mf":  # the deviations all live in `bulb`
        kept = [d for d in BULB_DEVIATIONS if d not in omit]
        changes += (
            f", deviations {', '.join(kept)} in bulb (notes/deviations.md)" if kept
            else ", no deviations"
        )  # fmt: skip
    return [
        f"% {ours}: GENERATED from Knuth's {knuth} by `{COMMAND}`; do not edit.",
        f"% Computer Postmodern overlay: {changes}; line numbers are {knuth}'s.",
    ]


def quote_text() -> str:
    """cpmquote.mf: a two-line header, then Knuth's "Straight single quote"
    (romsub.mf:18-27) at oct"200" and his "Straight double quotes"
    (sym.mf:406-422) at oct"201", unconditional, with `spread+2` (a pixel
    constant) at zero. ValueError if a replacement does not match once."""
    lines = [
        f"% {QUOTES_FILE}: GENERATED from Knuth's romsub.mf:18-27 and sym.mf:406-422 "
        f"by `{COMMAND}`; do not edit.",
        "% Computer Postmodern overlay: the straight quotes at codes 128 and 129 "
        "(input by cpmroman.mf:25 when ligs>1), pixel constants at zero.",
    ]
    for name, lo, hi, replacements in _QUOTE_PROGRAMS:
        text = "\n".join((KNUTH / name).read_text(encoding="latin-1").split("\n")[lo - 1 : hi])
        for old, new in replacements:
            if text.count(old) != 1:
                raise ValueError(f"{name}:{lo}-{hi}: {old!r} not once")
            text = text.replace(old, new)
        lines += text.split("\n")
    return "\n".join(lines) + "\n"


def _rename(text: str) -> str:
    for knuth, ours in OVERLAY_FILES.items():
        text = re.sub(rf"\binput {knuth.removesuffix('.mf')}\b",
                      f"input {ours.removesuffix('.mf')}", text)  # fmt: skip
    return re.sub(r"\bcmbase\b", "cpmbase", text)


def render_overlay(omit: frozenset[str] = frozenset()) -> dict[str, str]:
    """Overlay file name -> text, without the deviations in `omit`."""
    omit = frozenset(omit)
    lines = {
        name: (KNUTH / name).read_text(encoding="latin-1").split("\n")
        for name in OVERLAY_FILES
    }
    apply_patches(lines, 0.0)
    for name, line, old, new in HOOKS:
        text = lines[name][line - 1]
        if text.count(old) != 1:
            raise ValueError(f"{name}:{line}: {old!r} not once in {text!r}")
        lines[name][line - 1] = text.replace(old, new)
    # the deviations: a step of their own, after the hooks
    lo, hi = BULB_LINES
    if lines["cmbase.mf"][lo - 1 : hi] != bulb_lines(frozenset(BULB_DEVIATIONS)):
        raise ValueError("a patch or hook touches cmbase's bulb")
    lines["cmbase.mf"][lo - 1 : hi] = bulb_lines(omit)
    out = {}
    for knuth, ours in OVERLAY_FILES.items():
        body = lines[knuth]
        if not body[0].startswith("% THIS IS THE OFFICIAL COMPUTER MODERN SOURCE FILE"):
            raise ValueError(f"{knuth}: no notice on line 1")
        body = _header(knuth, ours, omit) + [_rename(t) for t in body[2:]]
        if ours == "cpmbase.mf":
            body = body[:-1] + _BASE_TAIL if body[-1] == "" else body + _BASE_TAIL
        out[ours] = "\n".join(body)
    out[QUOTES_FILE] = quote_text()  # a file of its own, not a copy of one
    return out


def write_overlay(dest: Path = OVERLAY) -> None:
    for name, text in render_overlay().items():
        (dest / name).write_text(text, encoding="latin-1")


def main() -> int:
    write_overlay()
    for name in render_overlay():
        print(f"wrote {OVERLAY / name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
