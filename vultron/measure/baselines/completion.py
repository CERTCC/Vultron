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

"""The vendor's completion goal, as two desiderata of the catalog (ADR-0229).

The vendor's own completion events, which need its awareness, and the
case's, which do not, are ordered before its close in two desiderata; the
second is scoped to the histories in which the vendor learned of the vul
before the public, so that the close's need for awareness earns no credit.
"""

from collections.abc import Iterable

from vultron.measure.baselines.catalog import (
    Query,
    Theme,
    process_models_desideratum as _extended,
)
from vultron.measure.baselines.events import Event, EventKind
from vultron.measure.baselines.walk import Ordering, OrderingQuery

_K = EventKind
_V, _F, _D = Event(_K.V, 1), Event(_K.F, 1), Event(_K.D, 1)
_P, _EX, _C = Event(_K.P), Event(_K.EXIT), Event(_K.CLOSED, 1)


VENDOR_OWN_COMPLETION_EVENTS: tuple[Event, ...] = (_F,)
"""The vendor's own completion events that the one-vendor walk scores (ADR-0229).

Its fix ready.  A vendor that also deploys adds its own deployment
(:data:`DEPLOYER_OWN_COMPLETION_EVENTS`): the history reads a vendor's
deployment only while it holds the Deployer role or none (CEH-04-004), and
no walk ends before the model's ``D``, so a vendor that deploys nothing
would break a goal holding ``D`` by every close.  Each needs the vendor's
awareness, so no scope beyond its occurrence is needed: a vendor that does
not know of the vul cannot reach one.

The walk's published fix (``Fpub``) is not here, though the path
preference counts it for the vendor
(:data:`~vultron.measure.preferences.ROLE_COMPLETION`).  ``Fpub`` is
optional (CEH-12-002) and never keeps a walk going, so most walks never
reach it, and an ordering scoped to its occurrence would lower this
baseline and raise the weight that a case with no published fix earns by
its absence.  Whether the walk holds it waits on how the measures credit
an event that never occurs (Epic #7293, Task #7326).  No published mitigation or
detection is here either: the walk names no publisher for them.
"""

DEPLOYER_OWN_COMPLETION_EVENTS: tuple[Event, ...] = (
    *VENDOR_OWN_COMPLETION_EVENTS,
    _D,
)
"""A deploying vendor's own completion events: its fix ready and its deployment."""

PUBLIC_COMPLETION_EVENTS: tuple[Event, ...] = (_P, _EX)
"""The case's completion events the vendor's walk scores (ADR-0229).

Public awareness and the embargo's exit.  A public exploit and observed
attacks are not completion events.

The model holds one embargo.  Its exit stands for the exit of every embargo
active while the vendor was a participant: an embargo that starts after the
close starts before public awareness, which the walk always reaches, so a
history in which such an exit follows the close already breaks the goal
by ``P``.

Neither event needs the vendor's awareness, but the close does: a vendor
that does not know of the vul cannot close, so in every history in which
the public learns before the vendor, the close comes after public awareness
by necessity.  :data:`VENDOR_LEARNED_FIRST` scopes the goal to the
histories in which the vendor learned before the public, so that necessity
earns no credit and telling an unaware vendor costs the goal nothing.
"""

VENDOR_LEARNED_FIRST: Ordering[Event] = Ordering(_V, _P, strict=True)
"""The vendor learned of the vul in an earlier step than the public did.

Strict, because the history places an implied vendor awareness at the
public awareness that forces it (CEH-05-009): a vendor whose awareness
ties with the public's learned with the public or after it.  The walk
never emits the two in one step.
"""


def completion_query(
    events: Iterable[Event],
    close: Event,
    given_orderings: Iterable[Ordering[Event]] = (),
) -> Query:
    """The completion goal: no event of *events* comes after *close*.

    One ordering ``e ≺ close`` for each completion event, each scoped to
    the histories in which ``e`` occurs (ADR-0229): a close before an
    event that never occurs breaks nothing, and a report never closed
    meets every ordering.  *given_orderings* narrows the scope further
    (:attr:`~.OrderingQuery.given_orderings`).
    """
    return OrderingQuery(
        tuple(Ordering(e, close, if_before_occurs=True) for e in events),
        given_orderings=tuple(given_orderings),
    )


_OWN_SCOPE = (
    "every vendor, each scored alone; only the completion events its"
    " history contains"
)

VENDOR_OWN_COMPLETION = _extended(
    r"$\evF_i \prec \evC_i$",
    Theme.HANDLING,
    completion_query(VENDOR_OWN_COMPLETION_EVENTS, _C),
    f"{_OWN_SCOPE}, for a vendor that does not deploy",
    deployer=False,
)
"""A vendor that does not deploy closes its report only after its own
completion events (ADR-0229).

An end desideratum (ADR-0200's end part), since what it orders is the
close.  :data:`DEPLOYER_OWN_COMPLETION` takes its place for a vendor that
also deploys.
"""

DEPLOYER_OWN_COMPLETION = _extended(
    r"$\evF_i, \evD_i \prec \evC_i$",
    Theme.HANDLING,
    completion_query(DEPLOYER_OWN_COMPLETION_EVENTS, _C),
    f"{_OWN_SCOPE}, for a vendor that also deploys",
    deployer=True,
)
"""A vendor that also deploys closes only after its fix and its deployment."""

PUBLIC_COMPLETION = _extended(
    r"$\evP, \evEx \prec \evC_i$",
    Theme.HANDLING,
    completion_query(PUBLIC_COMPLETION_EVENTS, _C, (VENDOR_LEARNED_FIRST,)),
    f"{_OWN_SCOPE}, in cases where the vendor learned of the vul before the"
    " public",
)
"""The vendor closes only after public awareness and the embargo's exit,
in the cases where it learned of the vul before the public (ADR-0229).

A history in which the public learned before the vendor is outside the
scope: neither credit nor blame.
"""
