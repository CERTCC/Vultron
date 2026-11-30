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
"""The CASE_MANAGER's handling of an offered item update (CM-34-002).

An update of an item the case holds is recorded and held for the
CASE_MANAGER's decision.  An update of an item the case does not hold, or
one that changes nothing the item holds, is recorded and declined at once
(CM-34-008, CM-34-007).  An admitted update changes only the fields it
supplies: a single-valued field is replaced and a list keeps its entries
and gains each one it lacks (CM-34-007, CM-34-011).
"""

from typing import Any

import pytest

from test.support.act_runner import run_in_act
from test.support.content_offer import (
    ADVISORY_ID,
    CASE_ID,
    CASE_MANAGER_ID,
    CVE_ID,
    HELD_ID,
    HELD_ITEM_ID,
    HELD_NOTE,
    INVITEE_ID,
    ITEM_UPDATE,
    OFFERER_ID,
    OWNER_ID,
    STRANGER_ID,
    answers,
    decide,
    deliver,
    entries,
    held_item,
    item_update,
    listed,
    listed_items,
    ports,
    seed_held_item,
    seed_inline_item,
    semantic_types,
    store,
    stored_item,
    update_offer_of,
)
from test.support.objects import authored_at
from test.support.received import received_event
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.models.vulnerability_item import (
    NoteCategory,
    VulnerabilityItem,
    VulnerabilityItemNote,
)
from vultron.core.use_cases.received.case import (
    AcceptVulnerabilityItemUpdateOfferReceivedUseCase,
    RejectVulnerabilityItemUpdateOfferReceivedUseCase,
)
from vultron.errors import (
    VultronBTInternalError,
    VultronError,
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
)
from vultron.wire.as2.factories import (
    accept_case_content_offer_activity,
    reject_case_content_offer_activity,
)

_K = ITEM_UPDATE


def _held_store() -> Any:
    dl = store(CASE_MANAGER_ID)
    seed_held_item(dl)
    return dl


def _admit(dl: Any, update: Any, offer_id: str) -> Any:
    """Deliver an offer of *update* and admit it through the trigger."""
    offer = update_offer_of(update, offer_id=f"{CASE_ID}/offers/{offer_id}")
    deliver(dl, _K, offer)
    decide(dl, offer.id_, admit=True)
    return offer


# ---------------------------------------------------------------------------
# Receipt
# ---------------------------------------------------------------------------


def test_an_update_of_a_held_item_is_recorded_and_held_unanswered():
    """The offer is ledgered and waits for the decision (CM-34-010 default)."""
    dl = _held_store()

    result = deliver(dl, _K, update_offer_of())

    assert result.disposition is HandlerDisposition.APPLIED
    assert semantic_types(dl) == [_K.offer_type]
    assert answers(dl) == []
    assert stored_item(dl) == held_item().model_copy(
        update={
            "published": stored_item(dl).published,
            "updated": stored_item(dl).updated,
        }
    )


@pytest.mark.spec("CM-34-008")
@pytest.mark.spec("CM-34-006")
@pytest.mark.parametrize(
    "item_id",
    [f"{CASE_ID}/items/unknown", HELD_ITEM_ID],
    ids=["unknown-id", "not-listed"],
)
def test_an_update_of_an_item_the_case_does_not_hold_is_declined(
    item_id: str,
):
    """Recorded and declined with a Reject; the case and store unchanged."""
    dl = store(CASE_MANAGER_ID)
    if item_id == HELD_ITEM_ID:
        # Stored, but not on the case's list: the case does not hold it.
        dl.create(held_item())
    offer = update_offer_of(item_update(item_id, ids=[CVE_ID]))

    result = deliver(dl, _K, offer)

    assert result.disposition is HandlerDisposition.APPLIED
    assert semantic_types(dl) == [_K.offer_type, _K.reject_type]
    (reject,) = answers(dl)
    assert reject["type"] == "Reject"
    assert reject["to"] == [OFFERER_ID]
    assert reject["inReplyTo"] == offer.id_
    assert "does not hold" in reject["summary"]
    assert listed(dl, _K) == []
    if item_id == HELD_ITEM_ID:
        assert stored_item(dl).ids == [HELD_ID]
    else:
        assert dl.read(item_id) is None
    with pytest.raises(VultronInvalidStateTransitionError):
        decide(dl, offer.id_, admit=True)


