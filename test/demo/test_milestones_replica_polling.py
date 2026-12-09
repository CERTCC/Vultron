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

"""Regression tests for reporter-replica polling in milestone helpers.

Covers two async race patterns (Bugs #2134-adjacent and #2376):

1. ``verify_case_active`` — reporter's case replica arrives via an async
   outbox delivery, so the helper must poll rather than read once.
2. ``verify_publicly_disclosed`` — after ``actor_notifies_published`` returns
   HTTP 202, the CaseActor's ``Add(CaseStatus)`` broadcast may not have
   reached the reporter's DataLayer yet.  ``verify_publicly_disclosed`` must
   poll for pxa_state on every replica before asserting it (ADR-0058) —
   the reporter's (#2376) and the receiver's (#3903).
3. ``wait_for_participant_pxa_state`` — underlying pxa polling helper must
   retry until pxa_state is public-aware and raise on timeout.
"""

import json
from typing import cast
from unittest.mock import MagicMock, patch

import pytest

from test.support.case_owner import (
    CASE_OWNER_ID,
    CASE_PUBLISHED,
    INBOUND_CASE_OWNERSHIP,
    INBOUND_CASE_STATUS_PUBLISHED,
)
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
)
from vultron.core.states.cs import CS_pxa
from vultron.demo.helpers.milestones import (
    verify_case_active,
    verify_publicly_disclosed,
)
from vultron.demo.helpers.polling import (
    find_ownership_transfer_offer_for_actor,
    wait_for_initialized_case,
    wait_for_participant_pxa_state,
)
from vultron.demo.helpers.polling.finders import (
    _is_ownership_transfer_offer_for,
)
from vultron.demo.utils import DataLayerClient
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_CASE_ID = "urn:uuid:test-case-replica-0001"
_RECEIVER_ID = "http://coordinator:7999/api/v2/actors/coordinator"
_REPORTER_ID = "http://reporter:7999/api/v2/actors/reporter"
_CASE_ACTOR_ID = "http://coordinator:7999/api/v2/actors/case-actor-1"


def _receiver_case_payload() -> dict:
    """Minimal receiver-side case satisfying the pre-replica assertions."""
    return {
        **INBOUND_CASE_OWNERSHIP,
        "id": _CASE_ID,
        "type": "VulnerabilityCase",
        "published": CASE_PUBLISHED.isoformat(),
        "actorParticipantIndex": {
            _RECEIVER_ID: "urn:uuid:p-receiver",
            _REPORTER_ID: "urn:uuid:p-reporter",
            _CASE_ACTOR_ID: "urn:uuid:p-case-actor",
        },
        "caseStatuses": [
            {
                "id": "urn:uuid:cs-1",
                "type": "CaseStatus",
                "context": _CASE_ID,
                "published": INBOUND_CASE_STATUS_PUBLISHED,
                "em": {"state": "ACTIVE"},
                "pxa": {"state": "pxa"},
            }
        ],
        "embargoRegister": [
            {
                "type": "EmbargoEvent",
                "id": "urn:uuid:embargo-1",
                "context": _CASE_ID,
                "published": CASE_PUBLISHED.isoformat(),
                "endTime": "2099-01-01T00:00:00+00:00",
                "status": "ACTIVE",
            }
        ],
    }


def _reporter_case_payload() -> dict:
    """The reporter's replica: a served case carries its status history
    (CM-29-004), so it is the receiver's case as replicated."""
    return _receiver_case_payload()


def _receiver_client() -> MagicMock:
    client = MagicMock()
    client.get.return_value = _receiver_case_payload()
    return client


def _real_dl_path(base_url: str, actor_id: str, key: str = "") -> str:
    """Build a DataLayer path with the *real* client, for use by stubs.

    Stubs below delegate here rather than hard-coding ``/datalayer/...``: a stub
    that spells the path itself keeps answering after the production path changes
    shape, which is how these stubs survived the move to
    ``/actors/{segment}/datalayer/`` unnoticed.

    Delegation rather than borrowing ``DataLayerClient.dl_path`` as an unbound
    method — which is what these stubs used to do. That passed a non-client
    ``self`` to a method annotated for ``DataLayerClient``, which the type checker
    rejects when run over ``test/`` as CI does. The anti-drift property is the same,
    because the real implementation is still what computes the path.
    """
    return DataLayerClient(base_url=base_url, actor_id=actor_id).dl_path(key)


