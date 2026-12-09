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

"""Tests for the CASE_MANAGER's ledger-record activities (``ledger.py``).

Each ``record_*`` method builds the activity a ledger entry records, as the
CASE_MANAGER, and seals it; the sealed blob is the entry's
``payloadSnapshot``, verbatim (VM-08-003, CLP-07-013).  These replace the
snapshot dicts core used to assemble itself (#3743).
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest

from test.support.ledger_labels import registry_label
from test.support.objects import authored_at, make, with_times
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.trigger_activity_adapter.ledger import (
    _LedgerRecordsMixin,
)
from vultron.core.behaviors.sync.nodes.canonical_entry import (
    _validate_canonical_entry,
)
from vultron.core.models._helpers import parse_published
from vultron.core.models._helpers.inbound import without_proofs
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_reference import (
    CaseReference,
    CaseReferenceVisibility,
)
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.product import Product
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.vulnerability_item import (
    VulnerabilityItem,
    VulnerabilityItemId,
)
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.errors import VultronOwnRecordMissingError
from vultron.wire.as2.parser import parse_inline_object
from vultron.wire.as2.vocab.base.registry import (
    resolve_wire_type,
    resolved_wire_type_name,
)

VENDOR_ID = "https://example.org/actors/vendor"
EMBARGO_ID = "https://example.org/embargoes/urn:uuid:embargo-1"


def _consent_row(state: EmbargoConsentState) -> EmbargoConsent:
    """The vendor's consent row, as a consent-row entry carries it."""
    return EmbargoConsent(
        embargo_id=EMBARGO_ID,
        state=state,
        attributed_to=VENDOR_ID,
    )


CASE_ACTOR_ID = "https://example.org/actors/case-actor"
#: The actor whose store the adapter writes to (SIG-05-004).
STORE_OWNER = CASE_ACTOR_ID
CASE_ID = "https://example.org/cases/urn:uuid:snapshot-test"
REPORT_ID = "https://example.org/reports/urn:uuid:report-1"
OFFER_ID = "https://example.org/activities/urn:uuid:offer-1"
#: The received act a commit-caused record names (ADR-0204, CM-24-023).
CAUSE_ID = "https://example.org/activities/urn:uuid:received-accept-1"
#: A creation-time embargo, built once so two builds of its record compare.
_EMBARGO = make(
    EmbargoEvent,
    id_=f"{CASE_ID}/embargo_events/default",
    context=CASE_ID,
    start_time=datetime(2026, 1, 1, tzinfo=UTC),
    end_time=datetime(2026, 4, 1, tzinfo=UTC),
)


@pytest.fixture
def vendor_actor(dl: SqliteDataLayer) -> VultronService:
    actor = make(VultronService, id_=VENDOR_ID, name="Vendor Co")
    dl.create(actor)
    return actor


@pytest.fixture
def report(dl: SqliteDataLayer) -> VulnerabilityReport:
    r = make(VulnerabilityReport, id_=REPORT_ID, name="Test Report")
    dl.create(r)
    return r


@pytest.fixture
def participant(dl: SqliteDataLayer) -> CaseParticipant:
    p = make(
        CaseParticipant,
        id_=f"{CASE_ID}/participants/vendor",
        attributed_to=VENDOR_ID,
        context=CASE_ID,
        name="Vendor participant",
    )
    dl.create(p)
    return p


@pytest.fixture
def case(
    dl: SqliteDataLayer,
    vendor_actor: VultronService,
    report: VulnerabilityReport,
    participant: CaseParticipant,
) -> VulnerabilityCase:
    c = make(
        VulnerabilityCase,
        id_=CASE_ID,
        attributed_to=VENDOR_ID,
        name="Snapshot Test Case",
    )
    c.vulnerability_reports.append(REPORT_ID)
    c.add_participant(participant)
    dl.save(c)
    return c


Recipe = Callable[[TriggerActivityAdapter], tuple[str, str]]