@pytest.mark.parametrize(
    "fields",
    [
        {"ids": [HELD_ID]},
        {"vul_notes": [HELD_NOTE]},
        {"name": "Overflow in the widget parser"},
    ],
    ids=["held-id", "held-note", "same-name"],
)
def test_an_update_that_changes_nothing_is_declined(fields: dict):
    """An admission would commit an entry that changes nothing (CM-34-007)."""
    dl = _held_store()
    offer = update_offer_of(item_update(**fields))

    deliver(dl, _K, offer)

    assert semantic_types(dl) == [_K.offer_type, _K.reject_type]
    (reject,) = answers(dl)
    assert "already holds every value" in reject["summary"]
    assert stored_item(dl).ids == [HELD_ID]


@pytest.mark.spec("CM-34-009")
@pytest.mark.parametrize(
    "sender",
    [INVITEE_ID, STRANGER_ID],
    ids=["invitee-not-joined", "not-on-the-roster"],
)
def test_an_update_from_a_sender_not_an_active_participant_is_refused(
    sender: str,
):
    """The sender guard refuses it: no entry, no answer, the item unchanged."""
    dl = _held_store()
    offer = update_offer_of(sender=sender)

    result = deliver(dl, _K, offer)

    assert result.disposition is HandlerDisposition.REFUSED
    assert semantic_types(dl) == []
    assert answers(dl) == []
    assert stored_item(dl).ids == [HELD_ID]
    with pytest.raises(VultronNotFoundError):
        decide(dl, offer.id_, admit=True)


def test_a_resent_update_offer_is_answered_by_the_seen_before_door():
    """The same offer delivered again changes and records nothing."""
    dl = _held_store()
    offer = update_offer_of()
    deliver(dl, _K, offer)
    decide(dl, offer.id_, admit=True)
    recorded = semantic_types(dl)
    queued = answers(dl)

    result = deliver(dl, _K, offer)

    assert result.disposition is HandlerDisposition.SKIPPED
    assert semantic_types(dl) == recorded
    assert answers(dl) == queued


def test_a_new_offer_of_an_update_already_admitted_is_declined():
    """A second offer, under its own id, of a change the item now holds."""
    dl = _held_store()
    _admit(dl, item_update(ids=[CVE_ID]), "first")
    recorded = semantic_types(dl)
    again = update_offer_of(
        item_update(ids=[CVE_ID]), offer_id=f"{CASE_ID}/offers/again"
    )

    deliver(dl, _K, again)

    assert semantic_types(dl) == [*recorded, _K.offer_type, _K.reject_type]
    assert answers(dl)[-1]["inReplyTo"] == again.id_
    assert stored_item(dl).ids == [HELD_ID, CVE_ID]


# ---------------------------------------------------------------------------
# Admission and its merge (CM-34-004, CM-34-005, CM-34-007, CM-34-011)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-34-004")
@pytest.mark.spec("CM-34-005")
@pytest.mark.spec("CM-34-007")
def test_an_admitted_update_changes_only_the_fields_it_supplies():
    """A new name and a CVE id: the name replaced, the note and the other id
    kept, the CVE id appended; the revised item is its own entry."""
    dl = _held_store()
    offer = update_offer_of(
        item_update(name="Use after free in the widget parser", ids=[CVE_ID])
    )
    deliver(dl, _K, offer)

    decide(dl, offer.id_, admit=True)

    (accept,) = answers(dl)
    assert accept["type"] == "Accept"
    assert accept["to"] == [OFFERER_ID]
    assert accept["inReplyTo"] == offer.id_
    assert semantic_types(dl) == [
        _K.offer_type,
        _K.accept_type,
        _K.change_type,
    ]
    item = stored_item(dl)
    assert item.name == "Use after free in the widget parser"
    assert item.ids == [HELD_ID, CVE_ID]
    assert item.vul_notes == [HELD_NOTE]
    change = entries(dl)[-1].payload_snapshot
    assert change["type"] == "Update"
    assert change["actor"] == CASE_MANAGER_ID
    assert change["context"] == CASE_ID
    carried = change["object"]
    assert carried["id"] == HELD_ITEM_ID
    assert carried["name"] == "Use after free in the widget parser"
    assert [entry["identifier"] for entry in carried["ids"]] == [
        HELD_ID.identifier,
        CVE_ID.identifier,
    ]
    assert carried["vulNotes"][0]["content"] == HELD_NOTE.content
    assert listed(dl, _K) == [HELD_ITEM_ID]