class _LateReporterClient:
    """Reporter client whose replica appears only after *delay* GET calls."""

    def dl_path(self, key: str = "") -> str:
        """Delegate to the real client; see :func:`_real_dl_path`."""
        return _real_dl_path(self.base_url, self.actor_id, key)

    def __init__(self, delay: int) -> None:
        self.base_url = "http://reporter:7999/api/v2"
        self.actor_id = _REPORTER_ID
        self._delay = delay
        self.calls = 0

    def get(self, path: str) -> dict | None:
        if path.endswith("/VulnerabilityCases/"):
            self.calls += 1
            if self.calls <= self._delay:
                return {}
            return {_CASE_ID: {}}
        return _reporter_case_payload() if self.calls > self._delay else None


def _as_client(stub: object) -> DataLayerClient:
    """Cast a duck-typed stub to ``DataLayerClient``.

    ``DataLayerClient`` is a concrete Pydantic model rather than a Protocol, so
    a stub cannot subclass it without inheriting the httpx machinery these
    tests exist to avoid.
    """
    return cast(DataLayerClient, stub)


class TestVerifyCaseActivePollsForReporterReplica:
    def test_succeeds_when_replica_arrives_late(self) -> None:
        """A replica that lands after the first poll must not fail M1."""
        reporter = _LateReporterClient(delay=2)

        verify_case_active(
            receiver_client=_as_client(_receiver_client()),
            reporter_client=_as_client(reporter),
            case_id=_CASE_ID,
            receiver_actor_id=_RECEIVER_ID,
            reporter_actor_id=_REPORTER_ID,
        )

        assert reporter.calls > 2, "helper must have polled more than once"

    def test_still_fails_when_replica_never_arrives(self) -> None:
        """The poll must not mask a genuinely missing replica."""
        reporter = _LateReporterClient(delay=10**6)

        with patch(
            "vultron.demo.helpers.milestones.lifecycle.wait_for_case_on_container",
            side_effect=AssertionError("Timed out waiting for case"),
        ):
            with pytest.raises(AssertionError, match="Timed out waiting"):
                verify_case_active(
                    receiver_client=_as_client(_receiver_client()),
                    reporter_client=_as_client(reporter),
                    case_id=_CASE_ID,
                    receiver_actor_id=_RECEIVER_ID,
                    reporter_actor_id=_REPORTER_ID,
                )


# ---------------------------------------------------------------------------
# Bug #2178: forwarded-Offer polling helpers for ownership transfer
# ---------------------------------------------------------------------------

_OT_CASE_ID = "urn:uuid:ot-case-0001"
_OT_TRANSFEREE_ID = "http://coordinator:7999/api/v2/actors/coordinator"
_OT_FORWARDED_OFFER_ID = "urn:uuid:forwarded-offer-0001"
_OT_ORIGINAL_OFFER_ID = "urn:uuid:original-offer-0001"
_OT_CASE_ACTOR_ID = "http://vendor:7999/api/v2/actors/case-actor-1"


def _forwarded_offer_payload() -> dict:
    """Wire payload of a forwarded Offer(VulnerabilityCase) from CaseActor to transferee."""
    return {
        "type": "Offer",
        "published": "2026-01-01T00:00:00+00:00",
        "target": _OT_TRANSFEREE_ID,
        "object": {
            "attributedTo": CASE_OWNER_ID,
            "id": _OT_CASE_ID,
            "type": "VulnerabilityCase",
            "published": "2026-01-01T00:00:00+00:00",
        },
    }


def _record(activity: dict) -> dict:
    """*activity* as the transferee's archive record serves it (DL-06-006)."""
    return {
        "type": "ReceivedActivityRecord",
        "id": "received-activity/x",
        "received_body": json.dumps(activity),
    }


