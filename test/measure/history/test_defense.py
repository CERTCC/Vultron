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
"""The defensive facts read from admitted tagged case references (ADR-0228).

No committed recording admits a case reference, so every shape here is a
hand-built ledger (CEH-06-006, ``notes/case-event-history.md`` § "What the
Recorded Corpus Does Not Cover").
"""

from __future__ import annotations

from datetime import datetime

import pytest

from test.measure.history.builders import (
    CM,
    OWNER,
    REPORTER,
    VENDOR,
    Ledger,
    add_reference,
    answer_reference_offer,
    case_reference,
    case_status,
    offer_reference,
    publish,
    stamp,
    status,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history import (
    DEFENSIVE_KINDS,
    CaseEvent,
    CaseEventHistory,
    EventKind,
    EventScope,
    GapLabel,
)

_DEFENSE_AND_PUBLIC = DEFENSIVE_KINDS | {CSEvent.P, CSEvent.X}


def _ledger() -> Ledger:
    """A genesis, then the Case Owner's first act, so the entries after it
    are past the creation sequence (CEH-03-011)."""
    ledger = Ledger()
    ledger.standard_genesis()
    ledger.add_status(OWNER, status("owner-v", OWNER, "VALID"))
    return ledger


def _defense(history: CaseEventHistory) -> list[tuple[object, int]]:
    """The defensive and public-awareness events, as (kind, log index)."""
    return [
        (event.kind, event.log_index)
        for event in history.events
        if event.kind in _DEFENSE_AND_PUBLIC
    ]


# ---------------------------------------------------------------------------
# The event record (CEH-03, CEH-04-033)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-03-004")
@pytest.mark.spec("CEH-03-005")
@pytest.mark.spec("CEH-03-006")
@pytest.mark.spec("CEH-03-007")
@pytest.mark.spec("CEH-04-033")
def test_a_defensive_fact_belongs_to_the_case_with_its_entrys_clocks() -> None:
    ledger = _ledger()
    at = add_reference(ledger, case_reference("urn:uuid:ref-m", "mitigation"))

    (event,) = ledger.history().of_kind(EventKind.MITIGATION_AVAILABLE)

    assert event.scope is EventScope.CASE
    assert event.participant is None
    assert event.log_index == at
    assert event.semantic_type is MessageSemantics.ADD_CASE_REFERENCE_TO_CASE
    assert event.committed_at == datetime.fromisoformat(stamp(at * 2 + 1))
    assert event.claimed_at == datetime.fromisoformat(stamp(at * 2))
    assert event.reference_id == "urn:uuid:ref-m"
    assert event.gaps == []


@pytest.mark.spec("CEH-03-001")
@pytest.mark.spec("CEH-04-033")
@pytest.mark.parametrize("kind", sorted(DEFENSIVE_KINDS))
def test_a_defensive_fact_must_name_its_reference(kind: EventKind) -> None:
    fields = {
        "kind": kind,
        "semantic_type": MessageSemantics.ADD_CASE_REFERENCE_TO_CASE,
        "log_index": 3,
        "committed_at": stamp(7),
    }
    with pytest.raises(ValueError, match="must name the case reference"):
        CaseEvent.model_validate(fields)
    named = CaseEvent.model_validate({**fields, "reference_id": "urn:uuid:r"})
    assert named.reference_id == "urn:uuid:r"
    assert named.scope is EventScope.CASE


@pytest.mark.spec("CEH-04-033")
def test_only_a_defensive_fact_names_a_reference() -> None:
    with pytest.raises(ValueError, match="only a defensive fact"):
        CaseEvent(
            kind=CSEvent.P,
            semantic_type=MessageSemantics.ADD_CASE_STATUS_TO_CASE,
            log_index=3,
            committed_at=datetime.fromisoformat(stamp(7)),
            reference_id="urn:uuid:r",
        )


# ---------------------------------------------------------------------------
# The first admitted reference of each kind (CEH-04-029, CEH-04-030)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-04-029")
@pytest.mark.parametrize(
    ("tag", "kind"),
    [
        ("mitigation", EventKind.MITIGATION_AVAILABLE),
        ("signature", EventKind.DETECTION_AVAILABLE),
    ],
)
def test_only_the_first_tagged_reference_is_available(
    tag: str, kind: EventKind
) -> None:
    ledger = _ledger()
    first = add_reference(ledger, case_reference("urn:uuid:ref-1", tag))
    add_reference(ledger, case_reference("urn:uuid:ref-2", tag))

    assert _defense(ledger.history()) == [(kind, first)]


@pytest.mark.spec("CEH-04-030")
@pytest.mark.parametrize(
    ("tag", "available", "published"),
    [
        (
            "mitigation",
            EventKind.MITIGATION_AVAILABLE,
            EventKind.MITIGATION_PUBLISHED,
        ),
        (
            "signature",
            EventKind.DETECTION_AVAILABLE,
            EventKind.DETECTION_PUBLISHED,
        ),
    ],
)
def test_a_later_public_reference_publishes_without_a_second_available(
    tag: str, available: EventKind, published: EventKind
) -> None:
    ledger = _ledger()
    private = add_reference(ledger, case_reference("urn:uuid:private", tag))
    public = add_reference(
        ledger,
        case_reference(
            "urn:uuid:public", tag, visibility="public_not_disclosing"
        ),
    )
    add_reference(
        ledger,
        case_reference("urn:uuid:again", tag, visibility="public_disclosing"),
    )

    history = ledger.history()

    assert _defense(history) == [(available, private), (published, public)]
    (event,) = history.of_kind(published)
    assert event.reference_id == "urn:uuid:public"


@pytest.mark.spec("CEH-04-014")
@pytest.mark.spec("CEH-04-029")
def test_an_offer_and_its_admission_emit_only_at_the_add_entry() -> None:
    ledger = _ledger()
    reference = case_reference(
        "urn:uuid:ref-m", "mitigation", visibility="public_not_disclosing"
    )
    offer = offer_reference(ledger, VENDOR, reference)
    answer_reference_offer(ledger, offer, admit=True)
    admitted = add_reference(ledger, reference)

    assert _defense(ledger.history()) == [
        (EventKind.MITIGATION_AVAILABLE, admitted),
        (EventKind.MITIGATION_PUBLISHED, admitted),
    ]


@pytest.mark.spec("CEH-04-014")
def test_a_declined_offer_emits_nothing() -> None:
    ledger = _ledger()
    reference = case_reference(
        "urn:uuid:ref-p", "patch", "mitigation", visibility="public_disclosing"
    )
    publish(ledger, "Pxa")
    offer = offer_reference(ledger, VENDOR, reference)
    answer_reference_offer(ledger, offer, admit=False)

    history = ledger.history()

    assert history.of_kind(*DEFENSIVE_KINDS) == []
    assert history.unreadable_entries == []


@pytest.mark.spec("CEH-04-029")
def test_a_reference_with_no_defensive_tag_emits_nothing() -> None:
    ledger = _ledger()
    add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-a", "vendor-advisory", visibility="public_disclosing"
        ),
    )

    history = ledger.history()

    assert history.of_kind(*DEFENSIVE_KINDS) == []
    assert history.unreadable_entries == []


