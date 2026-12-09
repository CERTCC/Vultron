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

"""Which evidence of a status's public-state bases a case does not hold yet.

A status that raises P, X or A may link evidence to each basis, as case
references (SDO-03-011).  Whether that evidence becomes the case's own
references is the Case Owner's choice (CM-34-012); under this codebase's
default the CASE_MANAGER lifts each reference the case does not already hold
(CM-34-013).  Bases are observations recorded as received, so one link may
arrive in several bases, from several senders, and in several updates
(RSH-09-016).  This module decides which of them are new to the case, so a
reference is added once (CM-34-014).

Two references are the same reference when they share an id, or when their
links point at the same resource: the same ``url.href``, compared as
written.  The id rule is the one an offered reference meets (CM-34-011); the
link rule catches two senders that each wrote their own reference, under
ids of their own, for the one advisory or post.

The module also answers whether a received claim is supported: whether
every P, X or A a status newly raises has a basis that links evidence
(:func:`unsupported_signals`, RSH-07-010).
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.embargo_termination import (
    ThreatSignal,
    threat_signals_of,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.public_state_basis import PublicStateBasis
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.held_references import read_held
from vultron.errors import VultronOwnRecordMissingError


@dataclass(frozen=True, slots=True)
class EvidenceLift:
    """The evidence of a status's bases, sorted by what the case may take.

    Attributes:
        new: The references the case does not hold, each once, in the order
            the bases state them, each as the store holds it when it already
            does.  Lifting them adds each to the case.
        clashing: References whose id already names another object in the
            CASE_MANAGER's store, one that is not the same reference.
            Listing the id would list that other object, so they are not
            lifted.
    """

    new: tuple[CaseReference, ...] = ()
    clashing: tuple[CaseReference, ...] = ()


def basis_evidence(
    bases: Iterable[PublicStateBasis],
) -> list[CaseReference]:
    """Every evidence reference *bases* link, in order, repeats included."""
    return [reference for basis in bases for reference in basis.evidence]


def new_claims(
    current: CaseStatus, reported: CaseStatus
) -> list[ThreatSignal]:
    """The P, X or A *reported* sets and *current* does not, in that order.

    Each is a new claim; a signal *current* already sets is no claim.
    """
    held = set(threat_signals_of(current.pxa.state))
    return [
        signal
        for signal in threat_signals_of(reported.pxa.state)
        if signal not in held
    ]


def unsupported_signals(
    current: CaseStatus, reported: CaseStatus
) -> list[ThreatSignal]:
    """The P, X or A *reported* raises over *current* with no evidence.

    A signal *reported* sets and *current* does not is a new claim; it is
    supported when a basis *reported* states for it links at least one
    evidence reference (RSH-07-010).  Evidence for X also supports P,
    because a public exploit makes the vul public, and adopting X sets P
    (SM-09-003).  A signal *current* already sets is no new claim, so it
    needs no evidence.  Neither a basis's "who" nor its references' tags
    are judged: what the evidence shows is the Case Owner's call.

    Returns:
        The unsupported signals, in ``P``, ``X``, ``A`` order; empty when
        every new claim is supported or *reported* raises none.
    """
    supported = {
        basis.signal for basis in reported.public_state_basis if basis.evidence
    }
    if ThreatSignal.X in supported:
        supported.add(ThreatSignal.P)
    return [
        signal
        for signal in new_claims(current, reported)
        if signal not in supported
    ]


def _same_link(first: CaseReference, second: CaseReference) -> bool:
    return first.url.href == second.url.href


class _HeldReferences:
    """The references a case holds, by id and by link, as a lift grows it."""

    def __init__(self, references: Iterable[CaseReference]) -> None:
        self._ids: set[str] = set()
        self._hrefs: set[str] = set()
        for reference in references:
            self.add(reference)

    def add(self, reference: CaseReference) -> None:
        self._ids.add(reference.id_)
        self._hrefs.add(reference.url.href)

    def holds(self, reference: CaseReference) -> bool:
        """Whether a held reference is the same as *reference*."""
        return reference.id_ in self._ids or reference.url.href in self._hrefs


def evidence_lift(
    dl: CasePersistence,
    case: VulnerabilityCase,
    bases: Iterable[PublicStateBasis],
) -> EvidenceLift:
    """Sort the evidence *bases* link against what *case* holds (CM-34-014).

    A reference is new when no reference *case* lists, and no earlier one in
    *bases*, is the same reference: the same id, or a link to the same
    ``url.href``.  A new reference whose id names a stored object that is
    not the same reference is clashing instead, and does not count as held,
    so another reference to its link may still be new.  A stored copy of the same
    reference, as another case's lift leaves, is not a clash: it is new as
    the stored copy, so the entry carries what the store lists.

    Raises:
        VultronOwnRecordMissingError: *case* lists a reference by an id its
            store does not hold as a ``CaseReference`` (:func:`read_held`).
    """
    evidence = basis_evidence(bases)
    if not evidence:
        # Nothing to sort, so the case's references are not read: a status
        # with no evidence never depends on them.
        return EvidenceLift()
    held = _HeldReferences(
        read_held(list(case.case_references), CaseReference, dl)
    )
    new: list[CaseReference] = []
    clashing: list[CaseReference] = []
    for reference in evidence:
        if held.holds(reference):
            continue
        stored = dl.read(reference.id_)
        if stored is not None and not (
            isinstance(stored, CaseReference) and _same_link(stored, reference)
        ):
            if reference not in clashing:
                clashing.append(reference)
            continue
        held.add(reference)
        # A stored copy of the same reference is the one the case lists, so
        # the entry carries that copy and the replicas hold what this store
        # holds.
        new.append(stored if isinstance(stored, CaseReference) else reference)
    return EvidenceLift(new=tuple(new), clashing=tuple(clashing))


def _received_status(
    dl: CasePersistence, case_id: str, status_id: str
) -> tuple[VulnerabilityCase, ParticipantStatus]:
    """The case *case_id* and the stored received status *status_id*.

    Raises:
        VultronOwnRecordMissingError: no ``VulnerabilityCase`` is stored at
            *case_id*, or no ``ParticipantStatus`` at *status_id*; the act
            already read the case and the append step stored the status, so
            this is a broken store (#6922).
    """
    case = dl.read(case_id)
    if not isinstance(case, VulnerabilityCase):
        raise VultronOwnRecordMissingError("VulnerabilityCase", case_id)
    status = dl.read(status_id)
    if not isinstance(status, ParticipantStatus):
        raise VultronOwnRecordMissingError("ParticipantStatus", status_id)
    return case, status


def received_status_evidence(
    dl: CasePersistence, case_id: str, status_id: str
) -> EvidenceLift:
    """The evidence the stored status *status_id* links, against *case_id*.

    Read from the status as the append step stored it, as received
    (RSH-09-016).  A status that embeds no case status states no basis.

    Raises:
        VultronOwnRecordMissingError: the case or the status is not stored
            (:func:`_received_status`).
    """
    case, status = _received_status(dl, case_id, status_id)
    if status.case_status is None:
        return EvidenceLift()
    return evidence_lift(dl, case, status.case_status.public_state_basis)


def _received_signals(
    dl: CasePersistence,
    case_id: str,
    status_id: str,
    compare: Callable[[CaseStatus, CaseStatus], list[ThreatSignal]],
) -> list[ThreatSignal]:
    """*compare* the case's current status with the one *status_id* embeds.

    A status that embeds no case status claims nothing, so it gives ``[]``.

    Raises:
        VultronOwnRecordMissingError: the case or the status is not stored
            (:func:`_received_status`).
        ValueError: the case has no case status; every case is created with
            one, so the store is broken.
    """
    case, status = _received_status(dl, case_id, status_id)
    if status.case_status is None:
        return []
    return compare(case.current_status, status.case_status)


def received_new_claims(
    dl: CasePersistence, case_id: str, status_id: str
) -> list[ThreatSignal]:
    """The :func:`new_claims` of the stored status *status_id* for *case_id*.

    A status that embeds no case status claims nothing.

    Raises:
        VultronOwnRecordMissingError: the case or the status is not stored
            (:func:`_received_status`).
        ValueError: the case has no case status; every case is created with
            one, so the store is broken.
    """
    return _received_signals(dl, case_id, status_id, new_claims)


def received_unsupported_signals(
    dl: CasePersistence, case_id: str, status_id: str
) -> list[ThreatSignal]:
    """What the stored status *status_id* claims for *case_id* unsupported.

    The :func:`unsupported_signals` of the case status the received status
    embeds, against the case's current status.  A status that embeds none
    claims nothing.

    Raises:
        VultronOwnRecordMissingError: the case or the status is not stored
            (:func:`_received_status`).
        ValueError: the case has no case status; every case is created with
            one, so the store is broken.
    """
    return _received_signals(dl, case_id, status_id, unsupported_signals)


__all__ = [
    "EvidenceLift",
    "basis_evidence",
    "evidence_lift",
    "new_claims",
    "received_new_claims",
    "received_status_evidence",
    "received_unsupported_signals",
    "unsupported_signals",
]