class TestIsOwnershipTransferOfferFor:
    """Unit tests for the _is_ownership_transfer_offer_for discriminator (Bug #2178)."""

    def test_matches_forwarded_offer_with_dict_object(self) -> None:
        obj = _forwarded_offer_payload()
        assert _is_ownership_transfer_offer_for(
            _record(obj), _OT_CASE_ID, _OT_TRANSFEREE_ID
        )

    def test_matches_offer_with_bare_string_object(self) -> None:
        obj = {
            "type": "Offer",
            "published": "2026-01-01T00:00:00+00:00",
            "target": _OT_TRANSFEREE_ID,
            "object": _OT_CASE_ID,
        }
        assert _is_ownership_transfer_offer_for(
            _record(obj), _OT_CASE_ID, _OT_TRANSFEREE_ID
        )

    def test_matches_offer_with_dict_target(self) -> None:
        obj = {
            "type": "Offer",
            "published": "2026-01-01T00:00:00+00:00",
            "target": {"id": _OT_TRANSFEREE_ID, "type": "Service"},
            "object": {
                "attributedTo": CASE_OWNER_ID,
                "id": _OT_CASE_ID,
                "type": "VulnerabilityCase",
                "published": "2026-01-01T00:00:00+00:00",
            },
        }
        assert _is_ownership_transfer_offer_for(
            _record(obj), _OT_CASE_ID, _OT_TRANSFEREE_ID
        )

    def test_rejects_wrong_activity_type(self) -> None:
        obj = {
            "type": "Accept",
            "published": "2026-01-01T00:00:00+00:00",
            "target": _OT_TRANSFEREE_ID,
            "object": {"id": _OT_CASE_ID},
        }
        assert not _is_ownership_transfer_offer_for(
            _record(obj), _OT_CASE_ID, _OT_TRANSFEREE_ID
        )

    def test_rejects_wrong_transferee(self) -> None:
        obj = {
            "type": "Offer",
            "published": "2026-01-01T00:00:00+00:00",
            "target": "http://other:7999/api/v2/actors/other",
            "object": {"id": _OT_CASE_ID},
        }
        assert not _is_ownership_transfer_offer_for(
            _record(obj), _OT_CASE_ID, _OT_TRANSFEREE_ID
        )

    def test_rejects_wrong_case_id(self) -> None:
        obj = {
            "type": "Offer",
            "published": "2026-01-01T00:00:00+00:00",
            "target": _OT_TRANSFEREE_ID,
            "object": {"id": "urn:uuid:different-case"},
        }
        assert not _is_ownership_transfer_offer_for(
            _record(obj), _OT_CASE_ID, _OT_TRANSFEREE_ID
        )

    def test_original_offer_to_case_actor_not_matched(self) -> None:
        """The ORIGINAL Offer addressed to the CaseActor must not match (wrong target)."""
        original = {
            "type": "Offer",
            "published": "2026-01-01T00:00:00+00:00",
            "target": _OT_CASE_ACTOR_ID,  # addressed to CaseActor, not transferee
            "object": {
                "attributedTo": CASE_OWNER_ID,
                "id": _OT_CASE_ID,
                "type": "VulnerabilityCase",
                "published": "2026-01-01T00:00:00+00:00",
            },
        }
        assert not _is_ownership_transfer_offer_for(
            _record(original), _OT_CASE_ID, _OT_TRANSFEREE_ID
        )


class _LateOTOfferClient:
    """Coordinator client where the forwarded Offer appears only after *delay* GET calls."""

    def dl_path(self, key: str = "", actor_id: str | None = None) -> str:
        """Delegate to the real client; see :func:`_real_dl_path`."""
        return _real_dl_path(self.base_url, actor_id or self.actor_id, key)

    def __init__(self, delay: int) -> None:
        self.base_url = "http://coordinator:7999/api/v2"
        self.actor_id = _OT_TRANSFEREE_ID
        self._delay = delay
        self.calls = 0

    def get(self, path: str, params: dict | None = None) -> dict | None:
        if path == self.dl_path():
            # The finder reads only the receiver's archive records (#4600,
            # DL-06-006), never the whole store or a row under the sender's id.
            assert params == {"type": ["ReceivedActivityRecord"]}, params
            self.calls += 1
            if self.calls <= self._delay:
                return {}
            record_id = ReceivedActivityRecord.build_id(_OT_FORWARDED_OFFER_ID)
            return {
                record_id: {
                    "id": record_id,
                    "type": "ReceivedActivityRecord",
                    "received_body": json.dumps(
                        {
                            "id": _OT_FORWARDED_OFFER_ID,
                            **_forwarded_offer_payload(),
                        }
                    ),
                }
            }
        return None