#: The id the creation's ``Create(VulnerabilityCase)`` is built under.
GENESIS_ID = f"{CASE_ID}/activities/create"


def _built_create(adapter: TriggerActivityAdapter) -> str:
    """Build the creation's ``Create`` as the create-case trigger does."""
    activity_id, _ = adapter.create_case(
        case_id=CASE_ID, actor=CASE_ACTOR_ID, id_=GENESIS_ID, at=authored_at()
    )
    return activity_id


@pytest.fixture
def recipes(
    case: VulnerabilityCase,
    report: VulnerabilityReport,
    participant: CaseParticipant,
) -> dict[str, Recipe]:
    """One call per ``record_*`` method, keyed by method name."""
    status = case.case_statuses[0]
    assert isinstance(status, CaseStatus)
    return {
        "record_case_created": lambda a: a.record_case_created(
            create_activity_id=_built_create(a)
        ),
        "record_report_added_to_case": lambda a: a.record_report_added_to_case(
            report_id=REPORT_ID,
            case_id=CASE_ID,
            actor=CASE_ACTOR_ID,
            in_reply_to=OFFER_ID,
            at=authored_at(),
        ),
        "record_participant_status_added": lambda a: (
            a.record_participant_status_added(
                status=participant.participant_statuses[0],
                participant=participant,
                case_id=CASE_ID,
                actor=CASE_ACTOR_ID,
                in_reply_to=CAUSE_ID,
                at=authored_at(),
            )
        ),
        "record_case_status_added": lambda a: a.record_case_status_added(
            status=status,
            case_id=CASE_ID,
            actor=CASE_ACTOR_ID,
            in_reply_to=CAUSE_ID,
            at=authored_at(),
        ),
        "record_case_participant_added": lambda a: (
            a.record_case_participant_added(
                participant=participant,
                case_id=CASE_ID,
                actor=CASE_ACTOR_ID,
                in_reply_to=CAUSE_ID,
                at=authored_at(),
            )
        ),
        "record_case_participant_updated": lambda a: (
            a.record_case_participant_updated(
                participant=participant,
                case_id=CASE_ID,
                actor=CASE_ACTOR_ID,
                cause_id=OFFER_ID,
                in_reply_to=CAUSE_ID,
                at=authored_at(),
            )
        ),
        "record_embargo_event_created": lambda a: (
            a.record_embargo_event_created(
                embargo=_EMBARGO,
                case_id=CASE_ID,
                actor=CASE_ACTOR_ID,
                in_reply_to=CAUSE_ID,
                at=authored_at(),
            )
        ),
        "record_embargo_consent_created": lambda a: (
            a.record_embargo_consent_created(
                row=_consent_row(EmbargoConsentState.UNINVITED),
                case_id=CASE_ID,
                actor=CASE_ACTOR_ID,
                in_reply_to=CAUSE_ID,
                at=authored_at(),
            )
        ),
        "record_embargo_consent_updated": lambda a: (
            a.record_embargo_consent_updated(
                row=_consent_row(EmbargoConsentState.AGREED),
                case_id=CASE_ID,
                actor=CASE_ACTOR_ID,
                cause_id=OFFER_ID,
                in_reply_to=CAUSE_ID,
                at=authored_at(),
            )
        ),
        "record_case_owner_updated": lambda a: a.record_case_owner_updated(
            case=case,
            actor=CASE_ACTOR_ID,
            cause_id=OFFER_ID,
            in_reply_to=CAUSE_ID,
            at=authored_at(),
        ),
        "record_vulnerability_item_added": lambda a: (
            a.record_vulnerability_item_added(
                item=make(
                    VulnerabilityItem,
                    id_=f"{CASE_ID}/items/1",
                    ids=[VulnerabilityItemId.cve("CVE-2026-0001")],
                ),
                case_id=CASE_ID,
                actor=CASE_ACTOR_ID,
                in_reply_to=CAUSE_ID,
                at=authored_at(),
            )
        ),
        "record_vulnerability_item_updated": lambda a: (
            a.record_vulnerability_item_updated(
                item=make(
                    VulnerabilityItem,
                    id_=f"{CASE_ID}/items/1",
                    ids=[VulnerabilityItemId.cve("CVE-2026-0001")],
                ),
                case_id=CASE_ID,
                actor=CASE_ACTOR_ID,
                cause_id=OFFER_ID,
                in_reply_to=CAUSE_ID,
                at=authored_at(),
            )
        ),
        "record_product_added": lambda a: a.record_product_added(
            product=make(
                Product,
                id_=f"{CASE_ID}/participants/vendor/products/1",
                name="Widget 2.4.1",
            ),
            participant_id=f"{CASE_ID}/participants/vendor",
            case_id=CASE_ID,
            actor=CASE_ACTOR_ID,
            in_reply_to=CAUSE_ID,
            at=authored_at(),
        ),
        "record_product_updated": lambda a: a.record_product_updated(
            product=make(
                Product,
                id_=f"{CASE_ID}/participants/vendor/products/1",
                name="Widget 2.4.2",
            ),
            case_id=CASE_ID,
            actor=CASE_ACTOR_ID,
            cause_id=OFFER_ID,
            in_reply_to=CAUSE_ID,
            at=authored_at(),
        ),
        "record_case_reference_added": lambda a: a.record_case_reference_added(
            reference=make(
                CaseReference,
                visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
                id_=f"{CASE_ID}/references/1",
                url={"href": "https://example.org/a"},
            ),
            case_id=CASE_ID,
            actor=CASE_ACTOR_ID,
            in_reply_to=CAUSE_ID,
            at=authored_at(),
        ),
        "record_case_announced": lambda a: a.record_case_announced(
            case_id=CASE_ID,
            actor=CASE_ACTOR_ID,
            object_id=CASE_ID,
            at=authored_at(),
        ),
    }


