"""Run a Computer Modern font under MetaPost (mfplain) with the cpmspy logger.

The CM programs run unchanged. MetaPost must use its default `scaled`
number system: under `double`, cmr10 stops with 54 errors (endpoints that
METAFONT computes as equal no longer are, so `&` joins fail).

mfplain fixes pt at 49.8 pixels whatever the mode, and makes the rounding
macros identities, so there is no resolution to choose: geometry comes out
in mfplain pixels and the spy log records pt and the design size.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from tools.check.make_reference import KNUTH, errors_in_log

ROOT = Path(__file__).resolve().parents[2]
OVERLAY = ROOT / "sources" / "overlay"

MODE = """\
% Computer Postmodern MetaPost mode: no proof marks, write a TFM, ideal shapes.
proofing:=0; fontmaking:=1; tracingtitles:=0;
pixels_per_inch:=72.27;
blacker:=0; fillin:=0; o_correction:=1;
"""


OVERLAY_FLAG = "cpm_overlay_:=1; "  # cpmspy.mp loads no Knuth cmbase when known
_CPMBASE = re.compile(r"\binput cpmbase\b")


def _inputs_cpmbase(font: str, dirs: list[Path]) -> bool:
    """Whether the driver `font`.mf that MetaPost will find first in `dirs`
    inputs the overlay's cpmbase."""
    for d in dirs:
        f = Path(d) / f"{font}.mf"
        if f.exists():
            return bool(_CPMBASE.search(f.read_text(encoding="latin-1")))
    return False


class MetaPostError(RuntimeError):
    pass


@dataclass
class MPResult:
    font: str
    spy: Path
    tfm: Path
    log: Path
    errors: list[str]
    returncode: int


def run_mp(
    font: str,
    outdir: Path,
    knuth: Path | None = None,
    overlay: Path | None = None,
    search: list[Path] | None = None,
    timeout: float | None = None,
    recorder: bool = False,
) -> MPResult:
    """Run `font`; `knuth` and `overlay` replace the source and overlay
    directories (tools/check/pixel_variants.py runs patched copies). `search`
    lists extra input directories, searched before both. After `timeout`
    seconds the run is killed (subprocess.TimeoutExpired). With `recorder`,
    MetaPost lists every file it opens in `font`.fls (-recorder)."""
    mpost = shutil.which("mpost")
    if mpost is None:
        raise MetaPostError("mpost not found on PATH (install TeX Live)")
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "cpmmode.mp").write_text(MODE)
    env = dict(os.environ)
    # MetaPost looks up .mp files on MPINPUTS but .mf files on MFINPUTS; the
    # trailing separator keeps TeX Live's path last (for mfplain.mp).
    dirs = [*(search or []), overlay or OVERLAY, knuth or KNUTH]
    inputs = os.pathsep.join(str(d) for d in dirs) + os.pathsep
    env["MPINPUTS"] = inputs
    env["MFINPUTS"] = inputs
    # an overlay driver loads cpmbase itself: the spy then loads no cmbase
    overlay_run = _inputs_cpmbase(font, dirs)
    cmd = [
        mpost,
        "-mem=mfplain",
        f"-jobname={font}",
        "-interaction=nonstopmode",
        "-numbersystem=scaled",
        *(["-recorder"] if recorder else []),
        f'\\relax smode="cpmmode.mp"; {OVERLAY_FLAG if overlay_run else ""}input cpmspy; input {font}',
    ]
    proc = subprocess.run(
        cmd, cwd=outdir, env=env, capture_output=True, text=True, timeout=timeout
    )
    log = outdir / f"{font}.log"
    errors = errors_in_log(log.read_text(encoding="latin-1")) if log.exists() else []
    spy, tfm = outdir / f"{font}.spy", outdir / f"{font}.tfm"
    if not spy.exists():
        raise MetaPostError(f"{font}: no spy log\n{proc.stdout[-2000:]}")
    return MPResult(font, spy, tfm, log, errors, proc.returncode)
