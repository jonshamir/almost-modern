"""A small test plot in the drafting style: points against tolerance.

    PYTHONPATH=. python -m tools.plot.demo

Writes notes/evidence/plot-style/demo.png. The numbers are the 12 sample
glyphs' point counts from the fewer-points spike's tolerance ladder
(notes/evidence/phase3/fewer-points/tolerance-ladder.md on its branch),
before rounding.
"""

from __future__ import annotations

from pathlib import Path

from tools.plot.style import d, plt

OUT = Path(__file__).resolve().parents[2] / "notes" / "evidence" / "plot-style" / "demo.png"

TODAY = 2535  # today's font, final points
N = (1, 2, 3, 5, 10, 20, 50, 100)  # tolerance, units of 2,000 to the em
SPLINES = (1863, 1690, 1651, 1565, 1454, 1358, 1259, 1143)  # the spike's fitter A
LOOSENED = (2156, 1871, 1749, 1598, 1422, 1334, 1251, 1222)  # today's method, loosened
FLOOR = 549  # corners and line ends alone


def main() -> Path:
    fig, ax = plt.subplots(figsize=(6.4, 4.6))
    fig.subplots_adjust(left=0.11, right=0.95, top=0.9, bottom=0.3)
    ax.plot(N, SPLINES, marker="o", ms=2.5, label="TANGENT SPLINES")
    ax.plot(N, LOOSENED, marker="o", ms=2.5, label="TODAY'S METHOD, LOOSENED")
    ax.axhline(TODAY, color=d.INK, lw=0.7, ls=":")
    ax.text(1.05, TODAY + 40, "TODAY'S FONT", size=6)
    ax.axhline(FLOOR, color=d.GRAY, lw=0.7, ls=":")
    ax.text(1.05, FLOOR + 40, "CORNERS AND LINE ENDS ALONE", size=6, color=d.GRAY)
    ax.set_xscale("log")
    ax.set_xticks(N, [str(n) for n in N])
    ax.set_xlim(0.9, 130)
    ax.set_ylim(0, 2800)
    ax.set_xlabel("TOLERANCE [UNITS]")
    ax.set_ylabel("POINTS [COUNT]")
    ax.set_title("FIG. 1  POINTS AGAINST TOLERANCE")
    ax.legend(loc="upper right", bbox_to_anchor=(1.0, 0.88))

    k = N.index(10)
    saved = 1 - SPLINES[k] / TODAY
    d.dimension(ax, SPLINES[k], TODAY, 14.5, f"-{saved:.0%}", axis="y")
    cross = next(i for i, (a, b) in enumerate(zip(SPLINES, LOOSENED)) if b < a)
    d.balloon(ax, (N[cross], LOOSENED[cross]), "1", offset=(-26, -34))
    fig.text(0.11, 0.2, "1  TODAY'S METHOD DRAWS LEVEL FROM HERE", size=6, color=d.RED)

    d.title_block(fig, "POINTS AGAINST TOLERANCE", {"GLYPHS": "12 SAMPLE", "GRID": "2000", "SHEET": "1/1"})
    d.border(fig)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT)
    return OUT


if __name__ == "__main__":
    print(main())
