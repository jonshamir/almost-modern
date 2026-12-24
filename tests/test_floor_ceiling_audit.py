"""The floor/ceiling audit (spec §6) lists every call site in the programs in scope."""

import re
from pathlib import Path

from tools.check import pixel_literals

ROOT = Path(__file__).resolve().parents[1]
KNUTH = ROOT / "sources" / "knuth"
AUDIT = ROOT / "notes" / "phase1-floor-ceiling.md"

IN_SCOPE = ["cmbase", "roman", "romanu", "romanl", "greeku", "romand", "romanp",
            "romspl", "romspu", "punct", "accent", "romlig", "comlig", "romsub"]


# A METAFONT symbolic token is a run of letters and underscores, so
# `2ceiling` (cmbase.mf:303) is a call; `\b` would miss it after a digit.
CALL = re.compile(r"(?<![A-Za-z_])(floor|ceiling)(?![A-Za-z_])")


def test_audit_covers_every_site():
    sites = {f"{f}.mf:{n}" for f in IN_SCOPE
             for n, line in enumerate((KNUTH / f"{f}.mf").read_text().splitlines(), 1)
             if CALL.search(line.split("%")[0])}
    assert len(sites) == 16  # spec §6 counted 15; it missed cmbase.mf:303
    rows = set(re.findall(r"^\| `?(\w+\.mf:\d+)`? \|", AUDIT.read_text(), re.M))
    assert rows == sites


def test_every_literal_is_a_row_or_a_listed_exclusion():
    hits, matches = pixel_literals.search()
    tally = pixel_literals.counts(hits, pixel_literals.audit_rows())
    assert tally.get("unclassified", 0) == 0, [
        f"{h.file}:{h.line}"
        for h in hits
        if pixel_literals.classify(h, pixel_literals.audit_rows()) == "unclassified"
    ]
    text = AUDIT.read_text()
    assert f"The patterns find {len(hits)} literals ({matches} pattern matches" in text
    for key, description in pixel_literals.CATEGORIES:
        assert f"- {tally[key]}: {description}\n" in text, key


def test_audit_rows_name_the_sites_of_both_tables():
    rows = pixel_literals.audit_rows()
    assert ("cmbase.mf", 303) in rows  # §1: `cmbase.mf:303`
    assert {("romanu.mf", n) for n in (344, 346, 380, 382)} <= rows  # §2: lists
    assert {("romanl.mf", n) for n in range(704, 708)} <= rows  # §2: a range
    assert ("romlig.mf", 152) in rows  # §2: in the expression cell


def test_pen_angles_are_the_second_argument_of_pos():
    def kind(code, literal):
        col = code.index(literal)
        hit = pixel_literals.Hit("x.mf", 1, col, float(literal), (1,), code)
        return pixel_literals.classify(hit, set())

    assert kind("pos1(hair,angle(z2-z1)+90);", "90") == "pen angle"
    assert kind("pos6(.2[vair,stem'],-90);", "90") == "pen angle"
    assert kind("penpos8'(cap_hair,-180);", "180") == "pen angle"
    assert kind("z9=z8+(1.75u,0) rotated(angle(z8-z10)+90);", "90") == "other angle"
    assert kind("top y4r=h+1;", "1") == "unclassified"
