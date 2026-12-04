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
"""
Unit tests for vultron.wire.as2.factories.sync.

Spec coverage:
- AF-01-002: Factory functions return plain AS2 base types.
- AF-01-003: Explicit, domain-typed parameters for protocol-significant fields.
- AF-04-001: Factory functions wrap ValidationError in
  VultronActivityConstructionError.
- AF-02-003: All factory functions re-exported from factories/__init__.py.
"""

import pytest

from test.support.act_clock import ACT_AT
from test.support.objects import authored_at, make
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.ledger_position import LedgerPosition
from vultron.wire.as2.factories import (
    VultronActivityConstructionError,
    add_log_entry_activity,
    read_ledger_at_entry_activity,
    read_ledger_position_activity,
    reject_log_entry_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Add,
    as_Read,
    as_Reject,
)
from vultron.wire.as2.vocab.base.objects.collections import (
    as_OrderedCollection,
)
from vultron.wire.as2.vocab.objects.case_ledger_entry import as_CaseLedgerEntry
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_ACTOR_URI = "https://example.org/actors/alice"
_LAST_HASH = "abc123def456"


@pytest.fixture
def sample_log_entry() -> as_CaseLedgerEntry:
    return make(
        as_CaseLedgerEntry,
        context="https://example.org/cases/case-001",
        log_object_id="https://example.org/activities/act-001",
        semantic_type="ReportCreated",
        payload_snapshot={"id": "https://example.org/activities/act-001"},
        received_at=ACT_AT,
        published=ACT_AT,
    )


# ---------------------------------------------------------------------------
# add_log_entry_activity
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-01-002")
@pytest.mark.spec("SYNC-02-001")
def test_add_log_entry_returns_add(sample_log_entry: CaseLedgerEntry) -> None:
    result = add_log_entry_activity(
        entry=sample_log_entry, actor=_ACTOR_URI, at=authored_at()
    )
    assert isinstance(result, as_Add)


@pytest.mark.spec("SYNC-02-001")
@pytest.mark.spec("SYNC-02-006")
@pytest.mark.spec("SYNC-02-007")
@pytest.mark.spec("MSM-05-009")
def test_add_log_entry_names_the_ledger_the_case_and_the_act(
    sample_log_entry: CaseLedgerEntry,
) -> None:
    result = add_log_entry_activity(
        entry=sample_log_entry, actor=_ACTOR_URI, at=authored_at()
    )
    body = result.model_dump(by_alias=True, exclude_none=True, mode="json")
    assert body["type"] == "Add"
    assert body["target"] == "https://example.org/cases/case-001/ledger"
    assert body["context"] == "https://example.org/cases/case-001"
    assert body["inReplyTo"] == "https://example.org/activities/act-001"
    assert "result" not in body


@pytest.mark.spec("SYNC-02-007")
def test_add_log_entry_refuses_an_entry_naming_no_act(
    sample_log_entry: CaseLedgerEntry,
) -> None:
    entry = sample_log_entry.model_copy(update={"payload_snapshot": {}})
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        add_log_entry_activity(entry=entry, actor=_ACTOR_URI, at=authored_at())
    assert "names no committed act" in str(exc_info.value.__cause__)


@pytest.mark.spec("SYNC-02-006")
@pytest.mark.spec("SYNC-02-007")
@pytest.mark.spec("SYNC-02-009")
@pytest.mark.parametrize(
    ("override", "rule"),
    [
        (
            {"target": "https://example.org/cases/other/ledger"},
            "target must be the case's ledger",
        ),
        (
            {"context": "https://example.org/cases/other"},
            "context must be the entry's case",
        ),
        (
            {"in_reply_to": "https://example.org/activities/other"},
            "inReplyTo must be the committed act",
        ),
        (
            {"result": "https://example.org/activities/follow-on"},
            "lists a result",
        ),
    ],
    ids=["other-ledger", "other-case", "other-act", "a-result"],
)
def test_add_log_entry_refuses_a_misnamed_slot(
    sample_log_entry: CaseLedgerEntry, override: dict[str, str], rule: str
) -> None:
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        add_log_entry_activity(
            entry=sample_log_entry,
            actor=_ACTOR_URI,
            at=authored_at(),
            **override,
        )
    assert rule in str(exc_info.value.__cause__)


@pytest.mark.spec("SYNC-02-006")
def test_add_log_entry_reads_an_inline_case_as_its_context(
    sample_log_entry: CaseLedgerEntry,
) -> None:
    """The case may be carried inline: its id is what the rule compares."""
    case = make(
        as_VulnerabilityCase,
        id_="https://example.org/cases/case-001",
        attributed_to=_ACTOR_URI,
    )
    result = add_log_entry_activity(
        entry=sample_log_entry,
        actor=_ACTOR_URI,
        context=case,
        at=authored_at(),
    )
    assert result.context == case


@pytest.mark.spec("SYNC-02-004")
def test_add_log_entry_object_is_entry(
    sample_log_entry: CaseLedgerEntry,
) -> None:
    result = add_log_entry_activity(
        entry=sample_log_entry, actor=_ACTOR_URI, at=authored_at()
    )
    assert result.object_ == sample_log_entry


@pytest.mark.spec("SYNC-02-002")
def test_add_log_entry_kwargs_forwarded(
    sample_log_entry: CaseLedgerEntry,
) -> None:
    result = add_log_entry_activity(
        entry=sample_log_entry, actor=_ACTOR_URI, at=authored_at()
    )
    assert result.actor == _ACTOR_URI


@pytest.mark.spec("AF-04-001")
def test_add_log_entry_invalid_raises() -> None:
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        add_log_entry_activity(
            entry="not-a-log-entry",  # type: ignore[arg-type]
            at=authored_at(),
        )
    assert exc_info.value.__cause__ is not None


