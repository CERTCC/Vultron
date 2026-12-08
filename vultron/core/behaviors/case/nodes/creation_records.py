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

"""What a new case's first creation entries carry.

Split from ``proposal_ledger.py`` to keep that module within the BTND-07-004
500-line leaf limit.  :func:`genesis_record` is the genesis entry's snapshot,
the ``Create(VulnerabilityCase)`` the creation built and queued, so the case's
creation is one activity, delivered and ledgered (CLP-07-011, ADR-0157).
:func:`creation_embargoes` is each embargo the creation wrote, which follows
genesis as its own ``create_embargo_event`` entry (CLP-07-013).
:func:`creation_contents` is the ``Add`` entry each item and reference the
creation wrote takes.  :class:`_CreationRefusals` holds the creation commit
node's failure reasons: a ledger refusal logs at DEBUG (SL-03-003), an entry
that cannot be built (our fault) at WARNING (SL-03-001).
"""

import logging
from datetime import datetime
from typing import Protocol, cast

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.node_logger import fail_with_reason
from vultron.core.models._helpers import reference_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.ports.trigger_activity import TriggerActivityPort
from vultron.core.sync_helpers import recorded_entries_for_case
from vultron.errors import VultronError, VultronOwnRecordMissingError

logger = logging.getLogger(__name__)

#: ``semantic_type`` of a case's genesis ledger entry, the root of the
#: CASE_MANAGER's hash chain.  Its presence is what "the case's creation
#: entries are committed" means to a later step (CM-14-014, CM-14-011).
CREATE_CASE_SEMANTIC_TYPE = MessageSemantics.CREATE_CASE.value


class _EntryNotCommitted(VultronError):
    """A creation entry that cannot be built, so none is committed (CLP-07-013)."""


class _Fail(Protocol):
    """How a node records a failure reason (``fail_with_reason`` or
    ``fail_with_fault``)."""

    def __call__(
        self,
        node: py_trees.behaviour.Behaviour,
        reason: str,
        *,
        prefix: str | None = None,
    ) -> Status: ...


class _CreationRefusals:
    """The creation commit node's failure reasons (CLP-07-013).

    Split from ``proposal_ledger.py`` for the BTND-07-004 line limit.
    """

    _case_id_bb: str | None

    def _sequence_stopped(
        self, failed: str, fail: _Fail = fail_with_reason
    ) -> Status:
        """Every creation entry is required (CLP-07-013): stop and fail.

        *fail* logs a ledger refusal at DEBUG (SL-03-003), an entry that
        cannot be built (our fault) at WARNING (SL-03-001).
        """
        return fail(
            cast(py_trees.behaviour.Behaviour, self),
            f"{failed} — the case's creation entries stop there (CLP-07-013)",
        )

    def _genesis_failed(
        self, reason: str, fail: _Fail = fail_with_reason
    ) -> Status:
        """Report a failed genesis entry as FAILURE (*fail* as above)."""
        return fail(
            cast(py_trees.behaviour.Behaviour, self),
            f"genesis create_case ledger commit failed for case"
            f" '{self._case_id_bb}' ({reason}) — the CASE_MANAGER ledger has"
            " no root",
        )


