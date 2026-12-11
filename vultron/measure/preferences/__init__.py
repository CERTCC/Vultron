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
"""The path preferences of a case, counted from its event history (ADR-0182).

A path preference is about the shape of a history rather than the order of
two events, so it is a count or a ratio, never a score against chance
(``docs/topics/measuring_cvd/embargo_desiderata.md``):

* :mod:`~vultron.measure.preferences.model` — the typed counts: one record
  for each participant and one for the case.
* :mod:`~vultron.measure.preferences.count` — :func:`path_preferences`, which
  reads them from a :class:`~vultron.measure.history.CaseEventHistory`.
* :mod:`~vultron.measure.preferences.invites` — :func:`case_invites`, each
  embargo Invite with how it first ended, which the answered-Invite ratio
  counts and case advice judges as a goal of its invitee.

One is judged against a limit: the outlive goal (ADR-0226,
:class:`EmbargoOutlive`), whether an embargo in force at public awareness, a
public exploit or observed attacks ended within the protocol default allowance
(:data:`EMBARGO_OUTLIVE_ALLOWANCE`) after the first status reporting it.

One is a record, not a count: each embargo that public awareness or a public
exploit reached while it was in force is one :class:`EmbargoBreach` of the
case, with its evidence and what each status said about it, side by side.

One is a mark, not a count: the terms check (ADR-0230,
:mod:`~vultron.measure.preferences.terms`) gives each embargo proposal, and
each Case Owner acceptance or rejection of one, one
:class:`EmbargoTermsMark`: good, bad or no mark by its terms, judged against
the extension threshold (:data:`EMBARGO_EXTENSION_THRESHOLD`).  While some
vendor's fix is not ready it marks a reasonable extension, small or agreed
by a quorum of participants, by the shares :class:`ExtensionShares` holds
(:data:`SMALL_EXTENSION_SHARE`, :data:`EXTENSION_QUORUM_SHARE`).

One is a judgment of each report closure (ADR-0229,
:mod:`~vultron.measure.preferences.completion`): whether a completion event
of the closer came after its close, and which.  The vendor's close is also a
desideratum of the case-advice list.
"""

from vultron.measure.preferences.breach import BREACH_SIGNALS, EmbargoBreach
from vultron.measure.preferences.completion import (
    ROLE_COMPLETION,
    CloseCompletion,
    CompletionBreak,
    CompletionEventKind,
    Whose,
    close_completions,
    completion_kinds,
)
from vultron.measure.preferences.count import path_preferences
from vultron.measure.preferences.invites import (
    EmbargoInvite,
    InviteEnd,
    case_invites,
    participant_invites,
)
from vultron.measure.preferences.model import (
    EMBARGO_OUTLIVE_ALLOWANCE,
    CasePathCounts,
    DurationUndefined,
    EmbargoDuration,
    EmbargoOutlive,
    ParticipantPathCounts,
    PathPreferences,
)
from vultron.measure.preferences.terms import terms_marks
from vultron.measure.preferences.terms_model import (
    EMBARGO_EXTENSION_THRESHOLD,
    EXTENSION_QUORUM_SHARE,
    SMALL_EXTENSION_SHARE,
    EmbargoTermsMark,
    ExtensionShares,
    TermsDecision,
    TermsMark,
    TermsRelation,
    TermsRule,
)

__all__ = [
    "BREACH_SIGNALS",
    "ROLE_COMPLETION",
    "CloseCompletion",
    "CompletionBreak",
    "CompletionEventKind",
    "Whose",
    "close_completions",
    "completion_kinds",
    "EMBARGO_EXTENSION_THRESHOLD",
    "EMBARGO_OUTLIVE_ALLOWANCE",
    "EXTENSION_QUORUM_SHARE",
    "SMALL_EXTENSION_SHARE",
    "CasePathCounts",
    "DurationUndefined",
    "EmbargoBreach",
    "EmbargoDuration",
    "EmbargoInvite",
    "EmbargoOutlive",
    "EmbargoTermsMark",
    "ExtensionShares",
    "InviteEnd",
    "ParticipantPathCounts",
    "PathPreferences",
    "TermsDecision",
    "TermsMark",
    "TermsRelation",
    "TermsRule",
    "case_invites",
    "participant_invites",
    "path_preferences",
    "terms_marks",
]
