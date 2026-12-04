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

"""Unit tests for CaseLedgerEntry, CaseLedger, and BTBridge
leadership guard.

Covers:

- ``CaseLedgerEntry`` construction, auto-hash computation, and ``verify_hash``
  (SYNC-07-001, CLP-02-001 through CLP-02-007).
- ``CaseLedger`` append-only semantics, hash-chain integrity,
  ``tail_hash``, and ``verify_chain``
  (SYNC-01-001, SYNC-01-002, SYNC-01-003, SYNC-07-001,
  CLP-04-001, CLP-04-003, CLP-04-007).
- ``CaseLedger.append()`` logging at INFO and DEBUG levels (SL-03-001,
  SL-04-001).
- ``VultronReplicationState`` construction and DataLayer serialisation
  (SYNC-04-001, SYNC-04-002).
- ``BTBridge`` leadership guard port — default always-True behaviour and
  non-leader short-circuit (SYNC-09-003).
"""

import hashlib
import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from unittest.mock import MagicMock

import py_trees
import pytest
from pydantic import ValidationError

from test.support.act_clock import ACT_AT
from test.support.act_runner import run_tree
from test.support.objects import with_times
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.models.case_ledger import (
    CaseLedger,
    HashChainLedgerRecord,
    compute_genesis_hash,
    ledger_entry_hash_intact,
)
from vultron.core.models.case_ledger.hashing import (
    _canonical_bytes,
    _sha256_hex,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.replication_state import VultronReplicationState

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

CASE_ID = "urn:uuid:case-1234"
OBJECT_ID = "urn:uuid:report-5678"
CASE_ACTOR_ID = "https://example.org/actors/case-actor"

# A fixed genesis hash for consistent tests — computed from known inputs
_FIXED_CREATED_AT = datetime(2024, 1, 1, 0, 0, 0, tzinfo=UTC)
CASE_GENESIS_HASH = compute_genesis_hash(
    CASE_ID, _FIXED_CREATED_AT, CASE_ACTOR_ID
)

_ZERO_HASH: str = "0" * 64  # arbitrary prev_log_hash for test chains


@pytest.fixture
def empty_log() -> CaseLedger:
    return CaseLedger(case_id=CASE_ID, genesis_hash=CASE_GENESIS_HASH)


@pytest.fixture
def log_with_one_entry(empty_log: CaseLedger) -> CaseLedger:
    empty_log.append(
        object_id=OBJECT_ID, semantic_type="report_received", at=ACT_AT
    )
    return empty_log


@pytest.fixture
def log_with_three_entries(empty_log: CaseLedger) -> CaseLedger:
    empty_log.append(
        object_id="urn:uuid:obj1",
        semantic_type="report_received",
        payload_snapshot={"id": "urn:uuid:obj1"},
        at=ACT_AT,
    )
    empty_log.append(
        object_id="urn:uuid:obj2",
        semantic_type="case_created",
        payload_snapshot={"id": "urn:uuid:obj2"},
        at=ACT_AT,
    )
    empty_log.append(
        object_id="urn:uuid:obj3",
        semantic_type="participant_added",
        at=ACT_AT,
    )
    return empty_log


# ---------------------------------------------------------------------------
# _canonical_bytes / _sha256_hex helpers
# ---------------------------------------------------------------------------


class TestCanonicalHelpers:
    def test_canonical_bytes_sorted_keys(self) -> None:
        data = {"z": 1, "a": 2, "m": 3}
        result = _canonical_bytes(data)
        parsed = json.loads(result.decode("utf-8"))
        assert list(parsed.keys()) == ["a", "m", "z"]

    def test_canonical_bytes_compact_no_whitespace(self) -> None:
        result = _canonical_bytes({"key": "value"})
        assert b" " not in result

    def test_sha256_hex_returns_64_char_hex(self) -> None:
        digest = _sha256_hex({"foo": "bar"})
        assert len(digest) == 64
        assert all(c in "0123456789abcdef" for c in digest)

    def test_sha256_hex_deterministic(self) -> None:
        data = {"a": 1, "b": 2}
        assert _sha256_hex(data) == _sha256_hex(data)

    def test_sha256_hex_matches_manual(self) -> None:
        data = {"key": "value"}
        canonical = json.dumps(
            data, sort_keys=True, separators=(",", ":"), default=str
        )
        expected = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        assert _sha256_hex(data) == expected


# ---------------------------------------------------------------------------
# compute_genesis_hash
# ---------------------------------------------------------------------------


class TestComputeGenesisHash:
    @pytest.mark.spec("CLP-08-002")
    def test_digest_is_sha256_of_the_pipe_joined_owner_anchored_inputs(
        self,
    ) -> None:
        owner = "https://example.org/actors/vendor"
        # The time takes the fixed six-digit form (CS-13-007), even at a
        # whole second.
        stamp = "2024-01-01T00:00:00.000000+00:00"
        expected = hashlib.sha256(
            f"{CASE_ID}|{stamp}|{owner}".encode()
        ).hexdigest()
        assert (
            compute_genesis_hash(
                case_id=CASE_ID,
                created_at=_FIXED_CREATED_AT,
                owner_actor_id=owner,
            )
            == expected
        )

    def test_returns_64_char_hex(self) -> None:
        result = compute_genesis_hash(
            CASE_ID, _FIXED_CREATED_AT, CASE_ACTOR_ID
        )
        assert len(result) == 64
        assert all(c in "0123456789abcdef" for c in result)

    def test_deterministic_same_inputs(self) -> None:
        h1 = compute_genesis_hash(CASE_ID, _FIXED_CREATED_AT, CASE_ACTOR_ID)
        h2 = compute_genesis_hash(CASE_ID, _FIXED_CREATED_AT, CASE_ACTOR_ID)
        assert h1 == h2

    def test_different_case_ids_give_different_hashes(self) -> None:
        h1 = compute_genesis_hash(CASE_ID, _FIXED_CREATED_AT, CASE_ACTOR_ID)
        h2 = compute_genesis_hash(
            "urn:uuid:other-case", _FIXED_CREATED_AT, CASE_ACTOR_ID
        )
        assert h1 != h2

    def test_different_actor_ids_give_different_hashes(self) -> None:
        h1 = compute_genesis_hash(CASE_ID, _FIXED_CREATED_AT, CASE_ACTOR_ID)
        h2 = compute_genesis_hash(
            CASE_ID, _FIXED_CREATED_AT, "https://example.org/actors/other"
        )
        assert h1 != h2

    def test_different_timestamps_give_different_hashes(self) -> None:
        h1 = compute_genesis_hash(CASE_ID, _FIXED_CREATED_AT, CASE_ACTOR_ID)
        h2 = compute_genesis_hash(
            CASE_ID,
            datetime(2024, 6, 1, 12, 0, 0, tzinfo=UTC),
            CASE_ACTOR_ID,
        )
        assert h1 != h2


# ---------------------------------------------------------------------------
# CaseLedgerEntry
# ---------------------------------------------------------------------------


class TestCaseLedgerEntry:
    def test_construction_sets_required_fields(self) -> None:
        entry = HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id=OBJECT_ID,
            semantic_type="report_received",
            prev_log_hash=_ZERO_HASH,
            received_at=ACT_AT,
        )
        assert entry.case_id == CASE_ID
        assert entry.log_index == 0
        assert entry.object_id == OBJECT_ID
        assert entry.semantic_type == "report_received"
        assert entry.prev_log_hash == _ZERO_HASH

    @pytest.mark.spec("SYNC-01-003")
    def test_entry_hash_auto_computed(self) -> None:
        entry = HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id=OBJECT_ID,
            semantic_type="report_received",
            prev_log_hash=_ZERO_HASH,
            received_at=ACT_AT,
        )
        assert entry.entry_hash != ""
        assert len(entry.entry_hash) == 64

    def test_entry_hash_verify_hash_passes(self) -> None:
        entry = HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id=OBJECT_ID,
            semantic_type="report_received",
            prev_log_hash=_ZERO_HASH,
            received_at=ACT_AT,
        )
        assert entry.verify_hash()

    @pytest.mark.spec("SYNC-01-003")
    def test_entry_hash_tamper_detection(self) -> None:
        entry = HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id=OBJECT_ID,
            semantic_type="report_received",
            prev_log_hash=_ZERO_HASH,
            received_at=ACT_AT,
        )
        # Manually tamper with object_id after creation
        object.__setattr__(entry, "object_id", "urn:uuid:tampered")
        assert not entry.verify_hash()

    @pytest.mark.spec("SYNC-01-008")
    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason=(
            "SYNC-01-008: the entry hash is over json.dumps(sort_keys=True, "
            "compact separators), which escapes non-ASCII text and writes "
            "9.0 where RFC 8785 JCS writes 9. Tracked by #3659."
        ),
    )
    def test_entry_hash_is_over_the_jcs_serialization(self) -> None:
        """The hash is SHA-256 of the RFC 8785 JCS bytes of the hashed content.

        The snapshot holds the two values where JCS and Python's ``json.dumps``
        disagree: non-ASCII text (JCS writes UTF-8, ``json.dumps`` writes
        ``\\u00fc``) and a whole-valued float (JCS writes ``9``, ``json.dumps``
        writes ``9.0``). The expected bytes are written out by hand, in JCS key
        order, so the test depends on no canonicalization library.
        """
        entry = HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id=OBJECT_ID,
            semantic_type="report_received",
            payload_snapshot={"name": "Jürgen", "score": 9.0},
            prev_log_hash=_ZERO_HASH,
            received_at=_FIXED_CREATED_AT,
        )
        jcs = (
            "{"
            f'"case_id":"{CASE_ID}",'
            '"log_index":0,'
            f'"object_id":"{OBJECT_ID}",'
            '"payload_snapshot":{"name":"Jürgen","score":9},'
            f'"prev_log_hash":"{_ZERO_HASH}",'
            '"received_at":"2024-01-01T00:00:00.000000+00:00",'
            '"semantic_type":"report_received",'
            '"term":null'
            "}"
        ).encode()

        assert entry.entry_hash == hashlib.sha256(jcs).hexdigest()

    def test_verify_hash_survives_pydantic_roundtrip(self) -> None:
        """``verify_hash()`` MUST return True after a model_dump / model_validate cycle.

        Replicas receive a ``HashChainLedgerRecord`` as wire data via
        ``Add(CaseLedgerEntry)`` and reconstruct it via Pydantic
        deserialization.  ``received_at`` MUST be preserved from the wire
        payload rather than regenerated by ``default_factory``, otherwise the
        recomputed hash diverges from the authored hash and ``verify_hash()``
        returns False.  This is the canonicality contract described in
        ``_hashable_dict`` (CLP-02-008, SYNC-01-003, AC-4 from ISSUE-2252).
        """
        original = HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id=OBJECT_ID,
            semantic_type="accept_case_ownership_transfer",
            prev_log_hash=_ZERO_HASH,
            payload_snapshot={
                "id": OBJECT_ID,
                "type": "Accept",
                "actor": CASE_ACTOR_ID,
                "context": CASE_ID,
            },
            received_at=ACT_AT,
        )
        assert original.verify_hash()

        # Simulate wire transmission: dump to dict, then deserialize.
        roundtripped = HashChainLedgerRecord.model_validate(
            original.model_dump()
        )

        assert roundtripped.entry_hash == original.entry_hash
        assert roundtripped.received_at == original.received_at
        assert roundtripped.verify_hash(), (
            "verify_hash() returned False after Pydantic roundtrip — "
            "received_at or payload_snapshot was not preserved (ISSUE-2252 AC-4)"
        )

    @pytest.mark.spec("CS-13-007")
    @pytest.mark.parametrize(
        "received_at",
        [
            _FIXED_CREATED_AT,
            "2024-01-01T00:00:00Z",
            "2024-01-01T00:00:00.000000+00:00",
        ],
        ids=["datetime", "whole-second-text", "fixed-form-text"],
    )
    def test_one_receipt_instant_hashes_alike_in_any_spelling(
        self, received_at: object
    ) -> None:
        """The hash input writes ``received_at`` in the fixed form, so a
        replica's spelling of the instant does not change the hash."""
        entry = HashChainLedgerRecord.model_validate(
            {
                "case_id": CASE_ID,
                "log_index": 0,
                "object_id": OBJECT_ID,
                "semantic_type": "test",
                "prev_log_hash": _ZERO_HASH,
                "received_at": received_at,
            }
        )
        assert entry._hashable_dict()["received_at"] == (
            "2024-01-01T00:00:00.000000+00:00"
        )
        assert entry.verify_hash()

    @pytest.mark.parametrize("received_at", ["not a time", 12.5j])
    def test_an_unreadable_receipt_time_is_refused(
        self, received_at: object
    ) -> None:
        """The hash input itself refuses a ``received_at`` it cannot read.

        Both values would also be refused by ordinary field validation, so a
        bare ``pytest.raises`` could not fail for the branch this names.  The
        locus tells them apart: the model-level validator that builds the hash
        input reports an empty ``loc``, while field validation reports
        ``("received_at",)``.
        """
        with pytest.raises(ValidationError) as exc_info:
            HashChainLedgerRecord.model_validate(
                {
                    "case_id": CASE_ID,
                    "log_index": 0,
                    "object_id": OBJECT_ID,
                    "semantic_type": "test",
                    "prev_log_hash": _ZERO_HASH,
                    "received_at": received_at,
                }
            )
        assert [e["loc"] for e in exc_info.value.errors()] == [()]

    def test_a_raw_datetime_in_a_snapshot_hashes_in_the_fixed_form(
        self,
    ) -> None:
        """``_canonical_bytes`` writes a stray ``datetime`` in the fixed form."""
        stamp = datetime(2024, 1, 1, tzinfo=UTC)
        assert _canonical_bytes({"at": stamp}) == (
            b'{"at":"2024-01-01T00:00:00.000000+00:00"}'
        )
        with pytest.raises(TypeError, match="no canonical JSON form"):
            _canonical_bytes({"x": object()})

    def test_term_defaults_to_none(self) -> None:
        entry = HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id=OBJECT_ID,
            semantic_type="test",
            prev_log_hash=_ZERO_HASH,
            received_at=ACT_AT,
        )
        assert entry.term is None

    @pytest.mark.spec("SYNC-08-006")
    def test_different_entries_have_different_hashes(self) -> None:
        e1 = HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id="urn:uuid:obj1",
            semantic_type="test",
            prev_log_hash=_ZERO_HASH,
            received_at=ACT_AT,
        )
        e2 = HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id="urn:uuid:obj2",
            semantic_type="test",
            prev_log_hash=_ZERO_HASH,
            received_at=ACT_AT,
        )
        assert e1.entry_hash != e2.entry_hash

    def test_entry_hash_not_in_hashable_dict(self) -> None:
        """entry_hash MUST be excluded from the content that is hashed."""
        entry = HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id=OBJECT_ID,
            semantic_type="test",
            prev_log_hash=_ZERO_HASH,
            received_at=ACT_AT,
        )
        hashable = entry._hashable_dict()
        assert "entry_hash" not in hashable

    def test_payload_snapshot_stored_as_dict(self) -> None:
        snap = {"id": OBJECT_ID, "type": "Offer"}
        entry = HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id=OBJECT_ID,
            semantic_type="test",
            prev_log_hash=_ZERO_HASH,
            payload_snapshot=snap,
            received_at=ACT_AT,
        )
        assert entry.payload_snapshot == snap