class TestFindOwnershipTransferOfferForActor:
    """find_ownership_transfer_offer_for_actor polls Coordinator for the forwarded Offer
    (Bug #2178)."""

    def test_returns_forwarded_offer_id_immediately(self) -> None:
        client = _LateOTOfferClient(delay=0)
        result = find_ownership_transfer_offer_for_actor(
            client=cast(DataLayerClient, client),
            case_id=_OT_CASE_ID,
            transferee_id=_OT_TRANSFEREE_ID,
            timeout_seconds=5.0,
            poll_interval=0.05,
        )
        assert result == _OT_FORWARDED_OFFER_ID

    def test_returns_forwarded_offer_id_when_arrives_late(self) -> None:
        client = _LateOTOfferClient(delay=2)
        result = find_ownership_transfer_offer_for_actor(
            client=cast(DataLayerClient, client),
            case_id=_OT_CASE_ID,
            transferee_id=_OT_TRANSFEREE_ID,
            timeout_seconds=5.0,
            poll_interval=0.05,
        )
        assert result == _OT_FORWARDED_OFFER_ID
        assert client.calls > 2, (
            "helper must have polled more than once before finding offer"
        )

    def test_raises_assertion_error_on_timeout(self) -> None:
        client = _LateOTOfferClient(delay=10**6)
        with pytest.raises(AssertionError, match="Timed out"):
            find_ownership_transfer_offer_for_actor(
                client=cast(DataLayerClient, client),
                case_id=_OT_CASE_ID,
                transferee_id=_OT_TRANSFEREE_ID,
                timeout_seconds=0.1,
                poll_interval=0.5,
            )

    def test_does_not_match_original_offer_sent_to_case_actor(self) -> None:
        """Original Offer (target=CaseActor) must never satisfy the poll — Bug #2178 root cause."""
        client = MagicMock()
        client.base_url = "http://coordinator:7999/api/v2"
        record_id = ReceivedActivityRecord.build_id(_OT_ORIGINAL_OFFER_ID)
        client.get.return_value = {
            record_id: {
                "type": "ReceivedActivityRecord",
                "received_body": json.dumps(
                    {
                        "id": _OT_ORIGINAL_OFFER_ID,
                        "type": "Offer",
                        "published": "2026-01-01T00:00:00+00:00",
                        # sent to CaseActor, NOT to transferee
                        "target": _OT_CASE_ACTOR_ID,
                        "object": {
                            "attributedTo": CASE_OWNER_ID,
                            "id": _OT_CASE_ID,
                            "type": "VulnerabilityCase",
                            "published": "2026-01-01T00:00:00+00:00",
                        },
                    }
                ),
            }
        }
        with pytest.raises(AssertionError, match="Timed out"):
            find_ownership_transfer_offer_for_actor(
                client=cast(DataLayerClient, client),
                case_id=_OT_CASE_ID,
                transferee_id=_OT_TRANSFEREE_ID,
                timeout_seconds=0.1,
                poll_interval=0.5,
            )


# ---------------------------------------------------------------------------
# Bug #2376: pxa_state race in verify_publicly_disclosed
# ---------------------------------------------------------------------------

_PXA_CASE_ID = "urn:uuid:pxa-case-0001"
_PXA_RECEIVER_ID = "http://coordinator:7999/api/v2/actors/coordinator"


def _pxa_case_payload(em_state: str = "EXITED") -> dict:
    """Minimal case payload with EM.EXITED and no participants (participants polled separately).

    EM is derived from the embargo register (ADR-0122), so the register holds
    the one embargo, ``TERMINATED`` for EXITED and ``ACTIVE`` for ACTIVE.
    """
    register_status = {"EXITED": "TERMINATED", "ACTIVE": "ACTIVE"}[em_state]
    entry: dict = {
        "type": "EmbargoEvent",
        "id": "urn:uuid:pxa-embargo",
        "context": _PXA_CASE_ID,
        "published": CASE_PUBLISHED.isoformat(),
        "endTime": "2099-01-01T00:00:00+00:00",
        "status": register_status,
    }
    if register_status == "TERMINATED":
        entry["termination"] = {"cause": {"kind": "OTHER"}}
    return {
        **INBOUND_CASE_OWNERSHIP,
        "id": _PXA_CASE_ID,
        "type": "VulnerabilityCase",
        "published": CASE_PUBLISHED.isoformat(),
        "actorParticipantIndex": {},
        "embargoRegister": [entry],
        "caseStatuses": [
            {
                "id": "urn:uuid:cs-pxa-1",
                "type": "CaseStatus",
                "context": _PXA_CASE_ID,
                "published": INBOUND_CASE_STATUS_PUBLISHED,
                "em": {"state": em_state},
                "pxa": {"state": "PXA"},
            }
        ],
    }


