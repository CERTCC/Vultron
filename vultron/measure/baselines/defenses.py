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

"""The optional defensive facts of the joint models (ADR-0228).

Five optional case events join the tables (ADR-0228): mitigation available
(``M``) and published (``Mpub``), detection available (``Dt``) and published
(``Dtpub``), and fix published (``Fpub``).  A complete history may never hold
them (:class:`Defenses`):

* **A published fact makes its available fact true.**  ``Mpub`` with no
  ``M`` before it emits ``M`` in the same step, and likewise ``Dtpub`` and
  ``Dt``.  A mitigation or detection published does not need ``P``, so
  either can come before it.
* **Fix published needs a fix and the public.**  ``Fpub`` is allowed once
  some vendor's fix is ready (``F``) and the public is aware (``P``).
* **An optional event never keeps a walk going.**  It is allowed only from
  a state with some other step, and never while an ephemeral projection
  restricts the next step, so a walk ends where the six-event, RM and EM
  rules end it, with or without the optional events.

No other step reads the optional facts, and each of the three defenses
(mitigation, detection, fix published) reads only its own fact and the
other rules' state.  So the walk's other events come in the same order
with chance the same whether a defense's steps are in the model or not: a
query that watches none of a defense's events has the same value in a
model without that defense (:func:`defenses_for`), which is how a
query is solved over as few states as it needs.
"""

from collections.abc import Iterable, Set as AbstractSet
from enum import StrEnum
from typing import NamedTuple

from vultron.measure.baselines.events import Event, EventKind


class Availability(StrEnum):
    """How far a mitigation or a detection has come in a case (ADR-0228)."""

    NONE = "none"
    """The case holds none."""
    AVAILABLE = "available"
    """The case holds one, and none is public."""
    PUBLISHED = "published"
    """One is public."""


class Defenses(NamedTuple):
    """The case's optional defensive facts (ADR-0228).

    A published fact implies its available one, so each of mitigation and
    detection is one :class:`Availability`; ``fix_published`` is whether the
    vul and a fix for it are both public.
    """

    mitigation: Availability = Availability.NONE
    detection: Availability = Availability.NONE
    fix_published: bool = False


NO_DEFENSES = Defenses()
"""A case with no mitigation, no detection and no published fix."""


class Defense(StrEnum):
    """One defense whose optional steps a joint model holds (:class:`Defenses`)."""

    MITIGATION = "mitigation"
    """Mitigation available and mitigation published."""
    DETECTION = "detection"
    """Detection available and detection published."""
    FIX_PUBLISHED = "fix_published"
    """Fix published."""


class _Availability(NamedTuple):
    """A defense that becomes available, then published: its available
    event and its published event.  Its :class:`Defenses` field is named
    for the defense."""

    defense: Defense
    available: EventKind
    published: EventKind


AVAILABILITIES: tuple[_Availability, ...] = (
    _Availability(
        Defense.MITIGATION,
        EventKind.MITIGATION,
        EventKind.MITIGATION_PUBLISHED,
    ),
    _Availability(
        Defense.DETECTION, EventKind.DETECTION, EventKind.DETECTION_PUBLISHED
    ),
)


def defenses_of(seen: AbstractSet[EventKind]) -> Defenses:
    """The defensive facts once the optional events *seen* have occurred.

    A published fact makes its available one true, as the history emits
    them (CEH-04-032).  Fix published is read as recorded: whose fix it
    published the history does not say, so it is no vendor's step and
    needs no fix of the vendor a walk scores.
    """
    found = NO_DEFENSES._replace(fix_published=EventKind.FIX_PUBLISHED in seen)
    for defense, available, published in AVAILABILITIES:
        if published in seen:
            held = Availability.PUBLISHED
        elif available in seen:
            held = Availability.AVAILABLE
        else:
            continue
        found = found._replace(**{defense.value: held})
    return found


def defense_events(defenses: Defenses) -> frozenset[EventKind]:
    """The optional events a case holding *defenses* has had: the inverse
    of :func:`defenses_of`.  A published fact has had its available fact
    too."""
    had: set[EventKind] = set()
    if defenses.fix_published:
        had.add(EventKind.FIX_PUBLISHED)
    for defense, available, published in AVAILABILITIES:
        held: Availability = getattr(defenses, defense.value)
        if held is not Availability.NONE:
            had.add(available)
        if held is Availability.PUBLISHED:
            had.add(published)
    return frozenset(had)


#: Each defense's optional events.
DEFENSE_EVENTS: dict[Defense, frozenset[EventKind]] = {
    **{
        a.defense: frozenset({a.available, a.published})
        for a in AVAILABILITIES
    },
    Defense.FIX_PUBLISHED: frozenset({EventKind.FIX_PUBLISHED}),
}

OPTIONAL_EVENTS: frozenset[EventKind] = frozenset().union(
    *DEFENSE_EVENTS.values()
)
"""The case events a complete history may never hold (:class:`Defenses`)."""

EVERY_DEFENSE: frozenset[Defense] = frozenset(Defense)
"""Every defense: the optional steps of the models every measure reads."""


def defenses_for(events: Iterable[Event]) -> frozenset[Defense]:
    """The defenses whose steps a query watching *events* needs.

    A defense none of whose events is watched changes no watched event's
    chance, so a model without it gives the query the same value.
    """
    kinds = {event.kind for event in events}
    return frozenset(d for d, held in DEFENSE_EVENTS.items() if held & kinds)