def test_an_admitted_update_keeps_the_items_identity_and_times():
    """The update states only content; the item's id, author and times
    stay, since the CASE_MANAGER authored none of them (AKM-02-006)."""
    dl = _held_store()
    before = stored_item(dl)

    _admit(dl, item_update(ids=[CVE_ID], attributed_to=OWNER_ID), "provenance")

    after = stored_item(dl)
    assert after.id_ == before.id_
    assert after.published == before.published
    assert after.attributed_to == before.attributed_to
    assert after.context == before.context
    assert after.updated == before.updated


@pytest.mark.spec("CM-34-004")
@pytest.mark.spec("CM-34-006")
def test_a_declined_update_is_rejected_and_changes_nothing():
    dl = _held_store()
    offer = update_offer_of()
    deliver(dl, _K, offer)

    decide(dl, offer.id_, admit=False)

    (reject,) = answers(dl)
    assert reject["type"] == "Reject"
    assert reject["summary"] == "Not about this case."
    assert semantic_types(dl) == [_K.offer_type, _K.reject_type]
    assert stored_item(dl).ids == [HELD_ID]
    assert stored_item(dl).name == "Overflow in the widget parser"


@pytest.mark.spec("CM-34-011")
@pytest.mark.parametrize(
    "cve_first", [True, False], ids=["cve-first", "ghsa-first"]
)
def test_two_updates_adding_different_ids_both_survive_in_either_order(
    cve_first: bool,
):
    """Held ids first, in order, then each new one in admission order."""
    dl = _held_store()
    first, second = (
        (CVE_ID, ADVISORY_ID) if cve_first else (ADVISORY_ID, CVE_ID)
    )
    one = update_offer_of(item_update(ids=[first]), offer_id=f"{CASE_ID}/o/1")
    two = update_offer_of(item_update(ids=[second]), offer_id=f"{CASE_ID}/o/2")
    # Both cross: each was offered against the held item alone.
    deliver(dl, _K, one)
    deliver(dl, _K, two)

    decide(dl, one.id_, admit=True)
    decide(dl, two.id_, admit=True)

    assert stored_item(dl).ids == [HELD_ID, first, second]


@pytest.mark.spec("CM-34-011")
def test_an_update_repeating_a_held_id_adds_only_the_new_one():
    dl = _held_store()

    _admit(dl, item_update(ids=[HELD_ID, CVE_ID, CVE_ID]), "repeat")

    assert stored_item(dl).ids == [HELD_ID, CVE_ID]


@pytest.mark.spec("CM-34-011")
def test_an_update_that_omits_a_held_note_keeps_it():
    """An update whose notes hold only a new one: held note kept, new added."""
    dl = _held_store()
    new_note = VulnerabilityItemNote(
        category=NoteCategory.SUMMARY, content="Remote code execution."
    )

    _admit(dl, item_update(vul_notes=[new_note]), "note")

    assert stored_item(dl).vul_notes == [HELD_NOTE, new_note]
    assert stored_item(dl).ids == [HELD_ID]


@pytest.mark.spec("CM-34-008")
def test_an_update_of_an_item_the_case_no_longer_holds_is_not_admitted(
    monkeypatch: pytest.MonkeyPatch,
):
    """Held while the case listed the item; the admission refuses it once
    the case does not, and nothing changes."""
    dl = _held_store()
    offer = update_offer_of()
    deliver(dl, _K, offer)
    case = dl.read_case(CASE_ID)
    assert case is not None
    case.vulnerability_items = []
    dl.save(case)
    recorded = semantic_types(dl)

    with pytest.raises(VultronInvalidStateTransitionError, match="CM-34-008"):
        decide(dl, offer.id_, admit=True)

    assert semantic_types(dl) == recorded
    assert answers(dl) == []


