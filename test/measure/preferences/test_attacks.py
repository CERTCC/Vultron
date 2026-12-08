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
"""Attacks observed after a report closure, and after every deployer of the
case had deployed: two hindsight indicators (ADR-0229, CEH-08-012 to
CEH-08-014)."""

from __future__ import annotations

from datetime import datetime

import pytest
from pydantic import ValidationError

from test.measure.history.builders import (
    DEPLOYER,
    VENDOR,
    VENDOR_2,
    Ledger,
    case_status,
    participant,
    publish,
    seat_vendor,
    status,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history import CaseEvent, EventKind, ReachedState
from vultron.measure.preferences import (
    AttacksAfterClose,
    AttacksAfterDeployment,
    AttackTiming,
    DeploymentUndefined,
    ParticipantPathCounts,
    PathPreferences,
    case_deployers,
    path_preferences,
)

pytestmark = [
    pytest.mark.spec("CEH-08-012"),
    pytest.mark.spec("CEH-08-013"),
    pytest.mark.spec("CEH-08-014"),
]

DEPLOYER_2 = "https://example.org/actors/deployer-2"


def _counts(ledger: Ledger) -> PathPreferences:
    return path_preferences(*ledger.derived())


def _close_of(ledger: Ledger, actor: str) -> AttacksAfterClose | None:
    counts = _counts(ledger).for_participant(actor)
    assert counts is not None, actor
    return counts.attacks_after_close


def _vendor_case() -> Ledger:
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "VF")
    return ledger


def _close(ledger: Ledger, actor: str = VENDOR) -> int:
    """*actor*, a vendor with its fix ready, closes its report."""
    return ledger.add_status(
        actor, status(f"{actor}-c", actor, "CLOSED", vf="VF")
    )


def _attack(ledger: Ledger) -> int:
    """The CASE_MANAGER adopts observed attacks."""
    return publish(ledger, "pxA")


def _seat_deployer(ledger: Ledger, actor: str, *, joined: bool = True) -> int:
    return ledger.seat(
        participant(
            actor,
            [
                status(
                    f"{actor}-r",
                    actor,
                    "ACCEPTED",
                    d="d",
                    roles=("DEPLOYER",),
                )
            ],
            roles=("DEPLOYER",),
            joined=joined,
        )
    )


def _deploy(ledger: Ledger, actor: str) -> int:
    return ledger.add_status(
        actor,
        status(f"{actor}-D", actor, "ACCEPTED", d="D", roles=("DEPLOYER",)),
    )


def _deployment(ledger: Ledger) -> AttacksAfterDeployment:
    return _counts(ledger).case.attacks_after_deployment


# ---------------------------------------------------------------------------
# Attacks after each report closure (CEH-08-012)
# ---------------------------------------------------------------------------


def test_attacks_before_a_close_are_not_after_it() -> None:
    ledger = _vendor_case()
    _attack(ledger)
    close = _close(ledger)
    reading = _close_of(ledger, VENDOR)
    assert reading is not None
    assert reading.close.log_index == close
    assert reading.attack is AttackTiming.BEFORE
    assert reading.observed_after is False


def test_attacks_after_a_close_are_recorded_for_the_closer() -> None:
    ledger = _vendor_case()
    _close(ledger)
    _attack(ledger)
    reading = _close_of(ledger, VENDOR)
    assert reading is not None
    assert reading.attack is AttackTiming.AFTER
    assert reading.observed_after is True


def test_with_no_attacks_a_close_has_none_after_it() -> None:
    ledger = _vendor_case()
    _close(ledger)
    reading = _close_of(ledger, VENDOR)
    assert reading is not None
    assert reading.attack is AttackTiming.NO_ATTACK
    assert reading.observed_after is False


def test_a_participant_whose_report_never_closed_has_no_reading() -> None:
    ledger = _vendor_case()
    _attack(ledger)
    assert _close_of(ledger, VENDOR) is None


