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

"""What the hindsight-mark tests share: the options, points and states each
test grades an entry by (#6672, ADR-0235).

Each test builds the point open before one entry by hand, the options its
standing record allows, with the states the case reached just before and
just after it, so each edge-case rule is pinned to the option that sets it.
A test that needs an option graded goal by goal patches the goal-by-goal
judgement with :func:`stub_goals`, so it pins which option is graded and not
the chance model's numbers; the judgement itself is
``test_hindsight_beaten.py``'s.
"""

from collections.abc import Callable

import pytest

from vultron.core.states.cs import CS, CS_d, CS_pxa, CS_vf
from vultron.core.states.cs_invariants import CSEvent
from vultron.core.states.em import EM, EM_Trigger
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.rm import RM
from vultron.measure.advice import NarrativeMark, hindsight_mark
from vultron.measure.advice.hindsight import (
    JudgedPoint,
    PointBefore,
    StepGoals,
    Verdict,
    grade,
)
from vultron.measure.history import (
    ReachedParticipant,
    ReachedState,
)
from vultron.measure.standing import (
    AllowedOption,
    CSOption,
    EMOption,
    RMOption,
    ScoredOption,
    StandingGap,
    StepOption,
)

_VENDOR = "https://example.org/actors/vendor"
_VENDOR_2 = "https://example.org/actors/vendor-2"
_OWNER = "https://example.org/actors/owner"
_EMBARGO = "urn:uuid:embargo-1"
_EMBARGO_2 = "urn:uuid:embargo-2"

_ACCEPT = RMOption(
    participant=_VENDOR, source=RM.VALID, destination=RM.ACCEPTED
)
_FIX = CSOption(
    participant=_VENDOR,
    event=CSEvent.F,
    source=CS.Vfdpxa,
    destination=CS.VFdpxa,
)
_PUBLISH = CSOption(
    participant=_VENDOR,
    event=CSEvent.P,
    source=CS.Vfdpxa,
    destination=CS.VfdPxa,
)
_EXPLOIT = CSOption(
    participant=_VENDOR,
    event=CSEvent.X,
    source=CS.Vfdpxa,
    destination=CS.VfdpXa,
)
_START = EMOption(
    participant=_OWNER,
    trigger=EM_Trigger.ACCEPT,
    source=EM.PROPOSED,
    destination=EM.ACTIVE,
)
_PROPOSE_AGAIN = EMOption(
    participant=_VENDOR,
    trigger=EM_Trigger.PROPOSE,
    source=EM.PROPOSED,
    destination=EM.PROPOSED,
)


def _scored(option: StepOption, unscored: str | None = None) -> ScoredOption:
    """*option* as its standing record lists it: scored, unless *unscored*
    says why not, and advice with neither when it keeps every state."""
    if option.source == option.destination:
        return ScoredOption(option=option)
    if unscored is not None:
        return ScoredOption(option=option, unscored=unscored)
    return ScoredOption(option=option, changes=())


#: A stand-in for the judged point: the stubbed judgement never reads it.
_JUDGED = JudgedPoint(None, {}, None)  # type: ignore[arg-type]


def _point(
    *options: ScoredOption,
    gap: StandingGap | None = None,
    judged: JudgedPoint | None = _JUDGED,
) -> PointBefore:
    return PointBefore(tuple(options), gap, judged)


_NOT_BEATEN = StepGoals(verdict=Verdict.NOT_BEATEN)


def stub_goals(
    monkeypatch: pytest.MonkeyPatch, goals: StepGoals = _NOT_BEATEN
) -> list[AllowedOption]:
    """Make the goal-by-goal judgement give *goals* for any step; the steps
    it was asked to grade, in order."""
    graded: list[AllowedOption] = []

    def judged(
        _point: JudgedPoint, taken: AllowedOption, _listed: object
    ) -> StepGoals:
        graded.append(taken)
        return goals

    monkeypatch.setattr(grade, "point_goals", judged)
    return graded


def _state(
    rm: RM = RM.VALID,
    vf: CS_vf = CS_vf.Vf,
    pxa: CS_pxa = CS_pxa.pxa,
    register: dict[str, EmbargoRegisterStatus] | None = None,
) -> ReachedState:
    return ReachedState(
        participants=[
            ReachedParticipant(participant=_VENDOR, rm=rm, vf=vf, d=CS_d.d),
            ReachedParticipant(participant=_OWNER),
        ],
        pxa=pxa,
        embargo_register=register
        or {_EMBARGO: EmbargoRegisterStatus.PROPOSED},
    )


_BEFORE = _state()
_ACCEPTED = _state(rm=RM.ACCEPTED)
_FIXED = _state(vf=CS_vf.VF)
_PUBLIC = _state(pxa=CS_pxa.Pxa)


def _mark(
    after: ReachedState,
    point: PointBefore | None,
    before: ReachedState = _BEFORE,
    actor: str | None = _VENDOR,
    *,
    ended_on_own_terms: bool = False,
    changes_consent: bool = False,
) -> NarrativeMark:
    return hindsight_mark(
        7,
        before,
        after,
        lambda: point,
        actor,
        ended_on_own_terms=ended_on_own_terms,
        changes_consent=changes_consent,
    )


#: A point where the vendor can fix, accept or publish.
_OPEN = _point(_scored(_FIX), _scored(_ACCEPT), _scored(_PUBLISH))


def _no_point_wanted(why: str) -> Callable[[], PointBefore]:
    """A point reader that fails the test when it is read: *why* the entry
    should read no point."""

    def read() -> PointBefore:
        raise AssertionError(why)

    return read