#: The ``(type, object type)`` each recipe records, and its semantic type.
_SHAPES: dict[str, tuple[str, str, str]] = {
    "record_case_created": ("Create", "VulnerabilityCase", "create_case"),
    "record_report_added_to_case": (
        "Add",
        "VulnerabilityReport",
        "add_report_to_case",
    ),
    "record_participant_status_added": (
        "Add",
        "ParticipantStatus",
        "add_participant_status_to_participant",
    ),
    "record_case_status_added": (
        "Add",
        "CaseStatus",
        "add_case_status_to_case",
    ),
    "record_case_participant_added": (
        "Add",
        "CaseParticipant",
        "add_case_participant_to_case",
    ),
    "record_case_participant_updated": (
        "Update",
        "CaseParticipant",
        "update_case_participant",
    ),
    "record_embargo_event_created": (
        "Create",
        "EmbargoEvent",
        "create_embargo_event",
    ),
    "record_embargo_consent_created": (
        "Create",
        "EmbargoConsent",
        "create_embargo_consent",
    ),
    "record_embargo_consent_updated": (
        "Update",
        "EmbargoConsent",
        "update_embargo_consent",
    ),
    "record_case_owner_updated": (
        "Update",
        "VulnerabilityCase",
        "update_case_owner",
    ),
    "record_case_announced": (
        "Announce",
        "VulnerabilityCase",
        "announce_vulnerability_case",
    ),
    "record_vulnerability_item_added": (
        "Add",
        "VulnerabilityItem",
        "add_vulnerability_item_to_case",
    ),
    "record_vulnerability_item_updated": (
        "Update",
        "VulnerabilityItem",
        "update_vulnerability_item",
    ),
    "record_product_added": (
        "Add",
        "Product",
        "add_product_to_participant",
    ),
    "record_product_updated": (
        "Update",
        "Product",
        "update_product",
    ),
    "record_case_reference_added": (
        "Add",
        "CaseReference",
        "add_case_reference_to_case",
    ),
}


