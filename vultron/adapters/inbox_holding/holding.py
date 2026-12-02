"""One actor's inbox holding: route as received, hold for replay, release.

:class:`InboxHolding` routes a delivery as its parse yields it, with its
references resolved and its inline objects as sent (ADR-0224), and holds a
deferred activity for replay on the activity's one
``ReceivedActivityRecord`` as its sealed body alone (IO-03-009, ADR-0154).
"""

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

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import cast

from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
)
from vultron.core.models.verified_proof import VerifiedProof
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.ports.datalayer import DataLayer
from vultron.core.services.received_activity import (
    held_received_record,
    sealed_body_of,
)
from vultron.core.services.received_holding import (
    held_for_replay,
    hold_for_replay as hold_body_for_replay,
    release_from_holding,
)
from vultron.errors import VultronWiringError
from vultron.wire.as2.parser import parse_received_body
from vultron.wire.as2.rehydration import resolve_received_references
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Routed:
    """What one routing of a delivery keeps, so a deferral can hold it."""

    received_body: str | None
    #: The proofs the inbox verified on that body (SIG-03-004).
    verified_proofs: tuple[VerifiedProof, ...] = ()


def carry_received_evidence(
    routing_copy: as_Activity,
    evidence: str | None,
    verified_proofs: Sequence[VerifiedProof],
) -> as_Activity:
    """Seal *evidence* and *verified_proofs* on *routing_copy*, and return it.

    A routing copy starts with no evidence (:meth:`~as_Activity.unsealed_copy`),
    so without this the evidence sealed at parse would stop at the first
    pipeline step (VM-08-002).  The evidence is the parsed body's, and the
    proofs are the ones the inbox verified on it (SIG-03-004): the copy only
    carries them, so they are copied, never re-derived.  With no *evidence*
    the copy is left with none.
    """
    if evidence is not None:
        routing_copy.seal_received_evidence(evidence)
        routing_copy.seal_verified_proofs(verified_proofs)
    return routing_copy


