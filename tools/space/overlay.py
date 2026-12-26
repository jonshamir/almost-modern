"""The zero overlay: Knuth's roman programs with the pixel constants at zero.

Every `PATCHES` row (tools/check/pixel_variants.py) is applied at factor 0
(Ruling 26: "scale" constants are gone, "drop" floors and ceilings are gone,
`change_width` is a no-op) to renamed copies of cmbase, roman and the roman
parts the rows touch: cmbase.mf becomes almbase.mf, roman.mf almroman.mf and
so on. Two hooks force the construction branches that flip inside the design
space; each is read only when known, so an unforced run takes Knuth's branch:

    alm_a_foot    1 = the a's foot, 0 = its hook (the test at romanl.mf:38)
    alm_arm_flip  1/0 for the test at cmbase.mf:110 in `arm`, for the 7's
                  second `arm` call only (romand.mf:230, the beak's upward
                  extension; the first, :227, keeps Knuth's test)

Each line stays at Knuth's line number (hooks go on the line they hook, the
header replaces Knuth's two-line notice), so a site named as `romanl.mf:38`
is line 38 of almromanl.mf. The files are generated; rewrite them with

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
    "cmbase.mf": "almbase.mf",
    "roman.mf": "almroman.mf",
    **{name: f"alm{name}" for name in _PARTS},
}

# (Knuth file, line, old, new): the branch hooks.
_A_TEST = "if hair#+.5stem#>1.5u#:"
_ARM_TEST = "if (y$$>y$) <> (ypart precontrol 1 of p_ > ypart postcontrol 1 of p_):"
# Only the beak's upward extension: Knuth's tests for the 7's two arms are
# (romand.mf:227, :230) = (F, F) at cmr5, cmr10, cmb10, cmbx12 and (F, T) at
# cmbx5 and cmbx7, so the first arm keeps Knuth's own test.
_SEVEN_ARM = "arm(2',3,b,beak_darkness,x3r-x.a0);"
HOOKS: list[tuple[str, int, str, str]] = [
    ("romanl.mf", 38, _A_TEST,
     "if if known alm_a_foot: alm_a_foot>0 else: hair#+.5stem#>1.5u# fi:"),
    ("cmbase.mf", 6, "cmbase:=1;", "almbase:=1; alm_seven_:=0;"),
    ("cmbase.mf", 110, _ARM_TEST,
     "if if (known alm_arm_flip) and (alm_seven_=1): alm_arm_flip>0 else: "
     + _ARM_TEST.removeprefix("if ").removesuffix(":") + " fi:"),
    ("romand.mf", 230, _SEVEN_ARM, "alm_seven_:=1; " + _SEVEN_ARM + " alm_seven_:=0;"),
]  # fmt: skip

# almspy.mp loads cmbase and then hooks its cmchar and font_setup; almbase,
# loaded after it by an overlay driver, redefines both, so hook them again.
# (cmbase.mf:491 then appends to extra_endchar twice: r:=r+shrink_fit is
# r:=r+0 under almspy, so the second copy changes nothing.)
_BASE_TAIL = [
    "% Almost Modern: almspy.mp hooks cmchar and font_setup after loading",
    "% cmbase; this file has just redefined both, so hook them again.",
    "if known alm_spy_: alm_hook_base_; fi",
    "",
]


def _header(knuth: str, ours: str) -> list[str]:
    """Two lines, in place of Knuth's notice (which names his file)."""
    return [
        f"% {ours}: GENERATED from Knuth's {knuth} by `{COMMAND}`; do not edit.",
        "% Almost Modern overlay: pixel constants at zero, alm_* branch hooks; "
        f"line numbers are {knuth}'s.",
    ]


def _rename(text: str) -> str:
    for knuth, ours in OVERLAY_FILES.items():
        text = re.sub(rf"\binput {knuth.removesuffix('.mf')}\b",
                      f"input {ours.removesuffix('.mf')}", text)  # fmt: skip
    return re.sub(r"\bcmbase\b", "almbase", text)


def render_overlay() -> dict[str, str]:
    """Overlay file name -> text."""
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
    out = {}
    for knuth, ours in OVERLAY_FILES.items():
        body = lines[knuth]
        if not body[0].startswith("% THIS IS THE OFFICIAL COMPUTER MODERN SOURCE FILE"):
            raise ValueError(f"{knuth}: no notice on line 1")
        body = _header(knuth, ours) + [_rename(t) for t in body[2:]]
        if ours == "almbase.mf":
            body = body[:-1] + _BASE_TAIL if body[-1] == "" else body + _BASE_TAIL
        out[ours] = "\n".join(body)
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
