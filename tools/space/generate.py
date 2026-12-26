"""Direct generation: any location of the axes, run by TeX itself, cached.

A location's parameters (params_at) are written as a driver file alm_<key>.mf
and run under MetaPost through the overlay (chars_at: the outlines' geometry)
or under METAFONT from Knuth's pristine sources (reference_at: bitmaps and
advance widths). The key covers the driver, the overlay and the code that runs
and reads TeX, so each result is computed once, in CACHE/<key>/.

A run works in its own directory and its files are renamed into place when it
is done, the one that marks a good result (chars.pkl, ref.gf) last. A run
that fails or dies leaves no marker and is rerun next time.
"""

from __future__ import annotations

import hashlib
import os
import pickle
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fontTools.tfmLib import TFM

from tools.check.gf import GFFont, read_gf
from tools.check.make_reference import ROOT, MetafontError, run_mf
from tools.check.raster import UPM
from tools.mfrun.run import OVERLAY, MetaPostError, run_mp
from tools.mfrun.spy import Char, parse_spy
from tools.space.axes import Location, params_at
from tools.space.params import Params, driver_text

CACHE = ROOT / "build" / "cache"
# the code a cached result depends on
CODE_FILES = [
    ROOT / "tools" / "mfrun" / "spy.py",
    ROOT / "tools" / "mfrun" / "run.py",
    ROOT / "tools" / "check" / "make_reference.py",
    Path(__file__).resolve(),
]
TIMEOUT = 300.0  # seconds for one TeX run; a normal one takes under 1


class GenerationError(RuntimeError):
    pass


def cache_key(params: Params, base: str, forced: dict[str, int]) -> str:
    """16 hex digits of the driver text, the overlay (almspy.mp too), CODE_FILES
    and UPM."""
    h = hashlib.sha256(driver_text(params, base, forced).encode("latin-1"))
    overlay = [
        p for p in sorted(OVERLAY.iterdir()) if p.is_file() and p.name[0] != "."
    ]
    for path in [*overlay, *CODE_FILES]:
        data = path.read_bytes()
        h.update(f"\0{path.name}\0{len(data)}\0".encode())
        h.update(data)
    h.update(f"\0upm {UPM}".encode())
    return h.hexdigest()[:16]


@contextmanager
def _run_dir(key: str, marker: str) -> Iterator[Path]:
    """A directory of its own for one run; on leaving, its files are renamed
    into CACHE/<key>/, `marker` last. After an exception the marker is
    dropped and the rest is kept for reading."""
    CACHE.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f"{key}.tmp-", dir=CACHE))
    ok = False
    try:
        yield work
        ok = True
    finally:
        final = CACHE / key
        final.mkdir(exist_ok=True)
        for path in sorted(work.iterdir(), key=lambda p: p.name == marker):
            if ok or path.name != marker:
                os.replace(path, final / path.name)
        shutil.rmtree(work)


def _write_driver(work: Path, job: str, text: str) -> None:
    (work / f"{job}.mf").write_text(text, encoding="latin-1")


def chars_at(loc: Location, forced: dict[str, int] | None = None) -> dict[int, Char]:
    """The characters at `loc` by code, as MetaPost paints them through the
    overlay; `forced` sets the overlay's branch hooks."""
    params = params_at(loc)
    key = cache_key(params, "overlay", forced or {})
    cached = CACHE / key / "chars.pkl"
    if cached.exists():
        return pickle.loads(cached.read_bytes())
    job = f"alm_{key}"
    with _run_dir(key, cached.name) as work:
        _write_driver(work, job, driver_text(params, "overlay", forced))
        try:
            res = run_mp(job, work, overlay=OVERLAY, search=[work], timeout=TIMEOUT)
        except subprocess.TimeoutExpired as e:
            raise GenerationError(f"{loc}: MetaPost timed out ({TIMEOUT} s)") from e
        except MetaPostError as e:
            raise GenerationError(f"{loc}: {e}") from e
        if res.errors:
            raise GenerationError(f"{loc}: {res.errors[0]}")
        if res.returncode != 0:
            raise GenerationError(f"{loc}: MetaPost exit code {res.returncode}")
        lines = res.spy.read_text().splitlines()
        begun = sum(line.startswith("CHAR ") for line in lines)
        if not begun or begun != lines.count("END"):
            raise GenerationError(f"{loc}: the spy log is incomplete")
        chars = {c.code: c for c in parse_spy("\n".join(lines))}
        if len(chars) != begun:
            raise GenerationError(f"{loc}: {begun} CHAR records, {len(chars)} codes")
        (work / cached.name).write_bytes(pickle.dumps(chars))
    return chars


def reference_at(loc: Location) -> tuple[GFFont, dict[int, float]]:
    """METAFONT's bitmaps at `loc`, at UPM pixels per em, from Knuth's sources,
    and its TFM widths by code, in font units."""
    params = params_at(loc)
    key = cache_key(params, "knuth", {})
    gf, tfm = CACHE / key / "ref.gf", CACHE / key / "ref.tfm"
    if not (gf.exists() and tfm.exists()):
        job = f"alm_{key}"
        with _run_dir(key, gf.name) as work:
            _write_driver(work, job, driver_text(params, "knuth"))
            try:
                res = run_mf(job, work, ppe=UPM, search=[work], timeout=TIMEOUT)
            except subprocess.TimeoutExpired as e:
                msg = f"{loc}: METAFONT timed out ({TIMEOUT} s)"
                raise GenerationError(msg) from e
            except MetafontError as e:
                # its first error line, else the whole message
                lines = str(e).splitlines()
                first = next((x for x in lines if x.startswith("! ")), str(e))
                raise GenerationError(f"{loc}: {first}") from e
            os.replace(res.tfm, work / tfm.name)
            os.replace(res.gf, work / gf.name)
    # fontTools gives TFM widths in em (one em = the design size)
    widths = {code: c["width"] * UPM for code, c in TFM(str(tfm)).chars.items()}
    return read_gf(gf), widths