def test_each_closer_is_read_against_its_own_close() -> None:
    """One vendor closes before the attacks and another after them."""
    ledger = _vendor_case()
    seat_vendor(ledger, VENDOR_2, "VF")
    _close(ledger, VENDOR)
    _attack(ledger)
    _close(ledger, VENDOR_2)
    first, second = _close_of(ledger, VENDOR), _close_of(ledger, VENDOR_2)
    assert first is not None
    assert second is not None
    assert (first.attack, second.attack) == (
        AttackTiming.AFTER,
        AttackTiming.BEFORE,
    )


@pytest.mark.parametrize(
    "kept",
    ["event", "report"],
    ids=["case-event-only", "status-report-only"],
)
def test_either_record_of_attacks_alone_is_an_observation(kept: str) -> None:
    """Attacks are first observed at the earlier of the first status that
    reports them and the case's ``A`` event, so either one alone is read."""
    ledger = _vendor_case()
    _close(ledger)
    _attack(ledger)
    history, reached = ledger.derived()
    assert history.of_kind(CSEvent.A)
    assert any(r.signal is CSEvent.A for r in history.signal_reports)
    if kept == "event":
        history = history.model_copy(
            update={
                "signal_reports": [
                    r
                    for r in history.signal_reports
                    if r.signal is not CSEvent.A
                ]
            }
        )
    else:
        history = history.model_copy(
            update={
                "events": [
                    e for e in history.events if e.kind is not CSEvent.A
                ]
            }
        )
    counts = path_preferences(history, reached).for_participant(VENDOR)
    assert counts is not None
    assert counts.attacks_after_close is not None
    assert counts.attacks_after_close.attack is AttackTiming.AFTER


def test_attacks_a_participant_reported_before_the_close_are_not_after() -> (
    None
):
    """The case's ``A`` is stamped when the CASE_MANAGER adopts it, after the
    status that reported it; the report is when attacks were observed."""
    ledger = _vendor_case()
    seat_vendor(ledger, VENDOR_2, "VF")
    ledger.add_status(
        VENDOR_2,
        status(
            "vendor-2-a",
            VENDOR_2,
            "ACCEPTED",
            vf="VF",
            roles=("VENDOR",),
            case_status=case_status("vendor-2-cs-a", "pxA"),
        ),
    )
    _close(ledger)
    _attack(ledger)
    history = ledger.history()
    assert history.of_kind(CSEvent.A)
    reading = _close_of(ledger, VENDOR)
    assert reading is not None
    assert reading.attack is AttackTiming.BEFORE


def test_attacks_in_the_closing_entry_are_not_after_it() -> None:
    """One entry does not order the records it holds."""
    ledger = _vendor_case()
    ledger.add_status(
        VENDOR,
        status(
            "vendor-c",
            VENDOR,
            "CLOSED",
            vf="VF",
            case_status=case_status("vendor-cs-a", "pxA"),
        ),
    )
    reading = _close_of(ledger, VENDOR)
    assert reading is not None
    assert reading.attack is AttackTiming.BEFORE


# ---------------------------------------------------------------------------
# Attacks after every deployer deployed (CEH-08-013, CEH-08-014)
# ---------------------------------------------------------------------------


def test_attacks_after_every_deployer_deployed_are_recorded() -> None:
    ledger = _vendor_case()
    _seat_deployer(ledger, DEPLOYER)
    _seat_deployer(ledger, DEPLOYER_2)
    _deploy(ledger, DEPLOYER)
    last = _deploy(ledger, DEPLOYER_2)
    _attack(ledger)
    reading = _deployment(ledger)
    assert reading.deployers == (DEPLOYER, DEPLOYER_2)
    assert reading.not_deployed == ()
    assert reading.undefined is None
    assert reading.all_deployed is not None
    assert reading.all_deployed.log_index == last
    assert reading.all_deployed.participant == DEPLOYER_2
    assert reading.attack is AttackTiming.AFTER
    assert reading.observed_after is True


