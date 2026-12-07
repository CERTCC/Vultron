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

from collections.abc import Callable
from typing import Any, Never

import pytest

from test.core.use_cases.received.conftest import (
    queued_bodies,
)
from test.support.act_runner import run_in_act
from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    INVITEE_ID,
    KINDS,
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
from test.support.ledger import fail_commits
from test.support.objects import make
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.behaviors.case.nodes import (
    content_offer as content_offer_nodes,
)
from vultron.core.models.actor import VultronOrganization
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.use_cases.triggers.case import (
    SvcAcceptCaseContentOfferUseCase,
    SvcRejectCaseContentOfferUseCase,
)
from vultron.core.use_cases.triggers.case.content_offer import (
    DEFAULT_DECLINE_REASON,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseContentOfferTriggerRequest,
    OfferVulnerabilityItemToCaseTriggerRequest,
    RejectCaseContentOfferTriggerRequest,
)
from vultron.errors import (
    VultronBTInternalError,
    VultronError,
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
    VultronValidationError,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer


@pytest.mark.spec("CM-34-001")
@pytest.mark.spec("CM-34-003")
@each_kind
def test_the_offer_trigger_sends_the_add_to_the_case_manager(
    kind: OfferKind,
) -> None:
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
    assert isinstance(record, dict)
    assert record["id"]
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
def test_an_actor_that_may_not_act_on_the_case_cannot_offer(
    kind: OfferKind,
) -> None:
    """The trigger refuses an invitee that has not joined; nothing is queued."""
    dl = store(INVITEE_ID)
    dl.create(make(VultronOrganization, id_=INVITEE_ID, name="Coordinator"))

    with pytest.raises(VultronValidationError, match="CM-34-009"):
        run_offer_trigger(dl, kind, INVITEE_ID)

    assert dl.outbox_list() == []


def test_an_item_offer_must_name_or_identify_its_vulnerability() -> None:
    with pytest.raises(ValueError, match="name or at least one"):
        OfferVulnerabilityItemToCaseTriggerRequest(
            actor_id=OFFERER_ID, case_id=CASE_ID
        )


# ---------------------------------------------------------------------------
# The CASE_MANAGER's decision (CM-34-004, CM-34-005, CM-34-006)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-34-004")
@pytest.mark.spec("CM-34-005")
@pytest.mark.spec("RF-08-005")
@each_kind
def test_an_admitted_offer_is_accepted_applied_and_ledgered(
    kind: OfferKind,
) -> None:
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
    # The change follows the Accept that started the run (RF-08-005).
    assert change["inReplyTo"] == accept["id"]
    assert listed(dl, kind) == [kind.record().id_]
    stored = dl.read(kind.record().id_)
    assert stored is not None
    assert stored.type_ == kind.record().type_


@pytest.mark.spec("CM-34-004")
@pytest.mark.spec("CM-34-006")
@each_kind
def test_a_declined_offer_is_rejected_and_changes_nothing(
    kind: OfferKind,
) -> None:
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
) -> None:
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
) -> None:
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
def test_an_offer_the_ledger_does_not_hold_cannot_be_decided(
    admit: bool,
) -> None:
    dl = store(CASE_MANAGER_ID)

    with pytest.raises(VultronNotFoundError):
        decide(dl, f"{CASE_ID}/offers/never", admit=admit)


@pytest.mark.parametrize("admit", [True, False])
@each_kind
def test_only_the_case_manager_decides_an_offer(
    kind: OfferKind, admit: bool
) -> None:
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


@each_kind
def test_a_decline_with_no_reason_gives_the_default_one(
    kind: OfferKind,
) -> None:
    dl = store(CASE_MANAGER_ID)
    offer = offer_of(kind)
    deliver(dl, kind, offer)

    decide(dl, offer.id_, admit=False, reason=None)

    (reject,) = answers(dl)
    assert reject["summary"] == DEFAULT_DECLINE_REASON


@each_kind
def test_an_offered_record_with_a_key_set_aside_is_admitted(
    kind: OfferKind,
) -> None:
    """The record is read as the parse edge took it, its unknown key aside."""
    dl = store(CASE_MANAGER_ID)
    offer = offer_of(kind)
    deliver(
        dl,
        kind,
        offer,
        alter_record=lambda record: record.update(futureField="x"),
    )

    decide(dl, offer.id_, admit=True)

    assert listed(dl, kind) == [kind.record().id_]
    assert entries(dl)[-1].semantic_type == kind.change_type


