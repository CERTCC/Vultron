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
"""The content-offer triggers (CM-34).

A participant's ``offer-vulnerability-item-to-case`` and
``offer-case-reference-to-case`` send ``Offer(Add(<record>)[target=<case>])``
to the CASE_MANAGER (CM-34-001, CM-34-003).  The CASE_MANAGER's
``accept-case-content-offer`` and ``reject-case-content-offer`` decide an
offer it holds (CM-34-004 to CM-34-006).  Each test runs for both kinds of
content.
"""

import pytest

from test.core.use_cases.received.conftest import (
    queued_bodies,
)
from test.support.act_runner import run_in_act
from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    INVITEE_ID,
    OFFERER_ID,
    OfferKind,
    answers,
    decide,
    deliver,
    each_kind,
    entries,
    listed,
    offer_of,
    ports,
    run_offer_trigger,
    semantic_types,
    store,
)
from test.support.objects import make
from vultron.adapters.driven.clock import SystemClock
from vultron.core.models.actor import VultronOrganization
from vultron.core.use_cases.triggers.case import (
    SvcAcceptCaseContentOfferUseCase,
    SvcRejectCaseContentOfferUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseContentOfferTriggerRequest,
    OfferVulnerabilityItemToCaseTriggerRequest,
    RejectCaseContentOfferTriggerRequest,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
    VultronValidationError,
)


@pytest.mark.spec("CM-34-001")
@pytest.mark.spec("CM-34-003")
@each_kind
def test_the_offer_trigger_sends_the_add_to_the_case_manager(kind: OfferKind):
    """One queued Offer of the Add, to the CASE_MANAGER, targeting the case."""
    dl = store(OFFERER_ID)

    run_offer_trigger(dl, kind, OFFERER_ID)

    (offer,) = queued_bodies(dl)
    assert offer["type"] == "Offer"
    assert offer["actor"] == OFFERER_ID
    assert offer["to"] == [CASE_MANAGER_ID]
    add = offer["object"]
    assert isinstance(add, dict)
    assert add["type"] == "Add"
    assert add["target"] == CASE_ID
    record = add["object"]
    assert isinstance(record, dict) and record["id"]
    if kind.name == "reference":
        # The reference object, with its id and its url Link (CM-34-003).
        assert record["type"] == "CaseReference"
        assert record["url"]["href"] == "https://example.org/patches/w"
    else:
        assert record["type"] == "VulnerabilityItem"
        assert record["ids"] == [
            {"systemName": "CVE", "identifier": "CVE-2026-0002"}
        ]
    # The sender changes nothing on its own replica (CM-34-005).
    assert listed(dl, kind) == []


@pytest.mark.spec("CM-34-009")
@each_kind
def test_an_actor_that_may_not_act_on_the_case_cannot_offer(kind: OfferKind):
    """The trigger refuses an invitee that has not joined; nothing is queued."""
    dl = store(INVITEE_ID)
    dl.create(make(VultronOrganization, id_=INVITEE_ID, name="Coordinator"))

    with pytest.raises(VultronValidationError, match="CM-34-009"):
        run_offer_trigger(dl, kind, INVITEE_ID)

    assert dl.outbox_list() == []


def test_an_item_offer_must_name_or_identify_its_vulnerability():
    with pytest.raises(ValueError, match="name or at least one"):
        OfferVulnerabilityItemToCaseTriggerRequest(
            actor_id=OFFERER_ID, case_id=CASE_ID
        )


# ---------------------------------------------------------------------------
# The CASE_MANAGER's decision (CM-34-004, CM-34-005, CM-34-006)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-34-004")
@pytest.mark.spec("CM-34-005")
@each_kind
def test_an_admitted_offer_is_accepted_applied_and_ledgered(kind: OfferKind):
    """Accept to the sender; the change is its own entry after the offer's."""
    dl = store(CASE_MANAGER_ID)
    offer = offer_of(kind)
    deliver(dl, kind, offer)

    decide(dl, offer.id_, admit=True)

    (accept,) = answers(dl)
    assert accept["type"] == "Accept"
    assert accept["to"] == [OFFERER_ID]
    assert accept["inReplyTo"] == offer.id_
    assert accept["object"]["id"] == offer.id_
    assert semantic_types(dl) == [
        kind.offer_type,
        kind.accept_type,
        kind.change_type,
    ]
    change = entries(dl)[-1].payload_snapshot
    assert change["type"] == "Add"
    assert change["actor"] == CASE_MANAGER_ID
    assert change["target"] == CASE_ID
    assert change["object"]["id"] == kind.record().id_
    assert listed(dl, kind) == [kind.record().id_]
    stored = dl.read(kind.record().id_)
    assert stored is not None and stored.type_ == kind.record().type_


