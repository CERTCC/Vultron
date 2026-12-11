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

"""Unit tests for TriggerActivityAdapter case-domain methods."""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Never
from unittest.mock import patch

import pytest
from pydantic import BaseModel, ValidationError

from test.support.case_owner import CASE_OWNER_ID
from test.support.embargo_register import activate
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.trigger_activity_adapter._base import (
    _to_wire_object,
)
from vultron.core.models.actor import VultronPerson
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_reference import CaseReferenceVisibility
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.note import VultronNote
from vultron.core.models.vulnerability_item import VulnerabilityItemId
from vultron.errors import (
    VultronActivityConstructionError,
    VultronNotFoundError,
    VultronOwnRecordMissingError,
    VultronValidationError,
)
from vultron.wire.as2 import signing
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_TransitiveActivity,
)
from vultron.wire.as2.vocab.base.objects.object_types import (
    as_Article,
    as_Note,
)
from vultron.wire.as2.vocab.objects.case_participant import (
    as_CaseParticipant,
)
from vultron.wire.as2.vocab.objects.case_status import (
    as_CaseStatus,
    as_ParticipantStatus,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_ACTOR = "https://example.org/actors/coordinator"
#: The actor whose store the adapter writes to (SIG-05-004).
STORE_OWNER = _ACTOR
_PEER = "https://example.org/actors/vendor"
#: The received ``Create(CaseProposal)`` a proposal answer names (RF-08-001).
_PROPOSAL_CREATE = "https://example.org/actors/vendor/creates/proposal-1"
_CONTEXT_ID = "https://example.org/contexts/ctx-001"


def _make_case(dl: SqliteDataLayer) -> as_VulnerabilityCase:
    case = make(
        as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, name="CVE-2025-001"
    )
    dl.create(case)
    return case


class TestCreateCase:
    def test_returns_id_and_dict(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case = _make_case(dl)

        activity_id, activity_dict = adapter.create_case(
            case_id=case.id_,
            actor=_ACTOR,
            at=authored_at(),
        )

        assert activity_id
        assert isinstance(activity_dict, str)
        assert "id" in json.loads(activity_dict)

    def test_persists_create_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case = _make_case(dl)

        activity_id, _ = adapter.create_case(
            case_id=case.id_,
            actor=_ACTOR,
            to=[_PEER],
            at=authored_at(),
        )

        assert dl.read(activity_id) is not None


class TestEngageCase:
    def test_returns_id_and_dict(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case = _make_case(dl)

        activity_id, activity_dict = adapter.engage_case(
            case_id=case.id_,
            actor=_ACTOR,
            at=authored_at(),
        )

        assert activity_id
        assert isinstance(activity_dict, str)

    def test_persists_accept_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case = _make_case(dl)

        activity_id, _ = adapter.engage_case(
            case_id=case.id_,
            actor=_ACTOR,
            to=[_PEER],
            at=authored_at(),
        )

        assert dl.read(activity_id) is not None


class TestDeferCase:
    def test_returns_id_and_dict(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case = _make_case(dl)

        activity_id, activity_dict = adapter.defer_case(
            case_id=case.id_,
            actor=_ACTOR,
            at=authored_at(),
        )

        assert activity_id
        assert isinstance(activity_dict, str)

    def test_persists_tentative_reject_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case = _make_case(dl)

        activity_id, _ = adapter.defer_case(
            case_id=case.id_,
            actor=_ACTOR,
            to=[_PEER],
            at=authored_at(),
        )

        assert dl.read(activity_id) is not None


class TestAddObjectToCase:
    @pytest.mark.spec("CS-13-002")
    def test_the_add_is_authored_at_the_acts_instant(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case = _make_case(dl)
        note = make(as_Note, name="Finding", content="details")
        dl.create(note)
        at = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)

        _, activity_dict = adapter.add_object_to_case(
            actor=_ACTOR,
            object_id=note.id_,
            case_id=case.id_,
            to=[_PEER],
            at=at,
        )

        body = json.loads(activity_dict)
        assert datetime.fromisoformat(body["published"]) == at
        assert datetime.fromisoformat(body["updated"]) == at

    def test_returns_id_and_dict(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case = _make_case(dl)
        note = make(as_Note, name="Finding", content="details")
        dl.create(note)

        activity_id, activity_dict = adapter.add_object_to_case(
            actor=_ACTOR,
            object_id=note.id_,
            case_id=case.id_,
            to=[_PEER],
            at=authored_at(),
        )

        assert activity_id
        assert isinstance(activity_dict, str)

    def test_persists_add_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case = _make_case(dl)
        note = make(as_Note, name="Finding", content="details")
        dl.create(note)

        activity_id, _ = adapter.add_object_to_case(
            actor=_ACTOR,
            object_id=note.id_,
            case_id=case.id_,
            to=[_PEER],
            at=authored_at(),
        )

        assert dl.read(activity_id) is not None

    @pytest.mark.spec("PCR-08-005")
    def test_addresses_add_to_given_recipients(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case = _make_case(dl)
        note = make(as_Note, name="Finding", content="details")
        dl.create(note)

        activity_id, _ = adapter.add_object_to_case(
            actor=_ACTOR,
            object_id=note.id_,
            case_id=case.id_,
            to=[_PEER],
            at=authored_at(),
        )

        activity = dl.read(activity_id)
        assert activity is not None
        assert getattr(activity, "to", None) == [_PEER]


class TestAddObjectToCaseSemantics:
    """The sender-side refusal reads the Add as a receiver would (TRIG-10-001)."""

    @pytest.mark.parametrize(
        ("make_object", "semantics"),
        [
            pytest.param(
                lambda case_id: make(as_Note, name="N", content="c"),
                MessageSemantics.ADD_NOTE_TO_CASE,
                id="note",
            ),
            pytest.param(
                lambda case_id: make(
                    as_VulnerabilityReport, name="R", content="c"
                ),
                MessageSemantics.ADD_REPORT_TO_CASE,
                id="report",
            ),
        ],
    )
    @pytest.mark.spec("TRIG-10-001")
    def test_routable_type_returns_its_semantics(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        make_object: Callable[..., Any],
        semantics: MessageSemantics,
    ) -> None:
        case = _make_case(dl)
        obj = make_object(case.id_)
        dl.create(obj)

        assert (
            adapter.add_object_to_case_semantics(
                object_id=obj.id_, case_id=case.id_, at=authored_at()
            )
            == semantics
        )

    @pytest.mark.parametrize(
        "make_object",
        [
            pytest.param(
                lambda case_id: make(as_Article, name="A", content="c"),
                id="no-add-pattern",
            ),
            pytest.param(
                lambda case_id: make(
                    as_EmbargoEvent,
                    context=case_id,
                    end_time=days_from_now(45),
                ),
                id="embargo-event",
            ),
            pytest.param(
                lambda case_id: make(
                    as_CaseParticipant, attributed_to=_PEER, context=case_id
                ),
                id="case-participant",
            ),
            pytest.param(
                lambda case_id: make(as_CaseStatus, context=case_id),
                id="case-status",
            ),
            pytest.param(
                # An Add(ParticipantStatus) targeting a case URI matches the
                # participant-status pattern, whose target is permissive;
                # it is still not an addition to the case.
                lambda case_id: make(as_ParticipantStatus, context=case_id),
                id="participant-status",
            ),
        ],
    )
    @pytest.mark.spec("TRIG-10-001", "VAM-01-020")
    def test_refused_type_raises_and_persists_nothing(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        make_object: Callable[..., Any],
    ) -> None:
        case = _make_case(dl)
        obj = make_object(case.id_)
        dl.create(obj)
        before = len(dl.outbox_list())

        with pytest.raises(VultronValidationError, match="cannot be added"):
            adapter.add_object_to_case_semantics(
                object_id=obj.id_, case_id=case.id_, at=authored_at()
            )

        assert len(dl.outbox_list()) == before

    def test_missing_case_raises_not_found(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        note = make(as_Note, name="N", content="c")
        dl.create(note)

        with pytest.raises(VultronNotFoundError):
            adapter.add_object_to_case_semantics(
                object_id=note.id_,
                case_id="urn:test:absent-case",
                at=authored_at(),
            )


_TO_WIRE_OBJECT_PATH = (
    "vultron.adapters.driven.trigger_activity_adapter.cases._to_wire_object"
)


class TestAddObjectToCaseConversionBranch:
    """Tests for the core→wire conversion path in add_object_to_case."""

    def _patched_read(
        self, dl: SqliteDataLayer, fake_id: str, fake_obj: object
    ) -> Callable[..., object]:
        """Return side_effect that serves fake_obj for fake_id, real dl otherwise."""
        original = dl.read

        def _side_effect(id_: str, *args: Any, **kwargs: Any) -> object:
            if id_ == fake_id:
                return fake_obj
            return original(id_, *args, **kwargs)

        return _side_effect

    def test_core_object_converted_to_wire_type(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """Successful core→wire conversion: non-as_Object is looked up and from_core called."""
        from vultron.core.models.case import VulnerabilityCase

        case = _make_case(dl)
        fake_id = "urn:test:core-vuln-case-1"
        core_obj = make(VulnerabilityCase, attributed_to=_ACTOR)

        with patch.object(
            dl, "read", side_effect=self._patched_read(dl, fake_id, core_obj)
        ):
            activity_id, activity_dict = adapter.add_object_to_case(
                actor=_ACTOR,
                object_id=fake_id,
                case_id=case.id_,
                to=[_PEER],
                at=authored_at(),
            )

        assert activity_id
        assert isinstance(activity_dict, str)

    def test_non_as2_object_raises_construction_error(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """An object that is neither ``as_Object`` nor ``CoreObject`` is refused."""
        case = _make_case(dl)
        fake_id = "urn:test:unregistered-1"

        class _UnknownDomainObj:
            pass

        with patch.object(
            dl,
            "read",
            side_effect=self._patched_read(dl, fake_id, _UnknownDomainObj()),
        ):
            with pytest.raises(
                VultronActivityConstructionError,
                match="'_UnknownDomainObj' is not an AS2 object",
            ):
                adapter.add_object_to_case(
                    actor=_ACTOR,
                    object_id=fake_id,
                    case_id=case.id_,
                    to=[_PEER],
                    at=authored_at(),
                )

    def test_core_record_raises_construction_error(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """A ``CoreRecord`` bookkeeping type has no AS2 form and is refused.

        ``VultronOfferRecord`` declares a ``type`` and is registered in
        ``CORE_TYPE_MAP``, so the class-name lookup this replaced found it and
        let it through to ``as_Add`` (ISSUE-3565).
        """
        from vultron.core.models.offer_record import VultronOfferRecord

        case = _make_case(dl)
        fake_id = "urn:test:offer-record-1"
        record = VultronOfferRecord(
            id_=fake_id,
            offer_id="urn:test:offer-1",
            report_id="urn:test:report-1",
            offer_actor_id=_ACTOR,
        )

        with patch.object(
            dl, "read", side_effect=self._patched_read(dl, fake_id, record)
        ):
            with pytest.raises(
                VultronActivityConstructionError,
                match="'VultronOfferRecord' is not an AS2 object",
            ):
                adapter.add_object_to_case(
                    actor=_ACTOR,
                    object_id=fake_id,
                    case_id=case.id_,
                    to=[_PEER],
                    at=authored_at(),
                )

    def test_core_only_class_error_names_its_type(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """A core class registered as its own wire class, but with no wire
        ``type`` (the abstract ``CoreActor``), fails with its type named.

        ``as_Add`` admits any ``CoreObject`` under ADR-0099, so the refusal is
        ``_to_wire_object``'s, not a Pydantic rejection of the ``Add``.
        """
        from vultron.core.models import CoreActor

        case = _make_case(dl)
        fake_id = "urn:test:core-actor-1"
        core_actor = make(CoreActor, id_=fake_id, name="Some Actor")

        with patch.object(
            dl,
            "read",
            side_effect=self._patched_read(dl, fake_id, core_actor),
        ):
            with pytest.raises(
                VultronActivityConstructionError,
                match="'CoreActor' declares no wire type",
            ):
                adapter.add_object_to_case(
                    actor=_ACTOR,
                    object_id=fake_id,
                    case_id=case.id_,
                    to=[_PEER],
                    at=authored_at(),
                )

    def test_missing_object_raises_not_found(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """A dl.read miss is a not-found error, not a vocabulary error.

        Before #3437 the ``None`` fell through to the vocabulary lookup and
        surfaced as "no wire class registered for 'NoneType'".
        """
        case = _make_case(dl)

        with pytest.raises(VultronNotFoundError) as exc_info:
            adapter.add_object_to_case(
                actor=_ACTOR,
                object_id="urn:test:absent-1",
                case_id=case.id_,
                to=[_PEER],
                at=authored_at(),
            )

        assert exc_info.value.resource_id == "urn:test:absent-1"
        assert "NoneType" not in str(exc_info.value)

    def test_add_construction_failure_raises_construction_error(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """A ValidationError from as_Add crosses the port as a VultronError."""
        case = _make_case(dl)
        note = make(as_Note, name="Finding", content="details")
        dl.create(note)

        class _NotAnAS2Object:
            pass

        with patch(_TO_WIRE_OBJECT_PATH, return_value=_NotAnAS2Object()):
            with pytest.raises(
                VultronActivityConstructionError,
                match="cannot be carried in an Add activity",
            ) as exc_info:
                adapter.add_object_to_case(
                    actor=_ACTOR,
                    object_id=note.id_,
                    case_id=case.id_,
                    to=[_PEER],
                    at=authored_at(),
                )

        assert isinstance(exc_info.value.__cause__, ValidationError)


class TestToWireObject:
    """Tests for the shared generic core→wire helper in ``_base``."""

    def test_none_raises_not_found(self) -> None:
        with pytest.raises(VultronNotFoundError, match="urn:test:absent-2"):
            _to_wire_object(None, "urn:test:absent-2")

    def test_as_object_returned_unchanged(self) -> None:
        note = make(as_Note, name="Finding", content="details")

        assert _to_wire_object(note, note.id_) is note

    @pytest.mark.spec("ARCH-23-002")
    @pytest.mark.parametrize(
        "core_obj",
        [
            pytest.param(
                make(VulnerabilityCase, attributed_to=_ACTOR),
                id="paired-VulnerabilityCase",
            ),
            pytest.param(
                make(VultronPerson, name="Pat"),
                id="class-name-differs-from-type-VultronPerson",
            ),
            pytest.param(
                make(VultronNote, content="details"), id="unpaired-VultronNote"
            ),
        ],
    )
    def test_core_object_is_carried_as_itself(
        self, core_obj: VulnerabilityCase | VultronNote | VultronPerson
    ) -> None:
        """A ``CoreObject`` is its own wire form (ARCH-25-003, ADR-0099).

        No counterpart is resolved by class name: that lookup matched
        ``WIRE_TYPE_MAP`` only by coincidence (``VulnerabilityCase``) and
        otherwise found the class itself through the core-map fallback
        (``VultronPerson``, ``VultronNote``), which ARCH-23-002 forbids and
        VM-06-013 no longer offers by default (ISSUE-3565).
        """
        assert _to_wire_object(core_obj, core_obj.id_) is core_obj

    @pytest.mark.spec("ARCH-23-002")
    def test_package_does_not_resolve_a_wire_counterpart(self) -> None:
        """No module in the package names a type registry or its lookups.

        A class-name counterpart lookup needs one of these to look the name up
        in, so naming none of them is what keeps ``_to_wire_object`` — and any
        sibling — from reintroducing it (ISSUE-3694). Import aliases are
        checked too, so ``import find_in_vocabulary as f`` is still caught.
        """
        import vultron.adapters.driven.trigger_activity_adapter as package
        from test.support.source_names import (
            REGISTRY_LOOKUP_NAMES,
            package_modules,
            referenced_names,
        )

        modules = package_modules(package)
        assert len(modules) > 1, "fixture must scan the package's submodules"

        found = {
            module.__name__: hits
            for module in modules
            if (hits := referenced_names(module) & REGISTRY_LOOKUP_NAMES)
        }
        assert found == {}


def _make_owned_case(dl: SqliteDataLayer) -> as_VulnerabilityCase:
    """A case with an owner, so it has a genesis hash to anchor its ledger."""
    case = make(
        as_VulnerabilityCase, name="CVE-2025-001", attributed_to=_ACTOR
    )
    dl.create(case)
    return case


class TestAnnounceVulnerabilityCase:
    @pytest.mark.spec("SIG-01-001")
    def test_a_body_that_cannot_be_signed_leaves_nothing_stored(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Sealing signs the body, so a refused signature stores no Announce."""
        from vultron.adapters import outbox_sealed_body
        from vultron.wire.as2.errors import VultronUnsignableJsonError

        def _refuse(
            _activity: BaseModel, _owner_id: str, _find: object = None
        ) -> Never:
            raise VultronUnsignableJsonError("value cannot be canonicalized")

        monkeypatch.setattr(
            outbox_sealed_body, "signed_outbound_body", _refuse
        )
        case = _make_owned_case(dl)

        with pytest.raises(VultronUnsignableJsonError):
            adapter.announce_vulnerability_case(
                case_id=case.id_,
                actor=_ACTOR,
                context_id=case.id_,
                to=[_PEER],
                in_reply_to=None,
                at=authored_at(),
            )

        assert dl.list_objects("Announce") == []

    def test_returns_activity_id(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case = _make_case(dl)

        activity_id = adapter.announce_vulnerability_case(
            case_id=case.id_,
            actor=_ACTOR,
            context_id=_CONTEXT_ID,
            to=[_PEER],
            in_reply_to=None,
            at=authored_at(),
        )

        assert activity_id

    def test_persists_announce_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case = _make_case(dl)

        activity_id = adapter.announce_vulnerability_case(
            case_id=case.id_,
            actor=_ACTOR,
            context_id=_CONTEXT_ID,
            to=[_PEER],
            in_reply_to=None,
            at=authored_at(),
        )

        assert dl.read(activity_id) is not None

    @pytest.mark.spec("SYNC-16-005")
    def test_an_empty_ledger_copy_names_the_genesis_position(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """No entry yet: the copy is at index -1 and the case's genesis hash."""
        from vultron.adapters.outbox_sealed_body import read_sealed_body_dict

        case = _make_owned_case(dl)

        activity_id = adapter.announce_vulnerability_case(
            case_id=case.id_,
            actor=_ACTOR,
            context_id=case.id_,
            to=[_PEER],
            in_reply_to=None,
            at=authored_at(),
        )

        body = read_sealed_body_dict(dl, activity_id)
        assert body is not None
        assert body["object"]["ledgerPosition"] == {
            "logIndex": -1,
            "entryHash": case.genesis_hash,
        }


class TestCaseOnTheWireCarriesItsParticipants:
    """CBT-05-005 / CBT-01-007 / AKM-02-004: a case put on the wire carries
    its participants inline, not as ids (CBT-01-007 at the bootstrap), and the
    reports its sender holds (AKM-02-004, a prototype choice at the bootstrap).

    The recipient of a bootstrap ``Create`` or ``Announce`` stores each embedded
    participant as its own record; with ids alone it has no participant at
    ``RM.RECEIVED`` to validate and no CASE_MANAGER participant to route its
    reply to — the vendor's validate-report trigger failed with "no routable
    recipients" and "RM.START -> RM.VALID" in the rcvcv demo once the outbox
    stopped expanding them at delivery time (#3923).
    """

    @staticmethod
    def _case_with_participant_ids(
        dl: SqliteDataLayer,
    ) -> tuple[VulnerabilityCase, set[str], str]:
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.enums.roles import CVDRole
        from vultron.wire.as2.vocab.objects.vulnerability_report import (
            as_VulnerabilityReport,
        )

        case_id = "https://example.org/cases/wire-participants"
        manager = make(
            CaseParticipant,
            context=case_id,
            attributed_to=_ACTOR,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        vendor = make(
            CaseParticipant,
            context=case_id,
            attributed_to=_PEER,
            case_roles=[CVDRole.VENDOR],
        )
        report = make(
            as_VulnerabilityReport, name="CVE-2025-030", content="PoC"
        )
        for obj in (manager, vendor, report):
            dl.create(obj)
        case = make(
            as_VulnerabilityCase,
            id_=case_id,
            name="CVE-2025-030",
            attributed_to=_ACTOR,
            case_participants=[str(manager.id_), str(vendor.id_)],
            actor_participant_index={
                _ACTOR: str(manager.id_),
                _PEER: str(vendor.id_),
            },
            vulnerability_reports=[str(report.id_)],
        )
        dl.create(case)
        return case, {str(manager.id_), str(vendor.id_)}, str(report.id_)

    @staticmethod
    def _sealed_case(dl: SqliteDataLayer, activity_id: str) -> dict[str, Any]:
        from vultron.adapters.outbox_sealed_body import read_sealed_body_dict

        body = read_sealed_body_dict(dl, activity_id)
        assert body is not None
        return body["object"]

    @pytest.mark.spec("CBT-05-005")
    @pytest.mark.spec("CBT-01-007")
    @pytest.mark.spec("AKM-02-004")
    def test_create_case_carries_participants_and_reports(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case, participant_ids, report_id = self._case_with_participant_ids(dl)

        activity_id, _ = adapter.create_case(
            case_id=case.id_, actor=_ACTOR, to=[_PEER], at=authored_at()
        )

        wire_case = self._sealed_case(dl, activity_id)
        carried = wire_case["caseParticipants"]
        assert all(
            isinstance(p, dict) and p["type"] == "CaseParticipant"
            for p in carried
        ), carried
        assert {p["id"] for p in carried} == participant_ids
        [report] = wire_case["vulnerabilityReports"]
        assert report["id"] == report_id
        assert report["content"] == "PoC"

    @pytest.mark.spec("VM-10-005")
    @pytest.mark.spec("AKM-02-004")
    @pytest.mark.parametrize("verb", ["create", "announce"])
    def test_the_carried_case_is_one_document(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer, verb: str
    ) -> None:
        """The case and the objects it carries render inside the activity:
        no nested ``@context``, and the reports only under
        ``vulnerabilityReports`` (#6046)."""
        case, _, report_id = self._case_with_participant_ids(dl)
        if verb == "create":
            activity_id, _ = adapter.create_case(
                case_id=case.id_, actor=_ACTOR, to=[_PEER], at=authored_at()
            )
        else:
            activity_id = adapter.announce_vulnerability_case(
                case_id=case.id_,
                actor=_ACTOR,
                context_id=case.id_,
                to=[_PEER],
                in_reply_to=None,
                at=authored_at(),
            )

        from vultron.adapters.outbox_sealed_body import read_sealed_body_dict

        body = read_sealed_body_dict(dl, activity_id)
        assert body is not None
        assert "@context" in body, "the activity itself carries the context"
        wire_case = body["object"]
        assert "vulnerability_reports" not in wire_case
        [report] = wire_case["vulnerabilityReports"]
        assert report["id"] == report_id
        carried = [wire_case, report, *wire_case["caseParticipants"]]
        # A signed object adds only the data-integrity context its own proof
        # needs (SIG-01-005), never the activity's (VM-10-004).
        own_proof_only = [signing.DATA_INTEGRITY_CONTEXT]
        assert [
            obj["id"]
            for obj in carried
            if obj.get("@context", own_proof_only) != own_proof_only
        ] == []

    @pytest.mark.spec("CBT-01-007")
    def test_create_case_refuses_a_participant_the_sender_cannot_read(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """The bootstrap carries each participant record inline, so a case
        naming one the sender's own store lacks is not sent with a bare id."""
        from vultron.errors import VultronValidationError

        case, participant_ids, _ = self._case_with_participant_ids(dl)
        assert dl.delete("CaseParticipant", sorted(participant_ids)[0])

        with pytest.raises(VultronValidationError, match="CBT-01-007"):
            adapter.create_case(
                case_id=case.id_, actor=_ACTOR, to=[_PEER], at=authored_at()
            )
        assert dl.outbox_list() == []

    @pytest.mark.spec("CBT-01-007")
    def test_create_case_names_a_report_the_sender_cannot_read_by_id(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The bootstrap requires its participant records inline, not its
        reports: the receiver offered the report, so it already holds it.  A
        case naming a report the sender's own store lacks is sent with the
        report's id and a WARNING, its participants still inline."""
        case, participant_ids, report_id = self._case_with_participant_ids(dl)
        assert dl.delete("VulnerabilityReport", report_id)

        with caplog.at_level("WARNING"):
            activity_id, _ = adapter.create_case(
                case_id=case.id_, actor=_ACTOR, to=[_PEER], at=authored_at()
            )

        wire_case = self._sealed_case(dl, activity_id)
        assert wire_case["vulnerabilityReports"] == [report_id]
        carried = wire_case["caseParticipants"]
        assert {p["id"] for p in carried} == participant_ids
        assert all(p["type"] == "CaseParticipant" for p in carried)
        assert any(
            report_id in r.message and "cannot be carried inline" in r.message
            for r in caplog.records
        )

    @pytest.mark.spec("SYNC-16-006")
    @pytest.mark.spec("PCR-02-004")
    def test_an_inline_participant_is_carried_as_the_store_holds_it(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """A case that holds a participant inline carries the stored record,
        not the snapshot it took in: a replica that judges the copy current
        replaces its own participants with what the copy carries."""
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.enums.roles import CVDRole

        case_id = "https://example.org/cases/wire-inline-participant"
        snapshot = make(
            CaseParticipant,
            context=case_id,
            attributed_to=_PEER,
            case_roles=[CVDRole.VENDOR],
        )
        current = snapshot.model_copy(
            update={"case_roles": [CVDRole.VENDOR, CVDRole.COORDINATOR]}
        )
        dl.create(current)
        case = make(
            as_VulnerabilityCase,
            id_=case_id,
            name="CVE-2025-031",
            attributed_to=_ACTOR,
            case_participants=[snapshot],
        )
        dl.create(case)

        activity_id = adapter.announce_vulnerability_case(
            case_id=case_id,
            actor=_ACTOR,
            context_id=case_id,
            to=[_PEER],
            in_reply_to=None,
            at=authored_at(),
        )

        [carried] = self._sealed_case(dl, activity_id)["caseParticipants"]
        assert carried["id"] == snapshot.id_
        assert set(carried["caseRoles"]) == {
            str(CVDRole.VENDOR),
            str(CVDRole.COORDINATOR),
        }

    @pytest.mark.spec("AKM-02-004")
    def test_announce_carries_participants(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case, participant_ids, _ = self._case_with_participant_ids(dl)

        activity_id = adapter.announce_vulnerability_case(
            case_id=case.id_,
            actor=_ACTOR,
            context_id=case.id_,
            to=[_PEER],
            in_reply_to=None,
            at=authored_at(),
        )

        carried = self._sealed_case(dl, activity_id)["caseParticipants"]
        assert {p["id"] for p in carried} == participant_ids
        assert all(p["type"] == "CaseParticipant" for p in carried)

    def test_the_stored_case_still_holds_ids(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """Carrying is done on a copy: the store keeps its reference shape."""
        case, participant_ids, _ = self._case_with_participant_ids(dl)

        adapter.create_case(
            case_id=case.id_, actor=_ACTOR, to=[_PEER], at=authored_at()
        )

        stored = dl.read(case.id_)
        assert isinstance(stored, VulnerabilityCase)
        assert {
            p if isinstance(p, str) else p.id_
            for p in stored.case_participants
        } == participant_ids

    def test_a_participant_the_store_lacks_stays_an_id(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Outside the bootstrap a sender-side gap is carried as it stands,
        with a WARNING; the bootstrap ``Create`` refuses it instead
        (``test_create_case_refuses_a_participant_the_sender_cannot_read``)."""
        case = make(
            as_VulnerabilityCase,
            name="CVE-2025-031",
            attributed_to=_ACTOR,
            case_participants=["https://example.org/participants/absent"],
        )
        dl.create(case)

        with caplog.at_level("WARNING"):
            activity_id = adapter.announce_vulnerability_case(
                case_id=case.id_,
                actor=_ACTOR,
                context_id=case.id_,
                to=[_PEER],
                in_reply_to=None,
                at=authored_at(),
            )

        assert self._sealed_case(dl, activity_id)["caseParticipants"] == [
            "https://example.org/participants/absent"
        ]
        assert any(
            "cannot be carried inline" in r.message for r in caplog.records
        )

    @pytest.mark.spec("EMB-18-003")
    def test_the_active_embargo_is_carried_inline(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        case = make(
            as_VulnerabilityCase, name="CVE-2025-032", attributed_to=_ACTOR
        )
        embargo = make(
            EmbargoEvent,
            id_=f"{case.id_}/embargo_events/e1",
            context=case.id_,
            end_time=days_from_now(45),
        )
        dl.create(embargo)
        activate(case, embargo)
        dl.create(case)

        activity_id, _ = adapter.create_case(
            case_id=case.id_, actor=_ACTOR, to=[_PEER], at=authored_at()
        )

        (carried,) = self._sealed_case(dl, activity_id)["embargoRegister"]
        assert isinstance(carried, dict)
        assert carried["id"] == embargo.id_


class TestAnnounceVulnerabilityCaseEmbedsEveryReport:
    """AKM-02-004: the Announce embeds each report the case names, or is not
    sent.  The sealed body is delivered as built, so a bare reference here
    would reach a recipient that cannot resolve it."""

    def _case_naming(
        self, dl: SqliteDataLayer, report_ids: list[str] | list[Any]
    ) -> VulnerabilityCase:
        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            name="CVE-2025-020",
        )
        case.vulnerability_reports.extend(report_ids)
        dl.create(case)
        return case

    @pytest.mark.spec("AKM-02-004")
    def test_a_report_the_store_lacks_fails_the_announce(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        missing = "https://example.org/reports/not-in-this-store"
        case = self._case_naming(dl, [missing])

        with pytest.raises(VultronOwnRecordMissingError) as raised:
            adapter.announce_vulnerability_case(
                case_id=case.id_,
                actor=_ACTOR,
                context_id=_CONTEXT_ID,
                to=[_PEER],
                in_reply_to=None,
                at=authored_at(),
            )

        # The error names the report the store lacks (EH-04-001, #7122).
        assert raised.value.resource_type == "VulnerabilityReport"
        assert raised.value.resource_id == missing
        assert f"'{missing}'" in str(raised.value)
        assert dl.outbox_list() == []

    @pytest.mark.spec("EH-04-001")
    def test_a_record_of_another_type_fails_the_announce_naming_it(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """A report id whose stored record is not a report raises the
        missing-record error naming the id, not an ``AttributeError`` from a
        conversion the class does not have (#7122)."""
        note = make(as_Note, name="not a report", content="text")
        dl.create(note)
        case = self._case_naming(dl, [note.id_])

        with pytest.raises(VultronOwnRecordMissingError) as raised:
            adapter.announce_vulnerability_case(
                case_id=case.id_,
                actor=_ACTOR,
                context_id=_CONTEXT_ID,
                to=[_PEER],
                in_reply_to=None,
                at=authored_at(),
            )

        assert raised.value.resource_type == "VulnerabilityReport"
        assert raised.value.resource_id == note.id_
        assert dl.outbox_list() == []

    @pytest.mark.spec("AKM-02-004")
    def test_a_held_report_is_embedded_inline(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        from vultron.wire.as2.vocab.objects.vulnerability_report import (
            as_VulnerabilityReport,
        )

        report = make(
            as_VulnerabilityReport, name="CVE-2025-020", content="PoC"
        )
        dl.create(report)
        case = self._case_naming(dl, [report.id_])

        activity_id = adapter.announce_vulnerability_case(
            case_id=case.id_,
            actor=_ACTOR,
            context_id=_CONTEXT_ID,
            to=[_PEER],
            in_reply_to=None,
            at=authored_at(),
        )

        from vultron.adapters.outbox_sealed_body import read_sealed_body_dict

        body = read_sealed_body_dict(dl, activity_id)
        assert body is not None
        [embedded] = body["object"]["vulnerabilityReports"]
        assert embedded["id"] == report.id_
        assert embedded["content"] == "PoC"

    @pytest.mark.spec("AKM-02-004", "CM-05-021")
    def test_held_items_and_references_are_embedded_inline(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """A participant seeded from the Announce cannot read the case's
        items and references unless they travel with it."""
        from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
        from vultron.core.models.case_reference import CaseReference
        from vultron.core.models.vulnerability_item import VulnerabilityItem

        item = make(
            VulnerabilityItem, ids=[VulnerabilityItemId.cve("CVE-2026-0001")]
        )
        ref = make(
            CaseReference,
            url={"href": "https://example.org/a"},
            visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
        )
        dl.create(item)
        dl.create(ref)
        case = self._case_naming(dl, [])
        case.vulnerability_items.append(item.id_)
        case.case_references.append(ref.id_)
        dl.save(case)

        activity_id = adapter.announce_vulnerability_case(
            case_id=case.id_,
            actor=_ACTOR,
            context_id=_CONTEXT_ID,
            to=[_PEER],
            in_reply_to=None,
            at=authored_at(),
        )

        body = read_sealed_body_dict(dl, activity_id)
        assert body is not None
        [carried_item] = body["object"]["vulnerabilityItems"]
        [carried_ref] = body["object"]["caseReferences"]
        assert (carried_item["id"], carried_item["ids"][0]["identifier"]) == (
            item.id_,
            "CVE-2026-0001",
        )
        assert carried_ref["url"]["href"] == "https://example.org/a"


class TestRejectCaseProposal:
    """CP-05-004: the case actor service's refusal of a proposal."""

    @staticmethod
    def _proposal_dict(*, attributed_to: str = _PEER) -> dict:
        from vultron.wire.as2.vocab.objects.case_proposal import (
            as_CaseProposal,
        )
        from vultron.wire.as2.vocab.objects.vulnerability_report import (
            as_VulnerabilityReport,
        )

        proposal = make(
            as_CaseProposal,
            attributed_to=attributed_to,
            object_=make(as_VulnerabilityReport, attributed_to=_PEER),
            target=_ACTOR,
        )
        return proposal.model_dump(
            mode="json", by_alias=True, serialize_as_any=True
        )

    def test_returns_id_and_json(
        self, adapter: TriggerActivityAdapter
    ) -> None:
        activity_id, activity_json = adapter.reject_case_proposal(
            actor=_ACTOR,
            proposal=self._proposal_dict(),
            to=[_PEER],
            in_reply_to=_PROPOSAL_CREATE,
            at=authored_at(),
        )

        assert activity_id
        payload = json.loads(activity_json)
        assert payload["type"] == "Reject"
        assert payload["object"]["type"] == "CaseProposal"

    def test_persists_the_activity_and_the_proposal(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        proposal = self._proposal_dict()

        activity_id, _ = adapter.reject_case_proposal(
            actor=_ACTOR,
            proposal=proposal,
            to=[_PEER],
            in_reply_to=_PROPOSAL_CREATE,
            at=authored_at(),
        )

        # Storage dehydrates an inline Activity sub-field to its URI, so the
        # proposal has to be stored for the read-back to resolve it (AKM-03-003).
        assert dl.read(activity_id) is not None
        assert dl.read(proposal["id"]) is not None

    def test_read_back_keeps_the_proposal_inline(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        proposal = self._proposal_dict()

        activity_id, _ = adapter.reject_case_proposal(
            actor=_ACTOR,
            proposal=proposal,
            to=[_PEER],
            in_reply_to=_PROPOSAL_CREATE,
            at=authored_at(),
        )

        stored = dl.read(activity_id)
        assert isinstance(stored, as_TransitiveActivity)
        assert not isinstance(stored.object_, str), (
            "a bare URI is unreadable to the vendor (AKM-03-003)"
        )
        assert stored.object_.id_ == proposal["id"]

    def test_addresses_the_proposer_when_no_recipients_given(
        self, adapter: TriggerActivityAdapter
    ) -> None:
        """The proposing vendor is the only party owed the refusal."""
        _, activity_json = adapter.reject_case_proposal(
            actor=_ACTOR,
            proposal=self._proposal_dict(),
            in_reply_to=_PROPOSAL_CREATE,
            at=authored_at(),
        )

        assert json.loads(activity_json)["to"] == [_PEER]

    def test_refuses_a_proposal_that_names_no_proposer(
        self, adapter: TriggerActivityAdapter
    ) -> None:
        """attributed_to is required, so there is always a vendor to address.

        CP-01-003 makes the field mandatory on the wire model, which is why the
        adapter needs no separate "no recipient" guard: a proposal that could not
        be addressed never validates.

        The refusal surfaces as a ``VultronValidationError``, not a raw
        ``ValidationError`` or a construction error. The proposal is
        peer-supplied, so a malformed one refuses the sender's message;
        ``BTBridge`` classifies any error but a ``VultronRefusalError``
        escaping a node as ``internal_error=True``, which would report another
        actor's bad message as a fault in this service (BTND-09-004).
        """
        proposal = self._proposal_dict()
        proposal.pop("attributedTo", None)
        proposal.pop("attributed_to", None)

        with pytest.raises(VultronValidationError, match="as_CaseProposal"):
            adapter.reject_case_proposal(
                actor=_ACTOR,
                proposal=proposal,
                in_reply_to=_PROPOSAL_CREATE,
                at=authored_at(),
            )

    def test_duplicate_proposal_does_not_abort_the_reject(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """A proposal already in the store is reused, not treated as an error."""
        proposal = self._proposal_dict()
        adapter.reject_case_proposal(
            actor=_ACTOR,
            proposal=proposal,
            to=[_PEER],
            in_reply_to=_PROPOSAL_CREATE,
            at=authored_at(),
        )

        second_id, _ = adapter.reject_case_proposal(
            actor=_ACTOR,
            proposal=proposal,
            to=[_PEER],
            in_reply_to=_PROPOSAL_CREATE,
            at=authored_at(),
        )

        assert dl.read(second_id) is not None
