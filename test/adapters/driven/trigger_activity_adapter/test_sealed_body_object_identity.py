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

"""An initiating activity's ``object`` is the object it acts on (AKM-03-001).

``test_sealed_body_audit.py`` checks that every initiating activity carries a
typed object.  This module checks *which* object: for each trigger-port
recipe whose sealed body is a Create, Offer, Invite, Announce, Add, Remove,
Update, Join, Ignore or Leave, the ``object`` is the domain object the recipe
handed the port — the same id where the world holds it, the same
identifying fields where the recipe builds it — so an inline ``Link``, the
case put where its report belongs, or any other stand-in fails.

The expectation table is a ratchet over the audit's recipe table: a recipe
that seals an initiating activity and has no expectation here fails, and so
does an expectation for a recipe that seals no initiating activity.
"""

import json
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

import pytest

from test.adapters.driven.trigger_activity_adapter.test_sealed_body_audit import (
    _CASE_ACTOR,
    _PEER,
    RECIPES,
    _World,
)
from vultron.adapters.driving.fastapi.outbox_addressing import type_label
from vultron.core.models.type_terms import names_type

#: The initiating activity types AKM-03-001 names.
_INITIATING = frozenset(
    {
        "Create",
        "Offer",
        "Invite",
        "Announce",
        "Add",
        "Remove",
        "Update",
        "Join",
        "Ignore",
        "Leave",
    }
)


@dataclass(frozen=True)
class _ActsOn:
    """The object an initiating activity must carry.

    ``id_`` pins the object the world holds; ``fields`` pins one the recipe
    builds itself (its id is minted inside the recipe), by dotted key path;
    ``inner`` pins the
    object of an offered act (``Offer(Add(item))``); ``sent_by`` pins an act
    another actor sealed, by its id.
    """

    type_: str
    id_: str | None = None
    fields: Mapping[str, object] = field(default_factory=dict)
    inner: _ActsOn | None = None
    sent_by: str | None = None


def _case(w: _World) -> _ActsOn:
    return _ActsOn("VulnerabilityCase", id_=w.case_id)


def _embargo(w: _World) -> _ActsOn:
    return _ActsOn("EmbargoEvent", id_=str(w.embargo.id_))


def _offered(act: str, inner: _ActsOn) -> _ActsOn:
    """An offered ``act`` the peer would perform on *inner*."""
    return _ActsOn(act, fields={"actor": _PEER}, inner=inner)


def _item(cve: str) -> _ActsOn:
    return _ActsOn(
        "VulnerabilityItem",
        fields={"ids": [{"systemName": "CVE", "identifier": cve}]},
    )


def _product(name: str) -> _ActsOn:
    return _ActsOn("Product", fields={"name": name})


#: For each recipe that seals an initiating activity, the object it acts on.
ACTS_ON: dict[str, Callable[[_World], _ActsOn]] = {
    # notes
    "add_note_to_case": lambda w: _ActsOn("Note", id_=w.note_id),
    "add_object_to_case": lambda w: _ActsOn("Note", id_=w.note_id),
    # reports
    "submit_report": lambda w: _ActsOn(
        "VulnerabilityReport", id_=str(w.report.id_)
    ),
    "record_report_added_to_case": lambda w: _ActsOn(
        "VulnerabilityReport", id_=str(w.report.id_)
    ),
    # cases
    "create_case": _case,
    "emit_prepared_create_case": _case,
    "record_case_created": _case,
    "engage_case": _case,
    "defer_case": _case,
    "close_case": _case,
    "announce_vulnerability_case": _case,
    "record_case_announced": _case,
    "record_case_owner_updated": _case,
    "invite_actor_to_case": _case,
    "invite_actor_to_full_case": _case,
    "offer_case_ownership_transfer": _case,
    "create_case_proposal": lambda w: _ActsOn(
        "CaseProposal",
        fields={"attributedTo": _PEER, "target": _CASE_ACTOR},
        inner=_ActsOn("VulnerabilityReport", id_=str(w.report.id_)),
    ),
    # case records
    "record_case_status_added": lambda w: _ActsOn(
        "CaseStatus", id_=str(w.case.current_status.id_)
    ),
    "record_participant_status_added": lambda w: _ActsOn(
        "ParticipantStatus", id_=str(w.status.id_)
    ),
    "add_participant_status_to_participant": lambda w: _ActsOn(
        "ParticipantStatus", id_=str(w.status.id_)
    ),
    "record_case_participant_added": lambda w: _ActsOn(
        "CaseParticipant", id_=str(w.participant.id_)
    ),
    "record_case_participant_updated": lambda w: _ActsOn(
        "CaseParticipant", id_=str(w.participant.id_)
    ),
    "record_vulnerability_item_added": lambda w: _item("CVE-2026-0001"),
    "record_vulnerability_item_updated": lambda w: _item("CVE-2026-0001"),
    "record_product_added": lambda w: _product("Example Widget 2.4.1"),
    "record_product_updated": lambda w: _product("Example Widget 2.4.2"),
    "record_case_reference_added": lambda w: _ActsOn(
        "CaseReference", fields={"url.href": "https://example.org/a"}
    ),
    "add_product_status_to_participant": lambda w: _ActsOn(
        "ProductStatus",
        fields={
            "attributedTo": _PEER,
            "product": f"{w.participant.id_}/products/1",
            "vulnerabilityItem": f"{w.case_id}/items/1",
        },
    ),
    # embargo
    "propose_embargo": _embargo,
    "activate_embargo": _embargo,
    "reject_embargo_proposal": _embargo,
    "terminate_embargo": _embargo,
    "withdraw_from_embargo": _embargo,
    "record_embargo_event_created": _embargo,
    "record_embargo_consent_created": lambda w: _ActsOn(
        "EmbargoConsent",
        fields={
            "embargoId": str(w.embargo.id_),
            "attributedTo": _PEER,
            "state": "UNINVITED",
        },
    ),
    "record_embargo_consent_updated": lambda w: _ActsOn(
        "EmbargoConsent",
        fields={
            "embargoId": str(w.embargo.id_),
            "attributedTo": _PEER,
            "state": "AGREED",
        },
    ),
    # actors
    "suggest_actor_to_case": lambda w: _ActsOn("Service", id_=_PEER),
    "offer_actor_to_case": lambda w: _ActsOn(
        "CaseParticipant", fields={"attributedTo": _PEER}
    ),
    "offer_case_participant_role": lambda w: _ActsOn(
        "CaseParticipantRole", fields={"role": "case_manager"}
    ),
    "remove_participant": lambda w: _ActsOn("Actor", id_=_PEER),
    "reinstate_participant": lambda w: _ActsOn("Actor", id_=_PEER),
    "announce_admitted_act": lambda w: _ActsOn(
        "Offer", fields={"actor": _PEER}, sent_by=_PEER
    ),
    # content offers: the object is the offered act on the content
    "offer_vulnerability_item_to_case": lambda w: _offered(
        "Add", _ActsOn("VulnerabilityItem", fields={"name": "Offered item"})
    ),
    "offer_vulnerability_item_update": lambda w: _offered(
        "Update", _item("CVE-2026-0002")
    ),
    "offer_product_to_participant": lambda w: _offered(
        "Add", _product("Offered product")
    ),
    "offer_product_update": lambda w: _offered(
        "Update", _product("Renamed product")
    ),
    "offer_case_reference_to_case": lambda w: _offered(
        "Add",
        _ActsOn(
            "CaseReference",
            fields={"url.href": "https://example.org/advisories/a1"},
        ),
    ),
    # faults
    "emit_processing_fault": lambda w: _ActsOn(
        "ProcessingFault",
        fields={"inReplyTo": "https://example.org/activities/failed-1"},
    ),
}