def genesis_record(
    datalayer: CasePersistence,
    port: TriggerActivityPort,
    case_id: str,
    create_activity_id: str | None,
) -> tuple[str, str] | None:
    """The genesis entry's ``(activity_id, sealed_body)``, or ``None``.

    The body is the ``Create(VulnerabilityCase)`` the creation built under
    *create_activity_id*, read back from its seal: the activity the case's
    first participant receives is the one the ledger records (CLP-07-011,
    CLP-02-013).  ``None`` when the case already has its genesis entry: a
    proposal that resolved to an existing case (CP-05-008) built no
    ``Create`` and commits none.

    Raises:
        _EntryNotCommitted: The case has no genesis entry and no ``Create``
            was built for it, or none is sealed under *create_activity_id*.
    """
    recorded = recorded_entries_for_case(case_id=case_id, dl=datalayer)
    if any(e.semantic_type == CREATE_CASE_SEMANTIC_TYPE for e in recorded):
        logger.debug(
            "case '%s' already has its genesis entry — not recording another",
            case_id,
        )
        return None
    if not create_activity_id:
        raise _EntryNotCommitted(
            f"case '{case_id}' has no genesis entry and no"
            " Create(VulnerabilityCase) was built for it to record"
            " (CLP-07-011)"
        )
    try:
        return port.record_case_created(create_activity_id=create_activity_id)
    except VultronOwnRecordMissingError as exc:
        raise _EntryNotCommitted(
            f"the Create(VulnerabilityCase) '{create_activity_id}' built for"
            f" case '{case_id}' is not sealed: {exc}"
        ) from exc


def creation_embargoes(case: VulnerabilityCase) -> list[EmbargoEvent]:
    """Each embargo *case*'s register holds, as its terms and start, in order.

    The default embargo, and a contested creation's losing terms
    (EP-04-003, CLP-07-013).  A replica's embargo decisions read the event's
    times, so each is carried whole (#5122); its register state is not part
    of the created embargo (ADR-0202).
    """
    return [embargo.with_register_state() for embargo in case.embargo_register]


def creation_contents(
    datalayer: CasePersistence,
    port: TriggerActivityPort,
    case: VulnerabilityCase,
    actor: str,
    at: datetime,
    *,
    in_reply_to: str | None,
) -> list[tuple[str, str, tuple[str, str]]]:
    """The entry each item and reference the creation wrote takes.

    One ``Add`` per record, carrying it in full with the case as its target,
    items first, each list in its order (CLP-07-021, CSAF-03-008,
    CSAF-03-009), as ``(object_id, semantic_type, activity)``, each built
    at *at*, the act's instant (ADR-0176), and naming *in_reply_to*, the
    act the records follow: the received act that caused the creation, or
    the genesis ``Create`` of a creation by trigger (RF-08-005, ADR-0204).

    Raises:
        _EntryNotCommitted: The case lists a record this store cannot read.
    """
    contents: list[tuple[str, str, tuple[str, str]]] = []
    for item_ref in case.vulnerability_items:
        item = _read_listed(datalayer, case, item_ref, VulnerabilityItem)
        contents.append(
            (
                item.id_,
                MessageSemantics.ADD_VULNERABILITY_ITEM_TO_CASE.value,
                port.record_vulnerability_item_added(
                    item, case.id_, actor, in_reply_to=in_reply_to, at=at
                ),
            )
        )
    for reference_ref in case.case_references:
        reference = _read_listed(datalayer, case, reference_ref, CaseReference)
        contents.append(
            (
                reference.id_,
                MessageSemantics.ADD_CASE_REFERENCE_TO_CASE.value,
                port.record_case_reference_added(
                    reference,
                    case.id_,
                    actor,
                    in_reply_to=in_reply_to,
                    at=at,
                ),
            )
        )
    return contents


def _read_listed[T: (VulnerabilityItem, CaseReference)](
    datalayer: CasePersistence,
    case: VulnerabilityCase,
    ref: str | T,
    cls: type[T],
) -> T:
    """The stored *cls* record *ref* names on *case*.

    Raises:
        _EntryNotCommitted: This store holds no *cls* under *ref*'s id.
    """
    ref_id = reference_id(ref)
    record = datalayer.read(ref_id)
    if not isinstance(record, cls):
        raise _EntryNotCommitted(
            f"{cls.__name__} '{ref_id}' of case '{case.id_}' cannot be read"
        )
    return record


__all__ = [
    "CREATE_CASE_SEMANTIC_TYPE",
    "creation_contents",
    "creation_embargoes",
    "genesis_record",
]
