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
shows here.  :data:`BUILT_CASES` names the case built for a pathology that no
case of the corpus tests, and :data:`BUILT_FAILS` the built cases that fail.
The results table of ``docs/research/goal_by_goal_pathologies.md`` must show
these counts, and
:func:`test_the_results_page_shows_the_recorded_counts` holds it to them.
"""

import re
from fractions import Fraction
from pathlib import Path

import pytest

from test.measure.advice.cases import ALL_CASES, CASES
from test.measure.advice.goal_pathologies import (
    GOAL_PATHOLOGIES,
    GoalPathology,
    judged,
)
from vultron.measure.advice.goals import LOSING_MOVES, GoalJudgment
from vultron.measure.advice.judgment import (
    Group,
    OptionJudgment,
    advise_judgments,
    beats,
    is_no_harm,
)
from vultron.measure.baselines import (
    DEPLOYER_OWN_COMPLETION,
    PUBLIC_COMPLETION,
    VENDOR_OWN_COMPLETION,
    EventKind,
    Step,
    VendorDesideratum,
    scope_desiderata,
)
from vultron.measure.standing import DesideratumStatus

_WITH_EMBARGO = frozenset(
    {
        "ready-unready embargo",
        "unready-unready embargo",
        "ready-unready-unaware embargo",
        "deployed-ready-unready-unaware embargo",
        "ready-unready embargo, three coordinator options",
    }
)

_WITH_UNAWARE = frozenset(
    {
        "ready-unready-unaware embargo",
        "ready-unready-unaware no-embargo",
        "deployed-ready-unready-unaware embargo",
        "deployed-ready-unready-unaware no-embargo",
    }
)

FAILS: dict[str, tuple[frozenset[str], str]] = {
    # The chance model gives an embargo revision no effect (#6492), so the
    # extension moves no desideratum.  With an unaware vendor the notice
    # beats it; otherwise it is neutral.  Either way it is shown after
    # publication now, a trade-off that nothing beats.
    "P2": (_WITH_EMBARGO, "SHD-03-011"),
}
"""The cases each pathology fails, and the requirement the failure challenges;
a pathology not listed fails none."""

BUILT_CASES: dict[str, str] = {
    # No option of the corpus beats a no-harm option.
    "P4": "test_p4_holds_in_a_case_built_for_it",
}
"""The pathologies no case of the corpus tests: each is held by a case built
for it, with the test that builds it."""

BUILT_FAILS: dict[str, str] = {}
"""The pathologies of :data:`BUILT_CASES` whose built case fails, with the
requirement the failure challenges; a pathology not listed passes."""

_PAGE = Path(__file__).parents[3] / "docs/research/goal_by_goal_pathologies.md"
_ROW = re.compile(
    r"^\| (P\d) \| (\d+) \| (\d+) \| (holds|fails|none) \|$", re.M
)


@pytest.mark.parametrize("pathology", GOAL_PATHOLOGIES, ids=lambda p: p.name)
def test_each_restated_pathology_has_a_case_that_tests_it_or_says_why_not(
    pathology: GoalPathology,
) -> None:
    tested = any(pathology.witness(c) for c in ALL_CASES)
    assert tested is (pathology.name not in BUILT_CASES)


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
    cited = [spec for _, spec in FAILS.values()] + list(BUILT_FAILS.values())
    assert all(spec.startswith("SHD-03-") for spec in cited)
    assert BUILT_FAILS.keys() <= BUILT_CASES.keys()
    assert all(name in globals() for name in BUILT_CASES.values())


def _built(name: str) -> str:
    if name not in BUILT_CASES:
        return "none"
    return "fails" if name in BUILT_FAILS else "holds"


@pytest.mark.spec("SHD-03-013")
def test_the_results_page_shows_the_recorded_counts() -> None:
    rows = {m[1]: m.groups()[1:] for m in _ROW.finditer(_PAGE.read_text())}
    expected = {
        p.name: (
            str(len(FAILS.get(p.name, (frozenset(), ""))[0])),
            str(sum(p.witness(c) for c in ALL_CASES)),
            _built(p.name),
        )
        for p in GOAL_PATHOLOGIES
    }
    assert rows == expected


def _key(index: int) -> VendorDesideratum:
    return VendorDesideratum(scope_desiderata()[index], 1)


def _in_play(index: int, likelihood: Fraction) -> GoalJudgment:
    _s = DesideratumStatus.IN_PLAY
    return GoalJudgment(_key(index), _s, _s, likelihood, Fraction(1, 2))


@pytest.mark.spec("SHD-03-011")
def test_p4_holds_in_a_case_built_for_it() -> None:
    """P4 holds where an option meets one desideratum and lets another fall
    inside its zone, and beats an option that improves the odds of the
    first.

    The comparison and the no-harm test both read zones (SHD-03-010,
    SHD-03-011), so the fall inside a zone shows only as its mark and is not
    given up: the option is no-harm,
    and the no-harm option it beats is shown below it.  A rise inside a zone
    would be no gain, so the beaten option's rise crosses into likely.
    """
    met = DesideratumStatus.MET
    options = CASES[0].options
    improves = OptionJudgment(
        options[0], (_in_play(0, Fraction(7, 10)), _in_play(1, Fraction(1, 2)))
    )
    meets_and_falls_in_zone = OptionJudgment(
        options[1],
        (
            GoalJudgment(_key(0), met, DesideratumStatus.IN_PLAY),
            _in_play(1, Fraction(4, 10)),
        ),
    )
    assert beats(meets_and_falls_in_zone, improves)
    assert is_no_harm(improves)
    assert is_no_harm(meets_and_falls_in_zone)
    assert meets_and_falls_in_zone.gives_up == ()
    placed = {
        a.judgment: a.group
        for a in advise_judgments([improves, meets_and_falls_in_zone])
    }
    assert placed[improves] is Group.BEATEN
    assert placed[meets_and_falls_in_zone] is Group.NO_HARM


_COMPLETION = frozenset(
    {VENDOR_OWN_COMPLETION, DEPLOYER_OWN_COMPLETION, PUBLIC_COMPLETION}
)


@pytest.mark.spec("CEH-13-004")
@pytest.mark.parametrize("name", sorted(_WITH_UNAWARE))
def test_a_notice_is_neutral_or_better_on_both_completion_parts(
    name: str,
) -> None:
    """Telling an unaware vendor of the vul is a prerequisite of all the
    rest, so it costs neither part of the vendor's completion goal
    anything (ADR-0229): the case's part is scoped to the vendor learning
    first, and the vendor's own part needs its awareness anyway."""
    (case,) = [c for c in ALL_CASES if c.name == name]
    notices = [
        (a, a.option)
        for a in judged(case).options
        if isinstance(a.option, Step) and a.option.event.kind is EventKind.V
    ]
    assert notices
    for advised, notice in notices:
        vendor = notice.event.vendor
        parts = [
            g
            for g in advised.judgment.goals
            if isinstance(g.key, VendorDesideratum)
            and g.key.vendor == vendor
            and g.key.desideratum in _COMPLETION
        ]
        assert len(parts) == 2
        assert not [g for g in parts if g.move in LOSING_MOVES]