# ---------------------------------------------------------------------------
# CaseLedger — append semantics
# ---------------------------------------------------------------------------


class TestCaseLedgerAppend:
    @pytest.mark.spec("CLP-08-004")
    def test_empty_log_tail_hash_is_genesis(
        self, empty_log: CaseLedger
    ) -> None:
        assert empty_log.tail_hash == CASE_GENESIS_HASH

    def test_empty_log_next_index_is_zero(self, empty_log: CaseLedger) -> None:
        assert empty_log.next_index == 0

    def test_first_entry_log_index_is_zero(
        self, log_with_one_entry: CaseLedger
    ) -> None:
        assert log_with_one_entry.entries[0].log_index == 0

    @pytest.mark.spec("CLP-08-001")
    def test_first_entry_prev_hash_is_genesis(
        self, log_with_one_entry: CaseLedger
    ) -> None:
        assert log_with_one_entry.entries[0].prev_log_hash == CASE_GENESIS_HASH

    def test_tail_hash_updates_after_append(
        self, log_with_one_entry: CaseLedger
    ) -> None:
        assert (
            log_with_one_entry.tail_hash
            == log_with_one_entry.entries[0].entry_hash
        )

    @pytest.mark.spec("SYNC-01-007")
    def test_second_entry_prev_hash_equals_first_entry_hash(
        self, empty_log: CaseLedger
    ) -> None:
        e1 = empty_log.append(
            object_id="urn:uuid:a", semantic_type="first", at=ACT_AT
        )
        e2 = empty_log.append(
            object_id="urn:uuid:b", semantic_type="second", at=ACT_AT
        )
        assert e2.prev_log_hash == e1.entry_hash

    def test_log_indices_monotonically_increase(
        self, log_with_three_entries: CaseLedger
    ) -> None:
        for i, entry in enumerate(log_with_three_entries.entries):
            assert entry.log_index == i

    def test_next_index_increments(self, empty_log: CaseLedger) -> None:
        assert empty_log.next_index == 0
        empty_log.append(
            object_id="urn:uuid:a", semantic_type="first", at=ACT_AT
        )
        assert empty_log.next_index == 1
        empty_log.append(
            object_id="urn:uuid:b", semantic_type="second", at=ACT_AT
        )
        assert empty_log.next_index == 2

    def test_returned_entry_matches_stored(
        self, empty_log: CaseLedger
    ) -> None:
        returned = empty_log.append(
            object_id=OBJECT_ID, semantic_type="test", at=ACT_AT
        )
        stored = empty_log.entries[0]
        assert returned is stored

    def test_omitting_payload_snapshot_gives_empty_dict(
        self, empty_log: CaseLedger
    ) -> None:
        """Omitting payload_snapshot produces an empty dict on the entry."""
        entry = empty_log.append(
            object_id=OBJECT_ID, semantic_type="test", at=ACT_AT
        )
        assert entry.payload_snapshot == {}
        assert entry.payload_snapshot is not None