@pytest.mark.spec("CEH-04-029")
def test_a_mitigation_written_as_a_note_is_available() -> None:
    ledger = _ledger()
    at = add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-note", "mitigation", href="urn:uuid:note-1"
        ),
    )

    assert _defense(ledger.history()) == [(EventKind.MITIGATION_AVAILABLE, at)]


@pytest.mark.spec("CEH-03-011")
def test_a_reference_the_creation_sequence_adds_is_seated_at_creation() -> (
    None
):
    ledger = Ledger()
    ledger.standard_genesis()
    add_reference(ledger, case_reference("urn:uuid:ref-m", "mitigation"))

    (event,) = ledger.history().of_kind(EventKind.MITIGATION_AVAILABLE)

    assert event.gaps == [GapLabel.SEATED_AT_CREATION]


# ---------------------------------------------------------------------------
# A published fact makes its available fact true (CEH-04-032)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-04-032")
@pytest.mark.parametrize(
    "visibility", ["public_not_disclosing", "public_disclosing"]
)
def test_a_first_public_reference_is_available_then_published(
    visibility: str,
) -> None:
    ledger = _ledger()
    at = add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-b", "mitigation", "signature", visibility=visibility
        ),
    )

    history = ledger.history()

    assert _defense(history) == [
        (EventKind.MITIGATION_AVAILABLE, at),
        (EventKind.MITIGATION_PUBLISHED, at),
        (EventKind.DETECTION_AVAILABLE, at),
        (EventKind.DETECTION_PUBLISHED, at),
    ]
    assert {e.reference_id for e in history.of_kind(*DEFENSIVE_KINDS)} == {
        "urn:uuid:ref-b"
    }


