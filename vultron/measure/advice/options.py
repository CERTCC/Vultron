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
Given the case's consent rows, it lists each participant's answers to its
open embargo Invites too (:class:`~vultron.measure.standing.PECOption`,
#6677), and no embargo start while the Case Owner's own row refuses the
proposal (MSM-07-037, :mod:`vultron.measure.baselines.answers`).
"""

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import overload

from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.measure.baselines import (
    OPTIONAL_EVENTS,
    Event,
    EventKind,
    JointState,
    Step,
)
from vultron.measure.baselines.answers import HOLDING_EM, answer_model, follow
from vultron.measure.baselines.values import CasePrefix, case_model
from vultron.measure.standing.consent import CaseConsent
from vultron.measure.standing.options import CSOption, PECOption

type Option = Step[JointState, Event] | PECOption
"""An open option: one step of the case's joint model, or a participant's
answer to its own embargo Invite."""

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
public is aware, are not acts that case advice weighs as options, so the
walk takes these steps only as chance does.
"""


def is_chance_option(option: object) -> bool:
    """Whether *option* is an event that no participant chooses: a public
    exploit or observed attacks (:data:`CHANCE_EVENTS`)."""
    return (
        isinstance(option, CSOption)
        and EventKind(option.event) in CHANCE_EVENTS
    )


def option_label(option: Option) -> str:
    """*option* in short: its joint event, such as ``F_2``, or a consent
    answer's name and participant, such as ``pec.agree by vendor``."""
    if isinstance(option, PECOption):
        return f"{option.name} by {option.participant}"
    return str(option.event)


def owner_row(
    prefix: CasePrefix, consent: CaseConsent | None
) -> EmbargoConsentState | None:
    """The Case Owner's row the chance model holds at *prefix*, from
    *consent* (:meth:`~vultron.measure.standing.CaseConsent.owner_row`):
    ``None`` with no consent rows, or away from a proposal of an embargo
    not yet started (EM ``PROPOSED``)."""
    if consent is None or prefix.state.em is not HOLDING_EM:
        return None
    return consent.owner_row()


def joint_options(
    prefix: CasePrefix, row: EmbargoConsentState | None = None
) -> tuple[Step[JointState, Event], ...]:
    """The joint model's steps from *prefix* that the Case Owner's row
    *row* allows: every one, but an embargo start while it refuses the
    proposal (:meth:`~vultron.measure.baselines.answers.AnswerModel.joint_steps`).

    Raises:
        ValueError: ``prefix.state`` holds no vendor.
    """
    model = case_model(len(prefix.state.vendors))
    return answer_model(model).joint_steps(prefix.state, row)


@overload
def open_options(
    prefix: CasePrefix, consent: None = None
) -> tuple[Step[JointState, Event], ...]: ...


@overload
def open_options(
    prefix: CasePrefix, consent: CaseConsent
) -> tuple[Option, ...]: ...


def open_options(
    prefix: CasePrefix, consent: CaseConsent | None = None
) -> tuple[Option, ...]:
    """Every option a participant can take from *prefix*.

    The allowed steps of the case's joint model, less those of the
    :data:`UNOFFERED_EVENTS` and, while the Case Owner's row refuses the
    proposal, the embargo start; then each answer to an open Invite in
    *consent* (:meth:`~vultron.measure.standing.CaseConsent.answers`).

    Raises:
        ValueError: ``prefix.state`` holds no vendor.
    """
    steps = joint_options(prefix, owner_row(prefix, consent))
    answers = () if consent is None else consent.answers()
    return (
        *(s for s in steps if s.event.kind not in UNOFFERED_EVENTS),
        *answers,
    )


def option_after(
    prefix: CasePrefix, option: Option, consent: CaseConsent | None
) -> tuple[CasePrefix, EmbargoConsentState | None]:
    """Where *option* takes the case from *prefix*: its point in the joint
    model, and the Case Owner's row the chance model then holds.

    A consent answer adds no joint event: it changes only that row, when it
    is the Case Owner's answer to the proposal (:func:`owner_row`).

    Raises:
        ValueError: *option* is not open from *prefix* with *consent*.
    """
    row = owner_row(prefix, consent)
    if isinstance(option, PECOption):
        if consent is None or option not in consent.answers():
            raise ValueError(
                f"{option_label(option)} is not an open answer here"
            )
        return prefix, owner_row(prefix, consent.after(option))
    if option not in joint_options(prefix, row):
        raise ValueError(
            f"{option_label(option)} is not a step from the case's state"
        )
    return prefix.then(option), follow(row, option.state).owner


__all__ = [
    "CHANCE_EVENTS",
    "DEFENSE_TRIGGER_EVENTS",
    "OFFERED_DEFENSE_EVENTS",
    "Option",
    "UNOFFERED_EVENTS",
    "DefenseTrigger",
    "is_chance_option",
    "joint_options",
    "open_options",
    "option_after",
    "option_label",
    "owner_row",
]