# ---------------------------------------------------------------------------
# reject_log_entry_activity
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-01-002")
def test_reject_log_entry_returns_reject(
    sample_log_entry: CaseLedgerEntry,
) -> None:
    result = reject_log_entry_activity(
        entry=sample_log_entry,
        actor=_ACTOR_URI,
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    assert isinstance(result, as_Reject)
    assert (
        result.in_reply_to
        == "https://example.org/activities/prompting-announce"
    )


@pytest.mark.spec("SYNC-03-001")
def test_reject_log_entry_object_is_entry(
    sample_log_entry: CaseLedgerEntry,
) -> None:
    result = reject_log_entry_activity(
        entry=sample_log_entry,
        actor=_ACTOR_URI,
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    assert result.object_ == sample_log_entry


@pytest.mark.spec("SYNC-03-002")
@pytest.mark.spec("SYNC-18-001")
def test_reject_log_entry_states_the_tail_as_its_position(
    sample_log_entry: CaseLedgerEntry,
) -> None:
    """The last accepted entry is the Reject's ``ledgerPosition``; ``context``
    names the case (SYNC-18-001)."""
    tail = LedgerPosition(log_index=0, entry_hash=_LAST_HASH)
    result = reject_log_entry_activity(
        entry=sample_log_entry,
        ledger_position=tail,
        actor=_ACTOR_URI,
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    assert result.ledger_position == tail
    assert result.context == sample_log_entry.context


@pytest.mark.spec("AF-04-001")
def test_reject_log_entry_invalid_raises() -> None:
    with pytest.raises(VultronActivityConstructionError) as exc_info:
        reject_log_entry_activity(
            entry="not-a-log-entry",  # type: ignore[arg-type]
            in_reply_to="https://example.org/activities/prompting-announce",
            at=authored_at(),
        )
    assert exc_info.value.__cause__ is not None


# ---------------------------------------------------------------------------
# __init__.py re-exports (AF-02-003)
# ---------------------------------------------------------------------------


@pytest.mark.spec("AF-02-003")
def test_all_sync_factories_importable_from_package() -> None:
    from vultron.wire.as2.factories import (  # noqa: F401
        add_log_entry_activity,
        reject_log_entry_activity,
    )


# ---------------------------------------------------------------------------
# Read(<case>/ledger) by position (SYNC-17-001, SYNC-17-008, ADR-0204)
# ---------------------------------------------------------------------------

_CASE_URI = "https://example.org/cases/case-001"
_POSITION = LedgerPosition(log_index=4, entry_hash="ab" * 32)


@pytest.mark.spec("SYNC-17-001", "SYNC-17-008")
def test_read_ledger_position_reads_the_cases_ledger() -> None:
    """The Read's object is the case's ledger; it states the position."""
    read = read_ledger_position_activity(
        _CASE_URI, _POSITION, actor=_ACTOR_URI, at=authored_at()
    )

    assert isinstance(read, as_Read)
    assert isinstance(read.object_, as_OrderedCollection)
    assert read.object_.id_ == f"{_CASE_URI}/ledger"
    assert read.object_.type_ == "OrderedCollection"
    assert read.context == _CASE_URI
    assert read.ledger_position == _POSITION


@pytest.mark.spec("SYNC-17-001")
@pytest.mark.spec("SYNC-16-027")
def test_read_ledger_position_states_the_empty_ledger() -> None:
    """The empty ledger's position is a statement too: it asks for every
    entry (ADR-0204)."""
    empty = LedgerPosition(log_index=-1, entry_hash="cd" * 32)

    read = read_ledger_position_activity(
        _CASE_URI, empty, actor=_ACTOR_URI, at=authored_at()
    )

    assert isinstance(read.object_, as_OrderedCollection)
    assert read.object_.id_ == f"{_CASE_URI}/ledger"
    assert read.ledger_position == empty


@pytest.mark.spec("SYNC-17-001")
def test_read_ledger_entry_is_the_read_of_its_position() -> None:
    """Naming an entry and naming its position build the same statement."""
    sample_log_entry = make(
        as_CaseLedgerEntry,
        context=_CASE_URI,
        log_index=4,
        log_object_id="https://example.org/activities/act-004",
        semantic_type="ReportCreated",
        prev_log_hash="ef" * 32,
        entry_hash="ab" * 32,
        received_at=ACT_AT,
        published=ACT_AT,
    )
    by_entry = read_ledger_at_entry_activity(
        sample_log_entry, actor=_ACTOR_URI, at=authored_at()
    )
    by_position = read_ledger_position_activity(
        sample_log_entry.context,
        LedgerPosition(
            log_index=sample_log_entry.log_index,
            entry_hash=sample_log_entry.entry_hash,
        ),
        actor=_ACTOR_URI,
        at=authored_at(),
    )

    assert isinstance(by_entry.object_, as_OrderedCollection)
    assert isinstance(by_position.object_, as_OrderedCollection)
    assert by_entry.object_.id_ == f"{_CASE_URI}/ledger"
    assert by_entry.object_.id_ == by_position.object_.id_
    assert by_entry.ledger_position == by_position.ledger_position


@pytest.mark.spec("AF-04-001")
def test_read_ledger_entry_without_a_hash_raises(
    sample_log_entry: CaseLedgerEntry,
) -> None:
    """An entry whose position cannot be stated is a construction error."""
    with pytest.raises(VultronActivityConstructionError):
        read_ledger_at_entry_activity(
            sample_log_entry, actor=_ACTOR_URI, at=authored_at()
        )
