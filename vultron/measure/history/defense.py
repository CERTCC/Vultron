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
"""The defensive facts a case reads from its admitted tagged references.

ADR-0228 makes five case-level facts of the case references the
CASE_MANAGER admits, each as its own ``Add(CaseReference)`` entry
(CM-34-005):

* mitigation available and detection available, from the first reference
  tagged ``mitigation`` or ``signature`` (CEH-04-029);
* mitigation published and detection published, from the first such
  reference whose ``visibility`` is public, disclosing the vul or not
  (CEH-04-030);
* fix published, at the later of the first public reference tagged
  ``patch`` and public awareness (CEH-04-031).

Each fact names the publisher its reference states in ``attributedTo``
(CEH-04-035, CM-05-030), which a public ``mitigation`` or ``signature``
reference must state (CM-05-031).  That is the fact's publisher as the
completion goal and the hindsight marks read it; who offered the
reference is not read in its place.

A published fact makes its available fact true, at the same entry and just
before it, when none came before (CEH-04-032).  Only the first of each
kind is an event: a later reference adds nothing.  A reference an entry
carries inside an ``Offer``, or in the ``Accept`` or ``Reject`` answering
one, is no admitted reference, so it yields nothing (CEH-04-014).

The case is public for fix published once its case status raises P, or
raises X: the public-unaware exploit state ``pX`` is ephemeral and its next
event must be P (CSB-17-012), so a ledger that never records that P still
implies it, as a sequence places a forced event (CEH-05-009).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from vultron.core.models.case_reference import (
    CVE_REFERENCE_TAG_RELS,
    PUBLISHER_STATING_TAGS,
    CaseReferenceVisibility,
)
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history.entry import LedgerEntryContext
from vultron.measure.history.kinds import EventKind
from vultron.measure.history.model import CaseEvent, GapLabel
from vultron.measure.history.snapshot import member_of
from vultron.measure.ledger import actor_uri
from vultron.measure.ledger.fields import first_present

#: The CVE reference tag each ``rel`` value a case reference may carry
#: spells (ADR-0187).
_TAG_OF_REL: Mapping[str, str] = {
    rel: tag for tag, rel in CVE_REFERENCE_TAG_RELS.items()
}

_PATCH = "patch"

#: Each tag that names a defense, with its available and published facts,
#: in the order one entry emits them (CEH-04-034).
_DEFENSES: tuple[tuple[str, EventKind, EventKind], ...] = (
    (
        "mitigation",
        EventKind.MITIGATION_AVAILABLE,
        EventKind.MITIGATION_PUBLISHED,
    ),
    (
        "signature",
        EventKind.DETECTION_AVAILABLE,
        EventKind.DETECTION_PUBLISHED,
    ),
)

#: The tags whose facts the history derives.
DEFENSIVE_TAGS: frozenset[str] = frozenset(
    {tag for tag, _, _ in _DEFENSES} | {_PATCH}
)


def reference_tags(reference: Mapping[str, Any]) -> frozenset[str]:
    """The CVE reference tags *reference*'s Link carries in its ``rel``.

    A bare string is one value, as AS2 allows; a value outside the tag
    vocabulary names no tag.
    """
    url = reference.get("url")
    rel = url.get("rel") if isinstance(url, Mapping) else None
    values = [rel] if isinstance(rel, str) else rel
    if not isinstance(values, list):
        return frozenset()
    return frozenset(
        _TAG_OF_REL[value]
        for value in values
        if isinstance(value, str) and value in _TAG_OF_REL
    )


@dataclass
class DefensiveFacts:
    """The defensive facts one case has reached, as the walk reads it.

    Each method returns the events the entry being read records, in order,
    and :meth:`reference` also the problems that left part of a reference
    unread.
    """

    #: The facts already emitted, each at most once.
    emitted: set[EventKind] = field(default_factory=set)
    #: The first public ``patch`` reference, while the case is not public.
    waiting_patch: str | None = None
    #: The publisher :attr:`waiting_patch` states, carried to the fix
    #: published that the case's first P or X releases.
    waiting_publisher: str | None = None
    #: Whether the case status has made the case public (P, or X).
    public: bool = False

    def reference(
        self,
        context: LedgerEntryContext,
        reference: object,
    ) -> tuple[list[CaseEvent], list[str]]:
        """The facts an admitted ``Add(CaseReference)`` entry records, each
        naming the publisher the reference states (CEH-04-035).  A public
        mitigation or detection that states none is reported: it cannot be
        built (CM-05-031), so only a malformed ledger holds one."""
        if not isinstance(reference, Mapping):
            return [], ["an added case reference carries no reference object"]
        tags = reference_tags(reference) & DEFENSIVE_TAGS
        if not tags:
            return [], []
        reference_id = actor_uri(reference)
        if reference_id is None:
            return [], ["a tagged case reference names no id"]
        visibility = member_of(
            CaseReferenceVisibility, reference.get("visibility")
        )
        problems = (
            []
            if visibility is not None
            else ["a tagged case reference states no known visibility"]
        )
        public = visibility is not None and visibility.is_public
        publisher = actor_uri(
            first_present(reference, "attributedTo", "attributed_to")
        )
        if public and publisher is None and tags & PUBLISHER_STATING_TAGS:
            problems.append(
                "a public mitigation or detection reference states no"
                " publisher (CM-05-031, CEH-04-036)"
            )
        events: list[CaseEvent] = []
        for tag, available, published in _DEFENSES:
            if tag not in tags:
                continue
            self._emit(events, context, available, reference_id, publisher)
            if public:
                self._emit(events, context, published, reference_id, publisher)
        if _PATCH in tags and public and self._patch_open():
            if self.public:
                self._emit(
                    events,
                    context,
                    EventKind.FIX_PUBLISHED,
                    reference_id,
                    publisher,
                )
            else:
                self.waiting_patch = reference_id
                self.waiting_publisher = publisher
        return events, problems

    def made_public(
        self, context: LedgerEntryContext, signal: CSEvent
    ) -> list[CaseEvent]:
        """The fix published the case's first P or X releases, if any.

        It is stamped when the CASE_MANAGER adopted *signal*, as that
        signal's own event is (CEH-03-012), and reported out of band too
        when *signal* is X (CEH-03-014).
        """
        if self.public:
            return []
        self.public = True
        if self.waiting_patch is None:
            return []
        gaps = [GapLabel.STAMPED_AT_ADOPTION]
        if signal is CSEvent.X:
            gaps.append(GapLabel.REPORTED_OUT_OF_BAND)
        events: list[CaseEvent] = []
        self._emit(
            events,
            context,
            EventKind.FIX_PUBLISHED,
            self.waiting_patch,
            self.waiting_publisher,
            gaps=gaps,
        )
        self.waiting_patch = None
        self.waiting_publisher = None
        return events

    def _patch_open(self) -> bool:
        """Whether no public patch reference has been read yet."""
        return (
            self.waiting_patch is None
            and EventKind.FIX_PUBLISHED not in self.emitted
        )

    def _emit(
        self,
        events: list[CaseEvent],
        context: LedgerEntryContext,
        kind: EventKind,
        reference_id: str,
        published_by: str | None,
        *,
        gaps: list[GapLabel] | None = None,
    ) -> None:
        if kind in self.emitted:
            return
        self.emitted.add(kind)
        events.append(
            context.event(
                kind,
                reference_id=reference_id,
                published_by=published_by,
                gaps=gaps or (),
            )
        )