# ---------------------------------------------------------------------------
# CaseLedger — append-only enforcement
# ---------------------------------------------------------------------------


@pytest.mark.spec("SYNC-01-001")
class TestCaseLedgerAppendOnly:
    def test_entries_returns_tuple(
        self, log_with_one_entry: CaseLedger
    ) -> None:
        assert isinstance(log_with_one_entry.entries, tuple)

    def test_entries_tuple_is_immutable(
        self, log_with_one_entry: CaseLedger
    ) -> None:
        entries = log_with_one_entry.entries
        with pytest.raises((TypeError, AttributeError)):
            entries[0] = None  # type: ignore[index]

    def test_adding_to_entries_tuple_does_not_affect_log(
        self, empty_log: CaseLedger
    ) -> None:
        """Mutating the returned tuple does not affect the underlying log."""
        empty_log.append(
            object_id="urn:uuid:a", semantic_type="first", at=ACT_AT
        )
        snapshot = empty_log.entries
        assert len(snapshot) == 1
        empty_log.append(
            object_id="urn:uuid:b", semantic_type="second", at=ACT_AT
        )
        # snapshot captured before second append is still length 1
        assert len(snapshot) == 1
        assert len(empty_log.entries) == 2

    def test_case_id_is_read_only(self, empty_log: CaseLedger) -> None:
        with pytest.raises(AttributeError):
            empty_log.case_id = "urn:uuid:modified"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# CaseLedger — entries view (CLP-04-001, CLP-04-003, CLP-04-007)
