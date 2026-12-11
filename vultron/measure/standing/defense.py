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

"""The publication of a mitigation or a detection as a standing option
(ADR-0228, #7328).

Publishing a mitigation and publishing a detection are open options of case
advice (:class:`DefenseTrigger`).  Each causes its published fact, and its
available fact in the same step where that fact was not yet true
(CEH-12-008), and neither causes public awareness (CEH-12-009).  The
standing lists each for every participant that holds the coordinator's
controller of case advice (:data:`COORDINATOR_ROLES`, SHD-03-021) until
the case has published that fact (:func:`defense_options`, SHD-06-012).
A published defense is one joint step whoever makes it, so the hindsight
marks grade a recorded publication by such an option and credit it to the
publisher its reference states (SHD-09-032, CEH-04-035).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from enum import StrEnum
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict, computed_field, model_validator

from vultron.enums.roles import CVDRole
from vultron.measure.baselines import EventKind
from vultron.measure.baselines.defenses import AVAILABILITIES, Availability
from vultron.primitives import NonEmptyString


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

#: The available fact each :class:`DefenseTrigger` also causes, where it
#: was not yet true (CEH-12-008).
DEFENSE_TRIGGER_AVAILABLE: Mapping[DefenseTrigger, EventKind] = (
    MappingProxyType(
        {
            trigger: available
            for trigger, published in DEFENSE_TRIGGER_EVENTS.items()
            for _, available, made in AVAILABILITIES
            if made is published
        }
    )
)

DEFENSE_OPTION_FACTS: frozenset[EventKind] = frozenset(
    {*DEFENSE_TRIGGER_EVENTS.values(), *DEFENSE_TRIGGER_AVAILABLE.values()}
)
"""Every defensive fact a :class:`DefenseOption` causes: a mitigation or a
detection made available or published.  A fix published is no option's
fact (ADR-0228)."""


def defense_facts(
    trigger: DefenseTrigger, source: Availability = Availability.NONE
) -> frozenset[EventKind]:
    """The defensive facts publishing *trigger* causes from *source*: its
    published fact, and its available fact where *source* is
    :attr:`~Availability.NONE` (CEH-12-008)."""
    published = DEFENSE_TRIGGER_EVENTS[trigger]
    if source is Availability.NONE:
        return frozenset({published, DEFENSE_TRIGGER_AVAILABLE[trigger]})
    return frozenset({published})


COORDINATOR_ROLES: frozenset[CVDRole] = frozenset(
    {CVDRole.CASE_OWNER, CVDRole.CASE_MANAGER}
)
"""The roles that hold the coordinator's controller of the joint model: the
participants case advice names for publication, every embargo step and a
published defense (SHD-03-021)."""


class DefenseOption(BaseModel):
    """One publication of a mitigation or a detection a participant can make
    for the case (ADR-0228, #7328).

    The fact belongs to the case, not to a vendor, so the option names the
    participant who can make it, as an EM option does.

    Fields:
        participant: The participant who can make the option.
        trigger: What it publishes.
        source: How far that defense has come in the case now: none, or
            available and not public.  A published one has no option.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    participant: NonEmptyString
    trigger: DefenseTrigger
    source: Availability

    @computed_field
    @property
    def destination(self) -> Availability:
        """The defense once published."""
        return Availability.PUBLISHED

    @computed_field
    @property
    def name(self) -> str:
        """The option's name: ``defense.`` and its trigger."""
        return f"defense.{self.trigger}"

    @property
    def facts(self) -> frozenset[EventKind]:
        """The defensive facts the option causes: its published fact, and
        its available fact where that was not yet true (CEH-12-008)."""
        return defense_facts(self.trigger, self.source)

    @model_validator(mode="after")
    def _not_yet_published(self) -> DefenseOption:
        if self.source is Availability.PUBLISHED:
            raise ValueError(
                f"{self.name} has no option once its fact is published: a"
                " later publication changes no state (SHD-05-024)"
            )
        return self


def defense_options(
    participant: str,
    roles: Iterable[CVDRole],
    mitigation: Availability,
    detection: Availability,
) -> tuple[DefenseOption, ...]:
    """The publications *participant*, holding *roles*, may make: a
    mitigation, then a detection, each until it is published.

    None unless *roles* holds one of :data:`COORDINATOR_ROLES`, the
    participants that case advice names for a published defense
    (SHD-03-021).
    """
    if not COORDINATOR_ROLES.intersection(roles):
        return ()
    held = {
        DefenseTrigger.PUBLISH_MITIGATION: mitigation,
        DefenseTrigger.PUBLISH_DETECTION: detection,
    }
    return tuple(
        DefenseOption(participant=participant, trigger=trigger, source=source)
        for trigger, source in held.items()
        if source is not Availability.PUBLISHED
    )