def _public_aware_participant(actor_id: str) -> MagicMock:
    """A participant whose latest status has a public-aware pxa_state."""
    p = MagicMock()
    p.id_ = f"urn:uuid:participant-{actor_id.rsplit('/', maxsplit=1)[-1]}"
    object.__setattr__(p, "case_roles", [])
    status = MagicMock()
    cs = MagicMock()
    cs.pxa.state = CS_pxa.PXA
    status.case_status = cs
    p.participant_status = status
    p.participant_statuses = [status]
    return p


class TestWaitForParticipantPxaState:
    """wait_for_participant_pxa_state polls until pxa_state is public-aware."""

    def test_returns_immediately_when_already_public_aware(self) -> None:
        participant = _public_aware_participant(_PXA_RECEIVER_ID)
        with patch(
            "vultron.demo.helpers.polling.participant._fetch_participant",
            return_value=participant,
        ):
            wait_for_participant_pxa_state(
                client=cast(DataLayerClient, MagicMock(base_url="http://x")),
                case_id=_PXA_CASE_ID,
                actor_id=_PXA_RECEIVER_ID,
                timeout_seconds=5.0,
                poll_interval=0.05,
            )

    def test_polls_until_pxa_becomes_public_aware(self) -> None:
        """pxa_state arrives on the 3rd call; helper must retry."""
        call_count = 0
        none_participant = MagicMock()
        object.__setattr__(none_participant, "case_roles", [])
        none_status = MagicMock()
        none_cs = MagicMock()
        none_cs.pxa = None
        none_status.case_status = none_cs
        none_participant.participant_status = none_status
        none_participant.participant_statuses = [none_status]

        public_participant = _public_aware_participant(_PXA_RECEIVER_ID)

        def _fetch(
            client: DataLayerClient, case_id: str, actor_id: str
        ) -> MagicMock:
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                return none_participant
            return public_participant

        with patch(
            "vultron.demo.helpers.polling.participant._fetch_participant",
            side_effect=_fetch,
        ):
            wait_for_participant_pxa_state(
                client=cast(DataLayerClient, MagicMock(base_url="http://x")),
                case_id=_PXA_CASE_ID,
                actor_id=_PXA_RECEIVER_ID,
                timeout_seconds=5.0,
                poll_interval=0.05,
            )

        assert call_count >= 3

    def test_raises_assertion_error_on_timeout(self) -> None:
        none_participant = MagicMock()
        none_status = MagicMock()
        none_cs = MagicMock()
        none_cs.pxa = None
        none_status.case_status = none_cs
        none_participant.participant_status = none_status
        none_participant.participant_statuses = [none_status]

        with patch(
            "vultron.demo.helpers.polling.participant._fetch_participant",
            return_value=none_participant,
        ):
            with pytest.raises(AssertionError, match="Timed out"):
                wait_for_participant_pxa_state(
                    client=cast(
                        DataLayerClient, MagicMock(base_url="http://x")
                    ),
                    case_id=_PXA_CASE_ID,
                    actor_id=_PXA_RECEIVER_ID,
                    timeout_seconds=0.1,
                    poll_interval=0.5,
                )


def _unaware_participant() -> MagicMock:
    """A participant whose latest status has not yet reached public-aware."""
    p = MagicMock()
    object.__setattr__(p, "case_roles", [])
    status = MagicMock()
    cs = MagicMock()
    cs.pxa = None
    status.case_status = cs
    p.participant_status = status
    p.participant_statuses = [status]
    return p


