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

"""The options open from where a case stands (ADR-0235).

:func:`open_options` lists every step a participant can take in the case's
joint model: every allowed step but the events no participant chooses
(:data:`CHANCE_EVENTS`), which the chance value already counts, and the
optional defensive facts (:data:`UNOFFERED_EVENTS`).
"""

from vultron.measure.baselines import (
    OPTIONAL_EVENTS,
    Event,
    EventKind,
    JointState,
    Step,
)
from vultron.measure.baselines.values import CasePrefix, case_model
from vultron.measure.standing.options import CSOption

CHANCE_EVENTS: frozenset[EventKind] = frozenset({EventKind.X, EventKind.A})
"""Events that no participant chooses, so no open option is one of them.

Public awareness is left in: publication is a participant's option.
"""


UNOFFERED_EVENTS: frozenset[EventKind] = CHANCE_EVENTS | OPTIONAL_EVENTS
"""Events no open option is: the :data:`CHANCE_EVENTS`, and the optional
defensive facts (ADR-0228).

A participant does publish a mitigation, a detection or a fix, by offering
a case reference, but case advice does not yet weigh that act as an
option, so the walk takes these steps only as chance does.
"""


def is_chance_option(option: object) -> bool:
    """Whether *option* is an event that no participant chooses: a public
    exploit or observed attacks (:data:`CHANCE_EVENTS`)."""
    return (
        isinstance(option, CSOption)
        and EventKind(option.event) in CHANCE_EVENTS
    )


def open_options(prefix: CasePrefix) -> tuple[Step[JointState, Event], ...]:
    """Every step a participant can take from *prefix*.

    The allowed steps of the case's joint model, less those of the
    :data:`UNOFFERED_EVENTS`.

    Raises:
        ValueError: ``prefix.state`` holds no vendor.
    """
    steps = case_model(len(prefix.state.vendors)).steps(prefix.state)
    return tuple(s for s in steps if s.event.kind not in UNOFFERED_EVENTS)


__all__ = [
    "CHANCE_EVENTS",
    "UNOFFERED_EVENTS",
    "is_chance_option",
    "open_options",
]
