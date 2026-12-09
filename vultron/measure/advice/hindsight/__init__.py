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
"""Hindsight marks: each step a case took, graded by the advice before it
(#6672).

:func:`hindsight_mark` reads the states the case had reached just before an
entry and just after it, finds the option of the advice open before the entry
that makes the same change, and grades that option by its band and layer:

* **best**: layer 1 of the first band, harm-free then trade-off, that holds
  any option, so a trade-off option is best when no harm-free option is open;
* **good**: harm-free, not best;
* **sub-optimal**: trade-off, not best, saying so when a harm-free option
  dominated it;
* **neutral**: unhelpful with every part of its shift zero, and an option that
  keeps every state, which is advice, not a step;
* **bad**: unhelpful with some vendor's part negative.

An entry that changes no state, such as a note, is also **neutral**: its
shift is zero.

Two marks grade nothing.  **Chance** marks an event no participant chooses,
whatever the advice: an exploit made public or attacks observed (X, A), and
the public becoming aware of the vul, unless the embargo ended on its own
terms at or before that entry and no exploit was public before it.  **Not
graded** marks every other state change: one that changes only a
participant's embargo consent, which the advice does not weigh, one whose
change no single listed option makes, one whose option has no band, an
embargo change that leaves the register with no EM state, and one with no
advice open before it, at the case's first entry or after a gap in the
ledger.  Every line has a mark, and every line that
grades nothing gives its reason.

The case public state P means the public is aware the vul exists, not that
anyone published: a public exploit forces it, and so may a leak.  The ledger
records only that the case became public, never whether a participant
published, so the vul becoming public is chance, with one exception: when the
case's embargo had ended on its own terms at or before it, the entry is
graded as the advice's public-awareness option, a participant's publication
(:data:`~vultron.measure.advice.shifts.CHANCE_EVENTS` holds publication
as an option).  Only the first
publication makes the case public; a later one changes no state and grades
nothing.  Telling a publication from a leak is #6732.

Beside the band-based grade, a step whose option has a band is graded goal
by goal (ADR-0235): **not beaten** when no option open before the entry beats
it, or **beaten** when one does, naming each such option and the desiderata on
which it does better.  Every such grade lists what the step gained and lost,
each with its state change, and what a trade traded for what
(:func:`point_goals`).  The chance, not graded and no-change marks keep
their meaning and get no such grade.

An entry is one step, so it gets one mark.  When it changes several machines,
the first machine in this order decides: the public state, a fix path, the
embargo, report management.  A case-state event drives the others, as a
publication ends an embargo, never the reverse.  Only an option of that machine
is the step: a change no single option makes, such as report management
passing two states in one entry, grades nothing, and is never passed over
for a later machine's change.

The package has one module per concern, and every name is imported from
here:

* :mod:`~vultron.measure.advice.hindsight.mark` — the marks, their notes,
  and :class:`NarrativeMark`.
* :mod:`~vultron.measure.advice.hindsight.taken` — which option of the advice
  an entry took (:func:`taken_option`).
* :mod:`~vultron.measure.advice.hindsight.chance` — when an entry's change
  is chance.
* :mod:`~vultron.measure.advice.hindsight.beaten` — the step graded goal
  by goal: beaten or not beaten (:func:`point_goals`).
* :mod:`~vultron.measure.advice.hindsight.grade` — the mark itself
  (:func:`hindsight_mark`).
"""

from vultron.measure.advice.hindsight.beaten import (
    BeatingOption,
    GoalChange,
    JudgedPoint,
    StepGoals,
    Verdict,
    judged_point,
    point_goals,
    step_goals,
)
from vultron.measure.advice.hindsight.chance import (
    embargo_ended_on_own_terms,
)
from vultron.measure.advice.hindsight.grade import (
    consent_entries,
    hindsight_mark,
)
from vultron.measure.advice.hindsight.mark import (
    CONSENT_ONLY,
    DID_AS_WELL,
    FORCED_BY_EXPLOIT,
    GRADED,
    NO_ADVICE,
    NO_ADVISED_OPTION,
    NO_KNOWN_PUBLISHER,
    NO_STATE_CHANGE,
    REGISTER_PROBLEM,
    SHADED,
    UNLISTED_CHANCE,
    HindsightMark,
    NarrativeMark,
    advice_gap,
    no_band,
)
from vultron.measure.advice.hindsight.taken import (
    PUBLIC_EVENTS,
    owns_state,
    register_trigger,
    taken_option,
)

__all__ = [
    "CONSENT_ONLY",
    "DID_AS_WELL",
    "FORCED_BY_EXPLOIT",
    "GRADED",
    "NO_ADVICE",
    "NO_ADVISED_OPTION",
    "NO_KNOWN_PUBLISHER",
    "NO_STATE_CHANGE",
    "PUBLIC_EVENTS",
    "REGISTER_PROBLEM",
    "SHADED",
    "UNLISTED_CHANCE",
    "BeatingOption",
    "GoalChange",
    "HindsightMark",
    "JudgedPoint",
    "NarrativeMark",
    "StepGoals",
    "Verdict",
    "advice_gap",
    "consent_entries",
    "embargo_ended_on_own_terms",
    "judged_point",
    "hindsight_mark",
    "no_band",
    "owns_state",
    "point_goals",
    "register_trigger",
    "step_goals",
    "taken_option",
]