def _snapshot(
    recipe: Recipe, adapter: TriggerActivityAdapter
) -> dict[str, Any]:
    activity_id, blob = recipe(adapter)
    snapshot = json.loads(blob)
    assert snapshot["id"] == activity_id
    return snapshot


def test_every_record_method_has_a_recipe(
    recipes: dict[str, Callable[[TriggerActivityAdapter], tuple[str, str]]],
) -> None:
    """Ratchet: a new ``record_*`` method is covered here."""
    exported = {
        name
        for name in vars(_LedgerRecordsMixin)
        if name.startswith("record_")
    }
    assert exported == set(recipes) == set(_SHAPES)


@pytest.mark.spec("VM-08-003")
@pytest.mark.spec("CLP-07-013")
@pytest.mark.parametrize("method", sorted(_SHAPES))
def test_the_record_is_the_case_managers_own_activity(
    adapter: TriggerActivityAdapter,
    recipes: dict[str, Callable[[TriggerActivityAdapter], tuple[str, str]]],
    method: str,
) -> None:
    snapshot = _snapshot(recipes[method], adapter)
    activity_type, object_type, _ = _SHAPES[method]
    assert snapshot["type"] == activity_type
    assert snapshot["actor"] == CASE_ACTOR_ID
    # An extension type is sent as a type list (VM-03-005, ADR-0201).
    assert resolved_wire_type_name(snapshot["object"]["type"]) == object_type
    assert snapshot["context"] == CASE_ID
    assert "to" not in snapshot, "the ledger fan-out delivers it"


@pytest.mark.spec("CLP-07-011")
@pytest.mark.spec("CLP-07-013")
@pytest.mark.parametrize("method", sorted(_SHAPES))
def test_the_record_passes_the_canonical_guard(
    adapter: TriggerActivityAdapter,
    recipes: dict[str, Callable[[TriggerActivityAdapter], tuple[str, str]]],
    method: str,
) -> None:
    _validate_canonical_entry(
        case_id=CASE_ID,
        payload_snapshot=_snapshot(recipes[method], adapter),
        semantic_type=_SHAPES[method][2],
        at=datetime.now(UTC),
    )


@pytest.mark.spec("SE-02-001")
@pytest.mark.spec("CLP-07-013")
@pytest.mark.parametrize("method", sorted(_SHAPES))
def test_the_registry_labels_the_record_with_its_entry_type(
    adapter: TriggerActivityAdapter,
    recipes: dict[str, Callable[[TriggerActivityAdapter], tuple[str, str]]],
    method: str,
) -> None:
    """Each record's payload is labelled with the type its entry commits.

    The CASE_MANAGER's own acts are registry entries too (ADR-0140, #4724
    AC-1), so the semantic type an entry stores is the registry's label for
    the activity the record built, never a name of its own.
    """
    snapshot = _snapshot(recipes[method], adapter)
    assert registry_label(snapshot) == _SHAPES[method][2]


@pytest.mark.spec("CLP-07-011")
@pytest.mark.parametrize("method", sorted(_SHAPES))
def test_the_record_carries_a_parseable_published(
    adapter: TriggerActivityAdapter,
    recipes: dict[str, Callable[[TriggerActivityAdapter], tuple[str, str]]],
    method: str,
) -> None:
    """A snapshot without ``published`` is not the verbatim activity (#2824)."""
    published = _snapshot(recipes[method], adapter).get("published")
    assert published
    assert parse_published(published) is not None


@pytest.mark.spec("ID-04-004")
@pytest.mark.parametrize("method", sorted(_SHAPES))
def test_a_rerun_hands_back_the_body_first_sealed(
    adapter: TriggerActivityAdapter,
    recipes: dict[str, Callable[[TriggerActivityAdapter], tuple[str, str]]],
    method: str,
) -> None:
    """The id is derived from what changed, so a retry commits one entry."""
    assert recipes[method](adapter) == recipes[method](adapter)


