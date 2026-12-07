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

"""CLP-14/CLP-15 timestamp enforcement at the ``CreateLogEntryNode`` boundary.

``_validate_entry_timestamps`` existed since ``fcc836ce8`` but the only
production call site never supplied the temporal context it needed, so the
guard never ran (ISSUE-2824).  These tests exercise it through the node — the
layer where it actually has to fire — rather than by calling the private
validator directly, so a future regression that unwires the call site fails
here.

Spec: CLP-14-006, CLP-14-007, CLP-14-008, CLP-14-009, CLP-15-003, CLP-15-005,
CLP-07-011.
"""

import logging
from datetime import UTC, datetime, timedelta

import py_trees
import pytest
from py_trees.common import Status

from test.core.behaviors.sync.nodes.conftest import (
    CASE_ID,
    OWNER_ACTOR_ID,
    PARTICIPANT_ACTOR_ID,
)
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_tree
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.config.app import config_override
from vultron.core.behaviors import act_keys
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.sync.nodes import CreateLogEntryNode
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord

_ZERO_HASH: str = "0" * 64
_ACT_UNDER_TEST = "https://example.org/activities/act-under-test"

# The case is created an hour ago so a snapshot can be stamped either side of
# it without tripping the staleness window (CLP-14-015, default seven days).
CASE_CREATED = datetime.now(tz=UTC) - timedelta(hours=1)


def _note_snapshot(actor_id: str, published: datetime) -> dict[str, object]:
    return {
        "type": "Add",
        "actor": actor_id,
        "published": published.isoformat(),
        "object": {
            "type": "Note",
            "id": f"https://example.org/notes/{published.timestamp()}",
            "context": CASE_ID,
        },
        "context": CASE_ID,
    }


@pytest.fixture
def datalayer() -> SqliteDataLayer:
    """Owner-scoped store, shadowing the package fixture.

    These trees execute as ``OWNER_ACTOR_ID``, and ``BTBridge._store_for_actor``
    reconciles the store to the executing actor (BT-05-005).  A
    participant-scoped store would leave the seeded case and predecessor entries
    in a store the node never reads, and every timestamp check would silently
    skip for want of context — the exact vacuous-pass shape this file exists to
    prevent.
    """
    return SqliteDataLayer("sqlite:///:memory:", actor_id=OWNER_ACTOR_ID)


@pytest.fixture
def timed_case(datalayer: SqliteDataLayer) -> VulnerabilityCase:
    """A stored case whose ``published`` is a known hour in the past."""
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        attributed_to=OWNER_ACTOR_ID,
        published=CASE_CREATED,
    )
    datalayer.save(case)
    return case


def _persist_prior_entry(
    datalayer: SqliteDataLayer,
    actor_id: str,
    published: datetime,
    log_index: int = 0,
) -> None:
    """Store one recorded entry so the node has a per-actor predecessor."""
    entry = _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=f"https://example.org/activities/prior-{log_index}",
            semantic_type="note_added",
            payload_snapshot=_note_snapshot(actor_id, published),
            prev_log_hash=_ZERO_HASH,
            received_at=ACT_AT,
        )
    )
    datalayer.save(entry)


def _run(
    bridge: BTBridge,
    snapshot: dict[str, object],
    tail_index: int = -1,
    at: datetime | None = None,
) -> BTExecutionResult:
    return run_tree(
        bridge,
        tree=with_act_keys(
            CreateLogEntryNode(
                semantic_type="note_added",
                name="CreateLogEntry",
            ),
            {
                act_keys.PAYLOAD_SNAPSHOT: snapshot,
                act_keys.CASE_ID: CASE_ID,
                act_keys.OBJECT_ID: _ACT_UNDER_TEST,
            },
        ),
        actor_id=OWNER_ACTOR_ID,
        tail_hash=_ZERO_HASH,
        tail_index=tail_index,
        at=at,
    )


@pytest.mark.spec("CLP-14-013")
def test_create_log_entry_node_rejects_payload_published_before_case_created(
    bridge: BTBridge, timed_case: VulnerabilityCase
) -> None:
    """An assertion stamped before the case existed is a CLP-14-013 violation."""
    result = _run(
        bridge,
        _note_snapshot(
            PARTICIPANT_ACTOR_ID, CASE_CREATED - timedelta(minutes=30)
        ),
    )

    assert result.status == Status.FAILURE
    assert "CLP-14-013" in result.feedback_message


@pytest.mark.spec("CLP-14-013")
def test_create_log_entry_node_tolerates_small_skew_before_case_created(
    bridge: BTBridge, timed_case: VulnerabilityCase
) -> None:
    """Clock skew within tolerance is not a violation (ADR-0079 option C)."""
    result = _run(
        bridge,
        _note_snapshot(
            PARTICIPANT_ACTOR_ID, CASE_CREATED - timedelta(seconds=30)
        ),
    )

    assert result.status == Status.SUCCESS


