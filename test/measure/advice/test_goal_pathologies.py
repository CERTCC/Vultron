#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University

"""The goal-by-goal comparison against the pathology cases (ADR-0235, #7154).

:data:`FAILS` records, for each restated pathology
(:mod:`test.measure.advice.goal_pathologies`), the cases the comparison
fails and the requirement each failure challenges; the test asserts the
recorded set exactly, so a change in the comparison or in the chance model
shows here.  :data:`BUILT_FAILS` records the same for a pathology that no case
of the corpus tests, from a case built for it.  The results table of
``docs/research/goal_by_goal_pathologies.md`` must show these counts, and
:func:`test_the_results_page_shows_the_recorded_counts` holds it to them.
"""

import re
from fractions import Fraction
from pathlib import Path

import pytest

from test.measure.advice.cases import CASES
from test.measure.advice.goal_pathologies import (
    GOAL_PATHOLOGIES,
    GoalPathology,
)
from test.measure.advice.pathologies import ALL_CASES
from vultron.measure.advice.goals import GoalJudgment
from vultron.measure.advice.judgment import (
    Group,
    OptionJudgment,
    advise_judgments,
    beats,
)
from vultron.measure.baselines import VendorDesideratum, scope_desiderata
from vultron.measure.standing import DesideratumStatus

_WITH_UNAWARE_EMBARGO = frozenset(
    {"ready-unready-unaware embargo", "deployed-ready-unready-unaware embargo"}
)

FAILS: dict[str, tuple[frozenset[str], str]] = {
    # The chance model gives an embargo revision no effect (#6492), so the
    # notice to the unaware vendor beats it, and a beaten option is shown
    # after publication now, which nothing beats.
    "P2": (_WITH_UNAWARE_EMBARGO, "SHD-03-011"),
}
"""The cases each pathology fails, and the requirement the failure challenges;
a pathology not listed fails none."""

BUILT_FAILS: dict[str, tuple[str, str]] = {
    # The comparison reads zones (SHD-03-010) and the no-harm test reads
    # marks, so an option that meets one desideratum and lowers another inside
    # its zone beats a no-harm option and is shown above it.
    "P4": ("test_p4_fails_in_a_case_built_for_it", "SHD-03-011"),
}
"""The pathologies no case of the corpus tests: each is held by a case built
for it, which fails, with the test that builds it and the requirement the
failure challenges."""

_PAGE = Path(__file__).parents[3] / "docs/research/goal_by_goal_pathologies.md"
_ROW = re.compile(r"^\| (P\d) \| (\d+) \| (\d+) \| (yes|no) \|$", re.M)


@pytest.mark.parametrize("pathology", GOAL_PATHOLOGIES, ids=lambda p: p.name)
def test_each_restated_pathology_has_a_case_that_tests_it_or_says_why_not(
    pathology: GoalPathology,
) -> None:
    tested = any(pathology.witness(c) for c in ALL_CASES)
    assert tested is (pathology.name not in BUILT_FAILS)


@pytest.mark.spec("SHD-03-013")
@pytest.mark.parametrize("pathology", GOAL_PATHOLOGIES, ids=lambda p: p.name)
def test_the_comparison_fails_only_its_recorded_cases(
    pathology: GoalPathology,
) -> None:
    failed = {
        case.name: lines
        for case in ALL_CASES
        if (lines := pathology.check(case))
    }
    recorded, _ = FAILS.get(pathology.name, (frozenset(), ""))
    assert set(failed) == recorded, failed


def test_each_recorded_failure_cites_an_advice_requirement() -> None:
    cited = [spec for _, spec in (*FAILS.values(), *BUILT_FAILS.values())]
    assert all(spec.startswith("SHD-03-") for spec in cited)
    assert all(name in globals() for name, _ in BUILT_FAILS.values())


@pytest.mark.spec("SHD-03-013")
def test_the_results_page_shows_the_recorded_counts() -> None:
    rows = {m[1]: m.groups()[1:] for m in _ROW.finditer(_PAGE.read_text())}
    expected = {
        p.name: (
            str(len(FAILS.get(p.name, (frozenset(), ""))[0])),
            str(sum(p.witness(c) for c in ALL_CASES)),
            "yes" if p.name in BUILT_FAILS else "no",
        )
        for p in GOAL_PATHOLOGIES
    }
    assert rows == expected


def _key(index: int) -> VendorDesideratum:
    return VendorDesideratum(scope_desiderata()[index], 1)


def _in_play(index: int, likelihood: Fraction) -> GoalJudgment:
    _s = DesideratumStatus.IN_PLAY
    return GoalJudgment(_key(index), _s, _s, likelihood, Fraction(1, 2))


@pytest.mark.spec("SHD-03-013")
def test_p4_fails_in_a_case_built_for_it() -> None:
    """P4 fails where an option meets one desideratum and lowers another
    inside its zone.

    The comparison reads zones (SHD-03-010) and the no-harm test reads marks
    (SHD-03-011), so the option beats a no-harm option, is a trade-off
    itself, and is shown above the no-harm option it beats.
    """
    met = DesideratumStatus.MET
    options = CASES[0].options
    raises = OptionJudgment(
        options[0], (_in_play(0, Fraction(6, 10)), _in_play(1, Fraction(1, 2)))
    )
    meets_and_lowers = OptionJudgment(
        options[1],
        (
            GoalJudgment(_key(0), met, DesideratumStatus.IN_PLAY),
            _in_play(1, Fraction(4, 10)),
        ),
    )
    assert beats(meets_and_lowers, raises)
    placed = {
        a.judgment: a.group
        for a in advise_judgments([raises, meets_and_lowers])
    }
    assert placed[raises] is Group.BEATEN
    assert placed[meets_and_lowers] is Group.TRADE_OFF