@pytest.mark.parametrize(
    "method",
    [
        "record_case_created",
        "record_report_added_to_case",
        "record_participant_status_added",
        "record_case_status_added",
        "record_case_participant_updated",
        "record_case_owner_updated",
        "record_embargo_event_created",
        "record_embargo_consent_created",
        "record_embargo_consent_updated",
        "record_vulnerability_item_added",
        "record_case_reference_added",
    ],
)
def test_the_object_revalidates_through_its_wire_class(
    adapter: TriggerActivityAdapter,
    recipes: dict[str, Callable[[TriggerActivityAdapter], tuple[str, str]]],
    method: str,
) -> None:
    """Every carried object is wire-reconstitutable (AC-7 of #1777), as the
    parse edge reads it: its author's ``proof`` set aside (SIG-01-005)."""
    obj = _snapshot(recipes[method], adapter)["object"]
    parse_inline_object(obj, resolve_wire_type(obj["type"]))


@pytest.mark.spec("CLP-07-021")
@pytest.mark.parametrize(
    "method",
    ["record_vulnerability_item_added", "record_case_reference_added"],
)
def test_a_case_list_member_is_added_with_the_case_as_target(
    adapter: TriggerActivityAdapter,
    recipes: dict[str, Callable[[TriggerActivityAdapter], tuple[str, str]]],
    method: str,
) -> None:
    """The one Add both brings the record and names the list it joins."""
    snapshot = _snapshot(recipes[method], adapter)
    assert snapshot["target"] == CASE_ID
    assert isinstance(snapshot["object"], dict)


@pytest.mark.spec("CP-01-007")
def test_the_report_record_names_its_offer_in_reply_to(
    adapter: TriggerActivityAdapter,
    recipes: dict[str, Callable[[TriggerActivityAdapter], tuple[str, str]]],
) -> None:
    snapshot = _snapshot(recipes["record_report_added_to_case"], adapter)
    assert snapshot["inReplyTo"] == OFFER_ID
    assert not {"offerId", "offerActorId"} & set(snapshot)


def test_the_report_record_omits_absent_offer_provenance(
    adapter: TriggerActivityAdapter, case: VulnerabilityCase
) -> None:
    _, blob = adapter.record_report_added_to_case(
        report_id=REPORT_ID,
        case_id=CASE_ID,
        actor=CASE_ACTOR_ID,
        in_reply_to=None,
        at=authored_at(),
    )
    assert "inReplyTo" not in json.loads(blob)


#: The records an act's commit causes, each naming that act (ADR-0204).
_COMMIT_CAUSED = sorted(
    set(_SHAPES)
    - {
        "record_case_created",
        "record_case_announced",
        "record_report_added_to_case",
    }
)


@pytest.mark.spec("CM-24-023")
@pytest.mark.spec("RF-08-005")
@pytest.mark.parametrize("method", _COMMIT_CAUSED)
def test_a_commit_caused_record_names_its_cause(
    adapter: TriggerActivityAdapter,
    recipes: dict[str, Callable[[TriggerActivityAdapter], tuple[str, str]]],
    method: str,
) -> None:
    """The record names the act it follows in ``inReplyTo`` (RF-08-005)."""
    assert _snapshot(recipes[method], adapter)["inReplyTo"] == CAUSE_ID


@pytest.mark.spec("CM-24-023")
def test_a_record_that_starts_a_thread_names_none(
    adapter: TriggerActivityAdapter, case: VulnerabilityCase
) -> None:
    """A record given no act to follow carries no ``inReplyTo``."""
    status = case.case_statuses[0]
    assert isinstance(status, CaseStatus)
    _, blob = adapter.record_case_status_added(
        status=status,
        case_id=CASE_ID,
        actor=CASE_ACTOR_ID,
        in_reply_to=None,
        at=authored_at(),
    )
    assert "inReplyTo" not in json.loads(blob)


