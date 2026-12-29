from tools.space.check_builds import check, read_hashes

TTF, WOFF2, OTHER = "a" * 64, "b" * 64, "c" * 64
RECORDED = {"font": {"ttf_sha256": TTF, "woff2_sha256": WOFF2}}


def output(ttf=TTF, woff2=WOFF2):
    return f"x.ttf\nx.woff2\nttf sha256 {ttf}\nwoff2 sha256 {woff2}\n"


def test_read_hashes():
    assert read_hashes(output()) == {"ttf": TTF, "woff2": WOFF2}


def test_identical_and_recorded_passes():
    assert check({"1": output(), "2": output()}, RECORDED) == []


def test_builds_that_differ_fail():
    lines = check({"1": output(), "2": output(woff2=OTHER)}, RECORDED)
    assert len(lines) == 1 and "woff2 builds differ" in lines[0]


def test_builds_that_agree_but_are_not_recorded_fail():
    lines = check({"1": output(ttf=OTHER), "2": output(ttf=OTHER)}, RECORDED)
    assert len(lines) == 1 and "not the recorded one" in lines[0]


def test_nothing_to_compare_fails():
    assert check({"1": output()}, RECORDED)
    assert len(check({"1": "stopped\n", "2": output()}, RECORDED)) == 2
    assert len(check({"1": output(), "2": output()}, {})) == 2


def test_toolchain_fields_are_tolerated():
    """masters.json records the toolchain next to the hashes."""
    recorded = {"font": {**RECORDED["font"], "toolchain": {"python": "3.14.4", "numpy": "2.5.5"}}}
    assert check({"1": output(), "2": output()}, recorded) == []


def test_build_only_mismatch_lines_are_not_read_as_hashes():
    """--build-only prints a mismatch next to the hashes, into the same file."""
    from tools.space.place import build_only_lines

    text = "\n".join(build_only_lines("x.ttf", "x.woff2", {"ttf": OTHER, "woff2": WOFF2}, RECORDED, {})) + "\n"
    assert read_hashes(text) == {"ttf": OTHER, "woff2": WOFF2}
    lines = check({"1": text, "2": text}, RECORDED)
    assert len(lines) == 1 and "not the recorded one" in lines[0]