@pytest.mark.spec("CLP-15-003")
@pytest.mark.spec("CLP-15-005")
def test_create_log_entry_node_records_same_actor_timestamp_regression(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    timed_case: VulnerabilityCase,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A claimed-timestamp regression is recorded and reported, never refused.

    CLP-15-003 binds the *participant*, and CLP-15-005 forbids the CaseActor
    from reconstructing participant-internal causal order it cannot verify.
    Arrival order is not causal order — the transport gives no ordering
    guarantee (ADR-0037) — so refusing here would drop a well-formed assertion.
    And it would drop it completely: the guarded commit is ordered before the
    effect nodes (CLP-10-006), so a raise aborts the whole receive sequence with
    no ledger record and no retry.

    Beyond the configured skew tolerance the regression is reported at WARNING;
    ``test_..._logs_info_within_skew_tolerance`` covers the milder band. The
    25-minute gap here is comfortably outside the default 5-minute tolerance —
    a gap *equal* to the tolerance lands in the INFO band, since the comparison
    is inclusive.
    """
    _persist_prior_entry(
        datalayer,
        PARTICIPANT_ACTOR_ID,
        CASE_CREATED + timedelta(minutes=30),
    )

    with caplog.at_level(
        logging.INFO,
        logger="vultron.core.behaviors.sync.nodes.canonical_entry",
    ):
        result = _run(
            bridge,
            _note_snapshot(
                PARTICIPANT_ACTOR_ID, CASE_CREATED + timedelta(minutes=5)
            ),
            tail_index=0,
        )

    assert result.status == Status.SUCCESS

    records = [r for r in caplog.records if "CLP-15-003" in r.getMessage()]
    assert records, "expected a CLP-15-003 report"
    assert records[0].levelno == logging.WARNING
    assert "outside" in records[0].getMessage()


@pytest.mark.spec("CLP-15-003")
def test_create_log_entry_node_logs_info_within_skew_tolerance(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    timed_case: VulnerabilityCase,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A regression inside the skew budget is the milder band, at INFO.

    Unsynchronised clocks and reordered delivery produce small regressions as a
    matter of course; logging those at WARNING would train operators to ignore
    the level that signals a participant actually misbehaving
    (CLP-15-001/002).
    """
    _persist_prior_entry(
        datalayer,
        PARTICIPANT_ACTOR_ID,
        CASE_CREATED + timedelta(minutes=10),
    )

    with caplog.at_level(
        logging.INFO,
        logger="vultron.core.behaviors.sync.nodes.canonical_entry",
    ):
        result = _run(
            bridge,
            # 1 minute back, well inside the default 5-minute tolerance.
            _note_snapshot(
                PARTICIPANT_ACTOR_ID, CASE_CREATED + timedelta(minutes=9)
            ),
            tail_index=0,
        )

    assert result.status == Status.SUCCESS

    records = [r for r in caplog.records if "CLP-15-003" in r.getMessage()]
    assert records, "expected a CLP-15-003 report"
    assert records[0].levelno == logging.INFO
    assert "within" in records[0].getMessage()


@pytest.mark.spec("CLP-15-003")
def test_create_log_entry_node_silent_when_timestamps_do_not_regress(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    timed_case: VulnerabilityCase,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """No report at all when the actor's claimed times are non-decreasing.

    Guards the two tests above against vacuity: they would still pass if the
    guard logged CLP-15-003 unconditionally.
    """
    _persist_prior_entry(
        datalayer,
        PARTICIPANT_ACTOR_ID,
        CASE_CREATED + timedelta(minutes=5),
    )

    with caplog.at_level(
        logging.INFO,
        logger="vultron.core.behaviors.sync.nodes.canonical_entry",
    ):
        result = _run(
            bridge,
            _note_snapshot(
                PARTICIPANT_ACTOR_ID, CASE_CREATED + timedelta(minutes=10)
            ),
            tail_index=0,
        )

    assert result.status == Status.SUCCESS
    assert not [r for r in caplog.records if "CLP-15-003" in r.getMessage()]


@pytest.mark.spec("CLP-15-003")
def test_create_log_entry_node_accepts_cross_actor_clock_skew(
    bridge: BTBridge, datalayer: SqliteDataLayer, timed_case: VulnerabilityCase
) -> None:
    """Monotonicity is per participant — never across participants.

    ADR-0079 rejected wall-clock ordering (option C) precisely because two
    actors' clocks cannot be compared.  A later-committed entry from a
    *different* actor carrying an earlier claimed timestamp is legitimate.
    """
    _persist_prior_entry(
        datalayer, OWNER_ACTOR_ID, CASE_CREATED + timedelta(minutes=10)
    )

    result = _run(
        bridge,
        _note_snapshot(
            PARTICIPANT_ACTOR_ID, CASE_CREATED + timedelta(minutes=5)
        ),
        tail_index=0,
    )

    assert result.status == Status.SUCCESS


@pytest.mark.spec("CLP-15-003")
def test_create_log_entry_node_accepts_redelivery_of_earlier_assertion(
    bridge: BTBridge, datalayer: SqliteDataLayer, timed_case: VulnerabilityCase
) -> None:
    """A retry is a duplicate, not a regression (ADR-0037).

    Out-of-order and retried delivery is designed for.  If the ordering check
    fired on a redelivery, a retry of assertion A arriving after the same
    actor's later assertion B would be rejected outright instead of being
    recognised by the idempotency path.
    """
    retried = _note_snapshot(
        PARTICIPANT_ACTOR_ID, CASE_CREATED + timedelta(minutes=5)
    )
    # A is already recorded, and so is the actor's later assertion B.
    _persist_prior_entry(
        datalayer,
        PARTICIPANT_ACTOR_ID,
        CASE_CREATED + timedelta(minutes=5),
        log_index=0,
    )
    _persist_prior_entry(
        datalayer,
        PARTICIPANT_ACTOR_ID,
        CASE_CREATED + timedelta(minutes=10),
        log_index=1,
    )

    result = _run(bridge, retried, tail_index=1)

    assert result.status == Status.SUCCESS


@pytest.mark.spec("CLP-07-011")
def test_create_log_entry_node_rejects_snapshot_without_published(
    bridge: BTBridge, timed_case: VulnerabilityCase
) -> None:
    """A snapshot missing ``published`` is not a verbatim AS2 activity."""
    snapshot = _note_snapshot(PARTICIPANT_ACTOR_ID, CASE_CREATED)
    del snapshot["published"]

    result = _run(bridge, snapshot)

    assert result.status == Status.FAILURE
    assert "CLP-07-011" in result.feedback_message


@pytest.mark.spec("CLP-14-007")
def test_create_log_entry_node_rejects_far_future_payload_published(
    bridge: BTBridge, timed_case: VulnerabilityCase
) -> None:
    """A claimed timestamp far ahead of the CaseActor's clock is rejected."""
    result = _run(
        bridge,
        _note_snapshot(PARTICIPANT_ACTOR_ID, datetime(2099, 1, 1, tzinfo=UTC)),
    )

    assert result.status == Status.FAILURE
    assert "CLP-14-007" in result.feedback_message


@pytest.mark.spec("CLP-14-007")
@pytest.mark.spec("CS-13-002")
@pytest.mark.parametrize(
    ("act_offset", "refused"),
    [
        pytest.param(timedelta(0), False, id="at-the-claim"),
        pytest.param(timedelta(minutes=-10), True, id="before-the-claim"),
    ],
)
def test_create_log_entry_node_judges_the_future_ceiling_at_the_acts_instant(
    bridge: BTBridge,
    timed_case: VulnerabilityCase,
    act_offset: timedelta,
    refused: bool,
) -> None:
    """The ceiling is measured from the act's instant, not a clock read.

    The claim is in the past by the wall clock either way, so only the act's
    instant can make the earlier act refuse it (ADR-0176).
    """
    published = CASE_CREATED + timedelta(minutes=30)

    result = _run(
        bridge,
        _note_snapshot(PARTICIPANT_ACTOR_ID, published),
        at=published + act_offset,
    )

    if refused:
        assert result.status == Status.FAILURE
        assert "CLP-14-007" in result.feedback_message
    else:
        assert result.status == Status.SUCCESS, result.feedback_message


@pytest.mark.spec("CLP-14-009")
def test_create_log_entry_node_honours_configured_skew_tolerance(
    bridge: BTBridge, timed_case: VulnerabilityCase
) -> None:
    """CLP-14-009: the deployment can widen the clock-skew tolerance.

    The same snapshot that trips CLP-14-013 at the default tolerance is
    accepted once the tolerance is configured wide enough to cover it.
    """
    snapshot = _note_snapshot(
        PARTICIPANT_ACTOR_ID, CASE_CREATED - timedelta(minutes=30)
    )

    with config_override(
        VULTRON_LEDGER__CLOCK_SKEW_TOLERANCE_SECONDS="3600"
    ) as cfg:
        # Assert the override actually bound.  Without this the test would
        # still pass if the env prefix drifted and the default (300 s) stayed
        # in force only because some other check happened not to fire.
        assert cfg.ledger.clock_skew_tolerance == timedelta(hours=1)
        result = _run(bridge, snapshot)

    assert result.status == Status.SUCCESS


# The staleness and future-tolerance checks run *after* CLP-14-013, so a stale
# claim against the hour-old ``timed_case`` would trip that check first. These
# use a long-lived case so the claim under test is comfortably after creation.
OLD_CASE_CREATED = datetime.now(tz=UTC) - timedelta(days=365)


@pytest.fixture
def old_case(datalayer: SqliteDataLayer) -> VulnerabilityCase:
    """A stored case created a year ago, so stale claims clear CLP-14-013."""
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        attributed_to=OWNER_ACTOR_ID,
        published=OLD_CASE_CREATED,
    )
    datalayer.save(case)
    return case


@pytest.mark.spec("CLP-14-008")
def test_create_log_entry_node_rejects_stale_payload_published(
    bridge: BTBridge, old_case: VulnerabilityCase
) -> None:
    """A claimed timestamp older than the staleness window is refused.

    CLP-14-008 is a replay defence, so unlike CLP-15-003 this one does refuse:
    a far-past claim is evidence of a replayed assertion rather than of two
    clocks disagreeing.
    """
    result = _run(
        bridge,
        _note_snapshot(
            PARTICIPANT_ACTOR_ID,
            datetime.now(tz=UTC) - timedelta(days=30),
        ),
    )

    assert result.status == Status.FAILURE
    assert "CLP-14-008" in result.feedback_message


@pytest.mark.spec("OX-06-002")
@pytest.mark.spec("CLP-14-008")
def test_create_log_entry_node_reuses_a_recorded_entry_past_the_staleness_window(
    bridge: BTBridge, datalayer: SqliteDataLayer, old_case: VulnerabilityCase
) -> None:
    """An act already recorded is reused, however old its claimed time.

    A retry that rebuilds an activity under its first id carries the first
    attempt's sealed body, and so its first ``published`` (OX-06-002,
    ID-04-005).  The entry recorded then was validated then; refusing the
    retry as stale would fail the tree for an act already on the ledger
    instead of reusing that entry, and would add nothing to the replay
    defence, because reuse records nothing new.
    """
    published = datetime.now(tz=UTC) - timedelta(days=30)
    snapshot = _note_snapshot(PARTICIPANT_ACTOR_ID, published)
    datalayer.save(
        _to_persistable_entry(
            HashChainLedgerRecord(
                case_id=CASE_ID,
                log_index=0,
                object_id=_ACT_UNDER_TEST,
                semantic_type="note_added",
                payload_snapshot=snapshot,
                prev_log_hash=_ZERO_HASH,
                received_at=ACT_AT,
            )
        )
    )

    result = _run(bridge, snapshot, tail_index=0)

    assert result.status == Status.SUCCESS
    blackboard = py_trees.blackboard.Client(name="assert-reused-entry")
    for key in ("log_entry", "log_entry_preexisting"):
        blackboard.register_key(key=key, access=py_trees.common.Access.READ)
    assert blackboard.log_entry_preexisting is True
    assert blackboard.log_entry.log_index == 0


@pytest.mark.spec("CLP-14-009")
def test_create_log_entry_node_honours_configured_staleness_window(
    bridge: BTBridge, old_case: VulnerabilityCase
) -> None:
    """CLP-14-009: the deployment can widen the staleness window.

    Asserts the override binds *and* changes the outcome — the same snapshot
    that fails above is accepted here. Without the outcome half this would pass
    even if the guard ignored the configured value entirely.
    """
    snapshot = _note_snapshot(
        PARTICIPANT_ACTOR_ID,
        datetime.now(tz=UTC) - timedelta(days=30),
    )

    with config_override(VULTRON_LEDGER__STALENESS_WINDOW_DAYS="3650") as cfg:
        assert cfg.ledger.staleness_window == timedelta(days=3650)
        result = _run(bridge, snapshot)

    assert result.status == Status.SUCCESS


@pytest.mark.spec("CLP-14-009")
def test_create_log_entry_node_honours_configured_future_tolerance(
    bridge: BTBridge, old_case: VulnerabilityCase
) -> None:
    """CLP-14-009: the deployment can widen the CLP-14-007 future ceiling."""
    snapshot = _note_snapshot(
        PARTICIPANT_ACTOR_ID,
        datetime.now(tz=UTC) + timedelta(hours=2),
    )

    # Default 300 s ceiling refuses a claim two hours ahead.
    assert _run(bridge, snapshot).status == Status.FAILURE

    with config_override(
        VULTRON_LEDGER__FUTURE_TOLERANCE_SECONDS="86400"
    ) as cfg:
        assert cfg.ledger.future_tolerance == timedelta(days=1)
        result = _run(bridge, snapshot)

    assert result.status == Status.SUCCESS