# ---------------------------------------------------------------------------
# Published facts and public awareness (CEH-04-030, CEH-04-031)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-04-030")
def test_a_non_disclosing_mitigation_is_published_before_public_awareness() -> (
    None
):
    ledger = _ledger()
    at = add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-m", "mitigation", visibility="public_not_disclosing"
        ),
    )
    public = publish(ledger, "Pxa")

    assert _defense(ledger.history()) == [
        (EventKind.MITIGATION_AVAILABLE, at),
        (EventKind.MITIGATION_PUBLISHED, at),
        (CSEvent.P, public),
    ]


@pytest.mark.spec("CEH-03-012")
@pytest.mark.spec("CEH-04-031")
def test_a_silent_public_patch_is_published_when_the_case_becomes_public() -> (
    None
):
    ledger = _ledger()
    add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-patch", "patch", visibility="public_not_disclosing"
        ),
    )
    add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-later", "patch", visibility="public_disclosing"
        ),
    )
    public = publish(ledger, "Pxa")

    history = ledger.history()

    assert _defense(history) == [
        (CSEvent.P, public),
        (EventKind.FIX_PUBLISHED, public),
    ]
    (fix,) = history.of_kind(EventKind.FIX_PUBLISHED)
    assert fix.reference_id == "urn:uuid:ref-patch"
    assert fix.semantic_type is MessageSemantics.ADD_CASE_STATUS_TO_CASE
    assert fix.gaps == [GapLabel.STAMPED_AT_ADOPTION]


@pytest.mark.spec("CEH-04-031")
def test_a_public_patch_after_public_awareness_is_published_at_its_entry() -> (
    None
):
    ledger = _ledger()
    public = publish(ledger, "Pxa")
    at = add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-patch", "patch", visibility="public_disclosing"
        ),
    )

    history = ledger.history()

    assert _defense(history) == [
        (CSEvent.P, public),
        (EventKind.FIX_PUBLISHED, at),
    ]
    (fix,) = history.of_kind(EventKind.FIX_PUBLISHED)
    assert fix.gaps == []


@pytest.mark.spec("CEH-04-031")
def test_a_private_patch_is_never_published() -> None:
    ledger = _ledger()
    add_reference(ledger, case_reference("urn:uuid:ref-patch", "patch"))
    publish(ledger, "Pxa")

    assert ledger.history().of_kind(EventKind.FIX_PUBLISHED) == []


@pytest.mark.spec("CEH-04-031")
def test_a_public_exploit_makes_a_waiting_patch_published() -> None:
    # pX is ephemeral: P must follow it, so X makes the case public for a
    # fix published even before the ledger records P.
    ledger = _ledger()
    add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-patch", "patch", visibility="public_not_disclosing"
        ),
    )
    exploit = publish(ledger, "pXa")
    publish(ledger, "PXa")

    history = ledger.history()

    (fix,) = history.of_kind(EventKind.FIX_PUBLISHED)
    assert fix.log_index == exploit
    assert fix.gaps == [
        GapLabel.STAMPED_AT_ADOPTION,
        GapLabel.REPORTED_OUT_OF_BAND,
    ]