# ---------------------------------------------------------------------------


class TestCaseLedgerRecordedProjection:
    def test_all_entries_canonical(
        self, log_with_three_entries: CaseLedger
    ) -> None:
        """All entries are canonical records — no rejected entries (CLP-04-007)."""
        assert len(log_with_three_entries.entries) == 3

    def test_entries_is_tuple(self, log_with_one_entry: CaseLedger) -> None:
        assert isinstance(log_with_one_entry.entries, tuple)


# ---------------------------------------------------------------------------
# CaseLedger — hash chain verification (SYNC-07-001)
# ---------------------------------------------------------------------------


class TestCaseLedgerVerifyChain:
    def test_empty_log_chain_valid(self, empty_log: CaseLedger) -> None:
        assert empty_log.verify_chain()

    def test_single_entry_chain_valid(
        self, log_with_one_entry: CaseLedger
    ) -> None:
        assert log_with_one_entry.verify_chain()

    def test_three_entry_chain_valid(
        self, log_with_three_entries: CaseLedger
    ) -> None:
        assert log_with_three_entries.verify_chain()

    def test_tampered_entry_hash_fails_verify_chain(
        self, log_with_one_entry: CaseLedger
    ) -> None:
        tampered = log_with_one_entry._entries[0]
        # Tamper with the stored hash to simulate corruption
        object.__setattr__(tampered, "entry_hash", "deadbeef" * 8)
        assert not log_with_one_entry.verify_chain()

    def test_tampered_prev_hash_fails_verify_chain(
        self, empty_log: CaseLedger
    ) -> None:
        empty_log.append(
            object_id="urn:uuid:a", semantic_type="first", at=ACT_AT
        )
        e2 = empty_log.append(
            object_id="urn:uuid:b", semantic_type="second", at=ACT_AT
        )
        # Tamper with e2's prev_log_hash to point at something wrong
        object.__setattr__(e2, "prev_log_hash", _ZERO_HASH)
        # verify_chain should detect the broken link
        assert not empty_log.verify_chain()

    @pytest.mark.spec("SYNC-08-006")
    def test_all_entry_hashes_unique(
        self, log_with_three_entries: CaseLedger
    ) -> None:
        hashes = [e.entry_hash for e in log_with_three_entries.entries]
        assert len(set(hashes)) == len(hashes)


