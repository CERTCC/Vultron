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
"""The CASE_MANAGER's and the offerer's receipt of content offers (CM-34).

The CASE_MANAGER records a fresh offer and holds it for its decision, and
its sender guard refuses, unrecorded and unanswered, an offer from a sender
that is not an active participant (CM-34-009).  The offerer records the
CASE_MANAGER's answer and changes nothing else (CM-34-004).
"""

from collections.abc import Callable
from typing import Any

import pytest

from test.support.act_runner import run_in_act
from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    INVITEE_ID,
    KINDS,
    OFFERER_ID,
    OWNER_ID,
    STRANGER_ID,
    OfferKind,
    answers,
    decide,
    deliver,
    each_kind,
    entries,
    listed,
    offer_of,
    ports,
    semantic_types,
    store,
)
from test.support.objects import authored_at
from test.support.received import received_event
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.use_cases.received.case import (
    AcceptVulnerabilityItemOfferReceivedUseCase,
    RejectCaseReferenceOfferReceivedUseCase,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
)
from vultron.wire.as2.factories import (
    accept_case_content_offer_activity,
    reject_case_content_offer_activity,
)

# ---------------------------------------------------------------------------
# The CASE_MANAGER's receipt of an offer
# ---------------------------------------------------------------------------


@each_kind
def test_a_fresh_offer_is_recorded_and_held_unanswered(
    kind: OfferKind,
) -> None:
    """The offer is ledgered and waits for the decision (CM-34-010 default)."""
    dl = store(CASE_MANAGER_ID)

    result = deliver(dl, kind, offer_of(kind))

    assert result.disposition is HandlerDisposition.APPLIED
    assert semantic_types(dl) == [kind.offer_type]
    assert entries(dl)[0].log_object_id == f"{CASE_ID}/offers/{kind.name}"
    assert answers(dl) == []
    assert listed(dl, kind) == []


@pytest.mark.spec("CM-34-009")
@pytest.mark.parametrize(
    ("sender", "notices"),
    # A participant, even one that has not joined, is told why; an actor
    # off the roster is not answered (CLP-05-006, CLP-05-010).
    [(INVITEE_ID, 1), (STRANGER_ID, 0)],
    ids=["invitee-not-joined", "not-on-the-roster"],
)
@each_kind
def test_an_offer_from_a_sender_not_an_active_participant_is_refused(
    kind: OfferKind, sender: str, notices: int
) -> None:
    """The sender guard refuses it: no entry, no answer but a
    participant's refusal notice, the case unchanged."""
    dl = store(CASE_MANAGER_ID)
    offer = offer_of(kind, sender=sender)

    result = deliver(dl, kind, offer)

    assert result.disposition is HandlerDisposition.REFUSED
    assert semantic_types(dl) == []
    assert [body["type"] for body in answers(dl)] == [
        ["Refuse", "Reject"]
    ] * notices
    assert listed(dl, kind) == []
    assert dl.read(kind.record().id_) is None
    # Nothing is held open for the CASE_MANAGER to decide later.
    with pytest.raises(VultronNotFoundError):
        decide(dl, offer.id_, admit=True)


@each_kind
def test_an_offer_of_a_record_the_case_lists_is_skipped(
    kind: OfferKind,
) -> None:
    """The offerer's second offer of its admitted record: it was answered
    the first time, so this one changes and records nothing."""
    dl = store(CASE_MANAGER_ID)
    first = offer_of(kind)
    deliver(dl, kind, first)
    decide(dl, first.id_, admit=True)
    recorded = semantic_types(dl)

    result = deliver(
        dl, kind, offer_of(kind, offer_id=f"{CASE_ID}/offers/again")
    )

    assert result.disposition is HandlerDisposition.SKIPPED
    assert semantic_types(dl) == recorded


@pytest.mark.spec("CM-34-004")
@each_kind
def test_another_senders_offer_of_a_listed_record_is_recorded_and_declined(
    kind: OfferKind,
) -> None:
    """Only the first offerer was answered, so this sender gets a Reject."""
    dl = store(CASE_MANAGER_ID)
    first = offer_of(kind)
    deliver(dl, kind, first)
    decide(dl, first.id_, admit=True)
    recorded = semantic_types(dl)
    answered = answers(dl)
    other = offer_of(kind, sender=OWNER_ID, offer_id=f"{CASE_ID}/offers/other")

    result = deliver(dl, kind, other)

    assert result.disposition is HandlerDisposition.APPLIED
    assert semantic_types(dl) == [*recorded, kind.offer_type, kind.reject_type]
    (reject,) = answers(dl)[len(answered) :]
    assert reject["type"] == "Reject"
    assert reject["to"] == [OWNER_ID]
    assert reject["inReplyTo"] == other.id_
    assert "already lists" in reject["summary"]
    assert listed(dl, kind) == [kind.record().id_]
    # Answered, so nothing is left open to decide.
    with pytest.raises(VultronInvalidStateTransitionError):
        decide(dl, other.id_, admit=False)


# ---------------------------------------------------------------------------
# The offerer's receipt of the answer (CM-34-004)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "build", "use_case"),
    [
        (
            KINDS[0],
            accept_case_content_offer_activity,
            AcceptVulnerabilityItemOfferReceivedUseCase,
        ),
        (
            KINDS[1],
            reject_case_content_offer_activity,
            RejectCaseReferenceOfferReceivedUseCase,
        ),
    ],
    ids=["accept-item", "reject-reference"],
)
@pytest.mark.parametrize("sender", [CASE_MANAGER_ID, OWNER_ID])
def test_the_offerer_archives_the_case_managers_answer_only(
    kind: OfferKind, build: Callable[..., Any], use_case: type, sender: str
) -> None:
    """Only the CASE_MANAGER answers; the answer changes nothing itself."""
    dl = store(OFFERER_ID)
    extra = (
        {"summary": "No."}
        if build is reject_case_content_offer_activity
        else {}
    )
    answer = build(
        offer_of(kind),
        context=CASE_ID,
        actor=sender,
        to=[OFFERER_ID],
        at=authored_at(),
        **extra,
    )

    result = run_in_act(
        use_case(
            dl,
            received_event(answer, receiving_actor_id=OFFERER_ID, at=dl),
            **ports(dl),
        )
    )

    expected = (
        HandlerDisposition.APPLIED
        if sender == CASE_MANAGER_ID
        else HandlerDisposition.REFUSED
    )
    assert result.disposition is expected
    assert semantic_types(dl) == []
    assert listed(dl, kind) == []