class TestVerifyPubliclyDisclosedPollsEveryReplica:
    """verify_publicly_disclosed polls pxa_state on every replica it asserts.

    Bug #2376 gated only the reporter replica; Bug #3903 showed the receiver
    replica races the same way — the CaseActor's ledger fan-out reaches each
    replica independently, so an instant read of either can see ``None``.
    """

    def test_polls_pxa_state_on_both_replicas(self) -> None:
        receiver_client = MagicMock(name="receiver_client")
        reporter_client = MagicMock(name="reporter_client")
        receiver_client.get.return_value = _pxa_case_payload()
        reporter_client.get.return_value = _pxa_case_payload()

        participant = _public_aware_participant(_PXA_RECEIVER_ID)

        with (
            patch(
                "vultron.demo.helpers.milestones.lifecycle.wait_for_participant_pxa_state"
            ) as mock_poll,
            patch(
                "vultron.demo.helpers.milestones.lifecycle._fetch_participant",
                return_value=participant,
            ),
        ):
            verify_publicly_disclosed(
                receiver_client=cast(DataLayerClient, receiver_client),
                reporter_client=cast(DataLayerClient, reporter_client),
                case_id=_PXA_CASE_ID,
                receiver_actor_id=_PXA_RECEIVER_ID,
            )

        polled = [c.kwargs["client"] for c in mock_poll.call_args_list]
        assert receiver_client in polled
        assert reporter_client in polled
        for c in mock_poll.call_args_list:
            assert c.kwargs["case_id"] == _PXA_CASE_ID
            assert c.kwargs["actor_id"] == _PXA_RECEIVER_ID

    def test_polls_em_exited_on_both_replicas(self) -> None:
        """EM.EXITED races the same fan-out, so it is polled per replica too."""
        receiver_client = MagicMock(name="receiver_client")
        reporter_client = MagicMock(name="reporter_client")

        participant = _public_aware_participant(_PXA_RECEIVER_ID)

        with (
            patch(
                "vultron.demo.helpers.milestones.lifecycle.wait_for_case_em_terminated"
            ) as mock_em_poll,
            patch(
                "vultron.demo.helpers.milestones.lifecycle.wait_for_participant_pxa_state"
            ),
            patch(
                "vultron.demo.helpers.milestones.lifecycle._fetch_participant",
                return_value=participant,
            ),
        ):
            verify_publicly_disclosed(
                receiver_client=cast(DataLayerClient, receiver_client),
                reporter_client=cast(DataLayerClient, reporter_client),
                case_id=_PXA_CASE_ID,
                receiver_actor_id=_PXA_RECEIVER_ID,
            )

        polled = [c.kwargs["client"] for c in mock_em_poll.call_args_list]
        assert receiver_client in polled
        assert reporter_client in polled
        for c in mock_em_poll.call_args_list:
            assert c.kwargs["case_id"] == _PXA_CASE_ID

    def test_succeeds_when_receiver_replica_exits_em_late(self) -> None:
        """The receiver replica still reads EM.ACTIVE for two polls."""
        receiver_reads = 0

        def _receiver_get(path: str) -> dict:
            nonlocal receiver_reads
            receiver_reads += 1
            return _pxa_case_payload(
                em_state="ACTIVE" if receiver_reads <= 2 else "EXITED"
            )

        receiver_client = MagicMock(name="receiver_client")
        receiver_client.get.side_effect = _receiver_get
        reporter_client = MagicMock(name="reporter_client")
        reporter_client.get.return_value = _pxa_case_payload()

        participant = _public_aware_participant(_PXA_RECEIVER_ID)

        with (
            patch(
                "vultron.demo.helpers.milestones.lifecycle.wait_for_participant_pxa_state"
            ),
            patch(
                "vultron.demo.helpers.milestones.lifecycle._fetch_participant",
                return_value=participant,
            ),
            patch("vultron.demo.helpers.polling.participant.time.sleep"),
        ):
            verify_publicly_disclosed(
                receiver_client=cast(DataLayerClient, receiver_client),
                reporter_client=cast(DataLayerClient, reporter_client),
                case_id=_PXA_CASE_ID,
                receiver_actor_id=_PXA_RECEIVER_ID,
            )

        assert receiver_reads > 2, "receiver replica must have been polled"

    def test_succeeds_when_receiver_replica_applies_status_late(self) -> None:
        """The receiver replica reads ``None`` for two polls, then catches up."""
        receiver_client = MagicMock(name="receiver_client", base_url="r")
        reporter_client = MagicMock(name="reporter_client", base_url="f")
        receiver_client.get.return_value = _pxa_case_payload()
        reporter_client.get.return_value = _pxa_case_payload()

        public = _public_aware_participant(_PXA_RECEIVER_ID)
        unaware = _unaware_participant()
        receiver_reads = 0

        def _fetch(
            client: DataLayerClient, case_id: str, actor_id: str
        ) -> MagicMock:
            nonlocal receiver_reads
            if client is receiver_client:
                receiver_reads += 1
                return unaware if receiver_reads <= 2 else public
            return public

        with (
            patch(
                "vultron.demo.helpers.polling.participant._fetch_participant",
                side_effect=_fetch,
            ),
            patch(
                "vultron.demo.helpers.milestones.lifecycle._fetch_participant",
                side_effect=_fetch,
            ),
            patch("vultron.demo.helpers.polling.participant.time.sleep"),
        ):
            verify_publicly_disclosed(
                receiver_client=cast(DataLayerClient, receiver_client),
                reporter_client=cast(DataLayerClient, reporter_client),
                case_id=_PXA_CASE_ID,
                receiver_actor_id=_PXA_RECEIVER_ID,
            )

        assert receiver_reads > 2, "receiver replica must have been polled"


