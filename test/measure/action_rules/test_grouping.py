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


"""Positions of one vendor grouped into patterns (SHD-06-004)."""

from __future__ import annotations

import pytest

from test.measure.action_rules.builders import ACTION_RULES_GROUP
from vultron.core.states.cs import CS
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.measure.action_rules import (
    Position,
    PositionKey,
    RulePattern,
    distinct_keys,
    group_positions,
    key_of,
    patterns_for,
)

pytestmark = ACTION_RULES_GROUP


def test_grouping_covers_the_targets_and_none_of_the_others() -> None:
    targets = [
        PositionKey(RM.ACCEPTED, CS.VFdpxa, EM.ACTIVE),
        PositionKey(RM.ACCEPTED, CS.VFdPxa, EM.NONE),
    ]
    others = [
        PositionKey(RM.ACCEPTED, CS.Vfdpxa, EM.ACTIVE),
        PositionKey(RM.DEFERRED, CS.VFdpxa, EM.ACTIVE),
    ]
    patterns = group_positions(targets, others)
    assert patterns
    for key in targets:
        assert any(_covers(p, key) for p in patterns)
    for key in others:
        assert not any(_covers(p, key) for p in patterns)


def test_a_part_that_does_not_reach_every_state_names_only_covered_ones() -> (
    None
):
    targets = [PositionKey(RM.ACCEPTED, CS.VFdpxa, EM.ACTIVE)]
    others = [PositionKey(RM.DEFERRED, CS.VFdpxa, EM.ACTIVE)]
    (pattern,) = group_positions(targets, others)
    assert pattern.rm == {RM.ACCEPTED}
    assert pattern.em is None
    assert pattern.cs == "......"


def test_a_position_both_target_and_other_is_refused() -> None:
    key = PositionKey(RM.ACCEPTED, CS.VFdpxa, EM.ACTIVE)
    with pytest.raises(ValueError, match="both targets and others"):
        group_positions([key], [key])


def _covers(pattern: RulePattern, key: PositionKey) -> bool:
    return (
        pattern.matches_cs(key.cs)
        and (pattern.rm is None or key.rm in pattern.rm)
        and (pattern.em is None or key.em in pattern.em)
    )


def test_patterns_for_hold_the_targets_and_no_other_position() -> None:
    held = PositionKey(RM.ACCEPTED, CS.VFdpxa, EM.ACTIVE)
    other = PositionKey(RM.DEFERRED, CS.VFdpxa, EM.ACTIVE)
    patterns = patterns_for([held], [held, other])
    assert patterns == group_positions([held], [other])


def test_a_position_keys_by_its_states_once_in_first_seen_order() -> None:
    first = Position(vendor="v", rm=RM.ACCEPTED, cs=CS.Vfdpxa, em=EM.NONE)
    again = first.model_copy(update={"vendor": "w"})
    second = first.model_copy(update={"em": EM.ACTIVE})
    assert key_of(first) == PositionKey(RM.ACCEPTED, CS.Vfdpxa, EM.NONE)
    assert distinct_keys([second, first, again]) == [
        key_of(second),
        key_of(first),
    ]
