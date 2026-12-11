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
"""The case event history: a case ledger as labeled, timestamped CVD events (CEH-03, CEH-04).

Read through :mod:`vultron.measure.ledger`, never beside it:

* :mod:`~vultron.measure.history.model` — the event record, its closed kind
  and gap enumerations, and the history that carries the ledger's holes.
* :mod:`~vultron.measure.history.snapshot` — the state-bearing records of one
  payload snapshot, recommendations and offers left out (CEH-04-014).
* :mod:`~vultron.measure.history.reached` — the states the ledger has
  reached at its last entry, from the same walk.
* :mod:`~vultron.measure.history.derive` — the derivation:
  :func:`case_event_history` for one selected case ledger,
  :func:`derive_case` for that history with the states reached,
  :func:`derive_case_steps` for it with the states reached at each entry.
* :mod:`~vultron.measure.history.reading` —
  :func:`read_case_event_histories` for the files a caller names.
* :mod:`~vultron.measure.history.offerers` — who brought each case
  reference to the case, which its defensive facts name (CEH-04-035).
* :mod:`~vultron.measure.history.intervals` — the interval between two
  case events, done, open, cut off by a close or unknown
  (:func:`case_event_interval`, CEH-07).
* :mod:`~vultron.measure.history.render` — the history as JSON or as a
  friendly-named Markdown table (:func:`case_history_report`, CEH-01-005).
* :mod:`~vultron.measure.history.narrative` — the case narrative: one line
  per ledger entry, naming who did what, when, and which states the entry
  changed (:func:`case_narrative`).
* :mod:`~vultron.measure.history.cli` — the ``vultron-case-history``
  command over it (CEH-01-004).
"""

from vultron.measure.history.derive import (
    case_event_history,
    derive_case,
    derive_case_steps,
)
from vultron.measure.history.intervals import (
    CaseEventInterval,
    IntervalClock,
    IntervalEnd,
    IntervalForm,
    IntervalOrder,
    UnknownReason,
    case_event_interval,
    close_of,
)
from vultron.measure.history.kinds import (
    CASE_KINDS,
    DEFENSIVE_KINDS,
    RM_EVENT_KINDS,
    CaseEventKind,
    EventKind,
    EventScope,
    scope_of,
)
from vultron.measure.history.model import (
    CaseEvent,
    CaseEventHistories,
    CaseEventHistory,
    ExcludedState,
    GapLabel,
    UnreadableEntry,
)
from vultron.measure.history.narrative import (
    PARTICIPANT_MACHINES,
    NarrativeLine,
    StateChange,
    StateMachine,
    case_narrative,
)
from vultron.measure.history.public_state import (
    THREAT_SIGNALS,
    PublicStateObservation,
    SignalReport,
)
from vultron.measure.history.reached import (
    BY_NAME,
    ParticipantRoles,
    PxaName,
    ReachedParticipant,
    ReachedState,
    holds_deployer_role,
    is_owner_or_relay,
    roles_at,
)
from vultron.measure.history.reading import read_case_event_histories
from vultron.measure.history.render import (
    HistoryFormat,
    case_history_report,
)

__all__ = [
    "BY_NAME",
    "CASE_KINDS",
    "DEFENSIVE_KINDS",
    "PARTICIPANT_MACHINES",
    "RM_EVENT_KINDS",
    "THREAT_SIGNALS",
    "CaseEvent",
    "CaseEventHistories",
    "CaseEventHistory",
    "CaseEventInterval",
    "CaseEventKind",
    "EventKind",
    "EventScope",
    "ExcludedState",
    "GapLabel",
    "HistoryFormat",
    "IntervalClock",
    "IntervalEnd",
    "IntervalForm",
    "IntervalOrder",
    "NarrativeLine",
    "ParticipantRoles",
    "PxaName",
    "ReachedParticipant",
    "ReachedState",
    "StateChange",
    "PublicStateObservation",
    "SignalReport",
    "StateMachine",
    "UnknownReason",
    "UnreadableEntry",
    "case_event_history",
    "case_event_interval",
    "close_of",
    "case_history_report",
    "case_narrative",
    "derive_case",
    "derive_case_steps",
    "holds_deployer_role",
    "is_owner_or_relay",
    "read_case_event_histories",
    "roles_at",
    "scope_of",
]
