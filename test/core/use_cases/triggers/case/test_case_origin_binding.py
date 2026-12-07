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

"""A created case binds its ledger to its origin (CLP-08-003/006/007).

Each test creates the case through the create-case trigger, the path a
Case Owner takes, so what is checked is the case and ledger that path
leaves in the store, not a hand-built case.
"""

import uuid
from collections.abc import Iterator
from itertools import pairwise
from urllib.parse import urlsplit

import pytest
from pydantic import ValidationError

from test.support.act_runner import run_in_act
from test.support.ledger import ledger_entries
from test.support.objects import make
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import compute_genesis_hash
from vultron.core.models.wire_keys import wire_key
from vultron.core.use_cases.triggers.case import SvcCreateCaseUseCase
from vultron.core.use_cases.triggers.requests import CreateCaseTriggerRequest
from vultron.wire.as2.vocab.base.objects.actors import as_Service


@pytest.fixture
def owner_store() -> Iterator[tuple[str, SqliteDataLayer]]:
    """A Case Owner's own store, holding its actor record."""
    actor = make(as_Service, name="Vendor Co")
    reset_datalayer(actor.id_)
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor.id_)
    dl.clear_all()
    dl.create(actor)
    yield actor.id_, dl
    dl.clear_all()
    reset_datalayer(actor.id_)


def _create_case(
    owner_id: str, dl: SqliteDataLayer, name: str, **extra: str
) -> VulnerabilityCase:
    """Create a case named *name* through the trigger and read it back."""
    request = CreateCaseTriggerRequest.model_validate(
        {"actor_id": owner_id, "name": name, "content": "c", **extra}
    )
    run_in_act(
        SvcCreateCaseUseCase(
            dl,
            request,
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
            clock=SystemClock(),
        )
    )
    (case,) = [
        obj
        for obj in dl.list_objects("VulnerabilityCase")
        if getattr(obj, "name", "") == name
    ]
    assert isinstance(case, VulnerabilityCase)
    return case


def _uuid_segment(case_id: str) -> uuid.UUID:
    """The UUID the case URI's path ends in, wherever it is minted.

    ``urn:uuid:<uuid>`` has the path ``uuid:<uuid>``; an HTTPS id
    ``https://host/cases/<uuid>`` ends its path in a ``/`` segment.  Either
    way the UUID is the path's last segment.
    """
    path = urlsplit(case_id).path
    segment = path.rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    return uuid.UUID(segment)


@pytest.mark.spec("CLP-08-003")
def test_a_created_case_stores_its_genesis_hash_and_its_ledger_starts_there(
    owner_store: tuple[str, SqliteDataLayer],
) -> None:
    """The hash is computed at creation, stored on the case, carried on the
    wire, and is what the first ledger entry chains from, so a receiver can
    check the ledger's start against the case alone."""
    owner_id, dl = owner_store

    case = _create_case(owner_id, dl, "Genesis Case")

    assert case.genesis_hash == compute_genesis_hash(
        case_id=case.id_,
        created_at=case.published,
        owner_actor_id=owner_id,
    )
    # Carried on the wire, so a receiver need not derive it again.
    assert (
        case.model_dump(mode="json", by_alias=True)[
            wire_key("genesis_hash", VulnerabilityCase)
        ]
        == case.genesis_hash
    )
    entries = ledger_entries(dl, case.id_)
    assert entries, "case creation commits its genesis entry"
    assert entries[0].log_index == 0
    assert entries[0].prev_log_hash == case.genesis_hash


@pytest.mark.spec("CLP-08-003")
def test_a_case_cannot_be_held_without_a_genesis_hash(
    owner_store: tuple[str, SqliteDataLayer],
) -> None:
    """The field is required: no case is held without its genesis hash.

    Blanking it on a held case is refused.  A stored record that states
    none, null or an empty string is read back with the hash computed from
    its own creation data, so a receiver always has the hash to check the
    ledger's first entry against.
    """
    owner_id, dl = owner_store
    case = _create_case(owner_id, dl, "Required Hash Case")

    for blank in (None, ""):
        with pytest.raises(ValidationError, match="genesis_hash"):
            case.genesis_hash = blank  # type: ignore[assignment]

    key = wire_key("genesis_hash", VulnerabilityCase)
    stored = dl.read(case.id_)
    assert isinstance(stored, VulnerabilityCase)
    record = stored.model_dump(mode="json", by_alias=True)
    assert record[key] == case.genesis_hash
    without = {k: v for k, v in record.items() if k != key}
    for variant in (without, {**record, key: None}, {**record, key: ""}):
        read_back = VulnerabilityCase.model_validate(variant)
        assert read_back.genesis_hash == case.genesis_hash


@pytest.mark.spec("CLP-08-006")
def test_a_created_case_uri_ends_in_a_random_uuid(
    owner_store: tuple[str, SqliteDataLayer],
) -> None:
    """The path segment the genesis hash binds is a version-4 UUID, the
    random kind, not a name or a derived (version 3 or 5) UUID."""
    owner_id, dl = owner_store

    case = _create_case(owner_id, dl, "Random Case")

    minted = _uuid_segment(case.id_)
    assert minted.version == 4
    assert minted.variant == uuid.RFC_4122


@pytest.mark.spec("CLP-08-007")
def test_successive_case_uris_are_not_sequential(
    owner_store: tuple[str, SqliteDataLayer],
) -> None:
    """Cases created one after another share no predictable progression:
    each segment is its own random UUID, never the one before plus one."""
    owner_id, dl = owner_store

    ids = [_create_case(owner_id, dl, f"Case {n}").id_ for n in range(4)]

    minted = [_uuid_segment(case_id) for case_id in ids]
    assert all(each.version == 4 for each in minted)
    assert len(set(minted)) == len(minted)
    steps = {later.int - earlier.int for earlier, later in pairwise(minted)}
    assert 1 not in steps
    # A shared prefix would mark a counter or a timestamp in the segment.
    assert len({each.hex[:8] for each in minted}) == len(minted)


@pytest.mark.spec("CLP-08-007")
@pytest.mark.parametrize("chosen_key", ["id", "id_", "case_id"])
def test_a_creator_cannot_choose_the_case_uri(
    owner_store: tuple[str, SqliteDataLayer], chosen_key: str
) -> None:
    """A create-case request naming its own case URI does not get it: the
    trigger mints the URI, so no human-chosen segment reaches the case."""
    owner_id, dl = owner_store
    chosen = "https://example.org/cases/my-case-1"

    case = _create_case(owner_id, dl, "Chosen Case", **{chosen_key: chosen})

    assert case.id_ != chosen
    assert dl.read(chosen) is None
    assert _uuid_segment(case.id_).version == 4
