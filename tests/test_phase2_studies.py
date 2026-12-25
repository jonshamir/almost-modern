import numpy as np

from tools.check.pixel_variants import PATCHES, make_sources
from tools.check.point_budget import straight, zero_length


def test_every_pixel_patch_applies(tmp_path):
    src = make_sources(tmp_path / "k", 0.0)
    for name, line, old, new in PATCHES:
        text = (src / name).read_text(encoding="latin-1").split("\n")[line - 1]
        assert new.replace("F", "0.000000") in text, (name, line)


def test_patches_are_audit_rows():
    # every patched line is a §1 or §2 site of the floor/ceiling audit
    from tools.check.pixel_literals import audit_rows

    rows = audit_rows()
    for name, line, _, _ in PATCHES:
        assert (name.removesuffix(".mf"), line) in rows or (name, line) in rows, (name, line)


def test_straight_and_zero_length():
    line = np.array([[[0, 0], [1, 0.1], [2, -0.1], [3, 0]]], float)
    bend = np.array([[[0, 0], [1, 2], [2, 2], [3, 0]]], float)
    dot = np.zeros((2, 4, 2))
    assert straight(line) and not straight(bend)
    assert zero_length(dot) and not zero_length(line)