@pytest.mark.spec("CEH-04-031")
def test_a_case_created_public_publishes_a_patch_at_its_entry() -> None:
    ledger = Ledger()
    ledger.genesis([], pxa="Pxa", with_embargo=False)
    ledger.add_status(OWNER, status("owner-v", OWNER, "VALID"))
    at = add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-patch", "patch", visibility="public_disclosing"
        ),
    )

    (fix,) = ledger.history().of_kind(EventKind.FIX_PUBLISHED)

    assert fix.log_index == at


# ---------------------------------------------------------------------------
# What cannot be read is reported (CEH-04-029)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-04-029")
def test_a_tagged_reference_with_no_known_visibility_is_available_only() -> (
    None
):
    ledger = _ledger()
    at = add_reference(
        ledger,
        case_reference("urn:uuid:ref-m", "mitigation", visibility="leaked"),
    )

    history = ledger.history()

    assert _defense(history) == [(EventKind.MITIGATION_AVAILABLE, at)]
    assert [(u.log_index, u.reason) for u in history.unreadable_entries] == [
        (at, "a tagged case reference states no known visibility")
    ]


@pytest.mark.spec("CEH-04-029")
@pytest.mark.parametrize(
    ("obj", "reason"),
    [
        (
            "urn:uuid:ref-bare",
            "an added case reference carries no reference object",
        ),
        (
            {
                **case_reference("urn:uuid:unused", "mitigation"),
                "id": None,
            },
            "a tagged case reference names no id",
        ),
    ],
    ids=["bare id", "no id"],
)
def test_an_unreadable_added_reference_is_reported(
    obj: object, reason: str
) -> None:
    ledger = _ledger()
    at = ledger.add("add_case_reference_to_case", "Add", CM, obj)

    history = ledger.history()

    assert history.of_kind(*DEFENSIVE_KINDS) == []
    assert [(u.log_index, u.reason) for u in history.unreadable_entries] == [
        (at, reason)
    ]


@pytest.mark.spec("CEH-04-029")
def test_a_bare_string_rel_names_its_tag() -> None:
    ledger = _ledger()
    reference = case_reference("urn:uuid:ref-m", "mitigation")
    reference["url"]["rel"] = reference["url"]["rel"][0]
    at = add_reference(ledger, reference)

    assert _defense(ledger.history()) == [(EventKind.MITIGATION_AVAILABLE, at)]


@pytest.mark.spec("CEH-04-029")
@pytest.mark.parametrize(
    "url",
    [
        {
            "type": "Link",
            "href": "https://example.org/r",
            "rel": ["mitigation"],
        },
        {"type": "Link", "href": "https://example.org/r"},
        "https://example.org/r",
    ],
    ids=["rel outside the vocabulary", "no rel", "url not a Link"],
)
def test_a_reference_naming_no_known_tag_yields_and_reports_nothing(
    url: object,
) -> None:
    ledger = _ledger()
    add_reference(
        ledger, {**case_reference("urn:uuid:ref-x", "mitigation"), "url": url}
    )

    history = ledger.history()

    assert history.of_kind(*DEFENSIVE_KINDS) == []
    assert history.unreadable_entries == []


@pytest.mark.spec("CEH-04-031")
@pytest.mark.spec("CEH-04-033")
@pytest.mark.spec("CEH-04-034")
def test_one_reference_emits_its_facts_in_order_all_of_the_case() -> None:
    ledger = _ledger()
    publish(ledger, "Pxa")
    at = add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-all",
            "patch",
            "signature",
            "mitigation",
            visibility="public_disclosing",
        ),
    )

    history = ledger.history()

    assert [k for k, _ in _defense(history) if k in DEFENSIVE_KINDS] == [
        EventKind.MITIGATION_AVAILABLE,
        EventKind.MITIGATION_PUBLISHED,
        EventKind.DETECTION_AVAILABLE,
        EventKind.DETECTION_PUBLISHED,
        EventKind.FIX_PUBLISHED,
    ]
    events = history.of_kind(*DEFENSIVE_KINDS)
    assert {e.log_index for e in events} == {at}
    assert all(
        e.scope is EventScope.CASE and e.participant is None for e in events
    )


