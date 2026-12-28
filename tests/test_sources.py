"""Vendored sources must stay byte-for-byte as vendored (see PLAN.md section 3)."""

import hashlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
KNUTH = ROOT / "sources" / "knuth"
MANIFEST = ROOT / "sources" / "knuth.sha256"
VENDORED = ["knuth", "concrete"]  # sources/<name>/ and sources/<name>.sha256


def read_manifest(name: str = "knuth"):
    entries = {}
    for line in (ROOT / "sources" / f"{name}.sha256").read_text().splitlines():
        digest, file = line.split(maxsplit=1)
        entries[file] = digest
    return entries


@pytest.mark.parametrize("name", VENDORED)
def test_manifest_lists_every_file(name):
    on_disk = {p.name for p in (ROOT / "sources" / name).iterdir() if p.is_file()}
    assert on_disk == set(read_manifest(name))


@pytest.mark.parametrize("name", VENDORED)
def test_files_match_manifest(name):
    folder = ROOT / "sources" / name
    bad = [
        file
        for file, digest in read_manifest(name).items()
        if hashlib.sha256((folder / file).read_bytes()).hexdigest() != digest
    ]
    assert bad == []


def test_core_programs_present():
    for name in ["cmbase.mf", "roman.mf", "cmr10.mf", "cmb10.mf", "cmr17.mf"]:
        assert (KNUTH / name).exists()


def test_concrete_parameter_files_present():
    for size in (5, 6, 7, 8, 9, 10):
        assert (ROOT / "sources" / "concrete" / f"ccr{size}.mf").exists()
