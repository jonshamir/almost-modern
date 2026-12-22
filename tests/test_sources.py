"""Knuth's sources must stay byte-for-byte as vendored (see PLAN.md section 3)."""

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KNUTH = ROOT / "sources" / "knuth"
MANIFEST = ROOT / "sources" / "knuth.sha256"


def read_manifest():
    entries = {}
    for line in MANIFEST.read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        entries[name] = digest
    return entries


def test_manifest_lists_every_file():
    on_disk = {p.name for p in KNUTH.iterdir() if p.is_file()}
    assert on_disk == set(read_manifest())


def test_files_match_manifest():
    bad = [
        name
        for name, digest in read_manifest().items()
        if hashlib.sha256((KNUTH / name).read_bytes()).hexdigest() != digest
    ]
    assert bad == []


def test_core_programs_present():
    for name in ["cmbase.mf", "roman.mf", "cmr10.mf", "cmb10.mf", "cmr17.mf"]:
        assert (KNUTH / name).exists()
