#!/usr/bin/env python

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


"""The words the goal-by-goal advice section puts on the page (ADR-0235)."""

from __future__ import annotations

from collections.abc import Mapping

from vultron.measure.advice import Concern, Group, Move

#: The picker's label.
WHOSE_OPTIONS = "Whose options"

#: The picker's choice for the whole case.
WHOLE_CASE = "The whole case"

#: The check box that shows the exact likelihoods.
EXACT_LIKELIHOODS = "Show exact likelihoods"

#: What the section says of every view (SHD-03-007, SHD-03-019).
GOALS_NOTE = (
    "Each option is judged on the whole case's desiderata, whoever's"
    " options are shown.  The whole case lists every open option; a"
    " participant lists only its own."
)

#: Who a desideratum of only shared events is for.
EVERY_VENDOR = "every vendor"

#: How many vendors a row of a shared desideratum names before it says
#: how many more share its reading; the row's count names them all.
NAMED_VENDORS = 5

#: Who must act for an event that no participant chooses.
NOBODY_LABEL = "nobody (chance)"

#: Each group's heading.
GROUP_TITLES: Mapping[Group, str] = {
    Group.NO_HARM: "No harm",
    Group.TRADE_OFF: "Trade-offs",
    Group.NEUTRAL: "Neutral",
    Group.BEATEN: "Beaten",
}

#: What each group means, under its heading.
GROUP_NOTES: Mapping[Group, str] = {
    Group.NO_HARM: (
        "Meets a desideratum or improves its odds, breaks none and raises"
        " the risk to none."
    ),
    Group.TRADE_OFF: "Gains on some desiderata and gives up others.",
    Group.NEUTRAL: (
        "Leaves every desideratum in its state and zone, though it still"
        " changes the case."
    ),
    Group.BEATEN: "Another open option does at least as well on every desideratum.",
}

#: The words that lead each kind of loss on an option's "gives up" line:
#: breaking a desideratum is for good, raising the risk to one moves it to a
#: lower likelihood zone, toward broken.
GIVE_UP_LEADS: Mapping[Move, str] = {
    Move.BREAKS: "breaks",
    Move.RAISES_RISK: "raises risk to",
}

#: What each group says when it holds no option.
GROUP_EMPTY: Mapping[Group, str] = {
    Group.NO_HARM: "No open option takes nothing away.",
    Group.TRADE_OFF: "No open option trades one desideratum for another.",
    Group.NEUTRAL: "No open option leaves every desideratum where it is.",
    Group.BEATEN: "No open option is beaten.",
}

#: How a participant's answer to its own embargo Invite reads, by its PEC
#: trigger's name (#6677).
ANSWER_LABELS: Mapping[str, str] = {
    "agree": "Agree to the embargo",
    "decline": "Decline the embargo",
}

#: What a participant's view with no option says.
NO_OPTIONS = "No open option is this participant's to take."

#: What the whole case's view says with no open option.
NO_CASE_OPTIONS = "The case has no open option."

#: What the "What has to go right" table says when nothing is needed.
NOTHING_NEEDED = "Nothing: the option leaves no desideratum in play."

#: What a view says of who controls a needed event.
CONCERN_LABELS: Mapping[Concern, str] = {
    Concern.IN_VIEW: "this participant",
    Concern.OTHER: "another participant",
    Concern.NOBODY: "nobody",
}

__all__ = [
    "ANSWER_LABELS",
    "CONCERN_LABELS",
    "EVERY_VENDOR",
    "EXACT_LIKELIHOODS",
    "GIVE_UP_LEADS",
    "GOALS_NOTE",
    "GROUP_EMPTY",
    "GROUP_NOTES",
    "GROUP_TITLES",
    "NAMED_VENDORS",
    "NOBODY_LABEL",
    "NOTHING_NEEDED",
    "NO_CASE_OPTIONS",
    "NO_OPTIONS",
    "WHOLE_CASE",
    "WHOSE_OPTIONS",
]
