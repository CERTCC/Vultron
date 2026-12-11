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
"""The options an action rule names, and the option each action is.

An option is named as case advice names it: its machine and its trigger
(``rm.close``, ``cs.fix_is_ready``, ``em.propose``; SHD-05-005).  A
publication of a mitigation or a detection is named by the defensive fact's
trigger (``defense.publish_mitigation``; ADR-0228).  PEC options
(``pec.agree``) are named the same way, and case advice scores them too
(#6677).  An action that is an option at some positions only, such as a
publication, is named by its member of
:class:`~vultron.core.scoring.potential_actions.Actions`, and
:data:`ACTION_OPTIONS` gives the option it is where its event has not happened
(SHD-05-018, SHD-05-019).

* :class:`Machine` is an option's prefix, and :func:`option_names` every
  option's name; :data:`OptionName` refuses any other.
* :data:`ACTION_OPTIONS` is the option each member of ``Actions`` that
  changes state is, and :data:`NO_STATE_ACTIONS` the members that change
  none (SHD-05-019).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from enum import StrEnum
from functools import cache
from types import MappingProxyType
from typing import Annotated

from pydantic import AfterValidator

from vultron.core.scoring.potential_actions import Actions
from vultron.core.states.cs_invariants import CSEvent
from vultron.core.states.em import EM, EM_TRANSITIONS, EM_Trigger
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
    consent_trigger_is_legal,
)
from vultron.core.states.rm import (
    RM,
    RM_Trigger,
    is_valid_rm_transition,
    rm_transition_trigger,
)
from vultron.measure.baselines import EventKind
from vultron.measure.standing.defense import (
    DEFENSE_TRIGGER_EVENTS,
    DefenseTrigger,
    defense_facts,
)
from vultron.measure.standing.options import CS_TRIGGERS


class Machine(StrEnum):
    """The state machine an option belongs to, the prefix of its name.

    ``defense`` is no state machine: its options cause the optional
    defensive facts (ADR-0228), named by :class:`DefenseTrigger`.
    """

    RM = "rm"
    CS = "cs"
    EM = "em"
    PEC = "pec"
    DEFENSE = "defense"


SCORED_MACHINES: frozenset[Machine] = frozenset(
    {Machine.RM, Machine.CS, Machine.EM, Machine.PEC, Machine.DEFENSE}
)
"""The machines whose options case advice scores, PEC answers too (#6677)
and the defensive publications (ADR-0228)."""


@cache
def option_names() -> Mapping[str, Machine]:
    """Every option name and its machine: each RM, CS, EM and PEC trigger
    and each :class:`DefenseTrigger`, named ``<machine>.<trigger>`` as case
    advice names it."""
    triggers: list[tuple[Machine, Iterable[StrEnum]]] = [
        (Machine.RM, RM_Trigger),
        (Machine.CS, CS_TRIGGERS.values()),
        (Machine.EM, EM_Trigger),
        (Machine.PEC, PEC_Trigger),
        (Machine.DEFENSE, DefenseTrigger),
    ]
    return MappingProxyType(
        {
            f"{machine}.{trigger}": machine
            for machine, members in triggers
            for trigger in members
        }
    )


def machine_of(option: str) -> Machine:
    """The machine of the option named *option*.

    Raises:
        ValueError: *option* names no option.
    """
    try:
        return option_names()[option]
    except KeyError:
        raise ValueError(
            f"{option!r} names no option; an option is named <machine>.<trigger>,"
            " as case advice names it"
        ) from None


def trigger_of(option: str) -> str:
    """The trigger of the option named *option*, its name less the machine.

    Raises:
        ValueError: *option* names no option.
    """
    machine = machine_of(option)
    return option.removeprefix(f"{machine}.")


def rm_sources(trigger: str) -> frozenset[RM]:
    """The RM states from which the RM trigger *trigger* moves."""
    return frozenset(
        source
        for source in RM
        for dest in RM
        if is_valid_rm_transition(source, dest)
        and rm_transition_trigger(source, dest) == trigger
    )


def em_sources(trigger: str) -> frozenset[EM]:
    """The EM states from which the EM trigger *trigger* moves."""
    return frozenset(
        source for source, _ in EM_TRANSITIONS[EM_Trigger(trigger)]
    )


def pec_sources(trigger: str) -> frozenset[EmbargoConsentState]:
    """The consent states from which the PEC trigger *trigger* is legal."""
    return frozenset(
        state
        for state in EmbargoConsentState
        if consent_trigger_is_legal(state, PEC_Trigger(trigger))
    )


def _an_option_name(option: str) -> str:
    machine_of(option)
    return option


OptionName = Annotated[str, AfterValidator(_an_option_name)]
"""An option's name, refused unless it names an RM, CS, EM or PEC trigger or
a :class:`DefenseTrigger`."""


def _cs_option(event: CSEvent) -> str:
    return f"{Machine.CS}.{CS_TRIGGERS[event]}"


#: The CS event each CS option causes, by option name.
CS_OPTION_EVENTS: Mapping[str, CSEvent] = MappingProxyType(
    {_cs_option(event): event for event in CS_TRIGGERS}
)


def _defense_option(trigger: DefenseTrigger) -> str:
    return f"{Machine.DEFENSE}.{trigger}"


#: The defensive fact each defense option causes, by option name.
DEFENSE_OPTION_EVENTS: Mapping[str, EventKind] = MappingProxyType(
    {
        _defense_option(trigger): kind
        for trigger, kind in DEFENSE_TRIGGER_EVENTS.items()
    }
)

#: Every defensive fact each defense option causes from no defense, by
#: option name: its published fact and the available fact it makes true
#: with it (CEH-12-008).
DEFENSE_OPTION_CAUSES: Mapping[str, frozenset[EventKind]] = MappingProxyType(
    {
        _defense_option(trigger): defense_facts(trigger)
        for trigger in DefenseTrigger
    }
)

_PUBLICATIONS = (
    Actions.PUBLISH_VULNERABILITY,
    Actions.PUBLISH_FIX,
    Actions.PUBLICIZE_PUBLISHED_EXPLOITS,
)

MITIGATION_PUBLICATIONS: tuple[Actions, ...] = (
    Actions.PUBLISH_MITIGATION,
    Actions.PUBLICIZE_MITIGATION,
)
"""The members of ``Actions`` that publish a mitigation."""

DETECTION_PUBLICATIONS: tuple[Actions, ...] = (
    Actions.PUBLISH_DETECTION_FOR_EXPLOITS,
    Actions.PUBLISH_DETECTION_FOR_ATTACKS,
)
"""The members of ``Actions`` that publish a detection."""

ACTION_OPTIONS: Mapping[Actions, str] = MappingProxyType(
    {
        Actions.NOTIFY_VENDOR: _cs_option(CSEvent.V),
        Actions.PAY_ATTENTION_TO_PUBLIC_REPORTS: _cs_option(CSEvent.V),
        Actions.CREATE_FIX: _cs_option(CSEvent.F),
        Actions.DEPLOY_FIX: _cs_option(CSEvent.D),
        **dict.fromkeys(_PUBLICATIONS, _cs_option(CSEvent.P)),
        **dict.fromkeys(
            MITIGATION_PUBLICATIONS,
            _defense_option(DefenseTrigger.PUBLISH_MITIGATION),
        ),
        **dict.fromkeys(
            DETECTION_PUBLICATIONS,
            _defense_option(DefenseTrigger.PUBLISH_DETECTION),
        ),
        Actions.PUBLISH_EXPLOIT_CODE: _cs_option(CSEvent.X),
        Actions.TERMINATE_ANY_EXISTING_EMBARGO: f"{Machine.EM}.terminate",
        Actions.CLOSE_CASE: f"{Machine.RM}.close",
    }
)
"""The option each member of ``Actions`` that changes state is (SHD-05-019).

A publication of the vul, a fix or an exploit is any publication; only the
first causes P, so where P has happened it is an action that changes no
state (ADR-0235, SHD-05-024).  The same holds for an action that causes V,
F, D or X.  Publishing or publicizing a mitigation is the option that
causes mitigation published, and publishing a detection for exploits or
for attacks the one that causes detection published; neither causes P
(CEH-12-009), and each changes no state once its own fact is published
(ADR-0228, SHD-05-024).
``INITIATE_EMBARGO_TERMINATION`` is in :data:`NO_STATE_ACTIONS`: the case
owner's own termination is a rule that names ``em.terminate``, and anyone
else's is a request that changes no state."""

NO_STATE_ACTIONS: frozenset[Actions] = frozenset(
    {
        Actions.SCRUTINIZE_APPROPRIATENESS_OF_EMBARGO_INITIATION,
        Actions.INITIATE_EMBARGO_TERMINATION,
        Actions.MAINTAIN_VIGILANCE_FOR_EMBARGO_EXIT_CRITERIA,
        Actions.MAINTAIN_ANY_EXISTING_EMBARGO,
        Actions.MOTIVATE_VENDOR_TO_FIX,
        Actions.ENCOURAGE_VENDOR_TO_CREATE_FIX,
        Actions.ENCOURAGE_VENDOR_TO_DEPLOY_FIX,
        Actions.DISCOURAGE_EXPLOIT_PUBLICATION,
        Actions.PROMOTE_FIX_DEPLOYMENT,
        Actions.MONITOR_FOR_EXPLOIT_PUBLICATION,
        Actions.MONITOR_FOR_EXPLOIT_REFINEMENT,
        Actions.MONITOR_FOR_ATTACKS,
        Actions.MONITOR_FOR_ADDITIONAL_ATTACKS,
        Actions.ESCALATE_RESPONSE_PRIORITY,
        Actions.ESCALATE_VENDOR_NOTIFICATION_PRIORITY,
        Actions.ESCALATE_FIX_PRIORITY,
        Actions.ESCALATE_DEPLOYMENT_PRIORITY,
        Actions.ESCALATE_VIGILANCE_FOR_EXPLOITS,
        Actions.ESCALATE_VIGILANCE_FOR_ATTACKS,
    }
)
"""The members of ``Actions`` that change no state at any position.

Two members are in neither this set nor :data:`ACTION_OPTIONS`:
``NEGOTIATE_OR_ESTABLISH_DISCLOSURE_EMBARGO``, which the authored rules split
into the EM and PEC options it is (ADR-0235, SHD-05-006), and ``INITIATE_VEP_USGOV``,
which is not an option of the protocol and does not carry over."""


__all__ = [
    "ACTION_OPTIONS",
    "CS_OPTION_EVENTS",
    "DEFENSE_OPTION_CAUSES",
    "DEFENSE_OPTION_EVENTS",
    "DETECTION_PUBLICATIONS",
    "MITIGATION_PUBLICATIONS",
    "NO_STATE_ACTIONS",
    "SCORED_MACHINES",
    "Machine",
    "OptionName",
    "em_sources",
    "machine_of",
    "option_names",
    "pec_sources",
    "rm_sources",
    "trigger_of",
]