class InboxHolding:
    """One actor's inbox holding: route as received, hold for replay, release.

    Shared by the ingress adapters and the pending-case queue port of one
    inbox run, so a delivery the queue defers can be held, as the body this
    run routed, for the replay that later routes it.

    Args:
        dl: The receiving actor's own DataLayer (ADR-0073), read only to
            resolve references.
    """

    def __init__(self, dl: DataLayer) -> None:
        self._dl = dl
        # The holding services take the narrow core port; the full DataLayer
        # satisfies it structurally but is not assignable to it, because
        # ``clone_for_actor`` returns the wider type (the cast every adapter
        # at this seam makes).
        self._store = cast(CasePersistence, dl)
        self._routed: dict[str, _Routed] = {}
        self._released: dict[str, ReceivedActivityRecord] = {}

    def rehydrate_parsed(self, activity: as_Activity) -> as_Activity:
        """The parsed *activity* with its references resolved, for routing.

        Each inline object stays as its sender sent it; only a bare id or a
        typed reference is resolved (ADR-0224, MV-10-011).  The copy carries
        no received evidence; the caller decides whether this delivery's
        evidence is the one to carry (VM-08-007).
        """
        return self._route(
            activity,
            received_body=activity.received_evidence_json,
            verified_proofs=activity.verified_proofs,
        )

    def _route(
        self,
        activity: as_Activity,
        *,
        received_body: str | None,
        verified_proofs: Sequence[VerifiedProof],
    ) -> as_Activity:
        """Route *activity*, keeping *received_body* as what arrived."""
        self._routed[activity.id_] = _Routed(
            received_body=received_body,
            verified_proofs=tuple(verified_proofs),
        )
        return resolve_received_references(activity, self._dl)

    def can_hold(self, activity_id: str) -> bool:
        """Whether this holding routed or released *activity_id*, so it can
        hold it again (:meth:`hold_for_replay`)."""
        return activity_id in self._released or activity_id in self._routed

    def hold_again(self, activity_id: str, *, received_at: datetime) -> bool:
        """Hold *activity_id* again before it is re-queued, if this holding
        can (:meth:`can_hold`).

        A retry or a dead letter needs the record the replay released, or
        the retry finds nothing to replay (DL-06-006).  *received_at* is the
        message's arrival stamp, as :meth:`hold_for_replay` takes it.
        Returns whether a record was written.
        """
        if not self.can_hold(activity_id):
            return False
        return self.hold_for_replay(activity_id, received_at=received_at)

    def held(self, activity_id: str) -> ReceivedActivityRecord | None:
        """The record owing a replay of *activity_id*, if one does.

        Not every record holding the activity: only one whose replay the
        inbox still owes (ADR-0154).  An archived record with nothing owed is
        answered by :meth:`rehydrate_archived` instead, which is the
        distinction that decides whether a routed copy carries received
        evidence.
        """
        return held_for_replay(self._store, activity_id)

    def rehydrate_held(self, activity_id: str) -> as_Activity | None:
        """Route a held activity, leaving the replay still owed.

        For a redelivery of an activity still waiting on its case: the held
        copy is routed (IE-10-001), with no received evidence, because the
        delivery being processed is not the one held (VM-08-010).
        """
        pending = self.held(activity_id)
        if pending is None:
            return None
        return self._route_from(pending)[0]

    def rehydrate_archived(self, activity_id: str) -> as_Activity | None:
        """Route an archived received activity from the body it holds.

        For a redelivery of an activity the receiver already holds: the held
        body is parsed and routed in place of the redelivered one
        (IE-10-001, ADR-0149).  It carries that body as its received
        evidence: the body is the first delivery's, sealed at its parse, so
        the copy routed is that delivery and not this one (VM-08-009).  Only
        a resend of exactly that body gets here; ingress refuses a different
        body under the same id before any copy is routed (IE-10-002).  Held
        for a replay, should the copy be deferred, it keeps the same body.
        Returns ``None`` when the receiver holds nothing under
        *activity_id*.  It reads the one body-bearing record whatever stage
        that record is in, because the only caller reaches this branch when
        no replay is owed: an archived record, or a ``HELD`` or ``HANDLED``
        one a run left with no verdict (CLP-10-074), whose body is the first
        delivery's either way.  The seen-before door of the tree that copy
        reaches answers it from that stage (ADR-0154).
        """
        record = held_received_record(self._store, activity_id)
        if record is None or record.is_receipt_stub:
            # A receipt stub holds no body to route: a refusal gave it up
            # (CLP-10-018).
            return None
        archived = parse_received_body(sealed_body_of(record))
        evidence = archived.received_evidence_json
        result = self._route(
            archived,
            received_body=evidence,
            verified_proofs=record.verified_proofs,
        )
        return carry_received_evidence(
            result, evidence, record.verified_proofs
        )

    def rehydrate_deferred(self, activity_id: str) -> as_Activity | None:
        """Route a held activity from its record, and release it.

        The held received body is parsed again, so the replay carries the
        evidence the first delivery did (VM-08-008), and is routed as a first
        delivery is: nothing but the body is held, so nothing is merged with
        stored records (ADR-0224).  The record goes once read, because a
        message owed a replay was never archived, so a replay the queue
        defers again holds it afresh (:meth:`hold_for_replay`), and the
        replay's seen-before door finds no record and lets it through
        (ADR-0154).

        Returns ``None`` when no replay is owed for *activity_id*: the
        receiver keeps no other copy of a received activity (DL-06-006).
        """
        pending = self.held(activity_id)
        if pending is None:
            logger.warning(
                "No held record owes a replay of activity %s; nothing to"
                " replay (DL-06-006).",
                activity_id,
            )
            return None
        # The replay has already taken the activity off the pending queue,
        # so the record is released even when routing raises: no later
        # replay or queue expiry could reach it (CBT-03-003).  A caller that
        # queues it again holds it again (:meth:`hold_for_replay`), from the
        # record as it was read.  The queue drain runs the pop, this release
        # and its settlement in one transaction (IE-06-005), so a raise it
        # does not settle restores both the queued id and this record.
        self._released[activity_id] = pending
        try:
            result, parsed = self._route_from(pending)
        finally:
            release_from_holding(self._store, activity_id)
        # The proofs the inbox verified on the held body, so the replay's
        # intake records them again (SIG-03-004).
        return carry_received_evidence(
            result, parsed.received_evidence_json, pending.verified_proofs
        )

    def hold_for_replay(
        self,
        activity_id: str,
        *,
        received_at: datetime,
        awaiting_case_id: str | None = None,
    ) -> bool:
        """Hold *activity_id* whole until its deferred replay.

        Marks the activity's one
        :class:`~vultron.core.models.received_activity_record.ReceivedActivityRecord`
        as owing a replay, from the sealed received body this run routed it
        from, and nothing derived from it (ADR-0149, ADR-0224).  A record
        already owing a replay is kept as it is, so a redelivery of a held
        activity is not held again (IE-10-001).  *awaiting_case_id* names the
        case the activity waits on, when that is what it waits for
        (IO-03-009).

        An activity this holding routed from its record and released
        (:meth:`rehydrate_deferred`) is held again as that record was, so a
        replay deferred again, or re-queued after a failure, keeps the body it
        was first held with, and the arrival stamp too.  Anything else is held
        stamped *received_at*, the message's arrival stamp, which is the
        instant of the act that holds it (ADR-0176).

        Hold before queueing: the record is the only copy of the activity, so
        an id queued with nothing held would be silently dropped.

        Returns whether this call wrote the record.

        Raises:
            VultronWiringError: When this holding neither routed nor released
                *activity_id*, so it has nothing to hold, or when what it
                routed carries no sealed body (VM-08-002).
        """
        released = self._released.pop(activity_id, None)
        if released is not None:
            return hold_body_for_replay(
                self._store,
                activity_id,
                sealed_body_of(released),
                # The first arrival, not this act's: a replay keeps the
                # stamp it was held with (ADR-0176).
                received_at=released.received_at,
                awaiting_case_id=awaiting_case_id or released.awaiting_case_id,
                verified_proofs=released.verified_proofs,
            )
        routed = self._routed.get(activity_id)
        if routed is None:
            # The record is the only copy the receiver keeps (DL-06-006), so
            # queueing an id with nothing held for it would drop the activity.
            raise VultronWiringError(
                f"Nothing routed for deferred activity {activity_id!r} in this"
                " inbox run: the queue port and the ingress adapter must"
                " share one InboxHolding"
            )
        if routed.received_body is None:
            # Every delivery is sealed at its parse (VM-08-002), and the
            # record holds the activity only as that body (ADR-0149).
            raise VultronWiringError(
                f"Deferred activity {activity_id!r} carries no sealed body to"
                " hold for its replay: only a parsed delivery can be deferred"
                " (VM-08-002)"
            )
        return hold_body_for_replay(
            self._store,
            activity_id,
            routed.received_body,
            received_at=received_at,
            awaiting_case_id=awaiting_case_id,
            verified_proofs=routed.verified_proofs,
        )

    def _route_from(
        self, pending: ReceivedActivityRecord
    ) -> tuple[as_Activity, as_Activity]:
        """Route *pending*'s held body; also return the body's parse."""
        body = sealed_body_of(pending)
        parsed = parse_received_body(body)
        result = self._route(
            parsed,
            received_body=body,
            verified_proofs=pending.verified_proofs,
        )
        return result, parsed