def test_attacks_after_only_some_deployers_deployed_are_not_read() -> None:
    """The moment every deployer had deployed never came."""
    ledger = _vendor_case()
    _seat_deployer(ledger, DEPLOYER)
    _seat_deployer(ledger, DEPLOYER_2)
    _deploy(ledger, DEPLOYER)
    _attack(ledger)
    reading = _deployment(ledger)
    assert reading.undefined is DeploymentUndefined.NOT_ALL_DEPLOYED
    assert reading.not_deployed == (DEPLOYER_2,)
    assert (reading.all_deployed, reading.attack) == (None, None)
    assert reading.observed_after is None


def test_attacks_before_every_deployer_deployed_are_not_after() -> None:
    ledger = _vendor_case()
    _seat_deployer(ledger, DEPLOYER)
    _attack(ledger)
    _deploy(ledger, DEPLOYER)
    reading = _deployment(ledger)
    assert reading.attack is AttackTiming.BEFORE
    assert reading.observed_after is False


def test_with_no_attacks_every_deployer_deployed_has_none_after() -> None:
    ledger = _vendor_case()
    _seat_deployer(ledger, DEPLOYER)
    _deploy(ledger, DEPLOYER)
    reading = _deployment(ledger)
    assert reading.attack is AttackTiming.NO_ATTACK
    assert reading.observed_after is False


def test_a_case_with_no_deployer_records_no_deployer_not_met() -> None:
    """With no deployer, "every deployer deployed" is not read as true."""
    ledger = _vendor_case()
    _attack(ledger)
    reading = _deployment(ledger)
    assert reading.undefined is DeploymentUndefined.NO_DEPLOYER
    assert reading.deployers == ()
    assert reading.observed_after is None


def test_a_vendor_that_also_deploys_is_a_deployer() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "VF", deployer=True)
    deployed = ledger.add_status(
        VENDOR,
        status(
            "vendor-D",
            VENDOR,
            "ACCEPTED",
            vf="VF",
            d="D",
            roles=("VENDOR", "DEPLOYER"),
        ),
    )
    _attack(ledger)
    reading = _deployment(ledger)
    assert reading.deployers == (VENDOR,)
    assert reading.all_deployed is not None
    assert reading.all_deployed.log_index == deployed
    assert reading.attack is AttackTiming.AFTER


def test_an_invitee_that_has_not_joined_is_not_a_deployer() -> None:
    ledger = _vendor_case()
    _seat_deployer(ledger, DEPLOYER, joined=False)
    assert case_deployers(*ledger.derived()) == []
    assert _deployment(ledger).undefined is DeploymentUndefined.NO_DEPLOYER


def test_a_participant_with_no_role_that_deployed_is_a_deployer() -> None:
    """The history emits a deployment for a participant naming no role
    (CEH-04-004), so it deployed."""
    ledger = _vendor_case()
    ledger.seat(
        participant(DEPLOYER, [status("dep-D", DEPLOYER, "ACCEPTED", d="D")])
    )
    assert case_deployers(*ledger.derived()) == [DEPLOYER]


def test_attacks_in_the_last_deployment_entry_are_not_after_it() -> None:
    ledger = _vendor_case()
    _seat_deployer(ledger, DEPLOYER)
    ledger.add_status(
        DEPLOYER,
        status(
            "dep-D-A",
            DEPLOYER,
            "ACCEPTED",
            d="D",
            roles=("DEPLOYER",),
            case_status=case_status("dep-cs-a", "pxA"),
        ),
    )
    reading = _deployment(ledger)
    assert reading.all_deployed is not None
    assert reading.attack is AttackTiming.BEFORE


def test_a_deployment_the_reached_states_omit_still_counts() -> None:
    """A participant with a fix-deployed event is a deployer (CEH-08-014)."""
    ledger = _vendor_case()
    _seat_deployer(ledger, DEPLOYER)
    _deploy(ledger, DEPLOYER)
    _attack(ledger)
    history = ledger.history()
    assert case_deployers(history, ReachedState()) == [DEPLOYER]
    reading = path_preferences(history, ReachedState())
    assert reading.case.attacks_after_deployment.observed_after is True