@pytest.mark.spec("CEH-03-012")
@pytest.mark.spec("CEH-03-014")
@pytest.mark.spec("CEH-04-031")
def test_p_and_x_raised_together_release_the_patch_as_public_awareness() -> (
    None
):
    ledger = _ledger()
    add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-patch", "patch", visibility="public_not_disclosing"
        ),
    )
    public = publish(ledger, "PXa")

    (fix,) = ledger.history().of_kind(EventKind.FIX_PUBLISHED)

    assert fix.log_index == public
    assert fix.scope is EventScope.CASE
    assert fix.participant is None
    assert fix.gaps == [GapLabel.STAMPED_AT_ADOPTION]


# ---------------------------------------------------------------------------
# Who offered the reference (CEH-04-035)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-04-035")
def test_a_defensive_fact_names_the_sender_of_the_accepted_offer() -> None:
    ledger = _ledger()
    reference = case_reference(
        "urn:uuid:ref-m", "mitigation", visibility="public_not_disclosing"
    )
    accepted = offer_reference(ledger, REPORTER, reference)
    answer_reference_offer(ledger, accepted, admit=True)
    declined = offer_reference(ledger, VENDOR, reference)
    answer_reference_offer(ledger, declined, admit=False)
    add_reference(ledger, reference)

    history = ledger.history()

    assert [e.offered_by for e in history.of_kind(*DEFENSIVE_KINDS)] == [
        REPORTER,
        REPORTER,
    ]


@pytest.mark.spec("CEH-04-035")
def test_a_reference_the_case_manager_adds_itself_names_no_offerer() -> None:
    ledger = _ledger()
    add_reference(
        ledger,
        case_reference(
            "urn:uuid:ref-d", "signature", visibility="public_not_disclosing"
        ),
    )

    history = ledger.history()

    assert [e.offered_by for e in history.of_kind(*DEFENSIVE_KINDS)] == [
        None,
        None,
    ]


@pytest.mark.spec("CEH-04-035")
def test_a_lifted_evidence_reference_names_the_status_reporter() -> None:
    """The CASE_MANAGER lifts a status's evidence as its own ``Add``
    (CM-34-013); the reporter of that status brought the reference."""
    ledger = _ledger()
    reference = case_reference(
        "urn:uuid:ref-lifted", "mitigation", visibility="public_disclosing"
    )
    reported = {
        "signal": "P",
        "madePublicBy": "SENDER",
        "evidence": [reference],
    }
    ledger.add_status(
        VENDOR,
        status(
            "vendor-P",
            VENDOR,
            "ACCEPTED",
            vf="Vf",
            roles=("VENDOR",),
            case_status=case_status("vendor-cs-P", "Pxa", bases=[reported]),
        ),
    )
    add_reference(ledger, reference)

    (published,) = ledger.history().of_kind(EventKind.MITIGATION_PUBLISHED)

    assert published.offered_by == VENDOR


@pytest.mark.spec("CEH-04-035")
def test_a_fix_published_at_public_awareness_names_the_patchs_offerer() -> (
    None
):
    ledger = _ledger()
    reference = case_reference(
        "urn:uuid:ref-patch", "patch", visibility="public_not_disclosing"
    )
    offer = offer_reference(ledger, VENDOR, reference)
    answer_reference_offer(ledger, offer, admit=True)
    add_reference(ledger, reference)
    publish(ledger, "Pxa")

    (fix,) = ledger.history().of_kind(EventKind.FIX_PUBLISHED)

    assert fix.offered_by == VENDOR


@pytest.mark.spec("CEH-04-035")
def test_only_a_defensive_fact_names_who_offered_its_reference() -> None:
    with pytest.raises(ValueError, match="who offered its reference"):
        CaseEvent(
            kind=CSEvent.P,
            semantic_type=MessageSemantics.ADD_CASE_STATUS_TO_CASE,
            log_index=3,
            committed_at=datetime.fromisoformat(stamp(7)),
            offered_by=VENDOR,
        )