_IC_REPORT_ID = "urn:uuid:test-report-ic-0001"
_IC_CASE_ACTOR_ID = "http://coordinator:7999/api/v2/actors/case-actor-1"
_IC_CASE_ID = "urn:uuid:test-case-ic-0001"
_IC_PARTICIPANT_ID = "urn:uuid:test-participant-ic-0001"

_IC_INITIALIZED_CASE = {
    **INBOUND_CASE_OWNERSHIP,
    "id": _IC_CASE_ID,
    "type": "VulnerabilityCase",
    "published": CASE_PUBLISHED.isoformat(),
    "vulnerabilityReports": [_IC_REPORT_ID],
    "caseParticipants": [
        {
            "id": _IC_PARTICIPANT_ID,
            "type": "CaseParticipant",
            "published": CASE_PUBLISHED.isoformat(),
        }
    ],
}
_IC_EMPTY_CASE = {
    **INBOUND_CASE_OWNERSHIP,
    "id": _IC_CASE_ID,
    "type": "VulnerabilityCase",
    "published": CASE_PUBLISHED.isoformat(),
    "vulnerabilityReports": [_IC_REPORT_ID],
    "caseParticipants": [],
}


class _LateInitializedCaseClient:
    """CaseActor container where the initialized case appears after *delay* GET calls."""

    def dl_path(self, key: str = "", actor_id: str | None = None) -> str:
        return _real_dl_path(self.base_url, actor_id or self.actor_id, key)

    def __init__(
        self,
        delay: int,
        empty_before_init: bool = False,
        store: dict | None = None,
    ) -> None:
        self.base_url = "http://coordinator:7999/api/v2"
        self.actor_id = _IC_CASE_ACTOR_ID
        self._delay = delay
        self._empty_before_init = empty_before_init
        self.calls = 0
        self.store = store

    def get(self, path: str) -> dict | None:
        expected = self.dl_path(
            "VulnerabilityCases/", actor_id=_IC_CASE_ACTOR_ID
        )
        if path == expected:
            self.calls += 1
            if self.store is not None:
                return self.store
            if self.calls <= self._delay:
                if self._empty_before_init:
                    return {_IC_CASE_ID: _IC_EMPTY_CASE}
                return {}
            return {_IC_CASE_ID: _IC_INITIALIZED_CASE}
        return None


