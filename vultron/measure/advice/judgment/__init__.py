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

"""Case advice that judges each open option goal by goal (ADR-0235).

:func:`judge_options` reads, for each open option and each desideratum of
the case, the :class:`~vultron.measure.advice.goals.GoalJudgment` after it,
and compares the options desideratum by desideratum.  Every view judges the
whole case's desiderata; a view picks only whose options are listed:

* option X **beats** option Y when it ranks at least as high as Y on every
  desideratum of the case and higher on one (:func:`beats`, SHD-03-010);
* a **no-harm** option meets at least one desideratum of the case or
  improves its odds, a move to a higher zone, and breaks none and raises
  the risk to none, a move to a lower zone (:func:`is_no_harm`,
  SHD-03-011);
* the advice shows the options that no option beats first, no-harm
  options before trade-offs and trade-offs before neutral options, which
  change nothing the advice judges, and names for each beaten option the options
  that beat it and the desiderata on which they do better
  (:attr:`CaseJudgment.options`, SHD-03-011).

Each option also says what has to go right
(:class:`~vultron.measure.advice.needed.NeededEvent`, SHD-03-012): for each
desideratum it leaves in play, the event still needed, with who controls it
(:mod:`.needed`), and an :class:`~vultron.measure.advice.needed.Ask` for each
one another participant controls.  An ask carries its stakes and no score.

An option is a joint-model step or an answer to an open Invite (SHD-03-026),
with premises taken as given (:mod:`.premises`).  Beside each vendor's
desiderata, the case's goals hold each embargo Invite as a goal of its
invitee, a reporter or a coordinator included (:mod:`.invite_goals`,
SHD-03-030).  It writes nothing.
"""

from __future__ import annotations

from vultron.measure.advice.judgment.compare import (
    GROUP_ORDER,
    AdvisedJudgment,
    BeatenBy,
    CaseJudgment,
    Group,
    OptionJudgment,
    advise_judgments,
    beats,
    better_on,
    is_neutral,
    is_no_harm,
)
from vultron.measure.advice.judgment.judge import (
    case_desiderata,
    case_goal_keys,
    compare_judgments,
    controls,
    judge_each,
    judge_option,
    judge_options,
    view_judgments,
)
from vultron.measure.advice.options import Option

__all__ = [
    "GROUP_ORDER",
    "AdvisedJudgment",
    "BeatenBy",
    "CaseJudgment",
    "Group",
    "Option",
    "OptionJudgment",
    "advise_judgments",
    "beats",
    "better_on",
    "case_desiderata",
    "case_goal_keys",
    "compare_judgments",
    "controls",
    "is_neutral",
    "is_no_harm",
    "judge_each",
    "judge_option",
    "judge_options",
    "view_judgments",
]