def test_participant_status_carries_no_consent_keys(
    adapter: TriggerActivityAdapter,
    recipes: dict[str, Callable[[TriggerActivityAdapter], tuple[str, str]]],
) -> None:
    """Consent lives on the participant rows (ADR-0122)."""
    snapshot = _snapshot(recipes["record_participant_status_added"], adapter)
    assert not {"consent", "emConsentState", "embargoAdherence"} & set(
        snapshot["object"]
    )


@pytest.mark.spec("AKM-02-004")
def test_an_announced_case_carries_its_participants_and_reports(
    adapter: TriggerActivityAdapter,
    recipes: dict[str, Callable[[TriggerActivityAdapter], tuple[str, str]]],
) -> None:
    obj = _snapshot(recipes["record_case_announced"], adapter)["object"]
    assert all(isinstance(p, dict) for p in obj["caseParticipants"])
    assert all(isinstance(r, dict) for r in obj["vulnerabilityReports"])


@pytest.mark.spec("CLP-07-013")
@pytest.mark.spec("CLP-07-011")
def test_the_genesis_record_is_the_built_create(
    adapter: TriggerActivityAdapter, case: VulnerabilityCase
) -> None:
    """The genesis entry is the ``Create`` the creation built and sealed,
    verbatim: one activity, delivered and ledgered (ADR-0157)."""
    built_id, built = adapter.create_case(
        case_id=CASE_ID,
        actor=CASE_ACTOR_ID,
        id_=GENESIS_ID,
        to=[VENDOR_ID],
        at=authored_at(),
    )

    assert adapter.record_case_created(create_activity_id=built_id) == (
        built_id,
        built,
    )
    obj = json.loads(built)["object"]
    assert (
        VulnerabilityCase.model_validate(
            with_times(VulnerabilityCase, without_proofs(obj))
        ).id_
        == case.id_
    )


@pytest.mark.spec("CLP-07-011")
def test_a_genesis_record_with_nothing_built_raises(
    adapter: TriggerActivityAdapter, case: VulnerabilityCase
) -> None:
    """No sealed ``Create`` under the id: the genesis has nothing to record."""
    with pytest.raises(VultronOwnRecordMissingError):
        adapter.record_case_created(create_activity_id=GENESIS_ID)


# Allow-listed camelCase-looking dict-literal keys in vultron/core/: the
# case-state pattern strings, which contain capitals but are not wire keys.
#
# The general form of this narrow scan lives in
# ``test/architecture/test_core_no_as2_spellings.py``, which covers every string
# literal rather than only dict keys, and tells an alias declaration from a use.
_AC8_ALLOW_LISTED: frozenset[str] = frozenset(
    {
        "v..P..",
        "v..pX.",
        "vF....",
        "vfdP..",
        "vfd..A",
        "vfd.X.",
    }
)


def test_no_camel_case_dict_keys_in_core() -> None:
    """AC-8: no vultron/core/ module constructs dicts with camelCase keys."""
    import ast
    import pathlib

    import vultron.core

    core_dir = pathlib.Path(vultron.core.__file__).parent
    violations: list[tuple[str, str]] = []
    for py in sorted(core_dir.rglob("*.py")):
        tree = ast.parse(py.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            for key in node.keys:
                if not isinstance(key, ast.Constant):
                    continue
                v = key.value
                if (
                    isinstance(v, str)
                    and len(v) > 1
                    and v[0].islower()
                    and any(c.isupper() for c in v[1:])
                    and v not in _AC8_ALLOW_LISTED
                ):
                    violations.append((str(py.relative_to(core_dir)), v))
    assert violations == [], (
        "Unexpected camelCase dict-literal keys in vultron/core/ "
        f"(add to _AC8_ALLOW_LISTED if intentional): {violations}"
    )
