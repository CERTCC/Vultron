#!/usr/bin/env python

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

"""The evidence of a received status's public-state bases becomes case
references, the prototype's default delegation (CM-34-012 to CM-34-014).

Runs the whole ``AddParticipantStatusBT`` at the CASE_MANAGER, so the
ledger order and the cause link are the tree's own.
"""

import logging

import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.case_owner import CASE_OWNER_ID
from test.support.ledger import fail_commits
from test.support.objects import authored_at, make
from test.support.received import received_event
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.call_out.bundles.status_authorization import (
    STATUS_AUTHORIZATION_DETERMINISTIC,
    StatusAuthorizationCallOutBundle,
)
from vultron.core.behaviors.call_out.nodes import AlwaysFail, AlwaysSucceed
from vultron.core.behaviors.status.add_participant_status_tree import (
    add_participant_status_tree,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_reference import (
    CaseReference,
    CaseReferenceLink,
    CaseReferenceVisibility,
)
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import PxaDimension
from vultron.core.models.embargo_termination import ThreatSignal
from vultron.core.models.events.status import (
    AddParticipantStatusToParticipantReceivedEvent,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.public_state_basis import (
    MadePublicBy,
    PublicStateBasis,
)
from vultron.core.states.cs import CS_pxa
from vultron.core.use_cases.received.status import (
    AddParticipantStatusToParticipantReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import add_status_to_participant_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Add
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

CASE_MANAGER_ID = "https://example.org/actors/case-actor"
VENDOR_ID = "https://example.org/actors/vendor"
REPORTER_ID = "https://example.org/actors/reporter"
CASE_ID = "https://example.org/cases/case-01"
VENDOR_RECORD_ID = f"{CASE_ID}/participants/vendor"
REPORTER_RECORD_ID = f"{CASE_ID}/participants/reporter"
CM_RECORD_ID = f"{CASE_ID}/participants/case-actor"

_ADD_REFERENCE = "add_case_reference_to_case"
_ADOPT_EVERY_STATUS = StatusAuthorizationCallOutBundle(
    status_adoption_gate_factory=AlwaysSucceed
)
_RULE = AddParticipantStatusToParticipantReceivedUseCase.sender_entitlement


def _reference(name: str, href: str | None = None) -> CaseReference:
    return make(
        CaseReference,
        visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
        id_=f"https://example.org/refs/{name}",
        url=CaseReferenceLink(href=href or f"https://news.example/{name}"),
    )


def _store() -> SqliteDataLayer:
    """The CASE_MANAGER's store: the case, the vendor (Case Owner), a
    reporter and the CASE_MANAGER's own record."""
    store = SqliteDataLayer("sqlite:///:memory:", actor_id=CASE_MANAGER_ID)
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        name="Test Case",
        attributed_to=CASE_MANAGER_ID,
    )
    for record_id, actor, role in (
        (VENDOR_RECORD_ID, VENDOR_ID, CVDRole.CASE_OWNER),
        (REPORTER_RECORD_ID, REPORTER_ID, CVDRole.REPORTER),
        (CM_RECORD_ID, CASE_MANAGER_ID, CVDRole.CASE_MANAGER),
    ):
        record = make(
            as_CaseParticipant,
            id_=record_id,
            context=CASE_ID,
            attributed_to=actor,
            case_roles=[role],
        )
        case.add_participant(record)
        store.create(record)
    store.create(case)
    return store


def _report(
    name: str,
    bases: list[PublicStateBasis],
    *,
    sender: str = VENDOR_ID,
    record_id: str = VENDOR_RECORD_ID,
) -> as_Add:
    """``Add(ParticipantStatus)`` raising P with *bases*."""
    return add_status_to_participant_activity(
        status=make(
            ParticipantStatus,
            id_=f"{record_id}/statuses/{name}",
            context=CASE_ID,
            case_status=make(
                CaseStatus,
                context=CASE_ID,
                pxa=PxaDimension(state=CS_pxa.Pxa),
                public_state_basis=bases,
            ),
        ),
        participant=make(
            as_CaseParticipant,
            id_=record_id,
            context=CASE_ID,
            attributed_to=sender,
        ),
        actor=sender,
        to=[CASE_MANAGER_ID],
        context=make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=CASE_ID,
            name="Test",
        ),
        at=authored_at(),
    )


def _basis(*evidence: CaseReference) -> PublicStateBasis:
    return PublicStateBasis(
        signal=ThreatSignal.P,
        made_public_by=MadePublicBy.OUTSIDE,
        evidence=list(evidence),
    )


def _receive(
    dl: SqliteDataLayer,
    activity: as_Add,
    *,
    adoption: StatusAuthorizationCallOutBundle = STATUS_AUTHORIZATION_DETERMINISTIC,
) -> BTExecutionResult:
    event = received_event(activity)
    assert isinstance(event, AddParticipantStatusToParticipantReceivedEvent)
    tree = add_participant_status_tree(
        request=event,
        case_id=CASE_ID,
        sender_rule=_RULE,
        call_out=adoption,
    )
    bridge = BTBridge(
        datalayer=dl,
        trigger_activity=TriggerActivityAdapter(dl),
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(dl),
    )
    return run_tree(
        bridge, tree=tree, actor_id=CASE_MANAGER_ID, activity=event
    )


def _entries(dl: SqliteDataLayer) -> list[CaseLedgerEntry]:
    return sorted(
        (
            obj
            for obj in dl.list_objects("CaseLedgerEntry")
            if isinstance(obj, CaseLedgerEntry) and obj.context == CASE_ID
        ),
        key=lambda entry: entry.log_index,
    )


def _reference_entries(dl: SqliteDataLayer) -> list[CaseLedgerEntry]:
    return [e for e in _entries(dl) if e.semantic_type == _ADD_REFERENCE]


def _listed(dl: SqliteDataLayer) -> list[str]:
    case = dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    return [
        ref if isinstance(ref, str) else ref.id_
        for ref in case.case_references
    ]


@pytest.mark.spec("CM-34-013")
@pytest.mark.spec("CM-34-005")
@pytest.mark.spec("RF-08-005")
def test_each_new_reference_is_its_own_entry_after_the_status() -> None:
    """Under the default policy every evidence reference becomes a case
    reference: one ``Add(CaseReference)`` entry each, after the status's
    entry, naming the status update, and listed on the case."""
    store = _store()
    advisory, post = _reference("advisory"), _reference("post")
    activity = _report("s1", [_basis(advisory), _basis(post)])

    result = _receive(store, activity)

    assert result.status == Status.SUCCESS, result.feedback_message
    entries = _entries(store)
    kinds = [e.semantic_type for e in entries]
    status_at = kinds.index("add_participant_status_to_participant")
    added = _reference_entries(store)
    assert [e.payload_snapshot["object"]["id"] for e in added] == [
        advisory.id_,
        post.id_,
    ]
    assert all(entries.index(e) > status_at for e in added)
    for entry, reference in zip(added, (advisory, post), strict=True):
        assert entry.payload_snapshot["inReplyTo"] == activity.id_
        assert entry.payload_snapshot["actor"] == CASE_MANAGER_ID
        assert entry.payload_snapshot["target"] == CASE_ID
        carried = entry.payload_snapshot["object"]
        assert carried["url"]["href"] == reference.url.href
    assert _listed(store) == [advisory.id_, post.id_]


@pytest.mark.spec("CM-05-028")
def test_a_lifted_reference_keeps_its_visibility_as_sent() -> None:
    """The evidence for a public state points at public resources, and each
    lifted case reference keeps the visibility its sender stated (ADR-0228)."""
    store = _store()
    advisory = _reference("advisory")
    poc = make(
        CaseReference,
        id_="https://example.org/refs/poc",
        url=CaseReferenceLink(href="https://news.example/poc"),
        visibility=CaseReferenceVisibility.PUBLIC_DISCLOSING,
    )
    activity = _report("s1", [_basis(advisory, poc)])

    result = _receive(store, activity)

    assert result.status == Status.SUCCESS, result.feedback_message
    carried = [
        entry.payload_snapshot["object"]["visibility"]
        for entry in _reference_entries(store)
    ]
    assert carried == ["public_not_disclosing", "public_disclosing"]
    for reference_id, visibility in (
        (advisory.id_, CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING),
        (poc.id_, CaseReferenceVisibility.PUBLIC_DISCLOSING),
    ):
        stored = store.read(reference_id)
        assert isinstance(stored, CaseReference)
        assert stored.visibility is visibility


@pytest.mark.spec("CM-34-014")
def test_a_reference_the_case_holds_is_not_added_twice() -> None:
    """The same reference, by id or by link, in several bases and in a
    later update from another sender, is added once."""
    store = _store()
    advisory = _reference("advisory")
    same_link = _reference("advisory-again", href=advisory.url.href)
    first = _report("s1", [_basis(advisory), _basis(advisory, same_link)])

    assert _receive(store, first).status == Status.SUCCESS
    assert _listed(store) == [advisory.id_]

    patch = _reference("patch")
    later = _report(
        "s2",
        [_basis(same_link, advisory, patch)],
        sender=REPORTER_ID,
        record_id=REPORTER_RECORD_ID,
    )
    result = _receive(store, later, adoption=_ADOPT_EVERY_STATUS)

    assert result.status == Status.SUCCESS, result.feedback_message
    assert _listed(store) == [advisory.id_, patch.id_]
    assert [
        e.payload_snapshot["object"]["id"] for e in _reference_entries(store)
    ] == [advisory.id_, patch.id_]


@pytest.mark.spec("CM-34-012")
def test_the_lift_is_the_case_managers_act_as_the_owners_delegate() -> None:
    """The Case Owner's choice, delegated to the CASE_MANAGER: each lifted
    reference's ``Add`` is the CASE_MANAGER's own act, not the sender's,
    and the recorded status keeps its evidence as received."""
    store = _store()
    advisory = _reference("advisory")

    result = _receive(store, _report("s1", [_basis(advisory)]))

    assert result.status == Status.SUCCESS, result.feedback_message
    (entry,) = _reference_entries(store)
    assert entry.payload_snapshot["actor"] == CASE_MANAGER_ID
    stored = store.read(f"{VENDOR_RECORD_ID}/statuses/s1")
    assert isinstance(stored, ParticipantStatus)
    assert stored.case_status is not None
    assert stored.case_status.public_state_basis[0].evidence == [advisory]


@pytest.mark.spec("CM-34-013")
def test_the_evidence_of_a_withheld_status_is_lifted() -> None:
    """A basis is an observation recorded as received, so its evidence is
    lifted even when the case does not adopt the status (RSH-09-016)."""
    store = _store()
    advisory = _reference("advisory")
    activity = _report(
        "s1",
        [_basis(advisory)],
        sender=REPORTER_ID,
        record_id=REPORTER_RECORD_ID,
    )

    result = _receive(
        store,
        activity,
        adoption=StatusAuthorizationCallOutBundle(
            status_adoption_gate_factory=AlwaysFail
        ),
    )

    assert result.status == Status.SUCCESS, result.feedback_message
    case = store.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    assert case.current_status.pxa.state == CS_pxa.pxa, "not adopted"
    assert _listed(store) == [advisory.id_]


@pytest.mark.spec("CM-34-014")
@pytest.mark.parametrize("held", [False, True], ids=["none", "all-held"])
def test_a_status_with_nothing_new_commits_no_reference(held: bool) -> None:
    """A status with no evidence, or only evidence the case holds, commits
    no reference entry."""
    store = _store()
    advisory = _reference("advisory")
    if held:
        assert _receive(store, _report("s0", [_basis(advisory)])).status == (
            Status.SUCCESS
        )
    before = _reference_entries(store)
    bases = [_basis(advisory)] if held else [_basis()]

    result = _receive(store, _report("s1", bases))

    assert result.status == Status.SUCCESS, result.feedback_message
    assert _reference_entries(store) == before


@pytest.mark.spec("CM-34-014")
def test_a_reference_whose_id_names_another_object_is_not_lifted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Listing the id would list the other object, so the reference stays on
    the status and the clash is reported at WARNING; a reference to the
    same link under a free id is still lifted."""
    store = _store()
    taken = _reference("taken")
    other = make(
        CaseReference,
        visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
        id_=taken.id_,
        url=CaseReferenceLink(href="https://elsewhere.example/other"),
    )
    store.create(other)
    free = _reference("free", href=taken.url.href)

    with caplog.at_level(logging.WARNING):
        result = _receive(store, _report("s1", [_basis(taken, free)]))

    assert result.status == Status.SUCCESS, result.feedback_message
    assert _listed(store) == [free.id_]
    assert any(
        taken.id_ in r.getMessage() and r.levelno == logging.WARNING
        for r in caplog.records
    )
    stored = store.read(taken.id_)
    assert isinstance(stored, CaseReference)
    assert stored.url.href == other.url.href, "the other object is untouched"


@pytest.mark.spec("CLP-07-015")
def test_a_failed_listing_keeps_nothing_the_act_wrote(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lift that cannot list its committed reference rolls the act back:
    no reference entry, no listing, and no appended status."""
    import vultron.core.behaviors.status.nodes.basis_evidence as lift_module

    store = _store()
    ledger_before = {e.id_ for e in _entries(store)}
    monkeypatch.setattr(
        lift_module, "attach_case_content", lambda *args, **kwargs: False
    )

    result = _receive(store, _report("s1", [_basis(_reference("advisory"))]))

    assert result.status == Status.FAILURE
    assert "already listed" in result.feedback_message
    assert {e.id_ for e in _entries(store)} == ledger_before
    assert _listed(store) == []
    vendor = store.read(VENDOR_RECORD_ID)
    assert isinstance(vendor, CaseParticipant)
    assert f"{VENDOR_RECORD_ID}/statuses/s1" not in [
        s if isinstance(s, str) else s.id_ for s in vendor.participant_statuses
    ]


@pytest.mark.spec("CLP-07-015")
def test_a_refused_reference_commit_keeps_nothing_the_act_wrote() -> None:
    """The ledger refusing a lifted reference's ``Add`` rolls the act back:
    no reference entry, no listing, and no appended status."""
    store = _store()
    ledger_before = {e.id_ for e in _entries(store)}

    with pytest.MonkeyPatch.context() as patch:
        fail_commits(
            patch, when=lambda kw: kw["semantic_type"] == _ADD_REFERENCE
        )
        result = _receive(
            store, _report("s1", [_basis(_reference("advisory"))])
        )

    assert result.status == Status.FAILURE
    assert "VultronLedgerCommitRefusedError" in result.feedback_message
    assert {e.id_ for e in _entries(store)} == ledger_before
    assert _listed(store) == []
    vendor = store.read(VENDOR_RECORD_ID)
    assert isinstance(vendor, CaseParticipant)
    assert f"{VENDOR_RECORD_ID}/statuses/s1" not in [
        s if isinstance(s, str) else s.id_ for s in vendor.participant_statuses
    ]


def _lift_alone(
    store: SqliteDataLayer, *, with_port: bool
) -> BTExecutionResult:
    """Run the lift subtree alone on the status ``s1`` already stored."""
    from vultron.core.behaviors.act_key_scope import with_act_keys
    from vultron.core.behaviors.act_keys import (
        CASE_ID as CASE_KEY,
        OBJECT_ID as OBJECT_KEY,
    )
    from vultron.core.behaviors.status.nodes.basis_evidence import (
        lift_basis_evidence,
    )

    bridge = BTBridge(
        datalayer=store,
        trigger_activity=TriggerActivityAdapter(store) if with_port else None,
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(store),
    )
    tree = with_act_keys(
        lift_basis_evidence(),
        {CASE_KEY: CASE_ID, OBJECT_KEY: f"{VENDOR_RECORD_ID}/statuses/s1"},
    )
    return run_tree(bridge, tree=tree, actor_id=CASE_MANAGER_ID)


def _store_status(store: SqliteDataLayer, *evidence: CaseReference) -> None:
    store.create(
        make(
            ParticipantStatus,
            id_=f"{VENDOR_RECORD_ID}/statuses/s1",
            context=CASE_ID,
            case_status=make(
                CaseStatus,
                context=CASE_ID,
                pxa=PxaDimension(state=CS_pxa.Pxa),
                public_state_basis=[_basis(*evidence)],
            ),
        )
    )


def test_a_lift_with_no_trigger_port_is_a_wiring_fault() -> None:
    """The entry is the factory-built activity, so no port is no fallback."""
    store = _store()
    _store_status(store, _reference("advisory"))

    result = _lift_alone(store, with_port=False)

    assert result.internal_error
    assert _listed(store) == []


def test_a_status_the_store_does_not_hold_is_a_broken_store() -> None:
    store = _store()

    result = _lift_alone(store, with_port=True)

    assert result.internal_error


def test_a_status_with_no_case_status_lifts_nothing() -> None:
    store = _store()
    store.create(
        make(
            ParticipantStatus,
            id_=f"{VENDOR_RECORD_ID}/statuses/s1",
            context=CASE_ID,
        )
    )

    result = _lift_alone(store, with_port=True)

    assert result.status == Status.SUCCESS
    assert _reference_entries(store) == []


@pytest.mark.spec("CM-34-014")
def test_a_status_linking_only_clashing_evidence_lifts_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A reference the case cannot take commits nothing; the clash is
    reported."""
    store = _store()
    taken = _reference("taken")
    store.create(
        make(
            CaseReference,
            visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
            id_=taken.id_,
            url=CaseReferenceLink(href="https://elsewhere.example/other"),
        )
    )

    with caplog.at_level(logging.WARNING):
        result = _receive(store, _report("s1", [_basis(taken)]))

    assert result.status == Status.SUCCESS, result.feedback_message
    assert _reference_entries(store) == []
    assert any(
        taken.id_ in r.getMessage() and r.levelno == logging.WARNING
        for r in caplog.records
    )


@pytest.mark.spec("CM-23-044")
def test_the_entry_carries_the_stored_copy_of_a_shared_reference() -> None:
    """A reference another case already lifted is listed as stored, and the
    entry carries that copy, so a replica holds what this store holds."""
    store = _store()
    stored = _reference("shared")
    store.create(stored)
    sent = make(
        CaseReference,
        visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
        id_=stored.id_,
        name="the sender's own title",
        url=CaseReferenceLink(href=stored.url.href),
    )

    result = _receive(store, _report("s1", [_basis(sent)]))

    assert result.status == Status.SUCCESS, result.feedback_message
    assert _listed(store) == [stored.id_]
    (entry,) = _reference_entries(store)
    assert "name" not in entry.payload_snapshot["object"]
    kept = store.read(stored.id_)
    assert isinstance(kept, CaseReference)
    assert kept.name is None


@pytest.mark.parametrize("node", ["condition", "lift"])
def test_a_case_the_store_does_not_hold_is_a_broken_store(node: str) -> None:
    """Both nodes raise on a missing case: the act already read it."""
    from vultron.core.behaviors.act_key_scope import with_act_keys
    from vultron.core.behaviors.act_keys import (
        CASE_ID as CASE_KEY,
        OBJECT_ID as OBJECT_KEY,
    )
    from vultron.core.behaviors.status.nodes.basis_evidence import (
        HasBasisEvidenceToLiftNode,
        LiftBasisEvidenceNode,
    )

    store = _store()
    _store_status(store, _reference("advisory"))
    bridge = BTBridge(
        datalayer=store,
        trigger_activity=TriggerActivityAdapter(store),
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(store),
    )
    leaf = (
        HasBasisEvidenceToLiftNode()
        if node == "condition"
        else LiftBasisEvidenceNode()
    )
    tree = with_act_keys(
        leaf,
        {
            CASE_KEY: "https://example.org/cases/missing",
            OBJECT_KEY: f"{VENDOR_RECORD_ID}/statuses/s1",
        },
    )

    result = run_tree(bridge, tree=tree, actor_id=CASE_MANAGER_ID)

    assert result.internal_error


def test_a_case_gone_after_the_commit_is_a_broken_store() -> None:
    from vultron.core.behaviors.status.nodes.basis_evidence import (
        LiftBasisEvidenceNode,
    )
    from vultron.errors import VultronOwnRecordMissingError

    node = LiftBasisEvidenceNode()
    node.datalayer = SqliteDataLayer(
        "sqlite:///:memory:", actor_id=CASE_MANAGER_ID
    )

    with pytest.raises(VultronOwnRecordMissingError):
        node._list(CASE_ID, _reference("advisory"))