@each_kind
def test_an_offered_record_id_that_names_a_held_object_is_not_admitted(
    kind: OfferKind,
) -> None:
    """An id the sender chose that names an object this store holds."""
    dl = store(CASE_MANAGER_ID)
    dl.create(make(VultronOrganization, id_=kind.record().id_, name="Other"))
    offer = offer_of(kind)
    deliver(dl, kind, offer)
    recorded = semantic_types(dl)

    with pytest.raises(VultronInvalidStateTransitionError, match="names"):
        decide(dl, offer.id_, admit=True)

    assert semantic_types(dl) == recorded
    assert answers(dl) == []
    assert listed(dl, kind) == []
    assert isinstance(dl.read(kind.record().id_), VultronOrganization)


def _fail(*args: object, **kwargs: object) -> Never:
    raise RuntimeError("the change step failed")


def _fail_building_the_change(
    kind: OfferKind, patched: pytest.MonkeyPatch
) -> None:
    """Fail before the change entry is committed."""
    method = (
        "record_vulnerability_item_added"
        if kind.name == "item"
        else "record_case_reference_added"
    )
    patched.setattr(TriggerActivityAdapter, method, _fail)


def _fail_applying_the_change(
    kind: OfferKind, patched: pytest.MonkeyPatch
) -> None:
    """Fail after the change entry is committed, as the case is changed."""
    patched.setattr(content_offer_nodes, "attach_case_content", _fail)


