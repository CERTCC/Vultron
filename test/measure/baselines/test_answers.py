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
"""The Case Owner's open answer to a proposal, in the chance model (#6677,
SHD-03-027)."""

from __future__ import annotations

import pytest

from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.measure.baselines import (
    ONE_VENDOR_MODEL,
    ConsentEvent,
    ConsentKind,
    Event,
    EventKind,
    Row,
)
from vultron.measure.baselines.answers import (
    AnswerState,
    answer_model,
    held_row,
    require_held_row,
)
from vultron.measure.baselines.values import CasePrefix, desiderata_readings
from vultron.measure.baselines.walk import replay

_S = EmbargoConsentState
_MODEL = answer_model(ONE_VENDOR_MODEL)
_START = Event(EventKind.EMBARGO_START)


def _proposed() -> CasePrefix:
    return replay(ONE_VENDOR_MODEL, [Event(EventKind.EMBARGO_PROPOSED)])


def _events(state: AnswerState) -> set[object]:
    return {step.event for step in _MODEL.steps(state)}


def _e_before_p(
    prefix: CasePrefix, owner: EmbargoConsentState | None
) -> float:
    (reading,) = [
        r
        for k, r in desiderata_readings(prefix, owner).items()
        if k.desideratum.notation == r"$\evE \prec \evP$"
    ]
    return float(reading.outcome)


@pytest.mark.spec("SHD-03-027")
def test_with_no_row_the_walk_is_the_joint_model() -> None:
    """From a state with no row, the walk takes the joint model's steps and
    its readings are the joint model's."""
    prefix = _proposed()
    joint = {s.event for s in ONE_VENDOR_MODEL.steps(prefix.state)}
    assert _events(AnswerState(prefix.state)) == joint
    assert _MODEL.initial == AnswerState(ONE_VENDOR_MODEL.initial)


@pytest.mark.spec("SHD-03-027")
def test_a_declined_owner_row_blocks_the_start_and_an_open_one_does_not() -> (
    None
):
    state = _proposed().state
    declined = _events(AnswerState(state, _S.DECLINED))
    invited = _events(AnswerState(state, _S.INVITED))
    assert _START not in declined
    assert _START in invited
    assert ConsentEvent(ConsentKind.AGREE, Row.PENDING) in declined
    assert {
        ConsentEvent(kind, Row.PENDING)
        for kind in (
            ConsentKind.AGREE,
            ConsentKind.DECLINE,
            ConsentKind.TIME_OUT,
        )
    } <= invited


@pytest.mark.spec("SHD-03-027")
def test_an_agreement_or_a_step_off_the_proposal_drops_the_row() -> None:
    state = _proposed().state
    steps = {
        s.event: s.state for s in _MODEL.steps(AnswerState(state, _S.INVITED))
    }
    assert steps[ConsentEvent(ConsentKind.AGREE, Row.PENDING)].owner is None
    assert (
        steps[ConsentEvent(ConsentKind.DECLINE, Row.PENDING)].owner
        is _S.DECLINED
    )
    assert steps[_START].owner is None
    assert steps[_START].base.em is not EM.PROPOSED


@pytest.mark.spec("SHD-03-027")
def test_a_refusing_row_lowers_the_chance_the_embargo_starts_first() -> None:
    """The start comes before public awareness less often while the Case
    Owner may still decline, and least while it has declined."""
    prefix = _proposed()
    joint = _e_before_p(prefix, None)
    invited = _e_before_p(prefix, _S.INVITED)
    declined = _e_before_p(prefix, _S.DECLINED)
    assert declined < invited < joint
    assert _e_before_p(prefix, _S.TIMED_OUT) == invited


def test_the_walk_holds_only_an_open_or_declined_row_at_a_proposal() -> None:
    assert held_row(_S.AGREED) is None
    assert held_row(_S.UNINVITED) is None
    assert held_row(_S.DECLINED) is _S.DECLINED
    with pytest.raises(ValueError, match="only at EM PROPOSED"):
        require_held_row(ONE_VENDOR_MODEL.initial, _S.INVITED)
    with pytest.raises(ValueError, match="no AGREED row"):
        require_held_row(_proposed().state, _S.AGREED)
    with pytest.raises(ValueError, match="only at EM PROPOSED"):
        desiderata_readings(replay(ONE_VENDOR_MODEL, []), _S.INVITED)