# ---------------------------------------------------------------------------
# CaseLedger — append logging (SL-03-001, SL-04-001)
# ---------------------------------------------------------------------------


class TestCaseLedgerAppendLogging:
    """Verify INFO and DEBUG log emission from CaseLedger.append()."""

    def test_info_log_emitted_on_recorded_append(
        self, empty_log: CaseLedger, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(
            logging.INFO, logger="vultron.core.models.case_ledger"
        ):
            empty_log.append(
                object_id=OBJECT_ID, semantic_type="report_received", at=ACT_AT
            )
        assert any(
            r.levelno == logging.INFO and "report_received" in r.message
            for r in caplog.records
        )

    def test_info_log_contains_semantic_type(
        self, empty_log: CaseLedger, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(
            logging.INFO, logger="vultron.core.models.case_ledger"
        ):
            empty_log.append(
                object_id=OBJECT_ID,
                semantic_type="participant_added",
                at=ACT_AT,
            )
        assert any("participant_added" in r.message for r in caplog.records)

    def test_info_log_contains_log_index(
        self, empty_log: CaseLedger, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(
            logging.INFO, logger="vultron.core.models.case_ledger"
        ):
            empty_log.append(
                object_id=OBJECT_ID, semantic_type="test_event", at=ACT_AT
            )
        assert any("log_index=0" in r.message for r in caplog.records)

    def test_debug_log_contains_entry_hash(
        self, empty_log: CaseLedger, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(
            logging.DEBUG, logger="vultron.core.models.case_ledger"
        ):
            entry = empty_log.append(
                object_id=OBJECT_ID, semantic_type="test_event", at=ACT_AT
            )
        expected_prefix = entry.entry_hash[:16]
        assert any(
            expected_prefix in r.message
            for r in caplog.records
            if r.levelno == logging.DEBUG
        )

    def test_debug_log_emitted_with_payload(
        self, empty_log: CaseLedger, caplog: pytest.LogCaptureFixture
    ) -> None:
        snap = {"id": OBJECT_ID, "type": "Create"}
        with caplog.at_level(
            logging.DEBUG, logger="vultron.core.models.case_ledger"
        ):
            empty_log.append(
                object_id=OBJECT_ID,
                semantic_type="test_event",
                payload_snapshot=snap,
                at=ACT_AT,
            )
        assert any(
            r.levelno == logging.DEBUG and "Create" in r.message
            for r in caplog.records
        )


# ---------------------------------------------------------------------------
# VultronReplicationState
# ---------------------------------------------------------------------------

CASE_URI = "urn:uuid:case-abcd"


class TestReplicationState:
    def test_construction_with_peer_id(self) -> None:
        peer = "https://example.org/vendor"
        state = VultronReplicationState(
            case_id=CASE_URI, peer_id=peer, updated_at=ACT_AT
        )
        assert state.peer_id == peer

    def test_default_last_acknowledged_hash_is_genesis(self) -> None:
        state = VultronReplicationState(
            case_id=CASE_URI,
            peer_id="https://example.org/finder",
            updated_at=ACT_AT,
        )
        assert state.last_acknowledged_hash == ""

    def test_custom_last_acknowledged_hash(self) -> None:
        digest = "a" * 64
        state = VultronReplicationState(
            case_id=CASE_URI,
            peer_id="https://example.org/finder",
            last_acknowledged_hash=digest,
            updated_at=ACT_AT,
        )
        assert state.last_acknowledged_hash == digest

    def test_updated_at_is_set(self) -> None:
        state = VultronReplicationState(
            case_id=CASE_URI,
            peer_id="https://example.org/finder",
            updated_at=ACT_AT,
        )
        assert state.updated_at is not None

    def test_pydantic_serialisation_round_trip(self) -> None:
        state = VultronReplicationState(
            case_id=CASE_URI,
            peer_id="https://example.org/finder",
            updated_at=ACT_AT,
        )
        dumped = state.model_dump(by_alias=True)
        restored = VultronReplicationState.model_validate(dumped)
        assert restored.peer_id == state.peer_id
        assert restored.last_acknowledged_hash == state.last_acknowledged_hash


# ---------------------------------------------------------------------------
# BTBridge — leadership guard (SYNC-09-003)
# ---------------------------------------------------------------------------


class TestBTBridgeLeadershipGuard:
    """Tests for the is_leader port added by SYNC-09-003."""

    def _make_bridge(
        self, is_leader_fn: Callable[[], bool] | None = None
    ) -> BTBridge:
        dl = MagicMock()
        if is_leader_fn is not None:
            return BTBridge(datalayer=dl, is_leader=is_leader_fn)
        return BTBridge(datalayer=dl)

    def test_default_is_leader_returns_true(self) -> None:
        bridge = self._make_bridge()
        assert bridge.is_leader() is True

    def test_custom_is_leader_false_skips_execution(self) -> None:
        bridge = self._make_bridge(is_leader_fn=lambda: False)
        dummy_tree = py_trees.behaviours.Success(name="noop")
        result = run_tree(
            bridge,
            tree=dummy_tree,
            actor_id="urn:uuid:actor1",
        )
        from py_trees.common import Status

        assert result.status == Status.FAILURE
        assert "not the replication leader" in result.feedback_message

    def test_custom_is_leader_true_executes_normally(self) -> None:
        """When is_leader() returns True, the tree executes normally."""
        bridge = self._make_bridge(is_leader_fn=lambda: True)
        dummy_tree = py_trees.behaviours.Success(name="noop")
        result = run_tree(
            bridge,
            tree=dummy_tree,
            actor_id="urn:uuid:actor1",
        )
        from py_trees.common import Status

        assert result.status == Status.SUCCESS

    def test_bridge_without_explicit_is_leader_executes_normally(self) -> None:
        """Omitting is_leader defaults to always-True (single-node behaviour)."""
        bridge = self._make_bridge()
        dummy_tree = py_trees.behaviours.Success(name="noop")
        result = run_tree(
            bridge,
            tree=dummy_tree,
            actor_id="urn:uuid:actor1",
        )
        from py_trees.common import Status

        assert result.status == Status.SUCCESS

    def test_inner_bridge_inherits_is_leader_false_from_blackboard(
        self,
    ) -> None:
        """Inner BTBridge inherits is_leader=False from outer blackboard (CLP-08-005).

        An outer execution with is_leader=False writes that guard to the
        blackboard via setup_tree().  A second BTBridge constructed inside
        the execution without an explicit is_leader must read and respect
        the inherited guard rather than defaulting to always-True.
        """
        import py_trees
        from py_trees.common import Status

        from vultron.core.behaviors.bridge import BTBridge

        # Manually write is_leader=False to the blackboard, simulating
        # what an outer BTBridge.setup_tree() does before a node runs.
        bb = py_trees.blackboard.Client(name="test-outer-setup")
        bb.register_key(key="is_leader", access=py_trees.common.Access.WRITE)
        bb.is_leader = lambda: False

        try:
            dl = MagicMock()
            # Inner bridge constructed without explicit is_leader — must inherit.
            inner_bridge = BTBridge(datalayer=dl)
            dummy_tree = py_trees.behaviours.Success(name="noop")
            result = run_tree(
                inner_bridge,
                tree=dummy_tree,
                actor_id="urn:uuid:actor1",
            )
            assert result.status == Status.FAILURE
            assert "not the replication leader" in result.feedback_message
        finally:
            py_trees.blackboard.Blackboard.storage.pop("/is_leader", None)
            py_trees.blackboard.Blackboard.storage.pop("is_leader", None)

    def test_inner_bridge_inherits_is_leader_true_from_blackboard(
        self,
    ) -> None:
        """Inner BTBridge inherits is_leader=True from outer blackboard (CLP-08-005).

        When the outer execution's is_leader is True, the inner bridge
        must execute normally (not block on leadership).
        """
        import py_trees
        from py_trees.common import Status

        from vultron.core.behaviors.bridge import BTBridge

        bb = py_trees.blackboard.Client(name="test-outer-setup-true")
        bb.register_key(key="is_leader", access=py_trees.common.Access.WRITE)
        bb.is_leader = lambda: True

        try:
            dl = MagicMock()
            inner_bridge = BTBridge(datalayer=dl)
            dummy_tree = py_trees.behaviours.Success(name="noop")
            result = run_tree(
                inner_bridge,
                tree=dummy_tree,
                actor_id="urn:uuid:actor1",
            )
            assert result.status == Status.SUCCESS
        finally:
            py_trees.blackboard.Blackboard.storage.pop("/is_leader", None)
            py_trees.blackboard.Blackboard.storage.pop("is_leader", None)

    def test_explicit_is_leader_overrides_blackboard(self) -> None:
        """Explicit is_leader on inner bridge overrides any blackboard value.

        A bridge constructed with an explicit guard must use that guard,
        not the inherited blackboard value.
        """
        import py_trees
        from py_trees.common import Status

        from vultron.core.behaviors.bridge import BTBridge

        # Blackboard says False — but the bridge was given explicit True.
        bb = py_trees.blackboard.Client(name="test-explicit-override")
        bb.register_key(key="is_leader", access=py_trees.common.Access.WRITE)
        bb.is_leader = lambda: False

        try:
            dl = MagicMock()
            # Explicitly constructed with is_leader=True — must win.
            inner_bridge = BTBridge(datalayer=dl, is_leader=lambda: True)
            dummy_tree = py_trees.behaviours.Success(name="noop")
            result = run_tree(
                inner_bridge,
                tree=dummy_tree,
                actor_id="urn:uuid:actor1",
            )
            assert result.status == Status.SUCCESS
        finally:
            py_trees.blackboard.Blackboard.storage.pop("/is_leader", None)
            py_trees.blackboard.Blackboard.storage.pop("is_leader", None)


# ---------------------------------------------------------------------------
# Stored-entry round trip (#3744)
# ---------------------------------------------------------------------------


class TestLedgerEntryRoundTrip:
    """The stored ``CaseLedgerEntry`` reproduces the record's hash."""

    @pytest.mark.spec("SYNC-01-003")
    @pytest.mark.spec("CLP-14-002")
    def test_to_ledger_entry_keeps_hashed_received_at(
        self, log_with_one_entry: CaseLedger
    ) -> None:
        record = log_with_one_entry.entries[0]

        entry = record.to_ledger_entry()

        assert entry.received_at == record.received_at
        assert entry.published == record.received_at
        assert entry.entry_hash == record.entry_hash
        assert ledger_entry_hash_intact(entry)

    @pytest.mark.spec("SYNC-03-006")
    def test_changed_content_is_not_intact(
        self, log_with_one_entry: CaseLedger
    ) -> None:
        entry = log_with_one_entry.entries[0].to_ledger_entry()

        tampered = entry.model_copy(update={"semantic_type": "other"})

        assert not ledger_entry_hash_intact(tampered)

    @pytest.mark.spec("SYNC-03-012")
    @pytest.mark.spec("SYNC-03-006")
    def test_entry_stating_no_hash_is_not_intact(
        self, log_with_one_entry: CaseLedger
    ) -> None:
        entry = log_with_one_entry.entries[0].to_ledger_entry()

        unhashed = entry.model_copy(update={"entry_hash": ""})

        assert not ledger_entry_hash_intact(unhashed)


@pytest.mark.spec("CLP-04-007", "CLP-02-004")
@pytest.mark.parametrize(
    "key", ["disposition", "reasonCode", "reasonDetail", "reason_code"]
)
def test_entry_carries_no_disposition_fields(key: str) -> None:
    """The ledger holds only admitted entries, so an entry has no verdict."""
    assert not {"disposition", "reason_code", "reason_detail"} & set(
        CaseLedgerEntry.model_fields
    )
    with pytest.raises(ValueError, match=key):
        CaseLedgerEntry.model_validate(
            with_times(
                CaseLedgerEntry,
                {
                    "context": CASE_ID,
                    "logIndex": 0,
                    "logObjectId": OBJECT_ID,
                    "semanticType": "invite_actor_to_case",
                    key: "refused",
                },
            )
        )
