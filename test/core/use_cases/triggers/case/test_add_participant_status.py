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

"""Unit tests for SvcAddParticipantStatusUseCase and CreateParticipantStatusNode.

Covers:
- ``resolve_participant_state_from_dl``
  helper that extracts the latest ``(RM, CS_vf | None, CS_d | None)`` triple from
  a participant record.
- ``CreateParticipantStatusNode`` BT node (BT-15-001: status record creation
  must live inside the BT, not directly in ``execute()``).
- ``SvcAddParticipantStatusUseCase.execute()`` full integration path.
"""

from collections.abc import Iterator
from logging import LogRecord
from typing import Any, NamedTuple, cast

import pytest
from py_trees.common import Status

from test.support.act_runner import run_in_act, run_tree
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTExecutionResult
from vultron.core.behaviors.case.nodes.participant import (
    resolve_participant_state_from_dl,
)
from vultron.core.models.dimensions import DDimension, RmDimension, VfDimension
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.use_case_result import StatusResult
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers.case import SvcAddParticipantStatusUseCase
from vultron.enums.roles import CVDRole
from vultron.errors import VultronValidationError
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_TransitiveActivity,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service

# ---------------------------------------------------------------------------
# Test stubs
# ---------------------------------------------------------------------------


class _NoEmbargoProposalError(Exception):
    """The CSB-09-001 xfail's one expected failure: no embargo proposal."""


class _FakeParticipantStatus:
    """Minimal stand-in for ParticipantStatus (core shape)."""

    def __init__(
        self,
        rm_state: RM,
        vf_state: CS_vf | None,
        d_state: CS_d | None,
    ) -> None:
        self.rm = RmDimension(state=rm_state)
        self.vf = VfDimension(state=vf_state) if vf_state is not None else None
        self.d = DDimension(state=d_state) if d_state is not None else None


class _FakeParticipantWithStatuses:
    """Participant stub with a non-empty participant_statuses list."""

    def __init__(self, statuses: list) -> None:
        self.participant_statuses = statuses


class _FakeParticipantNoStatuses:
    """Participant stub with an empty participant_statuses list.

    Uses an instance-level list (initialised in ``__init__``) so each
    instance gets its own independent list and mutable state cannot leak
    between tests.
    """

    def __init__(self) -> None:
        self.participant_statuses: list = []


class _FakeDL:
    """Minimal DataLayer stub — only ``read()`` is needed here."""

    def __init__(self, stored: object = None) -> None:
        self._stored = stored

    def read(self, obj_id: str) -> object:
        return self._stored


def _as_persistence(dl: _FakeDL) -> CaseOutboxPersistence:
    """Cast the stub to CaseOutboxPersistence so pyright is satisfied."""
    from vultron.core.ports.case_outbox import CaseOutboxPersistence

    return cast(CaseOutboxPersistence, dl)


# ---------------------------------------------------------------------------
# Store helpers for the end-to-end trigger tests
#
# The trigger stores the ParticipantStatus it sends but does not append it to
# the sender's participant record: the record changes only when the
# CASE_MANAGER's ledger entry for the status is copied, on the sender's
# replica as on every other (RSH-08-003, CM-23-016).
# ---------------------------------------------------------------------------


class _StatusSnapshot(NamedTuple):
    """Stored-status count and the participant record's status ids."""

    stored: int
    record_ids: list[str]


def _status_snapshot(
    dl: SqliteDataLayer, participant_id: str
) -> _StatusSnapshot:
    """What a trigger write may change: stored statuses, never the record."""
    from vultron.core.models.case_participant import CaseParticipant

    participant = dl.read(participant_id)
    assert isinstance(participant, CaseParticipant)
    return _StatusSnapshot(
        stored=dl.count_all().get("ParticipantStatus", 0),
        record_ids=[
            s if isinstance(s, str) else s.id_
            for s in participant.participant_statuses
        ],
    )


def _one_more_stored(before: _StatusSnapshot) -> _StatusSnapshot:
    """``before`` plus one stored status, with the record left as it was."""
    return before._replace(stored=before.stored + 1)


def _seed_copied_status(
    dl: SqliteDataLayer,
    participant_id: str,
    *,
    rm: RM = RM.START,
    vf: CS_vf | None = None,
    d: CS_d | None = None,
    pxa: CS_pxa | None = None,
    **fields: object,
) -> None:
    """Append a status to the record as a replica's copy of the entry would.

    The baseline a later trigger validates against: a trigger's own write no
    longer moves the record (RSH-08-003, CM-23-016). *fields* are passed to
    the status as given, for a field the dimensions above do not name.
    """
    from vultron.core.models.case_participant import CaseParticipant
    from vultron.core.models.case_status import CaseStatus
    from vultron.core.models.dimensions import PxaDimension
    from vultron.core.models.participant_status import ParticipantStatus

    participant = dl.read(participant_id)
    assert isinstance(participant, CaseParticipant)
    case_id = participant.context
    assert isinstance(case_id, str)
    status = make(
        ParticipantStatus,
        context=case_id,
        attributed_to=participant.attributed_to,
        rm=RmDimension(state=rm),
        vf=VfDimension(state=vf) if vf is not None else None,
        d=DDimension(state=d) if d is not None else None,
        case_status=(
            make(CaseStatus, context=case_id, pxa=PxaDimension(state=pxa))
            if pxa is not None
            else None
        ),
        **fields,
    )
    dl.create(status)
    participant.participant_statuses.append(status)
    dl.save(participant)


# ---------------------------------------------------------------------------
# resolve_participant_state_from_dl tests
# ---------------------------------------------------------------------------


def test_resolve_participant_state_returns_tuple_of_rm_cs_vf_cs_d() -> None:
    """Return type is tuple[RM, CS_vf | None, CS_d | None]."""
    status = _FakeParticipantStatus(
        RM.ACCEPTED, vf_state=CS_vf.Vf, d_state=CS_d.D
    )
    participant = _FakeParticipantWithStatuses([status])
    dl = _FakeDL(stored=participant)

    rm, vf, d = resolve_participant_state_from_dl(
        _as_persistence(dl), "any-id"
    )

    assert isinstance(rm, RM)
    assert isinstance(vf, CS_vf)
    assert isinstance(d, CS_d)


def test_resolve_participant_state_returns_latest_statuses() -> None:
    """Returns RM, CS_vf, CS_d values from the last entry in participant_statuses."""
    earlier = _FakeParticipantStatus(RM.RECEIVED, vf_state=None, d_state=None)
    later = _FakeParticipantStatus(RM.ACCEPTED, vf_state=None, d_state=CS_d.D)
    participant = _FakeParticipantWithStatuses([earlier, later])
    dl = _FakeDL(stored=participant)

    rm, vf, d = resolve_participant_state_from_dl(
        _as_persistence(dl), "any-id"
    )

    assert rm == RM.ACCEPTED
    assert vf is None
    assert d == CS_d.D


def test_resolve_participant_state_defaults_when_no_statuses() -> None:
    """Returns (RM.START, None, None) when participant_statuses is empty."""
    participant = _FakeParticipantNoStatuses()
    dl = _FakeDL(stored=participant)

    rm, vf, d = resolve_participant_state_from_dl(
        _as_persistence(dl), "any-id"
    )

    assert rm == RM.START
    assert vf is None
    assert d is None


def test_resolve_participant_state_defaults_when_participant_not_found() -> (
    None
):
    """Returns (RM.START, None, None) when dl.read() returns None."""
    dl = _FakeDL(stored=None)

    rm, vf, d = resolve_participant_state_from_dl(
        _as_persistence(dl), "missing-id"
    )

    assert rm == RM.START
    assert vf is None
    assert d is None


def test_resolve_participant_state_raises_when_invalid_rm_type() -> None:
    """Raises when the latest status carries an unusable RM state.

    This previously fell back to ``RM.START``, which silently reset the
    participant's RM ladder to its initial state and then rejected the next
    legitimate transition as backwards (#2264, a symptom of #2232).  A status
    that exists but exposes no usable ``rm`` is a shape mismatch, not an
    absence, so it must raise (ARCH-15-001..004).  Absence — an empty
    ``participant_statuses`` list — still returns ``RM.START``; see
    ``test_resolve_participant_state_defaults_when_no_statuses``.
    """

    class _BadRmAttr:
        state = "not-an-rm"

    class _BadStatus:
        rm = _BadRmAttr()
        vf = VfDimension(state=CS_vf.VF)

    participant = _FakeParticipantWithStatuses([_BadStatus()])
    dl = _FakeDL(stored=participant)

    with pytest.raises(VultronValidationError, match="no valid RM state"):
        resolve_participant_state_from_dl(_as_persistence(dl), "any-id")


def test_resolve_participant_state_raises_when_invalid_vf_type() -> None:
    """Raises when the latest status carries an unusable VF state.

    The VF counterpart of
    ``test_resolve_participant_state_raises_when_invalid_rm_type``: this
    previously fell back to ``CS_vfd.vfd``, resetting the participant's
    vendor-fix ladder to its initial state the same way ``RM.START`` reset the
    RM ladder (#2264, a symptom of #2232).  Absence — an empty
    ``participant_statuses`` list — still returns ``None``; see
    ``test_resolve_participant_state_defaults_when_no_statuses``.
    """

    class _BadVfAttr:
        state = "not-a-cs-vf"

    class _BadStatus:
        rm = RmDimension(state=RM.VALID)
        vf = _BadVfAttr()

    participant = _FakeParticipantWithStatuses([_BadStatus()])
    dl = _FakeDL(stored=participant)

    with pytest.raises(VultronValidationError, match="'vf' dimension"):
        resolve_participant_state_from_dl(_as_persistence(dl), "any-id")


# ---------------------------------------------------------------------------
# execute() — sender's participant record is updated after SvcAdd (#624)
# ---------------------------------------------------------------------------


