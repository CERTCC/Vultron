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

"""The events a joint-model step emits, and why an embargo exits.

:class:`EventKind` names each kind, :class:`Event` is one event with the
vendor it belongs to, and :class:`EmbargoEnd` is an embargo exit's cause
(:mod:`~vultron.measure.baselines.joint`).
"""

from enum import StrEnum
from typing import NamedTuple


class EmbargoEnd(StrEnum):
    """Why the embargo exited.

    ``what_a_case_records.md`` § "Splitting embargo exit by cause".
    """

    OWN_TERMS = "OWN_TERMS"
    THREAT_SIGNAL = "THREAT_SIGNAL"
    OTHER = "OTHER"


class EventKind(StrEnum):
    """The kinds of event a joint-model step emits.

    The symbols are those of ``docs/topics/measuring_cvd/_case_events.md``.
    """

    V = "V"
    """Vendor awareness, which is also report receipt."""
    F = "F"
    """Fix readiness."""
    D = "D"
    """Fix deployment."""
    P = "P"
    """Public awareness."""
    X = "X"
    """Exploit public."""
    A = "A"
    """Attacks observed."""
    INVALIDATED = "I"
    """The report moves to RM Invalid."""
    VALIDATED = "Va"
    """The report moves to RM Valid (report validation)."""
    DEFERRED = "Df"
    """The report moves to RM Deferred."""
    ACCEPTED = "Ac"
    """The report moves to RM Accepted (report acceptance)."""
    CLOSED = "C"
    """The report moves to RM Closed (report closure)."""
    EMBARGO_PROPOSED = "Ep"
    """An embargo is proposed while none is active."""
    EMBARGO_REJECTED = "Er"
    """Every pending proposal is rejected while none is active."""
    EMBARGO_CANCELLED = "Ec"
    """A threat signal cancels every pending proposal while none is active."""
    EMBARGO_START = "E"
    """An embargo becomes active."""
    REVISION_PROPOSED = "Rp"
    """A revision of the active embargo is proposed."""
    REVISION_SETTLED = "Rs"
    """Every pending revision is accepted or rejected."""
    EXIT = "Ex"
    """The embargo exits, whatever the cause."""
    EXIT_OWN_TERMS = "ExOwn"
    """The embargo exits on its own terms."""
    EXIT_THREAT = "ExThreat"
    """A threat signal ends the embargo."""
    EXIT_OTHER = "ExOther"
    """The embargo exits early for another reason, or none recorded."""
    MITIGATION = "M"
    """A mitigation is available to the case (mitigation available)."""
    MITIGATION_PUBLISHED = "Mpub"
    """A mitigation is public (mitigation published)."""
    DETECTION = "Dt"
    """A detection is available to the case (detection available)."""
    DETECTION_PUBLISHED = "Dtpub"
    """A detection is public (detection published)."""
    FIX_PUBLISHED = "Fpub"
    """The vul and a fix for it are both public (fix published)."""


class Event(NamedTuple):
    """One event: its kind, and the vendor it belongs to (``None`` for a case event)."""

    kind: EventKind
    vendor: int | None = None

    def __str__(self) -> str:
        return (
            self.kind.value
            if self.vendor is None
            else f"{self.kind.value}_{self.vendor}"
        )
