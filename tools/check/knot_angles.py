"""How far the engine's outlines turn at the knots between two cubics.

    python -m tools.check.knot_angles [--src DIR]

DIR holds a placement's cubic master UFOs (default build/place/committed-font).
At every knot where a cubic runs into another cubic (read as
tools.build.refit reads contours), the turn between the incoming and the
outgoing handle, in every master. The refit's corner rule
(tools.build.refit.KNOT_ANGLE_DEG) has to fall in the gap between the
engine's smooth knots and its corners; the table, written to
notes/evidence/phase3/point-reduction/knot-angles.md, shows where the gap is.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import ufoLib2

from tools.build.refit import KNOT_ANGLE_DEG, _cubic_segments, _unit

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "notes" / "evidence" / "phase3" / "point-reduction" / "knot-angles.md"
COMMAND = "python -m tools.check.knot_angles"
EDGES = (0, 1e-6, 1e-4, 1e-3, 2e-3, 5e-3, 1e-2, 2e-2, 5e-2, 0.1, 0.2, 0.5, math.pi + 1)  # radians


def knot_turns(src: Path) -> tuple[list[tuple[float, str, str]], int]:
    """(turn in radians, master, glyph) at every cubic-to-cubic knot, and
    the number of such knots where a handle has no length."""
    turns, zero = [], 0
    for path in sorted(src.glob("*.ufo")):
        font = ufoLib2.Font.open(path, lazy=True)
        for name in sorted(font.keys()):
            for segs in _cubic_segments(font[name]):
                for a, b in zip(segs, segs[1:]):
                    if len(a) != 4 or len(b) != 4:
                        continue
                    ta, tb = _unit(a[3] - a[2]), _unit(b[1] - b[0])
                    if ta is None or tb is None:
                        zero += 1
                        continue
                    turn = math.atan2(abs(float(ta[0] * tb[1] - ta[1] * tb[0])), float(ta @ tb))
                    turns.append((turn, path.stem, name))
    return turns, zero


def report(src: Path, turns: list[tuple[float, str, str]], zero: int) -> str:
    limit = math.radians(KNOT_ANGLE_DEG)
    smooth = [t for t in turns if t[0] <= limit]
    corners = [t for t in turns if t[0] > limit]
    masters = len({m for _, m, _ in turns})
    src = src.resolve()
    if src.is_relative_to(ROOT):
        src = src.relative_to(ROOT)
    elif "build" in src.parts:  # another checkout's build folder
        src = Path(*src.parts[src.parts.index("build") :])
    lines = [
        "# Turns at the knots between two cubics",
        "",
        f"`{COMMAND} --src {src}`: {masters} masters, {len(turns) + zero:,} knots where a",
        f"cubic runs into a cubic ({zero:,} of them with a handle of no length, left out).",
        "",
        "| turn (radians) | knots |",
        "|---|---:|",
    ]
    for lo, hi in zip(EDGES, EDGES[1:]):
        hi_text = "π" if hi > math.pi else f"{hi:g}"
        lines.append(f"| {lo:g} – {hi_text} | {sum(lo <= t < hi for t, _, _ in turns):,} |")
    top, bottom = max(smooth), min(corners)
    lines += [
        "",
        f"The refit's corner rule, KNOT_ANGLE_DEG = {KNOT_ANGLE_DEG:g}° ({limit:.4f} rad):",
        f"{len(smooth):,} knots at or under it, the largest {math.degrees(top[0]):.2f}° "
        f"({top[2]}, {top[1]}); {len(corners):,} over it, the smallest "
        f"{math.degrees(bottom[0]):.2f}° ({bottom[2]}, {bottom[1]}).",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--src", type=Path, default=ROOT / "build" / "place" / "committed-font")
    args = ap.parse_args(argv)
    turns, zero = knot_turns(args.src)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(report(args.src, turns, zero))
    print(OUT.read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