class TestSvcAddParticipantStatusExecuteUpdatesSenderRecord:
    """SvcAddParticipantStatusUseCase.execute() and the sender's own record.

    ``execute()`` stores the status and queues it for the CASE_MANAGER; the
    sender's record gains it only when the CASE_MANAGER's ledger entry is
    copied (RSH-08-003, CM-23-016).  ``resolve_participant_state_from_dl``
    then reads the copied status, not the bootstrap seed (#624).
    """

    @pytest.fixture(autouse=True)
    def setup(self) -> Iterator[None]:
        from vultron.adapters.driven.datalayer_sqlite import (
            SqliteDataLayer,
            reset_datalayer,
        )
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )
        from vultron.enums.roles import CVDRole
        from vultron.wire.as2.vocab.base.objects.actors import as_Service
        from vultron.wire.as2.vocab.objects.case_participant import (
            as_CaseParticipant,
        )
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        # Finder actor
        self.actor = make(as_Service, name="Finder Actor")
        actor_id = self.actor.id_
        reset_datalayer(actor_id)
        self.dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        self.dl.clear_all()
        self.dl.create(self.actor)

        # Case Actor (CASE_MANAGER)
        self.case_actor = make(as_Service, name="Case Actor")
        reset_datalayer(self.case_actor.id_)
        self.dl.create(self.case_actor)

        # Case
        self.case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            name="Test Case #624",
        )

        self.actor_participant = make(
            as_CaseParticipant,
            attributed_to=actor_id,
            context=self.case.id_,
            case_roles=[CVDRole.REPORTER],
        )
        self.case_manager_participant = make(
            as_CaseParticipant,
            attributed_to=self.case_actor.id_,
            context=self.case.id_,
            case_roles=[CVDRole.CASE_MANAGER],
        )

        self.case.actor_participant_index[actor_id] = (
            self.actor_participant.id_
        )
        self.case.actor_participant_index[self.case_actor.id_] = (
            self.case_manager_participant.id_
        )

        self.dl.create(self.case)
        self.dl.create(self.actor_participant)
        self.dl.create(self.case_manager_participant)

        self.trigger_activity = TriggerActivityAdapter(self.dl)
        yield
        try:
            self.dl.clear_all()
        finally:
            self.dl.close()
            reset_datalayer(actor_id)
            reset_datalayer(self.case_actor.id_)

    def _to_ids(
        self, activity: PersistableModel | as_TransitiveActivity
    ) -> list[str]:
        to = getattr(activity, "to", None)
        if isinstance(to, list):
            return [
                (
                    item
                    if isinstance(item, str)
                    else getattr(item, "id_", str(item))
                )
                for item in to
            ]
        if isinstance(to, str):
            return [to]
        return []

    @pytest.mark.spec("PCR-08-001")
    def test_outbox_activity_addressed_to_case_actor(self) -> None:
        """Activity queued by execute() is addressed to the Case Actor only (PCR-08-001)."""
        from vultron.core.use_cases.triggers.requests import (
            AddParticipantStatusTriggerRequest,
        )

        request = AddParticipantStatusTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            rm_state=RM.RECEIVED,
        )
        before = set(self.dl.outbox_list())
        run_in_act(
            SvcAddParticipantStatusUseCase(
                self.dl,
                request,
                trigger_activity=self.trigger_activity,
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )
        after = set(self.dl.outbox_list())
        new_ids = after - before
        assert new_ids, (
            "AddParticipantStatus must queue at least one outbox activity"
        )
        activity_id = next(iter(new_ids))
        activity = self.dl.read(activity_id)
        assert activity is not None
        to_ids = self._to_ids(activity)
        assert self.case_actor.id_ in to_ids, (
            f"PCR-08-001: activity must be addressed to CaseActor; to={to_ids!r}"
        )
        assert len(to_ids) == 1, (
            f"PCR-08-001: exactly one recipient expected, got {to_ids!r}"
        )

    def _sent_tracking_values(
        self,
        tracking_ids: list[dict[str, str]] | None,
        follows: str | None = None,
    ) -> list[str]:
        """The tracking-ID values of the status a trigger run sends."""
        return [entry.value for entry in self._send(tracking_ids, follows)[1]]

    def _send(
        self,
        tracking_ids: list[dict[str, str]] | None,
        follows: str | None = None,
    ) -> tuple[str, list]:
        """Run the trigger; return the sent status's id and tracking IDs."""
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.use_cases.triggers.requests import (
            AddParticipantStatusTriggerRequest,
        )

        request = AddParticipantStatusTriggerRequest.model_validate(
            {
                "actor_id": self.actor.id_,
                "case_id": self.case.id_,
                "rm_state": RM.RECEIVED,
                "tracking_ids": tracking_ids,
                "follows_status_id": follows,
            }
        )
        result = run_in_act(
            SvcAddParticipantStatusUseCase(
                self.dl,
                request,
                trigger_activity=self.trigger_activity,
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )
        assert result.status_id is not None
        sent = self.dl.read(result.status_id)
        assert isinstance(sent, ParticipantStatus)
        return sent.id_, list(sent.tracking_ids)

    @pytest.mark.spec("CM-35-005")
    def test_each_requested_tracking_id_list_is_the_whole_set_sent(
        self,
    ) -> None:
        """The request's list is the set the sent status holds, each in turn,
        and an empty list clears it."""
        for supplied in (
            ["ID1"],
            ["ID1", "ID2", "ID3", "ID4"],
            ["ID1", "ID3"],
            [],
        ):
            # Each sent status is copied onto the record, as the
            # CASE_MANAGER's entry would be, so the next run follows it.
            sent = self._sent_tracking_values(
                [{"value": value} for value in supplied]
            )
            assert sent == supplied
            _seed_copied_status(
                self.dl,
                self.actor_participant.id_,
                rm=RM.RECEIVED,
                tracking_ids=[{"value": value} for value in supplied],
            )

    @pytest.mark.spec("CM-35-004")
    def test_a_request_without_tracking_ids_sends_the_previous_set(
        self,
    ) -> None:
        """No list in the request keeps the set the record holds."""
        _seed_copied_status(
            self.dl,
            self.actor_participant.id_,
            rm=RM.RECEIVED,
            tracking_ids=[{"value": "SEC-1234", "tracker": "PSIRT"}],
        )

        assert self._sent_tracking_values(None) == ["SEC-1234"]

    @pytest.mark.spec("CM-35-004")
    def test_a_later_step_keeps_the_set_of_the_step_it_follows(self) -> None:
        """A step sent after another, with no list, keeps the earlier step's
        set: that step is not on the record yet (RSH-08-003)."""
        first_id, _ = self._send([{"value": "SEC-1234"}])

        assert self._sent_tracking_values(None, follows=first_id) == [
            "SEC-1234"
        ]

    @pytest.mark.spec("MSM-08-003")
    @pytest.mark.spec("CSB-15-003")
    @pytest.mark.spec("RSH-04-007")
    @pytest.mark.spec("CSB-15-011")
    @pytest.mark.spec("CSB-12-003")
    def test_notify_published_status_is_its_declared_occasion(self) -> None:
        """The status the notify-published trigger sends (CSB-15-003)
        carries the public-awareness occasion's distinguisher (#4569), and
        claims P only: no vf or d dimension rides along."""
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.use_cases.triggers.requests import (
            AddParticipantStatusTriggerRequest,
        )
        from vultron.semantic_registry import SEMANTIC_REGISTRY
        from vultron.semantic_registry._occasion import FieldValue
        from vultron.wire.as2.vocab.base.objects.activities.transitive import (
            as_TransitiveActivity,
        )

        occasion = next(
            o
            for e in SEMANTIC_REGISTRY
            for o in e.occasions
            if o.anchor == "participant-public-awareness"
        )
        distinguisher = occasion.distinguisher
        assert isinstance(distinguisher, FieldValue)

        # The request demo_notify_published builds.
        request = AddParticipantStatusTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            pxa_state=CS_pxa.Pxa,
        )
        before = set(self.dl.outbox_list())
        run_in_act(
            SvcAddParticipantStatusUseCase(
                self.dl,
                request,
                trigger_activity=self.trigger_activity,
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )
        (activity_id,) = set(self.dl.outbox_list()) - before
        activity = self.dl.read(activity_id)
        assert isinstance(activity, as_TransitiveActivity)
        status = activity.object_
        if isinstance(status, str):
            status = self.dl.read(status)
        assert isinstance(status, ParticipantStatus)
        assert distinguisher.read(status) is distinguisher.value
        assert status.vf is None
        assert status.d is None

    @pytest.mark.spec("CSB-09-001")
    @pytest.mark.xfail(
        strict=True,
        raises=_NoEmbargoProposalError,
        reason=(
            "CSB-09-001: a Vendor entering Vendor Aware with EM None does not "
            "yet begin embargo negotiation. Tracked by #7179."
        ),
    )
    def test_a_vendor_entering_vendor_aware_with_no_embargo_proposes_one(
        self,
    ) -> None:
        """A Vendor that reports Vendor Aware while the case has no embargo
        sends an embargo proposal as well as its status (CSB-09-001).

        Today only the status goes out, so the proposal assertion fails.
        """
        from vultron.core.models.case import VulnerabilityCase
        from vultron.core.use_cases.triggers.requests import (
            AddParticipantStatusTriggerRequest,
        )
        from vultron.enums.roles import CVDRole
        from vultron.wire.as2.vocab.objects.embargo_event import (
            as_EmbargoEvent,
        )

        self.dl.save(
            self.actor_participant.model_copy(
                update={"case_roles": [CVDRole.VENDOR]}
            )
        )
        case = cast(VulnerabilityCase, self.dl.read(self.case.id_))
        # Setup checks use pytest.fail, and the missing proposal raises its
        # own error: the xfail must catch only that, never a broken fixture
        # or a bare assert inside the code under test.
        if case.em_state != EM.NONE:
            pytest.fail(
                f"setup: the case must start at EM None, not {case.em_state}"
            )

        request = AddParticipantStatusTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            vf_state=CS_vf.Vf,
        )
        before = set(self.dl.outbox_list())
        run_in_act(
            SvcAddParticipantStatusUseCase(
                self.dl,
                request,
                trigger_activity=self.trigger_activity,
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

        sent = [self.dl.read(i) for i in set(self.dl.outbox_list()) - before]
        if not sent:
            pytest.fail("setup: the Vendor Aware status itself is not queued")
        objects = [getattr(activity, "object_", None) for activity in sent]
        proposals = [
            obj
            for obj in (
                self.dl.read(o) if isinstance(o, str) else o for o in objects
            )
            if isinstance(obj, as_EmbargoEvent)
        ]
        if not proposals:
            raise _NoEmbargoProposalError(
                "CSB-09-001: a Vendor entering Vendor Aware with EM None begins "
                "embargo negotiation"
            )

    @pytest.mark.spec("RSH-07-008")
    def test_notify_published_sends_the_bases_it_states(self) -> None:
        """The bases a notify-published request states ride, with their
        evidence, on the sent status's embedded case status (RSH-07-008)."""
        from test.support.public_state_evidence import supported_bases
        from vultron.core.models.embargo_termination import ThreatSignal
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.use_cases.triggers.requests import (
            AddParticipantStatusTriggerRequest,
        )
        from vultron.wire.as2.vocab.base.objects.activities.transitive import (
            as_TransitiveActivity,
        )

        bases = supported_bases(CS_pxa.Pxa)
        request = AddParticipantStatusTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            pxa_state=CS_pxa.Pxa,
            public_state_basis=bases,
        )
        before = set(self.dl.outbox_list())
        run_in_act(
            SvcAddParticipantStatusUseCase(
                self.dl,
                request,
                trigger_activity=self.trigger_activity,
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )
        (activity_id,) = set(self.dl.outbox_list()) - before
        activity = self.dl.read(activity_id)
        assert isinstance(activity, as_TransitiveActivity)
        status = activity.object_
        if isinstance(status, str):
            status = self.dl.read(status)
        assert isinstance(status, ParticipantStatus)
        assert status.case_status is not None
        (basis,) = status.case_status.public_state_basis
        assert basis.signal is ThreatSignal.P
        assert [ref.url.href for ref in basis.evidence] == [
            ref.url.href for ref in bases[0].evidence
        ]

    def test_a_basis_without_a_public_state_is_refused(self) -> None:
        """Bases ride on the embedded case status, so a request that states
        them with no ``pxa_state`` has nowhere to put them."""
        from pydantic import ValidationError

        from test.support.public_state_evidence import supported_bases
        from vultron.core.use_cases.triggers.requests import (
            AddParticipantStatusTriggerRequest,
        )

        with pytest.raises(ValidationError, match="needs a pxa_state"):
            AddParticipantStatusTriggerRequest(
                actor_id=self.actor.id_,
                case_id=self.case.id_,
                vf_state=CS_vf.VF,
                public_state_basis=supported_bases(CS_pxa.Pxa),
            )

    @pytest.mark.spec("PCR-08-001")
    @pytest.mark.parametrize(
        "reported",
        [
            pytest.param(
                CS_pxa.Pxa,
                id="P",
                marks=(
                    pytest.mark.spec("CSB-12-005"),
                    pytest.mark.spec("VP-11-003"),
                ),
            ),
            pytest.param(
                CS_pxa.pXa,
                id="X",
                marks=(
                    pytest.mark.spec("CSB-13-005"),
                    pytest.mark.spec("VP-11-003"),
                ),
            ),
            pytest.param(
                CS_pxa.pxA, id="A", marks=pytest.mark.spec("CSB-14-006")
            ),
        ],
    )
    @pytest.mark.parametrize("revising", [False, True], ids=["A", "R"])
    def test_a_threat_under_an_active_embargo_is_reported_not_ended(
        self, reported: CS_pxa, revising: bool
    ) -> None:
        """A non-manager Participant that enters P, X or A while an embargo
        is active reports the CS change to the CASE_MANAGER and sends
        nothing else: no ET, and the embargo stays in force in its store
        until the CASE_MANAGER ends it (CSB-12-005, CSB-13-005, CSB-14-006,
        EMB-03-003).  That report is how a Participant that learns of a
        public vul or exploit initiates the termination (VP-11-003)."""
        from test.support.embargo_register import activate, propose
        from test.support.future_dates import days_from_now
        from vultron.core.models.case import VulnerabilityCase
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.em import EM
        from vultron.core.use_cases.triggers.requests import (
            AddParticipantStatusTriggerRequest,
        )
        from vultron.wire.as2.vocab.base.objects.activities.transitive import (
            as_TransitiveActivity,
        )
        from vultron.wire.as2.vocab.objects.embargo_event import (
            as_EmbargoEvent,
        )

        embargo = make(
            as_EmbargoEvent, context=self.case.id_, end_time=days_from_now(30)
        )
        self.dl.create(embargo)
        case = cast(VulnerabilityCase, self.dl.read(self.case.id_))
        activate(case, embargo)
        if revising:
            revision = make(
                as_EmbargoEvent,
                context=self.case.id_,
                end_time=days_from_now(60),
            )
            self.dl.create(revision)
            propose(case, revision)
        self.dl.save(case)
        em_before = case.em_state
        assert em_before == (EM.REVISE if revising else EM.ACTIVE)

        request = AddParticipantStatusTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            pxa_state=reported,
        )
        before = set(self.dl.outbox_list())
        run_in_act(
            SvcAddParticipantStatusUseCase(
                self.dl,
                request,
                trigger_activity=self.trigger_activity,
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

        (activity_id,) = set(self.dl.outbox_list()) - before
        activity = self.dl.read(activity_id)
        assert isinstance(activity, as_TransitiveActivity)
        assert self._to_ids(activity) == [self.case_actor.id_]
        status = activity.object_
        if isinstance(status, str):
            status = self.dl.read(status)
        assert isinstance(status, ParticipantStatus)
        bit = next(letter for letter in reported.name if letter.isupper())
        assert status.case_status is not None
        assert bit in status.case_status.pxa.state.name
        after = cast(VulnerabilityCase, self.dl.read(self.case.id_))
        assert after.em_state == em_before
        assert after.active_embargo_id == embargo.id_

    @pytest.mark.spec("RSH-08-003")
    @pytest.mark.spec("RSH-08-006")
    @pytest.mark.spec("RSH-08-013")
    def test_execute_stores_status_without_appending_to_sender_record(
        self,
    ) -> None:
        """execute() stores the status and queues it, leaving the record alone.

        The CASE_MANAGER appends the status when it accepts the activity, and
        the sender's record changes only by copying that entry (RSH-08-003,
        CM-23-016).
        """
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.rm import RM
        from vultron.core.use_cases.triggers.requests import (
            AddParticipantStatusTriggerRequest,
        )

        request = AddParticipantStatusTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            rm_state=RM.RECEIVED,
        )
        before = _status_snapshot(self.dl, self.actor_participant.id_)
        outbox_before = set(self.dl.outbox_list())
        result = run_in_act(
            SvcAddParticipantStatusUseCase(
                self.dl,
                request,
                trigger_activity=self.trigger_activity,
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

        status_id = result.status_id
        assert status_id is not None, "execute() must return a status_id"

        stored = self.dl.read(status_id)
        assert isinstance(stored, ParticipantStatus)
        assert stored.rm.state == RM.RECEIVED

        (activity_id,) = set(self.dl.outbox_list()) - outbox_before
        activity = self.dl.read(activity_id)
        assert activity is not None
        carried = getattr(activity, "object_", None)
        assert getattr(carried, "id_", carried) == status_id

        assert _status_snapshot(
            self.dl, self.actor_participant.id_
        ) == _one_more_stored(before), (
            "the sender's record must change only by copying the "
            "CASE_MANAGER's entry (RSH-08-003)"
        )

    @pytest.mark.spec("RSH-08-006")
    @pytest.mark.spec("RSH-08-012")
    def test_a_followed_status_of_another_actor_is_refused(self) -> None:
        """``follows_status_id`` naming another actor's status sends nothing.

        The step is validated as the one after the followed status only when
        that status is the sender's own, in the same case; another actor's
        status is refused before anything is stored or sent.
        """
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.rm import RM
        from vultron.core.use_cases.triggers.requests import (
            AddParticipantStatusTriggerRequest,
        )
        from vultron.errors import VultronValidationError

        foreign = make(
            ParticipantStatus,
            context=self.case.id_,
            attributed_to=self.case_actor.id_,
            rm=RmDimension(state=RM.RECEIVED),
        )
        self.dl.create(foreign)
        request = AddParticipantStatusTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            rm_state=RM.RECEIVED,
            follows_status_id=foreign.id_,
        )
        before = _status_snapshot(self.dl, self.actor_participant.id_)
        outbox_before = set(self.dl.outbox_list())

        with pytest.raises(VultronValidationError):
            run_in_act(
                SvcAddParticipantStatusUseCase(
                    self.dl,
                    request,
                    trigger_activity=self.trigger_activity,
                    clock=SystemClock(),
                    **use_case_ports(self.dl),
                )
            )

        assert set(self.dl.outbox_list()) == outbox_before
        assert _status_snapshot(self.dl, self.actor_participant.id_) == before

    @pytest.mark.spec("CM-23-016")
    def test_resolve_current_state_returns_emitted_rm_once_copied(
        self,
    ) -> None:
        """The sender's record reads the emitted status once it is copied.

        The M6 bug (#624): a sender whose record never gains its emitted
        status reports RM.START on the next call, which the vendor rejects
        as a backwards transition.  The record gains it by copying the
        CASE_MANAGER's entry (CM-23-016), not by the trigger's own write
        (RSH-08-003), so until that copy lands the record still reads START.
        """
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.rm import RM
        from vultron.core.use_cases.triggers.requests import (
            AddParticipantStatusTriggerRequest,
        )

        request = AddParticipantStatusTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            rm_state=RM.RECEIVED,
        )
        use_case = SvcAddParticipantStatusUseCase(
            self.dl,
            request,
            trigger_activity=self.trigger_activity,
            clock=SystemClock(),
            **use_case_ports(self.dl),
        )
        result = run_in_act(use_case)

        rm, *_ = resolve_participant_state_from_dl(
            self.dl, self.actor_participant.id_
        )
        assert rm == RM.START, (
            "the trigger's own write must not move the record"
        )

        # The replica copies the CASE_MANAGER's entry for the emitted status.
        assert result.status_id is not None
        stored = self.dl.read(result.status_id)
        participant = self.dl.read(self.actor_participant.id_)
        assert isinstance(stored, ParticipantStatus)
        assert isinstance(participant, CaseParticipant)
        participant.participant_statuses.append(stored)
        self.dl.save(participant)

        rm, *_ = resolve_participant_state_from_dl(
            self.dl, self.actor_participant.id_
        )
        assert rm == RM.RECEIVED, (
            f"After execute() with rm_state=RM.RECEIVED, "
            f"the sender's record must read RM.RECEIVED; "
            f"got {rm!r} once the entry is copied (#624)"
        )


# ---------------------------------------------------------------------------
# CreateParticipantStatusNode — BT node unit tests (BT-15-001)
# ---------------------------------------------------------------------------


class TestCreateParticipantStatusNode:
    """CreateParticipantStatusNode creates a status snapshot inside the BT.

    These tests verify the BT node that was extracted from the inline
    as_ParticipantStatus creation in SvcAddParticipantStatusUseCase.execute()
    as part of the BT-15-001 remediation (issue #850).
    """

    @pytest.fixture(autouse=True)
    def setup(self) -> Iterator[None]:
        import py_trees

        from vultron.adapters.driven.datalayer_sqlite import (
            SqliteDataLayer,
            reset_datalayer,
        )
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )
        from vultron.core.behaviors.bridge import BTBridge
        from vultron.enums.roles import CVDRole
        from vultron.wire.as2.vocab.base.objects.actors import as_Service
        from vultron.wire.as2.vocab.objects.case_participant import (
            as_CaseParticipant,
        )
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        py_trees.blackboard.Blackboard.enable_activity_stream()

        self.actor = make(as_Service, name="Reporter")
        actor_id = self.actor.id_
        reset_datalayer(actor_id)
        self.dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        self.dl.clear_all()
        self.dl.create(self.actor)

        self.case_actor = make(as_Service, name="Case Actor")
        reset_datalayer(self.case_actor.id_)
        self.dl.create(self.case_actor)

        self.case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            name="Test Case BT-15-001",
        )

        self.actor_participant = make(
            as_CaseParticipant,
            attributed_to=actor_id,
            context=self.case.id_,
            case_roles=[CVDRole.VENDOR],
        )
        self.case_manager_participant = make(
            as_CaseParticipant,
            attributed_to=self.case_actor.id_,
            context=self.case.id_,
            case_roles=[CVDRole.CASE_MANAGER],
        )

        self.case.actor_participant_index[actor_id] = (
            self.actor_participant.id_
        )
        self.case.actor_participant_index[self.case_actor.id_] = (
            self.case_manager_participant.id_
        )

        self.dl.create(self.case)
        self.dl.create(self.actor_participant)
        self.dl.create(self.case_manager_participant)

        self.bridge = BTBridge(
            datalayer=self.dl,
            trigger_activity=TriggerActivityAdapter(self.dl),
        )

        yield

        try:
            self.dl.clear_all()
        finally:
            self.dl.close()
            reset_datalayer(actor_id)
            reset_datalayer(self.case_actor.id_)

    def _run_node(
        self, **kwargs: Any
    ) -> tuple[BTExecutionResult, dict[Any, Any]]:
        """Build and execute a tree containing only CreateParticipantStatusNode."""
        from vultron.core.behaviors.case.nodes.participant import (
            CreateParticipantStatusNode,
        )

        result_out: dict = {}
        node = CreateParticipantStatusNode(
            actor_id=self.actor.id_,
            result_out=result_out,
            **kwargs,
        )
        bt_result = run_tree(
            self.bridge, node, actor_id=self.actor.id_, case_id=self.case.id_
        )
        return bt_result, result_out

    def _seed_participant_vf_state(self, vf_target: CS_vf) -> None:
        """Directly persist a ParticipantStatus to advance the actor to vf_target."""
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.models.participant_status import ParticipantStatus

        seed = make(
            ParticipantStatus,
            context=self.case.id_,
            attributed_to=self.actor.id_,
            rm=RmDimension(state=RM.START),
            vf=VfDimension(state=vf_target),
        )
        self.dl.create(seed)
        participant = self.dl.read(self.actor_participant.id_)
        if isinstance(participant, CaseParticipant):
            participant.add_participant_status(seed)
            self.dl.save(participant)

    def _seed_participant_pxa_state(self, pxa_target: CS_pxa) -> None:
        """Directly persist a ParticipantStatus with an embedded CaseStatus."""
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.models.case_status import (
            CaseStatus as CoreCaseStatus,
        )
        from vultron.core.models.dimensions import EmDimension, PxaDimension
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.em import EM as _EM

        case_status = make(
            CoreCaseStatus,
            context=self.case.id_,
            attributed_to=self.actor.id_,
            em=EmDimension(state=_EM.NONE),
            pxa=PxaDimension(state=pxa_target),
        )
        seed = make(
            ParticipantStatus,
            context=self.case.id_,
            attributed_to=self.actor.id_,
            rm=RmDimension(state=RM.START),
            case_status=case_status,
        )
        self.dl.create(seed)
        participant = self.dl.read(self.actor_participant.id_)
        if isinstance(participant, CaseParticipant):
            participant.add_participant_status(seed)
            self.dl.save(participant)

    def test_node_succeeds_and_populates_result_out(self) -> None:
        """CreateParticipantStatusNode returns SUCCESS and sets result_out keys."""
        from py_trees.common import Status

        bt_result, result_out = self._run_node(
            rm_state=None, vf_state=None, d_state=None, pxa_state=None
        )

        assert bt_result.status == Status.SUCCESS
        assert "status_id" in result_out
        assert isinstance(result_out["status_id"], str)
        assert "participant_id" in result_out
        assert result_out["participant_id"] == self.actor_participant.id_

    def test_node_persists_status_with_explicit_rm_state(self) -> None:
        """CreateParticipantStatusNode persists ParticipantStatus with given RM.

        ``RM.RECEIVED`` is the only legal step from the participant's baseline
        ``RM.START``: since #3050 the write node validates the RM rung too, so
        an ``RM.ACCEPTED`` jump here would be refused rather than persisted.
        """
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.rm import RM

        bt_result, result_out = self._run_node(
            rm_state=RM.RECEIVED, vf_state=None, d_state=None, pxa_state=None
        )

        assert bt_result.status == Status.SUCCESS, bt_result.feedback_message
        status_id = result_out.get("status_id")
        assert isinstance(status_id, str), "result_out must contain status_id"
        stored = self.dl.read(status_id)
        assert isinstance(stored, ParticipantStatus)
        assert stored.rm.state == RM.RECEIVED

    def test_node_appends_status_to_participant(self) -> None:
        """CreateParticipantStatusNode appends the status to participant_statuses."""
        from vultron.core.states.rm import RM

        _, result_out = self._run_node(
            rm_state=RM.RECEIVED, vf_state=None, d_state=None, pxa_state=None
        )

        status_id = result_out.get("status_id")
        participant = self.dl.read(self.actor_participant.id_)
        statuses = getattr(participant, "participant_statuses", [])
        status_ids = [getattr(s, "id_", s) for s in statuses]
        assert status_id in status_ids, (
            f"CreateParticipantStatusNode must append status '{status_id}'"
            f" to participant_statuses. Got: {status_ids}"
        )

    def test_node_fails_when_actor_not_in_case(self) -> None:
        """CreateParticipantStatusNode returns FAILURE for unknown actor."""
        from py_trees.common import Status

        from vultron.core.behaviors.case.nodes.participant import (
            CreateParticipantStatusNode,
        )

        result_out: dict = {}
        node = CreateParticipantStatusNode(
            actor_id="https://example.org/unknown-actor",
            rm_state=None,
            vf_state=None,
            d_state=None,
            pxa_state=None,
            result_out=result_out,
        )
        bt_result = run_tree(
            self.bridge, node, actor_id=self.actor.id_, case_id=self.case.id_
        )

        assert bt_result.status == Status.FAILURE
        assert "status_id" not in result_out

    def test_node_uses_current_state_when_rm_none(self) -> None:
        """CreateParticipantStatusNode uses existing RM state when rm_state=None."""
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.rm import RM

        _, result_out = self._run_node(
            rm_state=None, vf_state=None, d_state=None, pxa_state=None
        )

        status_id = result_out.get("status_id")
        assert isinstance(status_id, str), "result_out must contain status_id"
        stored = self.dl.read(status_id)
        assert isinstance(stored, ParticipantStatus)
        # No prior statuses → defaults to RM.START
        assert stored.rm.state == RM.START

    def _latest_tracking_values(self, result_out: dict) -> list[str]:
        """The tracking-ID values of the status *result_out* names."""
        from vultron.core.models.participant_status import ParticipantStatus

        stored = self.dl.read(result_out["status_id"])
        assert isinstance(stored, ParticipantStatus)
        return [entry.value for entry in stored.tracking_ids]

    @pytest.mark.spec("CM-35-004")
    def test_a_status_written_without_tracking_ids_keeps_the_previous_set(
        self,
    ) -> None:
        """A status sent for an RM move keeps the participant's tracking IDs."""
        _seed_copied_status(
            self.dl,
            self.actor_participant.id_,
            tracking_ids=[{"value": "SEC-1234", "tracker": "PSIRT"}],
        )

        _, result_out = self._run_node(
            rm_state=RM.RECEIVED, vf_state=None, d_state=None, pxa_state=None
        )

        assert self._latest_tracking_values(result_out) == ["SEC-1234"]

    @pytest.mark.spec("CM-35-005")
    def test_a_supplied_tracking_id_list_replaces_the_set(self) -> None:
        """Each supplied list is the whole set, and an empty list clears it."""
        for supplied in (
            ["ID1"],
            ["ID1", "ID2", "ID3", "ID4"],
            ["ID1", "ID3"],
            [],
        ):
            _, result_out = self._run_node(
                rm_state=None,
                vf_state=None,
                d_state=None,
                pxa_state=None,
                tracking_ids=[{"value": value} for value in supplied],
            )

            assert self._latest_tracking_values(result_out) == supplied

    def _cs_narrative_records(
        self, caplog: pytest.LogCaptureFixture
    ) -> list[LogRecord]:
        """Return INFO-level CS narrative records emitted during the run."""
        import logging

        return [
            r
            for r in caplog.records
            if " CS: " in r.getMessage() and r.levelno == logging.INFO
        ]

    def test_vf_transition_logged_at_info(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A VF advance emits the SL-04-006 CS narrative line at INFO."""
        import logging

        self._seed_participant_vf_state(CS_vf.vf)
        with caplog.at_level(logging.INFO):
            self._run_node(
                rm_state=None, vf_state=CS_vf.Vf, d_state=None, pxa_state=None
            )

        records = self._cs_narrative_records(caplog)
        assert records, "Expected a CS narrative line at INFO for VF advance"
        message = records[0].getMessage()
        assert f"Actor '{self.actor.id_}' CS: vf → Vf" in message
        assert "(vendor aware)" in message
        assert f"for case '{self.case.id_}'" in message

    def test_pxa_transition_logged_at_info(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A PXA advance emits the SL-04-006 CS narrative line at INFO."""
        import logging

        from vultron.core.states.cs import CS_pxa

        with caplog.at_level(logging.INFO):
            self._run_node(
                rm_state=None,
                vf_state=None,
                d_state=None,
                pxa_state=CS_pxa.Pxa,
            )

        records = self._cs_narrative_records(caplog)
        assert records, "Expected a CS narrative line at INFO for PXA advance"
        # vP promotion may fire a VF narrative first; search all records for PXA
        pxa_records = [r for r in records if "pxa → Pxa" in r.getMessage()]
        assert pxa_records, (
            "Expected CS narrative containing 'pxa → Pxa'; got: "
            + str([r.getMessage() for r in records])
        )
        message = pxa_records[0].getMessage()
        assert f"Actor '{self.actor.id_}' CS: pxa → Pxa" in message
        assert "(publicly known)" in message

    def test_no_cs_line_when_no_cs_dimension_changes(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """An RM-only snapshot emits no CS narrative line (SL-04-007)."""
        import logging

        from vultron.core.states.rm import RM

        with caplog.at_level(logging.INFO):
            bt_result, _ = self._run_node(
                rm_state=RM.RECEIVED,
                vf_state=None,
                d_state=None,
                pxa_state=None,
            )

        # Assert the write actually happened: a refused write emits no CS line
        # either, which would make this test pass vacuously.
        assert bt_result.status == Status.SUCCESS, bt_result.feedback_message
        assert not self._cs_narrative_records(caplog)

    def test_no_cs_line_when_vf_state_unchanged(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Re-asserting the current VF state is not a transition."""
        import logging

        self._seed_participant_vf_state(CS_vf.vf)
        with caplog.at_level(logging.INFO):
            self._run_node(
                rm_state=None,
                vf_state=CS_vf.vf,
                d_state=None,
                pxa_state=None,
            )

        assert not self._cs_narrative_records(caplog)

    def test_created_participantstatus_line_is_debug(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The "Created ParticipantStatus" bookkeeping line is DEBUG."""
        import logging

        with caplog.at_level(logging.DEBUG):
            self._run_node(
                rm_state=None, vf_state=None, d_state=None, pxa_state=None
            )

        created = [
            r
            for r in caplog.records
            if "Created ParticipantStatus" in r.getMessage()
        ]
        assert created, "Expected the ParticipantStatus creation line"
        assert all(r.levelno == logging.DEBUG for r in created)

    def test_repeat_pxa_write_emits_no_second_cs_line(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The same public-disclosure milestone is not re-logged.

        The before-state must come from the participant's own latest
        ``case_status.pxa``: this node never appends to ``case.case_statuses``,
        so reading ``case.current_status`` reported a stale ``pxa`` and made
        every repeat write look like a fresh disclosure event.
        """
        import logging

        from vultron.core.states.cs import CS_pxa

        self._run_node(
            rm_state=None, vf_state=None, d_state=None, pxa_state=CS_pxa.Pxa
        )

        caplog.clear()
        with caplog.at_level(logging.INFO):
            self._run_node(
                rm_state=None,
                vf_state=None,
                d_state=None,
                pxa_state=CS_pxa.Pxa,
            )

        assert not self._cs_narrative_records(caplog), (
            "A repeat PXA write is a no-op and must not re-announce the"
            " public-disclosure milestone"
        )

    def _rm_narrative_records(
        self, caplog: pytest.LogCaptureFixture
    ) -> list[LogRecord]:
        import logging

        return [
            r
            for r in caplog.records
            if " RM: " in r.getMessage() and r.levelno == logging.INFO
        ]

    def test_rm_transition_logged_at_info(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """AC-12: this node is a second per-participant RM write path.

        ``update_participant_rm_state()`` is not the only RM writer — this node
        appends a ``ParticipantStatus`` with an explicit ``rm_state`` directly
        (used by e.g. the leave-case RM → CLOSED nodes), so it must emit the
        narrative RM line itself.
        """
        import logging

        from vultron.core.states.rm import RM

        with caplog.at_level(logging.INFO):
            self._run_node(
                rm_state=RM.RECEIVED,
                vf_state=None,
                d_state=None,
                pxa_state=None,
            )

        records = self._rm_narrative_records(caplog)
        assert records, "Expected a narrative RM line at INFO"
        message = records[0].getMessage()
        assert f"Actor '{self.actor.id_}' RM: START → RECEIVED" in message
        assert f"for case '{self.case.id_}'" in message

    def test_no_rm_line_when_rm_state_unchanged(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Re-asserting the current RM state is not a transition."""
        import logging

        from vultron.core.states.rm import RM

        with caplog.at_level(logging.INFO):
            self._run_node(
                rm_state=RM.START,
                vf_state=None,
                d_state=None,
                pxa_state=None,
            )

        assert not self._rm_narrative_records(caplog)

    def test_no_rm_line_when_rm_state_not_requested(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A CS-only snapshot emits no RM narrative line."""
        import logging

        self._seed_participant_vf_state(CS_vf.vf)
        with caplog.at_level(logging.INFO):
            self._run_node(
                rm_state=None,
                vf_state=CS_vf.Vf,
                d_state=None,
                pxa_state=None,
            )

        assert not self._rm_narrative_records(caplog)

    # ------------------------------------------------------------------
    # AC-4: write-boundary validation (CSB-16-001) — these tests call
    # _run_node() directly, bypassing ValidateTriggerTransitionsNode
    # ------------------------------------------------------------------

    @pytest.mark.spec("CSB-16-003")
    @pytest.mark.spec("CSB-16-006")
    def test_invalid_vf_jump_blocked_at_write_node(self) -> None:
        """CSB-16-003: illegal multi-step VF jump is rejected at the write boundary.

        vf → VF skips Vf; CreateParticipantStatusNode must return FAILURE
        without writing, independent of upstream guard coverage (AC-4).
        """
        from py_trees.common import Status

        # Seed current_vf=CS_vf.vf so the precondition check has something to
        # validate against.
        self._seed_participant_vf_state(CS_vf.vf)

        bt_result, result_out = self._run_node(
            rm_state=None, vf_state=CS_vf.VF, d_state=None, pxa_state=None
        )

        assert bt_result.status == Status.FAILURE
        assert "status_id" not in result_out

    @pytest.mark.spec("CSB-16-003")
    def test_same_state_vf_write_allowed_at_write_node(self) -> None:
        """CSB-16-003: same-state VF write (no actual transition) is allowed.

        Uses CS_vf.Vf because VENDOR participants cannot hold CS_vf.vf
        (Vendor-implies-V, PRM-06-002, ADR-0121).
        """
        from py_trees.common import Status

        self._seed_participant_vf_state(CS_vf.Vf)

        bt_result, result_out = self._run_node(
            rm_state=None, vf_state=CS_vf.Vf, d_state=None, pxa_state=None
        )

        assert bt_result.status == Status.SUCCESS
        assert "status_id" in result_out

    def test_vendor_aware_vf_requires_vendor_role_at_write_node(self) -> None:
        """ADR-0075 / #2862: Vf target is blocked when the actor has no VENDOR role.

        The adjacent transition vf → Vf is structurally valid; the node must
        still refuse it when the actor lacks VENDOR role.  This tests the
        write-boundary defense-in-depth check the write node performs through
        participant_transition_violations() (BTND-10-003), bypassing
        ValidateTriggerTransitionsNode.
        """
        from py_trees.common import Status

        from vultron.core.models.case_participant import CaseParticipant
        from vultron.enums.roles import CVDRole

        # Temporarily set actor to non-VENDOR so the role guard fires.
        participant = self.dl.read(self.actor_participant.id_)
        assert isinstance(participant, CaseParticipant)
        participant.case_roles = [CVDRole.REPORTER]
        self.dl.save(participant)

        bt_result, result_out = self._run_node(
            rm_state=None, vf_state=CS_vf.Vf, d_state=None, pxa_state=None
        )

        assert bt_result.status == Status.FAILURE
        assert "status_id" not in result_out
        assert "ADR-0075" in bt_result.feedback_message

    @pytest.mark.spec("CSB-15-006")
    @pytest.mark.spec("CSB-15-002")
    @pytest.mark.spec("CSB-15-009")
    def test_deploy_requires_deployer_role_at_write_node(self) -> None:
        """CSB-15-002: D target is blocked when the actor has no DEPLOYER role.

        The actor holds VENDOR but not DEPLOYER; attempting d → D must be
        refused by the write-boundary defense-in-depth in _check_d_precondition.
        """
        from py_trees.common import Status

        bt_result, result_out = self._run_node(
            rm_state=None, vf_state=None, d_state=CS_d.D, pxa_state=None
        )

        assert bt_result.status == Status.FAILURE
        assert "status_id" not in result_out
        assert "CSB-15-002" in bt_result.feedback_message

    @pytest.mark.spec("CSB-15-006")
    def test_d_not_deployed_requires_deployer_role_at_write_node(self) -> None:
        """#2963: d=d (not deployed) target is blocked when the actor has no DEPLOYER role.

        The bug: `if self._d_state == CS_d.D:` only guards the deployed state.
        A non-DEPLOYER actor asserting d=d (the initial d-unset state) bypasses
        the role guard.  The fix changes the condition to `if self._d_state is not None:`
        so any D-dimension write requires DEPLOYER role.
        """
        from py_trees.common import Status

        bt_result, result_out = self._run_node(
            rm_state=None, vf_state=None, d_state=CS_d.d, pxa_state=None
        )

        assert bt_result.status == Status.FAILURE
        assert "status_id" not in result_out
        assert "CSB-15-002" in bt_result.feedback_message

    # ------------------------------------------------------------------
    # AC-1: ephemeral-state promotion at write boundary (SM-09-003)
    # ------------------------------------------------------------------

    @pytest.mark.spec("CSB-13-006")
    @pytest.mark.spec("CSB-17-002")
    def test_ephemeral_pxa_pXa_promoted_before_write(self) -> None:
        """AC-1 / SM-09-003: pXa is promoted to PXa before writing, so the
        stored status sets P and X together (CSB-13-006)."""
        from py_trees.common import Status

        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.cs import CS_pxa

        bt_result, result_out = self._run_node(
            rm_state=None, vf_state=None, d_state=None, pxa_state=CS_pxa.pXa
        )

        assert bt_result.status == Status.SUCCESS
        stored = self.dl.read(result_out["status_id"])
        assert isinstance(stored, ParticipantStatus)
        assert stored.case_status is not None
        assert stored.case_status.pxa.state is CS_pxa.PXa

    def test_ephemeral_pxa_pXA_promoted_before_write(self) -> None:
        """AC-1 / SM-09-003: pXA is promoted to PXA before writing.

        pXA is reachable from pxA via the X event.  The test seeds pxA as the
        prior PXA state so the per-dimension precondition passes, then verifies
        the ephemeral pXA is promoted to PXA at the write boundary.
        """
        from py_trees.common import Status

        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.cs import CS_pxa

        # pxA (attacks observed) is a valid non-ephemeral prior state.
        # From pxA, X fires → pXA (exploit public, attacks, but public unaware).
        self._seed_participant_pxa_state(CS_pxa.pxA)

        bt_result, result_out = self._run_node(
            rm_state=None, vf_state=None, d_state=None, pxa_state=CS_pxa.pXA
        )

        assert bt_result.status == Status.SUCCESS
        stored = self.dl.read(result_out["status_id"])
        assert isinstance(stored, ParticipantStatus)
        assert stored.case_status is not None
        assert stored.case_status.pxa.state is CS_pxa.PXA

    @pytest.mark.spec("CSB-17-002")
    def test_ephemeral_vP_promotes_vf_when_writing_pxa(self) -> None:
        """AC-1 / SM-09-003: vP compound state forces VF promotion to Vf.

        When writing PXA=Pxa (P fires) while VF is still vf, the resulting
        vP compound state is ephemeral (vendor unaware, public aware).
        The write boundary must auto-promote VF to Vf before persisting.
        """
        from py_trees.common import Status

        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.cs import CS_pxa, CS_vf

        self._seed_participant_vf_state(CS_vf.vf)

        bt_result, result_out = self._run_node(
            rm_state=None, vf_state=None, d_state=None, pxa_state=CS_pxa.Pxa
        )

        assert bt_result.status == Status.SUCCESS
        stored = self.dl.read(result_out["status_id"])
        assert isinstance(stored, ParticipantStatus)
        assert stored.vf is not None
        assert stored.vf.state is CS_vf.Vf
        assert stored.case_status is not None
        assert stored.case_status.pxa.state is CS_pxa.Pxa

    # ------------------------------------------------------------------
    # AC-3: compound CS transition validation at write boundary (SM-09-002)
    # ------------------------------------------------------------------

    def test_compound_transition_rejected_when_two_dims_change(self) -> None:
        """AC-3 / SM-09-002: simultaneous VF+PXA change is rejected.

        A single CS event changes exactly one of the six dimensions.
        Attempting to advance both VF (vf→Vf) and PXA (pxa→Pxa) in one
        write must be refused at the persistence boundary.
        """
        from py_trees.common import Status

        from vultron.core.states.cs import CS_pxa, CS_vf

        self._seed_participant_vf_state(CS_vf.vf)

        bt_result, result_out = self._run_node(
            rm_state=None,
            vf_state=CS_vf.Vf,
            d_state=None,
            pxa_state=CS_pxa.Pxa,
        )

        assert bt_result.status == Status.FAILURE
        assert "status_id" not in result_out

    def test_single_vf_step_passes_compound_check(self) -> None:
        """AC-3 / SM-09-002: a valid single-dimension VF advance is accepted."""
        from py_trees.common import Status

        from vultron.core.states.cs import CS_vf

        self._seed_participant_vf_state(CS_vf.vf)

        bt_result, result_out = self._run_node(
            rm_state=None, vf_state=CS_vf.Vf, d_state=None, pxa_state=None
        )

        assert bt_result.status == Status.SUCCESS
        assert "status_id" in result_out

    def test_validate_transitions_reports_all_dimension_errors(self) -> None:
        """#2112: the write node collects all dimension failures.

        When VF and D are simultaneously invalid (actor lacks both VENDOR and
        DEPLOYER roles), both error messages must appear in feedback_message.
        Regression test for the first-error-only bug.
        """
        from py_trees.common import Status

        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.states.cs import CS_d, CS_vf
        from vultron.enums.roles import CVDRole

        # Actor has neither VENDOR nor DEPLOYER role → both role guards fire.
        participant = self.dl.read(self.actor_participant.id_)
        assert isinstance(participant, CaseParticipant)
        participant.case_roles = [CVDRole.REPORTER]
        self.dl.save(participant)

        bt_result, result_out = self._run_node(
            rm_state=None,
            vf_state=CS_vf.Vf,  # requires VENDOR (ADR-0075)
            d_state=CS_d.D,  # requires DEPLOYER (CSB-15-002)
            pxa_state=None,
        )

        assert bt_result.status == Status.FAILURE
        assert "status_id" not in result_out
        assert "ADR-0075" in bt_result.feedback_message, (
            f"Expected VF role error (ADR-0075) in feedback_message;"
            f" got: {bt_result.feedback_message!r}"
        )
        assert "CSB-15-002" in bt_result.feedback_message, (
            f"Expected D role error (CSB-15-002) in feedback_message;"
            f" got: {bt_result.feedback_message!r}"
        )

    # ------------------------------------------------------------------
    # #3050 AC-3: the write node does not assume the guard ran (BTND-10-003)
    # ------------------------------------------------------------------

    @pytest.mark.spec("BTND-10-010")
    @pytest.mark.spec("BTND-10-007")
    def test_write_node_validates_without_the_trigger_guard(self) -> None:
        """AC-3: constructed directly, the write node still refuses and reports.

        Production call sites reach this node without passing through
        ``ValidateTriggerTransitionsNode`` (``develop_fix.py``,
        ``deploy_fix.py``, and the Leave closure writer
        ``participant/rm_closure.py``), so for those its check is the only
        validation.  ``_run_node()`` builds the
        node alone, reproducing that shape.
        """
        bt_result, result_out = self._run_node(
            rm_state=RM.CLOSED,  # START → CLOSED skips the RM ladder
            vf_state=None,
            d_state=None,
            pxa_state=CS_pxa.PXA,  # pxa → PXA is not an adjacent step
        )

        assert bt_result.status == Status.FAILURE
        assert "status_id" not in result_out, "nothing may be persisted"
        assert "Invalid RM transition" in bt_result.feedback_message
        assert "Invalid PXA transition" in bt_result.feedback_message

    def test_write_node_publishes_structured_violations_to_result_out(
        self,
    ) -> None:
        """AC-4/AC-6: the aggregate error is data, not just a message string."""
        bt_result, result_out = self._run_node(
            rm_state=RM.CLOSED,
            vf_state=None,
            d_state=None,
            pxa_state=CS_pxa.PXA,
        )

        assert bt_result.status == Status.FAILURE
        error = result_out.get("error")
        assert isinstance(error, VultronValidationError)

        roots = [v for v in error.violations if v.classification == "root"]
        assert [v.dimensions for v in roots] == [("rm",), ("pxa",)], (
            "both independently-broken dimensions must arrive as structured"
            f" root violations: {[v.message for v in error.violations]}"
        )

    def test_force_rm_state_exempts_only_the_rm_rule(self) -> None:
        """The ``force_rm_state`` override advances RM past the ladder.

        Closure no longer uses it (RMB-14-005, ADR-0114); the bootstrap write
        in ``proposal_reporter.py`` is its only user.  The point of the test is
        that the exemption is narrow — every other rule still applies.
        """
        from vultron.core.behaviors.case.nodes.participant import (
            CreateParticipantStatusNode,
        )

        result_out: dict = {}
        node = CreateParticipantStatusNode(
            actor_id=self.actor.id_,
            rm_state=RM.CLOSED,  # START → CLOSED, illegal but exempted
            vf_state=None,
            d_state=None,
            pxa_state=CS_pxa.PXA,  # still an illegal PXA step
            result_out=result_out,
            force_rm_state=True,
        )
        bt_result = run_tree(
            self.bridge, node, actor_id=self.actor.id_, case_id=self.case.id_
        )

        assert bt_result.status == Status.FAILURE
        assert "Invalid RM transition" not in bt_result.feedback_message
        assert "Invalid PXA transition" in bt_result.feedback_message, (
            "force_rm_state exempts the RM rule only; it is not a validation"
            f" bypass. Got: {bt_result.feedback_message!r}"
        )

    def test_force_rm_state_permits_the_closure_stamp(self) -> None:
        """The exempted write itself succeeds.

        Closure no longer uses the override (RMB-14-005); the bootstrap writes
        still do, so the exemption's own behaviour stays pinned.
        """
        from vultron.core.behaviors.case.nodes.participant import (
            CreateParticipantStatusNode,
        )
        from vultron.core.models.participant_status import ParticipantStatus

        result_out: dict = {}
        node = CreateParticipantStatusNode(
            actor_id=self.actor.id_,
            rm_state=RM.CLOSED,
            vf_state=None,
            d_state=None,
            pxa_state=None,
            result_out=result_out,
            force_rm_state=True,
        )
        bt_result = run_tree(
            self.bridge, node, actor_id=self.actor.id_, case_id=self.case.id_
        )

        assert bt_result.status == Status.SUCCESS, bt_result.feedback_message
        stored = self.dl.read(result_out["status_id"])
        assert isinstance(stored, ParticipantStatus)
        assert stored.rm.state == RM.CLOSED


# ---------------------------------------------------------------------------
# ValidateTriggerTransitionsNode — AC-1 through AC-6 (issues #2081, #1903)
# ---------------------------------------------------------------------------


class TestValidateTriggerTransitions:
    """Trigger-path transition guard: fail-closed for invalid state jumps.

    AC-1: Invalid VF jump → VultronValidationError, no record persisted.
    AC-2: Invalid RM transition → VultronValidationError, no record persisted.
    AC-3: Backward PXA → VultronValidationError, no record persisted.
    AC-4: Same-state write → SUCCESS, record persisted; a restated
    RM.CLOSED is the exception, refused as terminal (CM-04-007).
    AC-5: None target → SUCCESS, record persisted.
    AC-6: Trigger path (end-to-end through use case) rejects invalid VF jump.

    Per BTND-10-001, SDO-02-004, CSB-16-001, CSB-16-002.
    Closes #2081, #1903.
    """

    @pytest.fixture(autouse=True)
    def setup(self) -> Iterator[None]:
        from vultron.adapters.driven.datalayer_sqlite import (
            SqliteDataLayer,
            reset_datalayer,
        )
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )
        from vultron.enums.roles import CVDRole
        from vultron.wire.as2.vocab.base.objects.actors import as_Service
        from vultron.wire.as2.vocab.objects.case_participant import (
            as_CaseParticipant,
        )
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        self.actor = make(as_Service, name="Vendor")
        actor_id = self.actor.id_
        reset_datalayer(actor_id)
        self.dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        self.dl.clear_all()
        self.dl.create(self.actor)

        self.case_actor = make(as_Service, name="Case Actor")
        reset_datalayer(self.case_actor.id_)
        self.dl.create(self.case_actor)

        self.case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            name="Test Case AC-1..6",
        )
        self.actor_participant = make(
            as_CaseParticipant,
            attributed_to=actor_id,
            context=self.case.id_,
            case_roles=[CVDRole.VENDOR],
        )
        self.case_manager_participant = make(
            as_CaseParticipant,
            attributed_to=self.case_actor.id_,
            context=self.case.id_,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        self.case.actor_participant_index[actor_id] = (
            self.actor_participant.id_
        )
        self.case.actor_participant_index[self.case_actor.id_] = (
            self.case_manager_participant.id_
        )
        self.dl.create(self.case)
        self.dl.create(self.actor_participant)
        self.dl.create(self.case_manager_participant)
        self.trigger_activity = TriggerActivityAdapter(self.dl)
        yield
        try:
            self.dl.clear_all()
        finally:
            self.dl.close()
            reset_datalayer(actor_id)
            reset_datalayer(self.case_actor.id_)

    def _execute(
        self,
        rm_state: RM | None = None,
        vf_state: CS_vf | None = None,
        d_state: CS_d | None = None,
        pxa_state: CS_pxa | None = None,
    ) -> StatusResult:
        from vultron.core.use_cases.triggers.requests import (
            AddParticipantStatusTriggerRequest,
        )

        request = AddParticipantStatusTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            rm_state=rm_state,
            vf_state=vf_state,
            d_state=d_state,
            pxa_state=pxa_state,
        )
        return run_in_act(
            SvcAddParticipantStatusUseCase(
                self.dl,
                request,
                trigger_activity=self.trigger_activity,
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

    def _status_snapshot(self) -> _StatusSnapshot:
        return _status_snapshot(self.dl, self.actor_participant.id_)

    def _seed(self, **dimensions: Any) -> None:
        _seed_copied_status(self.dl, self.actor_participant.id_, **dimensions)

    @pytest.mark.spec("CM-04-005")
    @pytest.mark.spec("CSB-16-001")
    @pytest.mark.spec("CSB-16-003")
    @pytest.mark.spec("CSB-16-005")
    @pytest.mark.spec("CSB-16-006")
    def test_ac1_invalid_vf_jump_raises_and_persists_nothing(self) -> None:
        """AC-1: vf → VF (skips Vf) raises VultronValidationError; no record written.

        The record is seeded at vf=CS_vf.vf, as a copy of the CASE_MANAGER's
        entry would leave it, so the VF adjacency check fires (CM-23-016).
        """
        from vultron.errors import VultronValidationError

        self._seed(rm=RM.START, vf=CS_vf.vf)
        before = self._status_snapshot()
        with pytest.raises(VultronValidationError):
            self._execute(vf_state=CS_vf.VF)
        assert self._status_snapshot() == before

    def test_ac2_invalid_rm_transition_raises_and_persists_nothing(
        self,
    ) -> None:
        """AC-2: START → CLOSED (non-adjacent) raises VultronValidationError; no record written."""
        from vultron.errors import VultronValidationError

        before = self._status_snapshot()
        with pytest.raises(VultronValidationError):
            self._execute(rm_state=RM.CLOSED)
        assert self._status_snapshot() == before

    @pytest.mark.spec("CM-04-005")
    @pytest.mark.spec("CSB-16-002")
    @pytest.mark.spec("CSB-16-004")
    @pytest.mark.spec("CSB-16-007")
    @pytest.mark.spec("CSB-16-008")
    def test_ac3_backward_pxa_raises_and_persists_nothing(self) -> None:
        """AC-3: Pxa → pxa (backward) raises VultronValidationError; no record written.

        Seeds the record at Pxa (as a copied entry would leave it; a trigger's
        own write no longer moves the record, RSH-08-003), then attempts a
        backward move to pxa to confirm the guard rejects it.
        """
        from vultron.core.states.cs import CS_pxa
        from vultron.errors import VultronValidationError

        self._seed(pxa=CS_pxa.Pxa)
        before = self._status_snapshot()

        # Backward step: Pxa → pxa must be rejected.
        with pytest.raises(VultronValidationError):
            self._execute(pxa_state=CS_pxa.pxa)
        assert self._status_snapshot() == before

    @pytest.mark.spec("CSB-16-001")
    @pytest.mark.spec("CSB-16-003")
    @pytest.mark.spec("CSB-16-005")
    def test_backward_d_raises_and_persists_nothing(self) -> None:
        """D → d (backward) on the deployer path raises; no record written.

        The participant holds DEPLOYER so the role gate (CSB-15-002) passes
        and the d sub-machine's own check is what refuses the move.
        """
        from vultron.enums.roles import CVDRole
        from vultron.errors import VultronValidationError
        from vultron.wire.as2.vocab.objects.case_participant import (
            as_CaseParticipant,
        )

        self.dl.save(
            make(
                as_CaseParticipant,
                id_=self.actor_participant.id_,
                attributed_to=self.actor.id_,
                context=self.case.id_,
                case_roles=[CVDRole.VENDOR, CVDRole.DEPLOYER],
            )
        )
        self._seed(rm=RM.ACCEPTED, vf=CS_vf.VF, d=CS_d.D)
        before = self._status_snapshot()

        with pytest.raises(
            VultronValidationError, match="Invalid D transition"
        ):
            self._execute(d_state=CS_d.d)
        assert self._status_snapshot() == before

    def test_ac4_same_state_write_succeeds(self) -> None:
        """AC-4: Same-state write (target == current) is a valid confirmation.

        The status is stored; the record is left to the CASE_MANAGER's entry
        (RSH-08-003).
        """
        before = self._status_snapshot()
        # START → START is a same-state write (initial RM state).
        self._execute(rm_state=RM.START)
        assert self._status_snapshot() == _one_more_stored(before)

    @pytest.mark.spec("CM-04-007")
    def test_repeated_close_raises_and_persists_and_sends_nothing(
        self,
    ) -> None:
        """A ``CLOSED`` request for a participant already at ``CLOSED`` is
        refused as terminal, not taken as a same-state confirmation: no
        status is stored and none is sent (CM-04-007, CM-04-011)."""
        self._seed(rm=RM.CLOSED)
        before = self._status_snapshot()
        outbox_before = list(self.dl.outbox_list())
        with pytest.raises(VultronValidationError, match="terminal"):
            self._execute(rm_state=RM.CLOSED)
        assert self._status_snapshot() == before
        assert list(self.dl.outbox_list()) == outbox_before

    def test_ac5_none_target_skips_validation_and_succeeds(self) -> None:
        """AC-5: All-None request skips all validation and stores a snapshot."""
        before = self._status_snapshot()
        self._execute(
            rm_state=None, vf_state=None, d_state=None, pxa_state=None
        )
        assert self._status_snapshot() == _one_more_stored(before)

    def test_ac6_trigger_path_rejects_invalid_vf_end_to_end(self) -> None:
        """AC-6: The add-participant-status trigger path rejects invalid VF via use case.

        Confirms the guard is wired into add_participant_status_trigger_bt
        and therefore fires for every HTTP-trigger invocation.
        """
        from vultron.errors import VultronValidationError

        # Seed current_vf so the adjacency check can fire (CM-23-016).
        self._seed(rm=RM.START, vf=CS_vf.vf)
        # vf → VF skips Vf — invalid.
        with pytest.raises(VultronValidationError, match="VF"):
            self._execute(vf_state=CS_vf.VF)

    def test_valid_adjacent_vf_step_succeeds(self) -> None:
        """Valid adjacent VF step (vf → Vf) is accepted and the status stored."""
        before = self._status_snapshot()
        self._execute(vf_state=CS_vf.Vf)
        assert self._status_snapshot() == _one_more_stored(before)

    def test_valid_adjacent_rm_step_succeeds(self) -> None:
        """Valid adjacent RM step (START → RECEIVED) is accepted; status stored."""
        before = self._status_snapshot()
        self._execute(rm_state=RM.RECEIVED)
        assert self._status_snapshot() == _one_more_stored(before)

    # ------------------------------------------------------------------
    # #3050 — report every violation, reject the batch (ADR-0086)
    # ------------------------------------------------------------------

    @pytest.mark.spec("BTND-10-010")
    def test_trigger_path_reports_every_violation_and_persists_nothing(
        self,
    ) -> None:
        """AC-4/AC-10: two illegal dimensions, both reported, nothing written.

        The fix-one-resubmit loop ISSUE-2112 reported: the caller used to be
        told about RM, fix it, resubmit, and only then hear about PXA.  Since
        the rejection is atomic nothing partial landed either, so the round trip
        bought no progress (EH-07-001).
        """
        before = self._status_snapshot()

        with pytest.raises(VultronValidationError) as exc_info:
            self._execute(rm_state=RM.CLOSED, pxa_state=CS_pxa.PXA)

        rendered = str(exc_info.value)
        assert "Invalid RM transition" in rendered, rendered
        assert "Invalid PXA transition" in rendered, rendered
        assert self._status_snapshot() == before, "the batch must be rejected"

    def test_trigger_path_error_carries_structured_violations(self) -> None:
        """AC-6/AC-7: the aggregate error reaches the caller as data.

        ``ValidateTriggerTransitionsNode`` writes it to ``result_out['error']``
        and ``SvcBTTriggerBase.execute()`` re-raises it, so the violation list
        survives the BT boundary without anyone parsing a joined string.
        """
        with pytest.raises(VultronValidationError) as exc_info:
            self._execute(rm_state=RM.CLOSED, pxa_state=CS_pxa.PXA)

        violations = exc_info.value.violations
        roots = [v for v in violations if v.classification == "root"]
        assert [v.dimensions for v in roots] == [("rm",), ("pxa",)], (
            "both single-dimension violations must arrive as structured data:"
            f" {[v.message for v in violations]}"
        )
        # The compound CS rule also trips (a 3-bit PXA jump is not one CS
        # event) but reads pxa, so it is reported as a consequence.
        assert any(v.classification == "derived" for v in violations)

    def test_trigger_path_labels_a_derived_violation(self) -> None:
        """AC-5/AC-10: the entailment is derived once vf itself is faulted.

        ``vf → VF`` skips ``Vf``, and the RM↔VF entailment it also trips reads
        ``vf``, so one fix clears both and only the VF step is a root cause
        (EH-07-002).
        """
        # Seed current_vf=CS_vf.vf, as a copied entry would (CM-23-016).
        self._seed(rm=RM.START, vf=CS_vf.vf)

        with pytest.raises(VultronValidationError) as exc_info:
            self._execute(vf_state=CS_vf.VF)

        by_dimensions = {v.dimensions: v for v in exc_info.value.violations}
        assert by_dimensions[("vf",)].classification == "root"
        assert by_dimensions[("rm", "vf")].classification == "derived", (
            "the RM↔VF entailment is a consequence of the illegal VF step,"
            f" not an independent problem: {exc_info.value.violations}"
        )


# ---------------------------------------------------------------------------
# CheckNotSoleObserverVfdNode — CM-25-005 end-to-end guard (#2192)
# ---------------------------------------------------------------------------


class TestSoleObserverVfdGuard:
    """End-to-end guard: sole-OBSERVER actor MUST NOT emit v→V (CM-25-005).

    Uses the full use-case stack (SqliteDataLayer → SvcAddParticipantStatusUseCase)
    to prove CheckNotSoleObserverVfdNode is wired into add_participant_status_trigger_bt
    and fires for every trigger invocation.

    AC: a sole-OBSERVER actor calling execute(vf_state=CS_vf.Vf) raises
    VultronValidationError and writes no record (CM-25-005).

    CM-26-001 union-of-permissions: an OBSERVER+VENDOR actor CAN emit v→V.
    """

    @pytest.fixture(autouse=True)
    def setup(self) -> Iterator[None]:
        from vultron.adapters.driven.datalayer_sqlite import (
            SqliteDataLayer,
            reset_datalayer,
        )
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )
        from vultron.enums.roles import CVDRole
        from vultron.wire.as2.vocab.base.objects.actors import as_Service
        from vultron.wire.as2.vocab.objects.case_participant import (
            as_CaseParticipant,
        )
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        self.actor = make(as_Service, name="Observer")
        actor_id = self.actor.id_
        reset_datalayer(actor_id)
        self.dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        self.dl.clear_all()
        self.dl.create(self.actor)

        self.case_actor = make(as_Service, name="Case Manager")
        reset_datalayer(self.case_actor.id_)
        self.dl.create(self.case_actor)

        self.case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            name="Test Case CM-25-005",
        )
        self.actor_participant = make(
            as_CaseParticipant,
            attributed_to=actor_id,
            context=self.case.id_,
            case_roles=[CVDRole.OBSERVER],
        )
        self.case_manager_participant = make(
            as_CaseParticipant,
            attributed_to=self.case_actor.id_,
            context=self.case.id_,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        self.case.actor_participant_index[actor_id] = (
            self.actor_participant.id_
        )
        self.case.actor_participant_index[self.case_actor.id_] = (
            self.case_manager_participant.id_
        )
        self.dl.create(self.case)
        self.dl.create(self.actor_participant)
        self.dl.create(self.case_manager_participant)
        self.trigger_activity = TriggerActivityAdapter(self.dl)
        yield
        try:
            self.dl.clear_all()
        finally:
            self.dl.close()
            reset_datalayer(actor_id)
            reset_datalayer(self.case_actor.id_)

    def _execute(
        self,
        rm_state: RM | None = None,
        vf_state: CS_vf | None = None,
        d_state: CS_d | None = None,
        pxa_state: CS_pxa | None = None,
    ) -> StatusResult:
        from vultron.core.use_cases.triggers.requests import (
            AddParticipantStatusTriggerRequest,
        )

        request = AddParticipantStatusTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            rm_state=rm_state,
            vf_state=vf_state,
            d_state=d_state,
            pxa_state=pxa_state,
        )
        return run_in_act(
            SvcAddParticipantStatusUseCase(
                self.dl,
                request,
                trigger_activity=self.trigger_activity,
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

    def _status_snapshot(self) -> _StatusSnapshot:
        return _status_snapshot(self.dl, self.actor_participant.id_)

    @pytest.mark.spec("CM-25-005")
    def test_sole_observer_vf_transition_blocked_end_to_end(self) -> None:
        """CM-25-005: sole-OBSERVER actor attempting v→V raises VultronValidationError."""
        from vultron.errors import VultronValidationError

        before = self._status_snapshot()
        with pytest.raises(VultronValidationError):
            self._execute(vf_state=CS_vf.Vf)
        assert self._status_snapshot() == before

    def _reseat_actor(self, roles: list[CVDRole]) -> None:
        """Give the actor's own record *roles*, in its own store."""
        from vultron.core.models.case_participant import CaseParticipant

        record = self.dl.read(self.actor_participant.id_)
        assert isinstance(record, CaseParticipant)
        self.dl.save(record.model_copy(update={"case_roles": roles}))

    @pytest.mark.spec("CM-26-001")
    def test_observer_vendor_vf_transition_admitted_end_to_end(self) -> None:
        """CM-26-001: the Observer's MUST NOT gives way to the Vendor's v→V.

        The actor judges its own action in its own store, a participant
        replica whose case names another actor as CASE_MANAGER.
        """

        self._reseat_actor([CVDRole.OBSERVER, CVDRole.VENDOR])
        before = self._status_snapshot()
        self._execute(vf_state=CS_vf.Vf)
        assert self._status_snapshot() == _one_more_stored(before)

    @pytest.mark.spec("CM-26-001")
    def test_observer_deployer_d_transition_admitted_end_to_end(self) -> None:
        """CM-26-001's example: an Observer that is also a Deployer emits D.

        The sole Observer is refused the same transition (CM-25-005).  A
        vendor of the case is at VF, so the d→D causal gate is met
        (CSB-15-004), and the actor is at RM ``ACCEPTED``, which D requires,
        so only the role decides.
        """
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.errors import VultronValidationError

        vendor_id = "https://example.org/actors/fixed-vendor"
        vendor = make(
            CaseParticipant,
            attributed_to=vendor_id,
            context=self.case.id_,
            case_roles=[CVDRole.VENDOR],
        )
        self.dl.create(vendor)
        case = self.dl.read_case(self.case.id_)
        assert case is not None
        case.actor_participant_index[vendor_id] = vendor.id_
        self.dl.save(case)
        _seed_copied_status(self.dl, vendor.id_, rm=RM.ACCEPTED, vf=CS_vf.VF)
        _seed_copied_status(
            self.dl, self.actor_participant.id_, rm=RM.ACCEPTED, d=CS_d.d
        )

        before = self._status_snapshot()
        with pytest.raises(VultronValidationError, match="DEPLOYER"):
            self._execute(d_state=CS_d.D)
        assert self._status_snapshot() == before

        self._reseat_actor([CVDRole.OBSERVER, CVDRole.DEPLOYER])
        self._execute(d_state=CS_d.D)
        assert self._status_snapshot() == _one_more_stored(before)

    def test_sole_observer_none_vf_request_succeeds(self) -> None:
        """Sole-OBSERVER actor with no VF override bypasses guard; status stored."""
        before = self._status_snapshot()
        self._execute(
            rm_state=None, vf_state=None, d_state=None, pxa_state=None
        )
        assert self._status_snapshot() == _one_more_stored(before)


# ---------------------------------------------------------------------------
# ValidateTriggerTransitionsNode — VFD role guard for VENDOR-aware states (#2862)
# ---------------------------------------------------------------------------


class TestVendorVfdRoleGuard:
    """End-to-end guard: only VENDOR actors may emit vendor-aware VF states (ADR-0075).

    V transitions (vf_state ∈ {Vf, VF}) are VENDOR-specific per ADR-0075.
    ValidateTriggerTransitionsNode MUST block any non-VENDOR actor requesting
    a vendor-aware state.

    CM-25-005 (sole-OBSERVER blocks v→V) is a weaker rule that covers
    observers-without-other-roles; this class tests the stronger VENDOR
    requirement (Closes #2862).
    """

    @pytest.fixture(autouse=True)
    def setup(self) -> Iterator[None]:
        from vultron.adapters.driven.datalayer_sqlite import (
            SqliteDataLayer,
            reset_datalayer,
        )
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )
        from vultron.enums.roles import CVDRole
        from vultron.wire.as2.vocab.base.objects.actors import as_Service
        from vultron.wire.as2.vocab.objects.case_participant import (
            as_CaseParticipant,
        )
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        self.vendor_actor = make(as_Service, name="Vendor")
        vendor_id = self.vendor_actor.id_
        reset_datalayer(vendor_id)
        self.dl = SqliteDataLayer("sqlite:///:memory:", actor_id=vendor_id)
        self.dl.clear_all()
        self.dl.create(self.vendor_actor)

        self.coord_actor = make(as_Service, name="Coordinator")
        reset_datalayer(self.coord_actor.id_)
        self.dl.create(self.coord_actor)

        self.case_manager_actor = make(as_Service, name="Case Manager")
        reset_datalayer(self.case_manager_actor.id_)
        self.dl.create(self.case_manager_actor)

        self.case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            name="Test Case #2862",
        )
        self.vendor_participant = make(
            as_CaseParticipant,
            attributed_to=vendor_id,
            context=self.case.id_,
            case_roles=[CVDRole.VENDOR],
        )
        self.coord_participant = make(
            as_CaseParticipant,
            attributed_to=self.coord_actor.id_,
            context=self.case.id_,
            case_roles=[CVDRole.COORDINATOR],
        )
        self.case_manager_participant = make(
            as_CaseParticipant,
            attributed_to=self.case_manager_actor.id_,
            context=self.case.id_,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        self.case.actor_participant_index[vendor_id] = (
            self.vendor_participant.id_
        )
        self.case.actor_participant_index[self.coord_actor.id_] = (
            self.coord_participant.id_
        )
        self.case.actor_participant_index[self.case_manager_actor.id_] = (
            self.case_manager_participant.id_
        )
        # The coordinator triggers from its own store, which holds its own
        # record and its replica of the case (ADR-0073).
        self.coord_dl = self.dl.clone_for_actor(self.coord_actor.id_)
        self.coord_dl.clear_all()
        self.coord_dl.create(self.coord_actor)
        for store in (self.dl, self.coord_dl):
            store.create(self.case)
            store.create(self.vendor_participant)
            store.create(self.coord_participant)
            store.create(self.case_manager_participant)
        self.trigger_activity = TriggerActivityAdapter(self.dl)
        self.coord_trigger_activity = TriggerActivityAdapter(self.coord_dl)
        yield
        try:
            self.dl.clear_all()
            self.coord_dl.clear_all()
        finally:
            self.dl.close()
            self.coord_dl.close()
            reset_datalayer(vendor_id)
            reset_datalayer(self.coord_actor.id_)
            reset_datalayer(self.case_manager_actor.id_)

    def _execute_as(
        self,
        actor: as_Service,
        rm_state: RM | None = None,
        vf_state: CS_vf | None = None,
        d_state: CS_d | None = None,
        pxa_state: CS_pxa | None = None,
    ) -> StatusResult:
        from vultron.core.use_cases.triggers.requests import (
            AddParticipantStatusTriggerRequest,
        )

        request = AddParticipantStatusTriggerRequest(
            actor_id=actor.id_,
            case_id=self.case.id_,
            rm_state=rm_state,
            vf_state=vf_state,
            d_state=d_state,
            pxa_state=pxa_state,
        )
        as_coordinator = actor is self.coord_actor
        dl = self.coord_dl if as_coordinator else self.dl
        return run_in_act(
            SvcAddParticipantStatusUseCase(
                dl,
                request,
                trigger_activity=(
                    self.coord_trigger_activity
                    if as_coordinator
                    else self.trigger_activity
                ),
                clock=SystemClock(),
                **use_case_ports(dl),
            )
        )

    def _status_snapshot(
        self, participant_id: str, store: SqliteDataLayer | None = None
    ) -> _StatusSnapshot:
        return _status_snapshot(store or self.dl, participant_id)

    def test_vendor_actor_can_emit_vendor_aware_vf(self) -> None:
        """VENDOR actor submitting vf_state=Vf (v→V) succeeds (ADR-0075)."""
        before = self._status_snapshot(self.vendor_participant.id_)
        self._execute_as(self.vendor_actor, vf_state=CS_vf.Vf)
        assert self._status_snapshot(
            self.vendor_participant.id_
        ) == _one_more_stored(before)

    def test_non_vendor_coordinator_blocked_for_vendor_aware_vf(self) -> None:
        """COORDINATOR (non-VENDOR) submitting vf_state=Vf is blocked (ADR-0075, #2862)."""
        from vultron.errors import VultronValidationError

        before = self._status_snapshot(
            self.coord_participant.id_, self.coord_dl
        )
        with pytest.raises(VultronValidationError):
            self._execute_as(self.coord_actor, vf_state=CS_vf.Vf)
        assert (
            self._status_snapshot(self.coord_participant.id_, self.coord_dl)
            == before
        )


# ---------------------------------------------------------------------------
# ValidateTriggerTransitionsNode — cross-machine entailments (#2236)
# ---------------------------------------------------------------------------


class TestCrossMachineEntailments:
    """Trigger-path cross-machine entailment guard (#2236).

    CSB-18-001: VF F bit (CS_vf.VF) requires RM ∈ {ACCEPTED, DEFERRED, CLOSED}.
    Both RM and VF are per-actor attributes; a contradictory combination is
    rejected at emit time.

    Motivating case: RCV failure shipped VFd + RM.RECEIVED — an impossible
    combination because fix readiness entails RM.ACCEPTED.

    Note: PXA→EM entailments (CSB-18-002..004) are causal, not contradictory
    from the emitter's perspective: asserting P CAUSES EM to terminate. Those
    constraints are enforced on the receive path.
    """

    @pytest.fixture(autouse=True)
    def setup(self) -> Iterator[None]:
        from vultron.adapters.driven.datalayer_sqlite import (
            SqliteDataLayer,
            reset_datalayer,
        )
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )
        from vultron.enums.roles import CVDRole
        from vultron.wire.as2.vocab.base.objects.actors import as_Service
        from vultron.wire.as2.vocab.objects.case_participant import (
            as_CaseParticipant,
        )
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        self.actor = make(as_Service, name="Vendor")
        actor_id = self.actor.id_
        reset_datalayer(actor_id)
        self.dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        self.dl.clear_all()
        self.dl.create(self.actor)

        self.case_actor = make(as_Service, name="Case Actor")
        reset_datalayer(self.case_actor.id_)
        self.dl.create(self.case_actor)

        self.case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            name="Test Case #2236",
        )
        self.actor_participant = make(
            as_CaseParticipant,
            attributed_to=actor_id,
            context=self.case.id_,
            case_roles=[CVDRole.VENDOR],
        )
        self.case_manager_participant = make(
            as_CaseParticipant,
            attributed_to=self.case_actor.id_,
            context=self.case.id_,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        self.case.actor_participant_index[actor_id] = (
            self.actor_participant.id_
        )
        self.case.actor_participant_index[self.case_actor.id_] = (
            self.case_manager_participant.id_
        )
        self.dl.create(self.case)
        self.dl.create(self.actor_participant)
        self.dl.create(self.case_manager_participant)
        self.trigger_activity = TriggerActivityAdapter(self.dl)
        yield
        try:
            self.dl.clear_all()
        finally:
            self.dl.close()
            reset_datalayer(actor_id)
            reset_datalayer(self.case_actor.id_)

    def _execute(
        self,
        rm_state: RM | None = None,
        vf_state: CS_vf | None = None,
        d_state: CS_d | None = None,
        pxa_state: CS_pxa | None = None,
    ) -> StatusResult:
        from vultron.core.use_cases.triggers.requests import (
            AddParticipantStatusTriggerRequest,
        )

        request = AddParticipantStatusTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            rm_state=rm_state,
            vf_state=vf_state,
            d_state=d_state,
            pxa_state=pxa_state,
        )
        return run_in_act(
            SvcAddParticipantStatusUseCase(
                self.dl,
                request,
                trigger_activity=self.trigger_activity,
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

    def _status_snapshot(self) -> _StatusSnapshot:
        return _status_snapshot(self.dl, self.actor_participant.id_)

    def _seed(self, **dimensions: Any) -> None:
        _seed_copied_status(self.dl, self.actor_participant.id_, **dimensions)

    # --- CSB-18-001: RM ↔ VF entailment ---

    def test_csb18_001_vf_fix_ready_with_rm_received_raises(self) -> None:
        """CSB-18-001: Vf → VF while RM is RECEIVED raises (RCV motivating case).

        The actor advances to vendor-aware (Vf) while still at RM.RECEIVED,
        then tries to assert fix-ready (VF). This is the RCV failure pattern:
        fix readiness requires RM.ACCEPTED.
        """
        from vultron.errors import VultronValidationError

        # Copied baseline: vendor aware while reporting received.
        self._seed(rm=RM.RECEIVED, vf=CS_vf.Vf)
        before = self._status_snapshot()
        # Cross-machine violation: VF requires RM ≥ ACCEPTED; current is RECEIVED.
        with pytest.raises(VultronValidationError, match="Cross-machine"):
            self._execute(vf_state=CS_vf.VF)
        assert self._status_snapshot() == before

    def test_csb18_001_vf_fix_ready_with_current_rm_valid_raises(self) -> None:
        """CSB-18-001: Vf → VF when actor is at RM.VALID raises.

        After advancing to RM.VALID and Vf, the actor must not assert VF
        because fix readiness requires RM.ACCEPTED.
        """
        from vultron.errors import VultronValidationError

        self._seed(rm=RM.VALID, vf=CS_vf.Vf)
        before = self._status_snapshot()
        with pytest.raises(VultronValidationError, match="Cross-machine"):
            self._execute(vf_state=CS_vf.VF)
        assert self._status_snapshot() == before

    def test_csb18_001_vf_fix_ready_with_rm_accepted_succeeds(self) -> None:
        """CSB-18-001: Vf → VF when actor is at RM.ACCEPTED is valid."""
        self._seed(rm=RM.ACCEPTED, vf=CS_vf.Vf)
        before = self._status_snapshot()
        self._execute(vf_state=CS_vf.VF)
        assert self._status_snapshot() == _one_more_stored(before)

    def test_csb18_001_vf_fix_deployed_with_rm_accepted_succeeds(self) -> None:
        """CSB-18-001: VF + d→D when actor is at RM.ACCEPTED is valid.

        DEPLOYER role is required for the d→D dimension; the participant is
        re-registered with CVDRole.VENDOR+DEPLOYER before the test.
        """
        from vultron.enums.roles import CVDRole
        from vultron.wire.as2.vocab.objects.case_participant import (
            as_CaseParticipant,
        )

        # Re-register the participant as VENDOR+DEPLOYER so the d dimension is active.
        deployer_participant = make(
            as_CaseParticipant,
            id_=self.actor_participant.id_,
            attributed_to=self.actor.id_,
            context=self.case.id_,
            case_roles=[CVDRole.VENDOR, CVDRole.DEPLOYER],
        )
        self.dl.save(deployer_participant)

        self._seed(rm=RM.ACCEPTED, vf=CS_vf.VF, d=CS_d.d)
        before = self._status_snapshot()
        self._execute(d_state=CS_d.D)
        assert self._status_snapshot() == _one_more_stored(before)

    def test_csb18_001_vf_vendor_aware_with_rm_received_succeeds(self) -> None:
        """CSB-18-001: vf → Vf when actor is at RM.RECEIVED is valid.

        The V bit (vendor aware) has no RM constraint; only F/D bits do.
        """
        before = self._status_snapshot()
        self._execute(rm_state=RM.RECEIVED, vf_state=CS_vf.Vf)
        assert self._status_snapshot() == _one_more_stored(before)

    def test_pxa_public_aware_succeeds(self) -> None:
        """Asserting Pxa (P bit) is valid — PXA is an actor-level attribute."""
        from vultron.core.states.cs import CS_pxa

        before = self._status_snapshot()
        self._execute(pxa_state=CS_pxa.Pxa)
        assert self._status_snapshot() == _one_more_stored(before)

    def test_csb17_001_vf_not_ready_and_d_deployed_rejected(self) -> None:
        """CSB-17-001: vf != VF with d=D is structurally impossible — trigger rejects it.

        The compound *fD* state (fix deployed but fix not ready) is forbidden.
        The trigger path must refuse it even when RM and individual VF/D
        transitions are valid in isolation (#2893).
        """
        # Register participant as VENDOR+DEPLOYER so the D dimension guard passes.
        from vultron.enums.roles import CVDRole
        from vultron.errors import VultronValidationError
        from vultron.wire.as2.vocab.objects.case_participant import (
            as_CaseParticipant,
        )

        deployer_participant = make(
            as_CaseParticipant,
            id_=self.actor_participant.id_,
            attributed_to=self.actor.id_,
            context=self.case.id_,
            case_roles=[CVDRole.VENDOR, CVDRole.DEPLOYER],
        )
        self.dl.save(deployer_participant)

        # Seed RM.ACCEPTED (RM↔D entailment satisfied) and Vf (vendor aware,
        # fix NOT ready), as a copied entry would leave the record.
        self._seed(rm=RM.ACCEPTED, vf=CS_vf.Vf, d=CS_d.d)
        # Now try to assert d=D without vf=VF — must be refused.
        # CSB-15-004 causal gate fires before the cross-machine check.
        before = self._status_snapshot()
        with pytest.raises(VultronValidationError, match=r"CSB-15-004"):
            self._execute(d_state=CS_d.D)
        assert self._status_snapshot() == before, (
            "Status count must not increase when vf≠VF + d=D (CSB-17-001)"
        )


class TestViolationPxaEmEntailment:
    """Unit tests for violation_pxa_em_entailment() (CSB-18-002..004).

    These rules are provided for future receive-path enforcement and are NOT
    wired into the emit path.  Tests document the expected semantics so future
    maintainers have a baseline when adding the receive-path guard.
    """

    def _check(self, pxa: CS_pxa, em: EM) -> str | None:
        from vultron.core.states.composite_state_invariants import (
            violation_pxa_em_entailment,
        )

        return violation_pxa_em_entailment(pxa, em)

    def test_p_bit_with_active_embargo_returns_error(self) -> None:
        """CSB-18-002: P bit (public aware) with EM.ACTIVE is a violation."""
        from vultron.core.states.cs import CS_pxa
        from vultron.core.states.em import EM

        result = self._check(CS_pxa.Pxa, EM.ACTIVE)
        assert result is not None
        assert "P bit" in result

    def test_x_bit_with_active_embargo_returns_error(self) -> None:
        """CSB-18-003: X bit (exploit public) with EM.ACTIVE is a violation.

        Uses pXa (X set, P not set) to isolate the X-bit check from the P-bit
        check (P is tested first in violation_pxa_em_entailment).
        """
        from vultron.core.states.cs import CS_pxa
        from vultron.core.states.em import EM

        result = self._check(CS_pxa.pXa, EM.ACTIVE)
        assert result is not None
        assert "X bit" in result

    def test_a_bit_with_active_embargo_returns_error(self) -> None:
        """CSB-18-004: A bit (attacks observed) with EM.ACTIVE is a violation."""
        from vultron.core.states.cs import CS_pxa
        from vultron.core.states.em import EM

        result = self._check(CS_pxa.pxA, EM.ACTIVE)
        assert result is not None
        assert "A bit" in result

    def test_p_bit_with_revise_embargo_returns_error(self) -> None:
        """CSB-18-002: P bit with EM.REVISE (also active) is a violation."""
        from vultron.core.states.cs import CS_pxa
        from vultron.core.states.em import EM

        result = self._check(CS_pxa.Pxa, EM.REVISE)
        assert result is not None

    def test_pxa_no_bits_with_active_embargo_returns_none(self) -> None:
        """No bit set with EM.ACTIVE — no entailment violated."""
        from vultron.core.states.cs import CS_pxa
        from vultron.core.states.em import EM

        assert self._check(CS_pxa.pxa, EM.ACTIVE) is None

    def test_p_bit_without_active_embargo_returns_none(self) -> None:
        """P bit with EM.NONE — no embargo, no constraint."""
        from vultron.core.states.cs import CS_pxa
        from vultron.core.states.em import EM

        assert self._check(CS_pxa.Pxa, EM.NONE) is None


class TestCreateParticipantStatusNodeCrossMachineOnBypassPath:
    """CreateParticipantStatusNode enforces cross-machine entailments (#3100).

    Bypass callers (DevelopFixNode, DeployFixNode, etc.) reach
    CreateParticipantStatusNode without going through
    ValidateTriggerTransitionsNode.  The write node must reject a
    CSB-18-001/CSB-17-001 violation so those callers cannot persist an
    impossible RM+VF or VF+D combination.
    """

    @pytest.fixture(autouse=True)
    def setup(self) -> Iterator[None]:
        import py_trees

        from vultron.adapters.driven.datalayer_sqlite import (
            SqliteDataLayer,
            reset_datalayer,
        )
        from vultron.adapters.driven.trigger_activity_adapter import (
            TriggerActivityAdapter,
        )
        from vultron.core.behaviors.bridge import BTBridge
        from vultron.enums.roles import CVDRole
        from vultron.wire.as2.vocab.base.objects.actors import as_Service
        from vultron.wire.as2.vocab.objects.case_participant import (
            as_CaseParticipant,
        )
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        py_trees.blackboard.Blackboard.enable_activity_stream()

        self.actor = make(as_Service, name="Vendor Bypass")
        actor_id = self.actor.id_
        reset_datalayer(actor_id)
        self.dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        self.dl.clear_all()
        self.dl.create(self.actor)

        self.case_actor = make(as_Service, name="Case Actor Bypass")
        reset_datalayer(self.case_actor.id_)
        self.dl.create(self.case_actor)

        self.case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            name="Test Case #3100",
        )
        self.actor_participant = make(
            as_CaseParticipant,
            attributed_to=actor_id,
            context=self.case.id_,
            case_roles=[CVDRole.VENDOR],
        )
        self.case_manager_participant = make(
            as_CaseParticipant,
            attributed_to=self.case_actor.id_,
            context=self.case.id_,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        self.case.actor_participant_index[actor_id] = (
            self.actor_participant.id_
        )
        self.case.actor_participant_index[self.case_actor.id_] = (
            self.case_manager_participant.id_
        )
        self.dl.create(self.case)
        self.dl.create(self.actor_participant)
        self.dl.create(self.case_manager_participant)
        self.bridge = BTBridge(
            datalayer=self.dl,
            trigger_activity=TriggerActivityAdapter(self.dl),
        )
        yield
        try:
            self.dl.clear_all()
        finally:
            self.dl.close()
            reset_datalayer(actor_id)
            reset_datalayer(self.case_actor.id_)

    def _run_node(
        self, **kwargs: Any
    ) -> tuple[BTExecutionResult, dict[Any, Any]]:
        from vultron.core.behaviors.case.nodes.participant import (
            CreateParticipantStatusNode,
        )

        result_out: dict = {}
        node = CreateParticipantStatusNode(
            actor_id=self.actor.id_,
            result_out=result_out,
            **kwargs,
        )
        bt_result = run_tree(
            self.bridge, node, actor_id=self.actor.id_, case_id=self.case.id_
        )
        return bt_result, result_out

    def test_vf_fix_ready_with_rm_start_rejected_by_write_node(self) -> None:
        """CSB-18-001 bypass guard (#3100): write node refuses VF=VF when RM=START.

        CreateParticipantStatusNode now calls composite_state_violations() so a
        caller that bypasses ValidateTriggerTransitionsNode cannot persist a
        state that the trigger guard would have refused.
        """
        from py_trees.common import Status

        bt_result, result_out = self._run_node(
            rm_state=None, vf_state=CS_vf.VF, d_state=None, pxa_state=None
        )

        assert bt_result.status == Status.FAILURE
        assert "status_id" not in result_out


def test_validate_trigger_returns_failure_on_corrupt_participant_status() -> (
    None
):
    """#3103: VultronValidationError from resolve_participant_state_from_dl is caught.

    Before the fix, a participant with a non-core-shaped status let
    VultronValidationError escape update(), producing a 500.  After the fix the
    node returns Status.FAILURE with a descriptive feedback_message.

    Uses a stubbed DataLayer so the bad RM state bypasses the SQLite adapter's
    rehydration path — matching the test pattern at line 176 in this file.
    """
    from py_trees.common import Status

    from vultron.core.behaviors.case.nodes.participant.trigger_validation import (
        ValidateTriggerTransitionsNode,
    )

    ACTOR_ID = "https://example.org/corrupt-vendor"
    CASE_ID = "https://example.org/case-3103"
    PARTICIPANT_ID = "https://example.org/participant-3103"

    class _BadRmDim:
        state = "not-an-rm"

    class _CorruptStatus:
        rm = _BadRmDim()
        vf = None
        d = None

    class _CorruptParticipant:
        participant_statuses = [_CorruptStatus()]

    class _StubCase:
        actor_participant_index = {ACTOR_ID: PARTICIPANT_ID}
        case_participants: list = []

    class _StubDL:
        def read_case(self, case_id: str) -> _StubCase:
            return _StubCase()

        def read(self, id_: str) -> _CorruptParticipant:
            return _CorruptParticipant()

    node = ValidateTriggerTransitionsNode(
        case_id=CASE_ID,
        actor_id=ACTOR_ID,
        rm_state=RM.RECEIVED,
        vf_state=None,
        d_state=None,
        pxa_state=None,
        result_out={},
    )
    node.datalayer = _StubDL()  # type: ignore[assignment]

    result = node.update()

    assert result == Status.FAILURE
    assert "core-shaped" in node.feedback_message