@pytest.mark.spec("CEH-04-035")
def test_an_accept_carrying_no_offer_names_no_offerer() -> None:
    """An ``Accept`` whose object is a bare id, or an offer naming no
    reference, leaves the admitted reference with no offerer."""
    ledger = _ledger()
    reference = case_reference(
        "urn:uuid:ref-m", "mitigation", visibility="public_not_disclosing"
    )
    ledger.add("accept_case_reference_offer", "Accept", CM, "urn:uuid:o-1")
    ledger.add(
        "accept_case_reference_offer",
        "Accept",
        CM,
        {"id": "urn:uuid:o-2", "type": "Offer", "actor": VENDOR},
    )
    add_reference(ledger, reference)

    history = ledger.history()

    assert [e.offered_by for e in history.of_kind(*DEFENSIVE_KINDS)] == [
        None,
        None,
    ]


@pytest.mark.spec("CEH-04-035")
def test_evidence_the_case_manager_relays_names_no_offerer() -> None:
    """A case status is the CASE_MANAGER's, so its evidence names no
    participant that brought it."""
    ledger = _ledger()
    reference = case_reference(
        "urn:uuid:ref-relayed", "signature", visibility="public_disclosing"
    )
    publish(
        ledger,
        "Pxa",
        bases=[
            {"signal": "P", "madePublicBy": "SENDER", "evidence": [reference]}
        ],
    )
    add_reference(ledger, reference)

    (published,) = ledger.history().of_kind(EventKind.DETECTION_PUBLISHED)

    assert published.offered_by is None


@pytest.mark.spec("CEH-04-035")
def test_an_accepted_offer_outranks_the_status_that_held_its_reference() -> (
    None
):
    """A participant's status evidence held the reference, but another
    participant's offer of it was accepted: the offer's sender brought it."""
    ledger = _ledger()
    reference = case_reference(
        "urn:uuid:ref-both", "mitigation", visibility="public_disclosing"
    )
    reported = {
        "signal": "P",
        "madePublicBy": "SENDER",
        "evidence": [reference],
    }
    ledger.add_status(
        VENDOR,
        status(
            "vendor-P",
            VENDOR,
            "ACCEPTED",
            vf="Vf",
            roles=("VENDOR",),
            case_status=case_status("vendor-cs-P", "Pxa", bases=[reported]),
        ),
    )
    offer = offer_reference(ledger, REPORTER, reference)
    answer_reference_offer(ledger, offer, admit=True)
    add_reference(ledger, reference)

    (published,) = ledger.history().of_kind(EventKind.MITIGATION_PUBLISHED)

    assert published.offered_by == REPORTER


@pytest.mark.spec("CEH-04-035")
def test_the_latest_accepted_offer_of_a_reference_names_its_offerer() -> None:
    ledger = _ledger()
    reference = case_reference(
        "urn:uuid:ref-twice", "mitigation", visibility="public_not_disclosing"
    )
    first = offer_reference(ledger, REPORTER, reference)
    answer_reference_offer(ledger, first, admit=True)
    second = offer_reference(ledger, VENDOR, reference)
    answer_reference_offer(ledger, second, admit=True)
    add_reference(ledger, reference)

    (published,) = ledger.history().of_kind(EventKind.MITIGATION_PUBLISHED)

    assert published.offered_by == VENDOR


@pytest.mark.spec("CEH-04-035")
def test_a_patch_added_once_the_case_is_public_names_its_offerer() -> None:
    """The fix published is emitted at the patch's own ``Add`` when the case
    is already public, and names that patch's offerer."""
    ledger = _ledger()
    publish(ledger, "Pxa")
    reference = case_reference(
        "urn:uuid:ref-late-patch", "patch", visibility="public_not_disclosing"
    )
    offer = offer_reference(ledger, VENDOR, reference)
    answer_reference_offer(ledger, offer, admit=True)
    add_reference(ledger, reference)

    (fix,) = ledger.history().of_kind(EventKind.FIX_PUBLISHED)

    assert fix.offered_by == VENDOR
    assert fix.reference_id == "urn:uuid:ref-late-patch"
