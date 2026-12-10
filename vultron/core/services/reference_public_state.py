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

"""Whether a case reference states one claim and agrees with its sender's
own status (ADR-0228).

A reference's claim is explicit, never interpreted by its receiver
(CM-34-015).  A reference whose resource is public and discloses the vul
implies public awareness (P), and a disclosing one tagged ``exploit`` a
public exploit (X) too.  A ``public_not_disclosing`` reference tagged
``exploit`` has no single meaning, so it is ambiguous and refused whole: its
sender marks it ``public_disclosing`` or drops the tag.

A reference that implies a state is valid only when its sender's own
participant status already asserts that state; the reference never adopts
the state for the case, which only the Case Owner's authorization of a
status claim does (RSH-07-001).

The sender's trigger and the CASE_MANAGER ask the same question,
:func:`reference_refusal_reason`, of the sender's participant record as
each store holds it (CM-34-016, CM-34-017).
"""

from collections.abc import Sequence

from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_reference import (
    CVE_REFERENCE_TAG_RELS,
    CaseReference,
    CaseReferenceVisibility,
)
from vultron.core.models.embargo_termination import (
    ThreatSignal,
    threat_signals_of,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.cs import CS_pxa
from vultron.errors import VultronValidationError, VultronWiringError

#: The ``rel`` a reference tagged ``exploit`` carries on its Link.
EXPLOIT_REL = CVE_REFERENCE_TAG_RELS["exploit"]


def ambiguity_of(reference: CaseReference) -> str | None:
    """Why *reference* states no single claim, or ``None`` when it does.

    A ``public_not_disclosing`` reference tagged ``exploit`` is ambiguous: a
    public exploit for this vul would let an adversary reproduce it, and an
    exploit that is not for this vul has no place in the case.  The reason
    names the two explicit forms its sender may state instead (CM-34-015).
    A ``mitigation``, ``signature`` or ``patch`` tag means one thing at every
    visibility, so only the ``exploit`` tag is checked.
    """
    if (
        reference.visibility is CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING
        and EXPLOIT_REL in reference.url.rel
    ):
        return (
            f"case reference '{reference.id_}' is tagged 'exploit' and"
            " marked 'public_not_disclosing', which states no single claim;"
            " mark it 'public_disclosing' if it is a public exploit for this"
            " vul, or drop the 'exploit' tag (CM-34-015, ADR-0228)"
        )
    return None


def implied_public_signals(reference: CaseReference) -> list[ThreatSignal]:
    """The public states *reference* implies, in ``P``, ``X`` order.

    A ``public_disclosing`` reference implies P, and one tagged ``exploit``
    implies X too.  A private or ``public_not_disclosing`` reference implies
    nothing (CM-34-015).

    Raises:
        VultronValidationError: *reference* is ambiguous
            (:func:`ambiguity_of`), so it implies no reading at all.
    """
    if (ambiguity := ambiguity_of(reference)) is not None:
        raise VultronValidationError(ambiguity)
    if reference.visibility is not CaseReferenceVisibility.PUBLIC_DISCLOSING:
        return []
    signals = [ThreatSignal.P]
    if EXPLOIT_REL in reference.url.rel:
        signals.append(ThreatSignal.X)
    return signals


def latest_reported_pxa(
    statuses: Sequence[ParticipantStatus],
) -> CS_pxa | None:
    """The most recent P/X/A value *statuses* report, oldest first.

    A status that omits its case status leaves the value it last reported in
    place rather than resetting it (RSH-09-003).  ``None`` when no status
    reports one.
    """
    pxa: CS_pxa | None = None
    for status in statuses:
        if status.case_status is not None:
            pxa = status.case_status.pxa.state
    return pxa


def asserted_public_signals(participant: CaseParticipant) -> set[ThreatSignal]:
    """The P, X and A *participant*'s recorded status asserts.

    Read from its most recent reported P/X/A (:func:`latest_reported_pxa`).
    A status asserting X also asserts P: a public exploit makes the vul
    public (the pX → PX invariant, SM-09-003).
    """
    pxa = latest_reported_pxa(participant.participant_statuses)
    if pxa is None:
        return set()
    signals = set(threat_signals_of(pxa))
    if ThreatSignal.X in signals:
        signals.add(ThreatSignal.P)
    return signals


def unasserted_public_signals(
    reference: CaseReference, participant: CaseParticipant
) -> list[ThreatSignal]:
    """The states *reference* implies that *participant*'s status does not
    assert, in ``P``, ``X`` order; empty when the two agree."""
    asserted = asserted_public_signals(participant)
    return [
        signal
        for signal in implied_public_signals(reference)
        if signal not in asserted
    ]


_SIGNAL_WORDS = {
    ThreatSignal.P: "public awareness (P)",
    ThreatSignal.X: "a public exploit (X)",
}


def reference_refusal_reason(
    reference: CaseReference,
    participant: CaseParticipant | None,
    sender_id: str,
) -> str | None:
    """Why *reference* may not be offered, or ``None`` when it may.

    An ambiguous reference is refused with the reason
    :func:`ambiguity_of` gives, naming what its sender must state.  Any
    other is refused when it implies a state the status of *sender_id*,
    read from *participant*, does not assert; the reason names every such
    state (EH-07-001), so the sender learns what to claim first
    (CM-34-016, CM-34-017).

    Raises:
        VultronWiringError: *participant* is ``None``.  Both callers run
            after the check that the sender is an active participant of the
            case (CM-34-009), so a missing record is a composition fault,
            never a status that asserts nothing.
    """
    if participant is None:
        raise VultronWiringError(
            f"no participant record for '{sender_id}' to judge case"
            f" reference '{reference.id_}' against; the active-participant"
            " check (CM-34-009) runs first"
        )
    if (ambiguity := ambiguity_of(reference)) is not None:
        return ambiguity
    missing = unasserted_public_signals(reference, participant)
    if not missing:
        return None
    states = " and ".join(_SIGNAL_WORDS[signal] for signal in missing)
    return (
        f"case reference '{reference.id_}' ({reference.visibility.value})"
        f" implies {states}, which the status of '{sender_id}' does not"
        " assert; a reference never makes the case public, so claim the"
        " state in a status first (CM-34-016, CM-34-017, ADR-0228)"
    )


__all__ = [
    "EXPLOIT_REL",
    "ambiguity_of",
    "asserted_public_signals",
    "implied_public_signals",
    "latest_reported_pxa",
    "reference_refusal_reason",
    "unasserted_public_signals",
]