class TestWaitForInitializedCase:
    """wait_for_initialized_case polls the CaseActor's store until participants appear
    (ISSUE-2359)."""

    def _run(self, client: _LateInitializedCaseClient) -> as_VulnerabilityCase:
        with patch(
            "vultron.demo.helpers.polling.case.case_actor_id_for_report",
            return_value=_IC_CASE_ACTOR_ID,
        ):
            return wait_for_initialized_case(
                client=cast(DataLayerClient, client),
                report_id=_IC_REPORT_ID,
                timeout_seconds=5.0,
                poll_interval=0.05,
            )

    def test_returns_case_immediately_when_present(self) -> None:
        """First poll finds an initialized case — returns it without retrying."""
        client = _LateInitializedCaseClient(delay=0)
        result = self._run(client)
        assert result.id_ == _IC_CASE_ID
        assert client.calls == 1

    def test_returns_case_when_arrives_late(self) -> None:
        """Polls until the case with participants appears."""
        client = _LateInitializedCaseClient(delay=3)
        result = self._run(client)
        assert result.id_ == _IC_CASE_ID
        assert client.calls > 3, "must have polled more than once"

    def test_skips_cases_without_participants(self) -> None:
        """A case dict present but with empty case_participants is not returned."""
        client = _LateInitializedCaseClient(delay=2, empty_before_init=True)
        result = self._run(client)
        assert result.id_ == _IC_CASE_ID
        assert client.calls > 2, (
            "must have polled past the empty-participants case"
        )

    def test_returns_the_case_for_each_report_in_a_shared_store(self) -> None:
        """Two initialized cases on one CaseActor: each report gets its own (#3666)."""
        other_report = "urn:uuid:test-report-ic-0002"
        other_case = {
            **_IC_INITIALIZED_CASE,
            "id": "urn:uuid:test-case-ic-0002",
            "vulnerabilityReports": [other_report],
        }
        # The other report's case is listed first, so a first-found read
        # would return it for _IC_REPORT_ID.
        store = {
            other_case["id"]: other_case,
            _IC_CASE_ID: _IC_INITIALIZED_CASE,
        }
        client = _LateInitializedCaseClient(delay=0, store=store)
        for report_id, expected in (
            (_IC_REPORT_ID, _IC_CASE_ID),
            (other_report, other_case["id"]),
        ):
            with patch(
                "vultron.demo.helpers.polling.case.case_actor_id_for_report",
                return_value=_IC_CASE_ACTOR_ID,
            ):
                result = wait_for_initialized_case(
                    client=cast(DataLayerClient, client),
                    report_id=report_id,
                    timeout_seconds=5.0,
                    poll_interval=0.05,
                )
            assert result.id_ == expected

    def test_times_out_rather_than_return_another_reports_case(self) -> None:
        """Only a different report's case is initialized: time out, don't return it (#3666)."""
        client = _LateInitializedCaseClient(delay=0)
        with (
            patch(
                "vultron.demo.helpers.polling.case.case_actor_id_for_report",
                return_value=_IC_CASE_ACTOR_ID,
            ),
            pytest.raises(AssertionError, match="Timed out"),
        ):
            wait_for_initialized_case(
                client=cast(DataLayerClient, client),
                report_id="urn:uuid:some-other-report",
                timeout_seconds=0.1,
                poll_interval=0.05,
            )

    def test_raises_on_timeout_when_no_initialized_case(self) -> None:
        """Raises AssertionError when no initialized case appears within timeout."""
        client = _LateInitializedCaseClient(delay=10**6)
        with pytest.raises(AssertionError, match="Timed out"):
            with patch(
                "vultron.demo.helpers.polling.case.case_actor_id_for_report",
                return_value=_IC_CASE_ACTOR_ID,
            ):
                wait_for_initialized_case(
                    client=cast(DataLayerClient, client),
                    report_id=_IC_REPORT_ID,
                    timeout_seconds=0.1,
                    poll_interval=0.5,
                )

    def test_timeout_message_reveals_construction_error(self) -> None:
        """Bug #2769: timeout message names the actual exception, not just a generic timeout.

        When reading the served case raises on every tick, the
        AssertionError on timeout must include the exception type and message
        so callers can diagnose schema breakage rather than chasing a slow poll.
        """
        client = _LateInitializedCaseClient(delay=0)
        with (
            patch(
                "vultron.demo.helpers.polling.case.case_actor_id_for_report",
                return_value=_IC_CASE_ACTOR_ID,
            ),
            patch(
                "vultron.demo.helpers.polling.case.from_server",
                side_effect=TypeError("simulated schema breakage"),
            ),
            pytest.raises(AssertionError) as exc_info,
        ):
            wait_for_initialized_case(
                client=cast(DataLayerClient, client),
                report_id=_IC_REPORT_ID,
                timeout_seconds=0.1,
                poll_interval=0.5,
            )
        assert "simulated schema breakage" in str(exc_info.value), (
            "timeout message must include the actual TypeError, "
            f"got: {exc_info.value}"
        )
