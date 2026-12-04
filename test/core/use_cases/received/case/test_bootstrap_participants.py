#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute
#    to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype
#  is licensed under a MIT (SEI)-style license, please see LICENSE.md
#  distributed with this Software or contact permission@sei.cmu.edu for full
#  terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
"""Tests for embedded-participant storage during case bootstrap (CBT-05-005/006).

Covers:
  CBT-05-005  Embedded as_CaseParticipant objects are stored as independent
              DataLayer records so BT nodes (SenderIsParticipantNode,
              AppendParticipantStatusNode) can look them up by UUID.
  CBT-05-006  AddParticipantStatusBT succeeds on the reporter's replica after
              bootstrap (regression for #563 — M4 timeout in two-actor demo).
"""

from collections.abc import Callable
from typing import Any, cast

import pytest

from test.support.act_runner import run_in_act
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import (
    RmDimension,
    VfDimension,
)
from vultron.core.models.events.case import CreateCaseReceivedEvent
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.states.cs import CS_vf
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.case.create import (
    CreateCaseReceivedUseCase,
)
from vultron.core.use_cases.received.status import (
    AddParticipantStatusToParticipantReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronBTInternalError
from vultron.wire.as2.factories import (
    add_status_to_participant_activity,
    create_case_activity,
)
from vultron.wire.as2.vocab.objects.case_participant import (
    as_CaseParticipant,
)
from vultron.wire.as2.vocab.objects.case_status import (
    as_ParticipantStatus as WireParticipantStatus,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

# ---------------------------------------------------------------------------
# Shared constants
# ---------------------------------------------------------------------------

_CREATOR_ID = "https://example.org/actors/creator"
_CASE_ACTOR_ID = "https://example.org/actors/case-actor"
_VENDOR_ID = "https://example.org/actors/vendor"
_CASE_ID = "https://example.org/cases/cbt-bp-001"
_REPORT_ID = "https://example.org/reports/cbt-bp-report-001"
_PARTICIPANT_ID = f"{_CASE_ID}/participants/case-actor"
_VENDOR_PARTICIPANT_ID = f"{_CASE_ID}/participants/vendor"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_link(
    *,
    case_creator_id: str | None = _CREATOR_ID,
    case_id: str | None = None,
    case_manager_id: str | None = None,
) -> VultronReportCaseLink:
    return VultronReportCaseLink(
        report_id=_REPORT_ID,
        case_id=case_id,
        case_creator_id=case_creator_id,
        case_manager_id=case_manager_id,
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def dl() -> SqliteDataLayer:
    return SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id=_CASE_ACTOR_ID,
    )


@pytest.fixture
def case_with_two_participants() -> tuple[
    VulnerabilityCase, CaseParticipant, CaseParticipant
]:
    """as_VulnerabilityCase with CASE_MANAGER and vendor participants inline."""
    case_actor_p = make(
        as_CaseParticipant,
        case_roles=[CVDRole.CASE_MANAGER],
        id_=_PARTICIPANT_ID,
        attributed_to=_CASE_ACTOR_ID,
        context=_CASE_ID,
    )
    vendor_p = make(
        as_CaseParticipant,
        case_roles=[CVDRole.VENDOR],
        id_=_VENDOR_PARTICIPANT_ID,
        attributed_to=_VENDOR_ID,
        context=_CASE_ID,
    )
    case = make(
        as_VulnerabilityCase,
        id_=_CASE_ID,
        name="CBT-05-005/006 participant storage case",
        vulnerability_reports=[_REPORT_ID],
        attributed_to=_CASE_ACTOR_ID,
        case_participants=[case_actor_p, vendor_p],
        actor_participant_index={
            _CASE_ACTOR_ID: _PARTICIPANT_ID,
            _VENDOR_ID: _VENDOR_PARTICIPANT_ID,
        },
    )
    return case, case_actor_p, vendor_p


@pytest.fixture
def create_event(
    make_payload: Callable[..., Any],
    case_with_two_participants: tuple[
        VulnerabilityCase, CaseParticipant, CaseParticipant
    ],
) -> CreateCaseReceivedEvent:
    case, _, _ = case_with_two_participants
    activity = create_case_activity(
        case, actor=_CREATOR_ID, to=[_CASE_ACTOR_ID], at=authored_at()
    )
    return make_payload(activity)


# ---------------------------------------------------------------------------
# CBT-05-005: Embedded participants are stored as separate DataLayer records
# ---------------------------------------------------------------------------


@pytest.mark.spec("CBT-05-005")
class TestBootstrapParticipantStorage:
    """CBT-05-005 — bootstrap Create stores embedded participants in DataLayer.

    BT nodes ``SenderIsParticipantNode`` (#561) and ``AppendParticipantStatus``
    (#562) look up participants by UUID via ``datalayer.read(participant_id)``.
    After a bootstrap ``Create(VulnerabilityCase)`` those participant records
    MUST exist as independent DataLayer entries so the BT nodes can find them.
    """

    def test_embedded_participant_stored_after_bootstrap(
        self, dl: SqliteDataLayer, create_event: CreateCaseReceivedEvent
    ) -> None:
        """Embedded as_CaseParticipant is stored as an independent DataLayer
        record after a valid bootstrap (CBT-05-005, fixes #561 and #562).
        """
        link = _build_link()
        dl.save(link)

        run_in_act(
            CreateCaseReceivedUseCase(
                dl,
                create_event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        stored = dl.read(_PARTICIPANT_ID)
        assert stored is not None, (
            "Embedded CaseActorParticipant must be stored as an independent "
            "DataLayer record after bootstrap so BT nodes can look it up by ID"
        )

    def test_stored_participant_line_is_debug(
        self,
        dl: SqliteDataLayer,
        create_event: CreateCaseReceivedEvent,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Per-participant storage chatter is DEBUG, not INFO (SL-04-007).

        This fires once per participant on every case announcement, so it
        drowns out the protocol story on the INFO channel.
        """
        import logging

        link = _build_link()
        dl.save(link)

        with caplog.at_level(logging.DEBUG):
            run_in_act(
                CreateCaseReceivedUseCase(
                    dl,
                    create_event,
                    wire_render_port=As2WireRenderAdapter(),
                    sync_port=SyncActivityAdapter(dl),
                )
            )

        stored_records = [
            r
            for r in caplog.records
            if "store_embedded_participants: stored participant"
            in r.getMessage()
        ]
        assert stored_records, "Expected the stored-participant log entry"
        assert all(r.levelno == logging.DEBUG for r in stored_records)

    def test_participant_stored_when_case_already_existed(
        self,
        dl: SqliteDataLayer,
        create_event: CreateCaseReceivedEvent,
        case_with_two_participants: tuple[
            VulnerabilityCase, CaseParticipant, CaseParticipant
        ],
    ) -> None:
        """Participants are stored even when the case replica was already seeded
        (e.g. by an earlier delivery of the same bootstrap) — #561, #562.
        """
        link = _build_link()
        dl.save(link)

        # Pre-seed the case to trigger the idempotency guard in _handle_bootstrap
        case, _, _ = case_with_two_participants
        dl.create(case)

        run_in_act(
            CreateCaseReceivedUseCase(
                dl,
                create_event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        stored = dl.read(_PARTICIPANT_ID)
        assert stored is not None, (
            "Participant must be stored even when the case was already seeded "
            "before _handle_bootstrap ran"
        )

    def test_save_failure_propagates_from_store_embedded_participants(
        self, dl: SqliteDataLayer, create_event: CreateCaseReceivedEvent
    ) -> None:
        """A DataLayer failure in store_embedded_participants propagates as an
        exception rather than being silently swallowed (leaves replica
        consistent — fail loudly instead of leaving participants missing).

        The failing write runs inside a BT node, so the bridge reports it as an
        internal error and the handler raises it (ADR-0095).
        """
        from unittest import mock

        link = _build_link()
        dl.save(link)

        # Patch dl.save to raise after the first successful call (link save)
        original_save = dl.save
        call_count = {"n": 0}

        def _patched_save(obj: PersistableModel) -> None:
            call_count["n"] += 1
            if call_count["n"] > 1:
                raise RuntimeError("storage failure")
            return original_save(obj)

        with mock.patch.object(dl, "save", side_effect=_patched_save):
            with pytest.raises(
                VultronBTInternalError, match="storage failure"
            ):
                run_in_act(
                    CreateCaseReceivedUseCase(
                        dl,
                        create_event,
                        wire_render_port=As2WireRenderAdapter(),
                        sync_port=SyncActivityAdapter(dl),
                    )
                )


# ---------------------------------------------------------------------------
# CBT-05-006: M4 AddParticipantStatusBT succeeds after bootstrap (#563)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CBT-05-006")
class TestM4AddParticipantStatusAfterBootstrap:
    """CBT-05-006 — AddParticipantStatusBT succeeds on reporter's replica.

    Regression test for #563: M4 timeout in two-actor demo.

    Before the fix (PRs #561, #562):
    - ``store_embedded_participants`` did not persist each embedded participant
      as an independent DataLayer record, so vendor's ``as_CaseParticipant`` could
      not be found by its UUID after bootstrap.
    - ``AppendParticipantStatusNode`` did ``dl.read(vendor_participant_id)``
      → ``None`` → ``FAILURE``, leaving finder's replica without the vendor's
      ``vfd_state`` update.
    - Finder's M4 poll returned 404 until timeout.

    After the fix:
    - ``store_embedded_participants`` stores all embedded participant objects
      during bootstrap (CBT-05-005).
    - ``AppendParticipantStatusNode`` finds the participant and appends the
      status successfully.
    - M4 completes without timeout.
    """

    def test_add_participant_status_succeeds_after_bootstrap(
        self,
        dl: SqliteDataLayer,
        make_payload: Callable[..., Any],
        case_with_two_participants: tuple[
            VulnerabilityCase, CaseParticipant, CaseParticipant
        ],
    ) -> None:
        """AddParticipantStatusBT appends VFd status on finder's replica.

        Full M4 path: bootstrap → verify participant stored → receive
        Add(ParticipantStatus) from case-actor → assert VFd status on vendor
        participant.  Regression for #563.
        """
        _vfd_status_id = f"{_VENDOR_PARTICIPANT_ID}/statuses/vfd-s1"
        case, _, vendor_p = case_with_two_participants

        activity = create_case_activity(
            case, actor=_CREATOR_ID, to=[_CASE_ACTOR_ID], at=authored_at()
        )
        bootstrap_event = make_payload(activity, at=dl)

        link = _build_link()
        dl.save(link)

        # Step 1: bootstrap — store_embedded_participants saves vendor's
        # as_CaseParticipant as an independent DataLayer record (CBT-05-005).
        run_in_act(
            CreateCaseReceivedUseCase(
                dl,
                bootstrap_event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        # Step 2: confirm vendor participant is independently stored (core fix).
        stored_p = dl.read(_VENDOR_PARTICIPANT_ID)
        assert stored_p is not None, (
            "Vendor as_CaseParticipant must be stored during bootstrap (CBT-05-005)"
        )

        # Step 3: vendor self-reports its VFd status to the case actor.
        # actor=_VENDOR_ID passes SenderIsParticipantNode
        # (case.actor_participant_index contains _VENDOR_ID), and is a valid
        # non-CaseActor participant sender for this message type.
        # The status is NOT pre-created — it arrives inline in the activity, so
        # AppendParticipantStatusNode must resolve it from the fallback and
        # persist it independently.
        # A ready fix entails an accepted report (CSB-18-001), and the status
        # is accepted whole or refused whole (RSH-09-004).
        status = make(
            WireParticipantStatus,
            id_=_vfd_status_id,
            context=_CASE_ID,
            rm=RmDimension(state=RM.ACCEPTED),
            vf=VfDimension(state=CS_vf.VF),
        )
        activity = add_status_to_participant_activity(
            status,
            participant=vendor_p,
            actor=_VENDOR_ID,
            to=[_CASE_ACTOR_ID],
            at=authored_at(),
        )
        event = make_payload(
            activity, receiving_actor_id=_CASE_ACTOR_ID, at=dl
        )

        run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        # Step 4: vendor participant now has the VFd status — M4 can observe it.
        updated_p = dl.read(_VENDOR_PARTICIPANT_ID)
        assert updated_p is not None, (
            "Vendor participant must still exist after AddParticipantStatus"
        )
        updated_p = cast(as_CaseParticipant, updated_p)
        status_ids = [
            getattr(s, "id_", s) for s in updated_p.participant_statuses
        ]
        assert _vfd_status_id in status_ids, (
            "Vendor participant must have the VFd status after M4 broadcast "
            "(regression for #563)"
        )
        # The status object must also exist as an independent DataLayer record.
        stored_status = dl.read(_vfd_status_id)
        assert stored_status is not None, (
            "as_ParticipantStatus must be persisted as an independent DataLayer"
            " record by AddParticipantStatusToParticipantReceivedUseCase"
        )
