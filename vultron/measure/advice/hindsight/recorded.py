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

"""What the event history records that a hindsight mark reads: each
entry's consent answers (#6677), and its published mitigation or detection
(ADR-0228, #7328, #7331).

The first publication of each kind is graded by the option that publishes
it (SHD-09-032), credited to the publisher its reference states in
``attributedTo`` (CEH-04-035, CM-05-030).  A published defense is one joint
step whoever makes it (:func:`~vultron.measure.standing.joint_step`), so the
step is scored as the standing scores the option, and named for its
publisher (:func:`credited_to`).  The offerer of the reference, and the
CASE_MANAGER that admits it, are never read in the publisher's place.
"""

from __future__ import annotations

from typing import NamedTuple

from vultron.core.states.participant_embargo_consent import PEC_Trigger
from vultron.measure.baselines import EventKind
from vultron.measure.history import (
    CaseEventHistory,
    CaseEventKind,
    EventKind as HistoryKind,
)
from vultron.measure.history.kinds import CONSENT_KINDS
from vultron.measure.scoring import RECORDED_DEFENSE_EVENTS
from vultron.measure.standing import (
    DEFENSE_OPTION_FACTS,
    DEFENSE_TRIGGER_EVENTS,
    DefenseOption,
    ScoredOption,
)

#: The published facts a publication option causes, whose publisher its
#: step is credited to (SHD-09-032).
PUBLISHED_DEFENSE_FACTS: frozenset[EventKind] = frozenset(
    DEFENSE_TRIGGER_EVENTS.values()
)

#: The history's published facts whose publisher the step is credited to.
_PUBLISHED_KINDS: frozenset[HistoryKind] = frozenset(
    {HistoryKind.MITIGATION_PUBLISHED, HistoryKind.DETECTION_PUBLISHED}
)


def recorded_defense_facts(
    history: CaseEventHistory,
) -> dict[int, frozenset[EventKind]]:
    """The facts a published defense causes that each entry of *history*
    records, by log index, as the joint model's optional events
    (:data:`~vultron.measure.standing.DEFENSE_OPTION_FACTS`, CEH-04-029,
    CEH-04-030, CEH-04-032, ADR-0228); an entry that records none is not
    listed.

    The history records each fact only at its first entry, so a later
    publication of the same kind records none.  A published mitigation or
    detection with no available one before it records both, the available
    one implied by the publication.  A fix published is no option's fact,
    so it is left out: an entry that records only it changes nothing a mark
    grades.
    """
    found: dict[int, set[EventKind]] = {}
    for event in history.events:
        fact = RECORDED_DEFENSE_EVENTS.get(event.kind)
        if fact is not None and fact in DEFENSE_OPTION_FACTS:
            found.setdefault(event.log_index, set()).add(fact)
    return {index: frozenset(facts) for index, facts in found.items()}


def recorded_defense_publishers(history: CaseEventHistory) -> dict[int, str]:
    """The publisher of the mitigation or detection each entry of *history*
    first publishes, by log index, as its reference states it (CEH-04-035).

    An entry that publishes neither, or whose reference states no publisher,
    is not listed: only a malformed ledger holds a public mitigation or
    detection with none (CM-05-031), and the history reports it.
    """
    return {
        event.log_index: event.published_by
        for event in history.events
        if event.kind in _PUBLISHED_KINDS and event.published_by is not None
    }


def credited_to(taken: ScoredOption, publisher: str) -> ScoredOption:
    """*taken*, a published defense, named for *publisher* (SHD-09-032).

    A published defense is the same joint step whichever participant makes
    it, so the step keeps *taken*'s score and names the publisher.  Any
    other option is returned as it is.
    """
    option = taken.option
    if (
        not isinstance(option, DefenseOption)
        or option.participant == publisher
    ):
        return taken
    return ScoredOption(
        option=DefenseOption(
            participant=publisher, trigger=option.trigger, source=option.source
        ),
        changes=taken.changes,
        unscored=taken.unscored,
    )


class RecordedAnswer(NamedTuple):
    """A participant's answer to an embargo Invite, as an entry records it:
    whose row, for which embargo, and whether it agreed or declined."""

    participant: str
    embargo_id: str
    trigger: PEC_Trigger


#: The consent events that record an answer, and the answer each is.
_ANSWER_TRIGGERS: dict[CaseEventKind, PEC_Trigger] = {
    HistoryKind.CONSENT_AGREED: PEC_Trigger.AGREE,
    HistoryKind.CONSENT_DECLINED: PEC_Trigger.DECLINE,
}


def recorded_answers(
    history: CaseEventHistory, log_index: int
) -> tuple[RecordedAnswer, ...]:
    """Each consent answer the entry at *log_index* records, in history
    order (CEH-04-008)."""
    return tuple(
        RecordedAnswer(event.participant, event.embargo_id, trigger)
        for event in history.events
        if event.log_index == log_index
        and (trigger := _ANSWER_TRIGGERS.get(event.kind)) is not None
        and event.participant is not None
        and event.embargo_id is not None
    )


def consent_entries(history: CaseEventHistory) -> frozenset[int]:
    """The log indices of the entries that change a participant's embargo
    consent: each caused an embargo invitation, a consent answer or a
    timed-out invitation in *history* (CEH-04-008, CEH-04-017)."""
    return frozenset(
        event.log_index
        for event in history.events
        if event.kind in CONSENT_KINDS
    )


__all__ = [
    "PUBLISHED_DEFENSE_FACTS",
    "RecordedAnswer",
    "consent_entries",
    "credited_to",
    "recorded_answers",
    "recorded_defense_facts",
    "recorded_defense_publishers",
]
