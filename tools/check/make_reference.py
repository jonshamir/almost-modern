"""Generate the METAFONT ground truth: high-resolution GF bitmaps and TFM files.

Every font runs under plain METAFONT from the pristine sources in
sources/knuth/, in a mode with blacker = 0, fillin = 0 and full overshoot
(METAFONT's ideal shapes, PLAN.md: GRAD 0 reference). The resolution is set
per font so that every font gets the same number of pixels per em (one em =
the design size).

    python -m tools.check.make_reference              # all fonts in scope
    python -m tools.check.make_reference cmr10 cmb10  # some fonts
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KNUTH = ROOT / "sources" / "knuth"
REFERENCE = ROOT / "reference"

# pixels per em. METAFONT keeps numbers below 4096; cmr5 overflows at 3000
# px/em, 2000 works for every font in scope (2000-3000 not tried).
DEFAULT_PPE = 2000

ROMAN = (
    [f"cmr{s}" for s in (5, 6, 7, 8, 9, 10, 12, 17)]
    + ["cmb10"]
    + [f"cmbx{s}" for s in (5, 6, 7, 8, 9, 10, 12)]
    + [f"cmsl{s}" for s in (8, 9, 10, 12)]
    + ["cmbxsl10", "cmcsc10"]
)
ITALIC = [f"cmti{s}" for s in (7, 8, 9, 10, 12)] + ["cmbxti10", "cmu10"]
SANS = (
    [f"cmss{s}" for s in (8, 9, 10, 12, 17)]
    + [f"cmssi{s}" for s in (8, 9, 10, 12, 17)]
    + ["cmssbx10", "cmssdc10", "cmssq8", "cmssqi8"]
)
MONO = [f"cmtt{s}" for s in (8, 9, 10, 12)] + [
    "cmsltt10",
    "cmitt10",
    "cmvtt10",
    "cmtcsc10",
]
FONTS_IN_SCOPE = ROMAN + ITALIC + SANS + MONO

MODE_TEMPLATE = """\
% Computer Postmodern reference mode: ideal shapes at {ppe} pixels per em.
proofing:=0; fontmaking:=1; tracingtitles:=0;
pixels_per_inch:=72.27;  % one pixel per point at mag 1; mag sets the size
blacker:=0; fillin:=0; o_correction:=1;
"""


class MetafontError(RuntimeError):
    pass


@dataclass
class RunResult:
    font: str
    gf: Path
    tfm: Path
    log: Path


def find_input(name: str, search: list[Path] | None = None) -> Path:
    for d in [*(search or []), KNUTH]:
        if (d / name).exists():
            return d / name
    raise FileNotFoundError(name)


def design_size(font: str, search: list[Path] | None = None) -> float:
    """Design size in points, from the driver file (`font_size 10pt#;`)."""
    text = find_input(f"{font}.mf", search).read_text(encoding="latin-1")
    m = re.search(r"font_size\s+([0-9.]+)\s*pt#", text)
    if not m:
        raise ValueError(f"no font_size in {font}.mf")
    return float(m.group(1))


def mf_env(search: list[Path] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    # Given directories, then the pristine sources; the trailing separator
    # keeps TeX Live's own search path last (for plain.mf and friends).
    dirs = [*(search or []), KNUTH]
    env["MFINPUTS"] = os.pathsep.join(str(d) for d in dirs) + os.pathsep
    return env


def errors_in_log(log_text: str) -> list[str]:
    return [line for line in log_text.splitlines() if line.startswith("! ")]


def run_mf(
    font: str,
    outdir: Path,
    ppe: float = DEFAULT_PPE,
    search: list[Path] | None = None,
    prelude: str = "",
    timeout: float | None = None,
) -> RunResult:
    """Run METAFONT on one font; return the GF, TFM and log paths.

    `search` lists extra input directories, searched before sources/knuth.
    `prelude` is METAFONT code run after the mode and `mag` are set and
    before the font's driver file is input. After `timeout` seconds the run
    is killed (subprocess.TimeoutExpired).
    """
    mf = shutil.which("mf")
    if mf is None:
        raise MetafontError("mf not found on PATH (install TeX Live)")
    outdir.mkdir(parents=True, exist_ok=True)
    # METAFONT numbers stay below 4096, so a huge pixels_per_inch would
    # overflow; one pixel per point times mag gives the same result.
    mag = ppe / design_size(font, search)
    mode = outdir / "amref.mf"
    mode.write_text(MODE_TEMPLATE.format(ppe=ppe))
    cmd = [
        mf,
        "-interaction=batchmode",
        f"-output-directory={outdir}",
        f"-jobname={font}",  # a prelude may input a file first
        f'\\smode="{mode}"; mag:={mag:.6f}; {prelude} input {font}',
    ]
    proc = subprocess.run(
        cmd,
        cwd=outdir,
        env=mf_env(search),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    log = outdir / f"{font}.log"
    log_text = log.read_text(encoding="latin-1") if log.exists() else proc.stdout
    errs = errors_in_log(log_text)
    gfs = sorted(outdir.glob(f"{font}.*gf"))
    tfm = outdir / f"{font}.tfm"
    if proc.returncode != 0 or errs or not gfs or not tfm.exists():
        detail = "\n".join(errs[:10]) or proc.stdout[-2000:]
        raise MetafontError(f"{font}: METAFONT failed\n{detail}")
    return RunResult(font, gfs[-1], tfm, log)


def build(font: str, ppe: int = DEFAULT_PPE, dest: Path = REFERENCE) -> dict:
    from tools.check.gf import read_gf

    with tempfile.TemporaryDirectory(prefix=f"amref-{font}-") as tmp:
        res = run_mf(font, Path(tmp), ppe)
        target = dest / font
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
        gf_path = target / f"{font}.gf"
        shutil.copy(res.gf, gf_path)
        shutil.copy(res.tfm, target / f"{font}.tfm")
        shutil.copy(res.log, target / f"{font}.mflog")
    gf = read_gf(gf_path)
    info = {
        "font": font,
        "design_size_pt": design_size(font),
        "pixels_per_em": ppe,
        "hppp": gf.hppp / 65536,
        "chars": len(gf.chars),
        "codes": sorted(gf.chars),
    }
    (target / "info.json").write_text(json.dumps(info, indent=1) + "\n")
    return info


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("fonts", nargs="*", help="fonts to build (default: all in scope)")
    ap.add_argument("--ppe", type=int, default=DEFAULT_PPE, help="pixels per em")
    ap.add_argument("--dest", type=Path, default=REFERENCE)
    args = ap.parse_args(argv)
    failed = []
    for font in args.fonts or FONTS_IN_SCOPE:
        try:
            info = build(font, args.ppe, args.dest)
            print(f"{font}: {info['chars']} chars at {args.ppe} px/em")
        except MetafontError as e:
            failed.append(font)
            print(e, file=sys.stderr)
    if failed:
        print(f"FAILED: {' '.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