@pytest.mark.parametrize(
    "fail_step", [_fail_building_the_change, _fail_applying_the_change]
)
@each_kind
def test_a_failed_change_step_takes_the_accept_back_and_a_retry_sends_one(
    kind: OfferKind,
    fail_step: Callable[[OfferKind, pytest.MonkeyPatch], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Admission is one act: the Accept is queued only with the change."""
    dl = store(CASE_MANAGER_ID)
    offer = offer_of(kind)
    deliver(dl, kind, offer)

    with monkeypatch.context() as patched:
        fail_step(kind, patched)
        with pytest.raises(
            VultronBTInternalError, match="the change step failed"
        ):
            decide(dl, offer.id_, admit=True)
    assert answers(dl) == []
    assert semantic_types(dl) == [kind.offer_type]
    assert listed(dl, kind) == []
    assert dl.read(kind.record().id_) is None

    decide(dl, offer.id_, admit=True)

    (accept,) = answers(dl)
    assert accept["type"] == "Accept"
    assert semantic_types(dl) == [
        kind.offer_type,
        kind.accept_type,
        kind.change_type,
    ]
    assert listed(dl, kind) == [kind.record().id_]


@pytest.mark.spec("OX-03-002")
@pytest.mark.spec("BT-14-001")
@pytest.mark.parametrize("admit", [True, False], ids=["accept", "reject"])
@each_kind
def test_a_refused_answer_commit_takes_the_answer_back_and_reports_nothing(
    kind: OfferKind,
    admit: bool,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The answer's commit is the node's child: its refusal leaves no answer.

    The answer was queued before its commit ran, so the refusal escapes as
    an internal error rather than a plain failure (BT-14-001), takes the
    queued answer back with the act (OX-03-002), and the node never logs
    the decision it did not make.
    """
    dl = store(CASE_MANAGER_ID)
    offer = offer_of(kind)
    deliver(dl, kind, offer)
    answer_type = kind.accept_type if admit else kind.reject_type

    with monkeypatch.context() as patched:
        failed = fail_commits(
            patched, when=lambda kw: kw["semantic_type"] == answer_type
        )
        with (
            caplog.at_level("INFO"),
            pytest.raises(VultronBTInternalError, match="ForcedCommitFailure"),
        ):
            decide(dl, offer.id_, admit=admit)

    assert failed, "the answer never reached its commit"
    assert answers(dl) == []
    assert semantic_types(dl) == [kind.offer_type]
    assert listed(dl, kind) == []
    assert "(CM-34-004)" not in caplog.text


def _hold_an_object_under_the_record_id(
    dl: SqliteDataLayer, kind: OfferKind, offer: as_Offer
) -> str:
    dl.create(make(VultronOrganization, id_=kind.record().id_, name="Other"))
    deliver(dl, kind, offer)
    return "names"


def _admit_another_offer_of_the_record(
    dl: SqliteDataLayer, kind: OfferKind, offer: as_Offer
) -> str:
    first = offer_of(kind, offer_id=f"{CASE_ID}/offers/first")
    deliver(dl, kind, first)
    deliver(dl, kind, offer)
    decide(dl, first.id_, admit=True)
    return "lists"


@pytest.mark.parametrize(
    "not_new",
    [_hold_an_object_under_the_record_id, _admit_another_offer_of_the_record],
)
@each_kind
def test_the_admit_step_itself_refuses_a_record_that_is_not_new(
    kind: OfferKind,
    not_new: Callable[[Any, OfferKind, Any], str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The admit subtree asks, so an admission the trigger does not make
    (the automatic one of CM-34-010) is refused the same way.

    The trigger reports only that its tree failed; the reason is the node's,
    logged by the bridge.
    """
    dl = store(CASE_MANAGER_ID)
    offer = offer_of(kind)
    reason = not_new(dl, kind, offer)
    recorded = semantic_types(dl)
    queued = answers(dl)
    held_list = listed(dl, kind)
    monkeypatch.setattr(
        SvcAcceptCaseContentOfferUseCase,
        "_decision_checks",
        lambda self: [],
    )

    with pytest.raises(VultronError):
        decide(dl, offer.id_, admit=True)

    assert f"already {reason}" in caplog.text
    assert semantic_types(dl) == recorded
    assert answers(dl) == queued
    assert listed(dl, kind) == held_list


def _another_kind(kind: OfferKind) -> VulnerabilityItem | CaseReference:
    (other,) = [k for k in KINDS if k.name != kind.name]
    return other.record()


def _another_id(kind: OfferKind) -> VulnerabilityItem | CaseReference:
    return kind.record().model_copy(update={"id_": f"{CASE_ID}/other"})


@pytest.mark.parametrize(
    "trigger_checks", [True, False], ids=["trigger", "admit-step"]
)
@pytest.mark.parametrize("held", [_another_kind, _another_id])
@each_kind
def test_a_held_record_unlike_its_ledger_entry_is_not_admitted(
    kind: OfferKind,
    held: Callable[[OfferKind], Any],
    trigger_checks: bool,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The kind and the id are the ledger entry's; the record must match.

    The trigger refuses first; with its check bypassed, the admit step
    refuses too, its reason logged by the bridge.
    """
    dl = store(CASE_MANAGER_ID)
    offer = offer_of(kind)
    deliver(dl, kind, offer)
    record = held(kind)
    monkeypatch.setattr(
        TriggerActivityAdapter,
        "held_offered_content",
        lambda self, offer_id: record,
    )
    if not trigger_checks:
        monkeypatch.setattr(
            SvcAcceptCaseContentOfferUseCase,
            "_decision_checks",
            lambda self: [],
        )

    with pytest.raises(VultronError) as raised:
        decide(dl, offer.id_, admit=True)

    if trigger_checks:
        assert isinstance(raised.value, VultronValidationError)
        assert "the held offer carries" in str(raised.value)
    else:
        assert "VultronValidationError" in caplog.text
        assert "the held offer carries" in caplog.text
    assert semantic_types(dl) == [kind.offer_type]
    assert answers(dl) == []
    assert listed(dl, kind) == []


@each_kind
def test_an_offer_the_port_cannot_read_as_received_keeps_its_refusal(
    kind: OfferKind, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The port's not-found answer reaches the caller as it is, never as
    an unexplained tree failure, and nothing is sent."""
    dl = store(CASE_MANAGER_ID)
    offer = offer_of(kind)
    deliver(dl, kind, offer)
    missing = VultronNotFoundError("Offer", offer.id_)

    def _held_nowhere(self: object, offer_id: str) -> Never:
        raise missing

    monkeypatch.setattr(
        TriggerActivityAdapter, "held_offered_content", _held_nowhere
    )

    with pytest.raises(VultronNotFoundError) as raised:
        decide(dl, offer.id_, admit=True)

    assert raised.value is missing
    assert answers(dl) == []
    assert semantic_types(dl) == [kind.offer_type]