def _at(obj: dict[str, Any], path: str) -> object:
    """The value at dotted *path* in *obj*, or ``None``."""
    value: object = obj
    for key in path.split("."):
        value = value.get(key) if isinstance(value, dict) else None
    return value


def _assert_acts_on(
    w: _World, method: str, obj: object, expected: _ActsOn, where: str
) -> None:
    if isinstance(obj, str):
        # A bare reference names its object by id alone (AKM-03-001 allows
        # it); only an id expectation can match it.
        failure = (
            f"{method}: {where} is the reference {obj!r}, not the"
            f" {expected.type_} {expected.id_ or dict(expected.fields)}"
        )
        assert expected.id_ is not None, failure
        assert obj == expected.id_, failure
        return
    assert isinstance(obj, dict), f"{method}: {where} is {obj!r}"
    assert names_type(obj.get("type"), {expected.type_}), (
        f"{method}: {where} is a {obj.get('type')!r}, not the"
        f" {expected.type_} the act is about"
    )
    if expected.id_ is not None:
        assert obj.get("id") == expected.id_, (
            f"{method}: {where} is {obj.get('id')!r}, not the"
            f" {expected.type_} {expected.id_} the act is about"
        )
    for key, value in expected.fields.items():
        found = _at(obj, key)
        assert found == value, (
            f"{method}: {where}.{key} is {found!r}, not {value!r}:"
            f" the {expected.type_} is not the one the recipe gave"
        )
    if expected.sent_by is not None:
        dl, sealed = w.sealed_by(str(obj.get("id")))
        assert dl is w.store(expected.sent_by), (
            f"{method}: {where} is no act {expected.sent_by} sent"
        )
        assert json.loads(sealed.body)["id"] == obj.get("id")
    if expected.inner is not None:
        _assert_acts_on(
            w, method, obj.get("object"), expected.inner, f"{where}.object"
        )


@pytest.fixture
def world() -> Iterator[_World]:
    world = _World()
    yield world
    world.close()


@pytest.mark.spec("AKM-03-001")
@pytest.mark.parametrize("method", sorted(RECIPES))
def test_the_initiating_activity_carries_the_object_it_acts_on(
    world: _World, method: str
) -> None:
    result: Any = RECIPES[method](world)
    activity_id = result[0] if isinstance(result, tuple) else result
    _store, sealed = world.sealed_by(activity_id)
    body: dict[str, Any] = json.loads(sealed.body)
    activity_type = type_label(body["type"])

    if activity_type not in _INITIATING:
        assert method not in ACTS_ON, (
            f"{method} seals a {activity_type}, no initiating activity:"
            " drop its stale ACTS_ON entry"
        )
        return
    assert method in ACTS_ON, (
        f"{method} seals an initiating {activity_type}: name the object it"
        " acts on in ACTS_ON"
    )
    assert "object" in body, (
        f"{method} sealed a {activity_type} with no object"
    )
    _assert_acts_on(
        world, method, body["object"], ACTS_ON[method](world), "object"
    )


def test_the_expectations_name_only_audited_recipes() -> None:
    """Every expectation belongs to a recipe the audit runs."""
    assert set(ACTS_ON) <= set(RECIPES)