@pytest.mark.spec("CM-34-004")
@pytest.mark.spec("CM-34-006")
@each_kind
def test_a_declined_offer_is_rejected_and_changes_nothing(kind: OfferKind):
    """Reject to the sender with the reason; no change entry follows."""
    dl = store(CASE_MANAGER_ID)
    offer = offer_of(kind)
    deliver(dl, kind, offer)

    decide(dl, offer.id_, admit=False)

    (reject,) = answers(dl)
    assert reject["type"] == "Reject"
    assert reject["to"] == [OFFERER_ID]
    assert reject["inReplyTo"] == offer.id_
    assert reject["summary"] == "Not about this case."
    assert semantic_types(dl) == [kind.offer_type, kind.reject_type]
    assert listed(dl, kind) == []
    assert dl.read(kind.record().id_) is None


@each_kind
def test_an_offer_of_a_record_the_case_now_lists_is_not_admitted(
    kind: OfferKind,
):
    """Two held offers of one record: once one is admitted, the other is not."""
    dl = store(CASE_MANAGER_ID)
    first = offer_of(kind)
    second = offer_of(kind, offer_id=f"{CASE_ID}/offers/second")
    deliver(dl, kind, first)
    deliver(dl, kind, second)
    decide(dl, first.id_, admit=True)
    recorded = semantic_types(dl)
    queued = answers(dl)

    with pytest.raises(VultronInvalidStateTransitionError, match="lists"):
        decide(dl, second.id_, admit=True)

    assert semantic_types(dl) == recorded
    assert answers(dl) == queued
    assert listed(dl, kind) == [kind.record().id_]


@pytest.mark.parametrize("first_admit", [True, False])
@pytest.mark.parametrize("then_admit", [True, False])
@each_kind
def test_an_answered_offer_is_not_decided_again(
    kind: OfferKind, first_admit: bool, then_admit: bool
):
    dl = store(CASE_MANAGER_ID)
    offer = offer_of(kind)
    deliver(dl, kind, offer)
    decide(dl, offer.id_, admit=first_admit)
    recorded = semantic_types(dl)
    queued = answers(dl)

    with pytest.raises(VultronInvalidStateTransitionError, match="once"):
        decide(dl, offer.id_, admit=then_admit)

    assert semantic_types(dl) == recorded
    assert answers(dl) == queued


@pytest.mark.parametrize("admit", [True, False])
def test_an_offer_the_ledger_does_not_hold_cannot_be_decided(admit: bool):
    dl = store(CASE_MANAGER_ID)

    with pytest.raises(VultronNotFoundError):
        decide(dl, f"{CASE_ID}/offers/never", admit=admit)


@pytest.mark.parametrize("admit", [True, False])
@each_kind
def test_only_the_case_manager_decides_an_offer(kind: OfferKind, admit: bool):
    dl = store(OFFERER_ID)
    use_case_class = (
        SvcAcceptCaseContentOfferUseCase
        if admit
        else SvcRejectCaseContentOfferUseCase
    )
    request_class = (
        AcceptCaseContentOfferTriggerRequest
        if admit
        else RejectCaseContentOfferTriggerRequest
    )

    with pytest.raises(VultronValidationError, match="CASE_MANAGER"):
        run_in_act(
            use_case_class(
                dl,
                request_class(
                    actor_id=OFFERER_ID,
                    case_id=CASE_ID,
                    offer_id=f"{CASE_ID}/offers/{kind.name}",
                ),
                **ports(dl),
                clock=SystemClock(),
            )
        )