# ---------------------------------------------------------------------------
# The offerer's receipt of the answer (CM-34-004)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("build", "use_case"),
    [
        (
            accept_case_content_offer_activity,
            AcceptVulnerabilityItemUpdateOfferReceivedUseCase,
        ),
        (
            reject_case_content_offer_activity,
            RejectVulnerabilityItemUpdateOfferReceivedUseCase,
        ),
    ],
    ids=["accept", "reject"],
)
@pytest.mark.parametrize("sender", [CASE_MANAGER_ID, OWNER_ID])
def test_the_offerer_archives_the_case_managers_answer_to_its_update(
    build: Any, use_case: type, sender: str
):
    """Only the CASE_MANAGER answers; the answer changes nothing itself."""
    dl = store(OFFERER_ID)
    seed_held_item(dl)
    extra = (
        {"summary": "No."}
        if build is reject_case_content_offer_activity
        else {}
    )
    answer = build(
        update_offer_of(),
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
    assert stored_item(dl).ids == [HELD_ID]


def _fail(*args: object, **kwargs: object) -> Any:
    raise RuntimeError("the change step failed")


@pytest.mark.parametrize(
    "method", ["record_vulnerability_item_updated", "save"]
)
def test_a_failed_update_step_takes_the_accept_back_and_a_retry_sends_one(
    method: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """Admission is one act: before the change commits, or as the revised
    item is saved after it, a failure keeps no Accept and no change."""
    dl = _held_store()
    offer = update_offer_of()
    deliver(dl, _K, offer)

    with monkeypatch.context() as patched:
        if method == "save":
            real_save = dl.save

            def _save(obj: Any) -> Any:
                if getattr(obj, "id_", None) == HELD_ITEM_ID:
                    raise RuntimeError("the save failed")
                return real_save(obj)

            patched.setattr(dl, "save", _save)
        else:
            patched.setattr(TriggerActivityAdapter, method, _fail)
        with pytest.raises(VultronError) as raised:
            decide(dl, offer.id_, admit=True)
    # The injected failure, logged by the bridge, is what failed the act.
    assert "failed" in str(raised.value) or "failed" in caplog.text
    assert answers(dl) == []
    assert semantic_types(dl) == [_K.offer_type]
    assert stored_item(dl).ids == [HELD_ID]

    decide(dl, offer.id_, admit=True)

    (accept,) = answers(dl)
    assert accept["type"] == "Accept"
    assert semantic_types(dl) == [
        _K.offer_type,
        _K.accept_type,
        _K.change_type,
    ]
    assert stored_item(dl).ids == [HELD_ID, CVE_ID]


# ---------------------------------------------------------------------------
# An item the case lists inline, as an Announce seeds a replica's case
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-34-008")
def test_an_item_the_case_lists_inline_is_held_and_its_update_admitted():
    """Held inline, with no record of its own: the update is admitted and
    the case's inline copy is the one revised."""
    dl = store(CASE_MANAGER_ID)
    seed_inline_item(dl)
    offer = update_offer_of(item_update(ids=[CVE_ID]))
    deliver(dl, _K, offer)

    decide(dl, offer.id_, admit=True)

    assert semantic_types(dl)[-1] == _K.change_type
    (entry,) = listed_items(dl)
    assert isinstance(entry, VulnerabilityItem)
    assert entry.ids == [HELD_ID, CVE_ID]


# ---------------------------------------------------------------------------
# A decline whose Reject fails fails the run, never falls through to a hold
# ---------------------------------------------------------------------------


def test_a_decline_whose_reject_fails_does_not_hold_the_offer(
    monkeypatch: pytest.MonkeyPatch,
):
    """The decline arm is a refusal arm: its failure fails the tree, so the
    offer is neither held unanswered nor admitted."""
    dl = store(CASE_MANAGER_ID)
    monkeypatch.setattr(
        TriggerActivityAdapter, "emit_reject_case_content_offer", _fail
    )

    offer = update_offer_of(
        item_update(f"{CASE_ID}/items/unknown", ids=[CVE_ID])
    )

    with pytest.raises(VultronBTInternalError, match="refusal failed"):
        deliver(dl, _K, offer)

    assert answers(dl) == []
    assert semantic_types(dl) == []
