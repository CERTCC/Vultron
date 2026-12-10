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
"""The premises the chance model leaves out, and the desiderata a rule
asserts under them (ADR-0240, SHD-05-045, SHD-05-049)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from test.measure.action_rules.builders import ACTION_RULES_GROUP, make_rule
from vultron.measure.action_rules import (
    PREMISES,
    AssertedGoal,
    authored_rules,
    case_advice_desiderata,
)
from vultron.measure.action_rules.goals import PathPreference
from vultron.measure.action_rules.premises import (
    EMBARGO_LOWERS_PUBLICATION,
    MORE_TIME_TO_DEPLOY,
    TAKEN_AS_GIVEN,
    asserted,
)

pytestmark = ACTION_RULES_GROUP


@pytest.mark.spec("SHD-05-045")
def test_the_list_holds_the_two_premises_each_in_plain_words() -> None:
    """The list starts with the embargo premise and the time premise; each
    says what practice holds and what the chance model leaves out."""
    assert list(PREMISES) == [EMBARGO_LOWERS_PUBLICATION, MORE_TIME_TO_DEPLOY]
    embargo = PREMISES[EMBARGO_LOWERS_PUBLICATION]
    assert "less likely than no embargo would" in embargo.holds
    assert "participant" in embargo.holds
    assert "outside" in embargo.holds
    assert "one source" in embargo.left_out
    assert PREMISES[MORE_TIME_TO_DEPLOY].left_out == (
        "The chance model has no clock."
    )
    for premise in PREMISES.values():
        assert premise.text == f"{premise.holds} {premise.left_out}"
        assert premise.holds.endswith(".")
        assert premise.left_out.endswith(".")


@pytest.mark.spec("SHD-05-049")
@pytest.mark.parametrize(
    ("premises", "problem"),
    [
        (("an embargo is good",), "not a premise on the list"),
        ((), "at least 1 item"),
        (
            (EMBARGO_LOWERS_PUBLICATION, EMBARGO_LOWERS_PUBLICATION),
            "named more than once",
        ),
    ],
    ids=["unlisted", "none", "twice"],
)
def test_an_assertion_names_listed_premises_each_once(
    premises: tuple[str, ...], problem: str
) -> None:
    with pytest.raises(ValidationError, match=problem):
        AssertedGoal(desideratum="D≺P", premises=premises)


@pytest.mark.spec("SHD-05-048")
def test_an_asserted_desideratum_reads_as_taken_as_given_in_full_words() -> (
    None
):
    goal = asserted("D≺P", EMBARGO_LOWERS_PUBLICATION, MORE_TIME_TO_DEPLOY)
    texts = tuple(PREMISES[k].text for k in goal.premises)
    assert goal.premise_texts == texts
    assert goal.label == (
        f"D≺P {TAKEN_AS_GIVEN}, because: {texts[0]} {texts[1]}"
    )
    assert EMBARGO_LOWERS_PUBLICATION not in goal.label


_TAKEN = (asserted("D≺P", EMBARGO_LOWERS_PUBLICATION),)


@pytest.mark.spec("SHD-05-004", "SHD-05-049")
@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        (
            {"asserted": (asserted("V≺Q", EMBARGO_LOWERS_PUBLICATION),)},
            "not in the case-advice desiderata list",
        ),
        ({"desiderata": ("D≺P",), "asserted": _TAKEN}, "checked and asserted"),
        (
            {"asserted": _TAKEN * 2, "desiderata": ()},
            "named more than once",
        ),
        (
            {
                "desiderata": (),
                "asserted": _TAKEN,
                "preference": PathPreference.TERMS,
                "action": "em.accept",
            },
            "a path preference or desiderata",
        ),
    ],
    ids=[
        "unlisted-desideratum",
        "checked-and-asserted",
        "twice",
        "preference",
    ],
)
def test_a_rule_names_each_desideratum_once_as_checked_or_asserted(
    fields: dict[str, Any], problem: str
) -> None:
    with pytest.raises(ValidationError, match=problem):
        make_rule(**fields)


@pytest.mark.spec("SHD-05-045")
def test_each_authored_assertion_names_listed_premises() -> None:
    """Every assertion of the authored table names a desideratum of the
    case-advice list, and only premises on the list."""
    listed = case_advice_desiderata()
    assertions = [a for r in authored_rules() for a in r.asserted]
    assert assertions
    for goal in assertions:
        assert goal.desideratum in listed
        assert set(goal.premises) <= set(PREMISES)
