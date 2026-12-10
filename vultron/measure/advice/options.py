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
optional defensive facts that no participant's act makes on its own
(:data:`UNOFFERED_EVENTS`).  Publishing a mitigation or a detection is an
option (:class:`DefenseTrigger`), scored by the fact it causes (ADR-0228).
"""

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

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


class DefenseTrigger(StrEnum):
    """A participant's act that causes an optional defensive fact: an open
    option of case advice, named ``defense.<trigger>`` (ADR-0228)."""

    PUBLISH_MITIGATION = "publish_mitigation"
    """Publish a mitigation: mitigation published, and mitigation available
    in the same step where it was not."""
    PUBLISH_DETECTION = "publish_detection"
    """Publish a detection: detection published, and detection available in
    the same step where it was not."""


DEFENSE_TRIGGER_EVENTS: Mapping[DefenseTrigger, EventKind] = MappingProxyType(
    {
        DefenseTrigger.PUBLISH_MITIGATION: EventKind.MITIGATION_PUBLISHED,
        DefenseTrigger.PUBLISH_DETECTION: EventKind.DETECTION_PUBLISHED,
    }
)
"""The defensive fact each :class:`DefenseTrigger` causes.

Neither needs public awareness (CEH-12-009), so neither causes it.  The
joint model offers each step once: where its fact is already published, it
holds no step for it, so a later publication of the same kind changes no
state (SHD-05-024)."""

OFFERED_DEFENSE_EVENTS: frozenset[EventKind] = frozenset(
    DEFENSE_TRIGGER_EVENTS.values()
)
"""The optional defensive facts an open option causes."""

UNOFFERED_EVENTS: frozenset[EventKind] = CHANCE_EVENTS | (
    OPTIONAL_EVENTS - OFFERED_DEFENSE_EVENTS
)
"""Events no open option is: the :data:`CHANCE_EVENTS`, and the optional
defensive facts that no :class:`DefenseTrigger` causes (ADR-0228).

A mitigation or detection becoming available among the participants, and
a fix published, which a public patch makes once a fix is ready and the
public is aware,
are not acts that case advice weighs as options, so the walk takes these
steps only as chance does.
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
    "DEFENSE_TRIGGER_EVENTS",
    "OFFERED_DEFENSE_EVENTS",
    "UNOFFERED_EVENTS",
    "DefenseTrigger",
    "is_chance_option",
    "open_options",
]
