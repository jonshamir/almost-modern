"""What cmr5 looks like with and without the f-ligatures and f-kerns.

Knuth's cmr5 is a `ligs=1` font: it has no ff, fi, fl, ffi, ffl and none of
the kerns after f. The variable font's masters are generated with `ligs=2`
at every size (tools/space/axes.py), so at opsz 5 they would form them.
This sets the same English text in TeX twice: in Knuth's cmr5, and in a
scratch copy of cmr5 with `ligs:=2` (never committed; Knuth's files are not
edited). It writes notes/evidence/phase3/cmr5-ligs/cmr5-ligs.png and a list
of the ligatures and kerns the two TFMs differ by.

    python -m tools.check.cmr5_ligs
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from tools.build.kerning import lig_kern

ROOT = Path(__file__).resolve().parents[2]
KNUTH = ROOT / "sources" / "knuth"
OUT = ROOT / "notes" / "evidence" / "phase3" / "cmr5-ligs"
MAG = 4  # cmr5 at 4x: 20 pt on the page, 2400 dpi bitmaps at -D 600

TEXT = [
    r"The office staff fled; fifty affluent firms shuffled off.",
    r"Chief? If! (off) [if] the cliff's edge, a flight of offers.",
]

TEX = r"""
\nopagenumbers \parindent=0pt \hsize=9in \raggedright
\font\knuth=cmr5 scaled %(m)d000
\font\ligs=cpmligfive scaled %(m)d000
\def\sample#1#2{{\tenrm #1}\par\nointerlineskip\vskip4pt{#2 %(text)s}\par\vskip14pt}
\sample{Knuth's cmr5 (ligs=1): no f-ligatures, no kerns after f}{\knuth}
\sample{cmr5 with ligs=2, as the variable font's masters are generated}{\ligs}
\bye
"""


def _run(cmd: list[str], cwd: Path, env: dict | None = None) -> None:
    subprocess.run(cmd, cwd=cwd, env=env, check=True, capture_output=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cpmligs-") as d:
        work = Path(d)
        src = (KNUTH / "cmr5.mf").read_text(encoding="latin-1")
        assert src.count("ligs:=1;") == 1
        (work / "cpmligfive.mf").write_text(src.replace("ligs:=1;", "ligs:=2;"), encoding="latin-1")
        env = dict(os.environ, MFINPUTS=f"{KNUTH}:")
        _run(["mf", rf"\mode=ljfour; mag={MAG}; nonstopmode; input cpmligfive"], work, env)
        dpi = 600 * MAG
        _run(["gftopk", f"cpmligfive.{dpi}gf", f"cpmligfive.{dpi}pk"], work)
        text = r"\par ".join(TEXT)
        (work / "sample.tex").write_text(TEX % {"m": MAG, "text": text})
        _run(["tex", "-interaction=nonstopmode", "sample.tex"], work)
        _run(["dvipng", "-D", "600", "-T", "tight", "-bg", "White",
              "-o", str(OUT / "cmr5-ligs.png"), "sample.dvi"], work)
        knuth = lig_kern(ROOT / "reference" / "cmr5" / "cmr5.tfm")  # TeX's first-match reading
        ligs = lig_kern(work / "cpmligfive.tfm")

    def pairs(t, attr):
        return {(a, b): v for a, row in getattr(t, attr).items() for b, v in row.items()}

    name = lambda c: chr(c) if 32 < c < 127 else f"0x{c:02X}"
    lines = ["# cmr5 with ligs=2 against Knuth's cmr5 (ligs=1)", ""]
    for attr, field, unit in (("ligatures", "ligatures", ""), ("kerning", "kerns", " em")):
        k, l = pairs(knuth, field), pairs(ligs, field)
        extra = sorted(set(l) - set(k))
        changed = sorted(p for p in set(l) & set(k) if l[p] != k[p])
        lines.append(f"## {attr}: {len(extra)} only with ligs=2, {len(changed)} changed")
        for a, b in extra:
            v = l[(a, b)]
            v = f"{v:+.4f}{unit}" if attr == "kerning" else f"-> {name(v[1]) if isinstance(v, tuple) else v}"
            lines.append(f"- {name(a)} {name(b)}: {v}")
        lines.append("")
    (OUT / "cmr5-ligs.md").write_text("\n".join(lines))
    print(OUT / "cmr5-ligs.png")


if __name__ == "__main__":
    main()