# ---------------------------------------------------------------------------
# The records refuse readings that contradict themselves
# ---------------------------------------------------------------------------


def _event(kind: CSEvent | EventKind, **fields: object) -> CaseEvent:
    return CaseEvent.model_validate(
        {
            "kind": kind,
            "semantic_type": MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT,
            "log_index": 1,
            "committed_at": datetime.fromisoformat(
                "2026-01-01T00:00:00+00:00"
            ),
            **fields,
        }
    )


def test_a_close_reading_needs_a_report_closure() -> None:
    with pytest.raises(ValidationError, match="not a report closure"):
        AttacksAfterClose(
            close=_event(EventKind.REPORT_ACCEPTED, participant=VENDOR),
            attack=AttackTiming.AFTER,
        )


def test_a_participant_holds_only_its_own_close() -> None:
    close = AttacksAfterClose(
        close=_event(EventKind.REPORT_CLOSED, participant=VENDOR_2),
        attack=AttackTiming.AFTER,
    )
    with pytest.raises(ValidationError, match="another participant's"):
        ParticipantPathCounts(participant=VENDOR, attacks_after_close=close)


_D = _event(CSEvent.D, participant=DEPLOYER)


@pytest.mark.parametrize(
    ("fields", "match"),
    [
        pytest.param(
            {}, "is no_deployer, not defined", id="no-deployer-unstated"
        ),
        pytest.param(
            {
                "deployers": (DEPLOYER,),
                "undefined": DeploymentUndefined.NO_DEPLOYER,
            },
            "is defined, not no_deployer",
            id="a-deployer-read-as-none",
        ),
        pytest.param(
            {
                "deployers": (DEPLOYER,),
                "not_deployed": (DEPLOYER,),
                "all_deployed": _D,
                "attack": AttackTiming.AFTER,
            },
            "is not_all_deployed, not defined",
            id="not-deployed-read-as-defined",
        ),
        pytest.param(
            {"deployers": (DEPLOYER,), "all_deployed": _D},
            "attack timing is set exactly",
            id="defined-without-attack-timing",
        ),
        pytest.param(
            {
                "undefined": DeploymentUndefined.NO_DEPLOYER,
                "all_deployed": _D,
                "attack": AttackTiming.AFTER,
            },
            "had deployed is set exactly",
            id="undefined-with-a-moment",
        ),
        pytest.param(
            {
                "deployers": (DEPLOYER,),
                "all_deployed": _event(
                    EventKind.REPORT_CLOSED, participant=DEPLOYER
                ),
                "attack": AttackTiming.AFTER,
            },
            "not a fix-deployed event",
            id="moment-not-a-deployment",
        ),
        pytest.param(
            {
                "deployers": (DEPLOYER_2,),
                "all_deployed": _D,
                "attack": AttackTiming.AFTER,
            },
            "not a deployer's deployment",
            id="moment-of-another-participant",
        ),
        pytest.param(
            {
                "deployers": (DEPLOYER,),
                "not_deployed": (DEPLOYER_2,),
                "undefined": DeploymentUndefined.NOT_ALL_DEPLOYED,
            },
            "not deployed is not a deployer",
            id="not-deployed-outside-the-deployers",
        ),
        pytest.param(
            {
                "deployers": (DEPLOYER, DEPLOYER),
                "all_deployed": _D,
                "attack": AttackTiming.AFTER,
            },
            "a deployer is listed twice",
            id="deployer-twice",
        ),
        pytest.param(
            {
                "deployers": (DEPLOYER,),
                "not_deployed": (DEPLOYER, DEPLOYER),
                "undefined": DeploymentUndefined.NOT_ALL_DEPLOYED,
            },
            "a deployer not deployed is listed twice",
            id="not-deployed-twice",
        ),
    ],
)
def test_a_deployment_reading_holds_exactly_what_it_implies(
    fields: dict[str, object], match: str
) -> None:
    with pytest.raises(ValidationError, match=match):
        AttacksAfterDeployment.model_validate(fields)
