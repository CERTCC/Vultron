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

"""Where a case stands: its states, its desiderata, its moves (ADR-0190).

The first level of the shadow's insights reads a case ledger as it stands:
each participant's states, the desiderata each vendor's case has met, broken
or left open (or cannot know, where its source cannot observe an event, or
cannot score, where the vendor's walk cannot go on), and the moves the state
machines allow from here.  It reads a
ledger through the layers below it and adds no rule of its own.

* :mod:`~vultron.measure.standing.moves` — the allowed moves, one typed
  class per machine; a case-state move extends a history a measure can
  score.
* :mod:`~vultron.measure.standing.desiderata` — each desideratum of a
  vendor's scope and its status, read from the vendor's score.
* :mod:`~vultron.measure.standing.model` — the standing record, the CVD
  actions each participant's case state makes possible, and the gap a ledger
  with a hole yields in its place.
* :mod:`~vultron.measure.standing.joint` — the standing as a point of the
  case's joint walk, and the joint step each move takes there.
* :mod:`~vultron.measure.standing.margins` — each desideratum's margin,
  read from the interval query (CEH-07): how long, never whether that was
  good.
* :mod:`~vultron.measure.standing.read` — :func:`case_standing`, each
  allowed move with each vendor's change in expected outcome (#6449).
"""

from vultron.measure.standing.desiderata import (
    DesideratumStanding,
    DesideratumStatus,
    desiderata_standing,
)
from vultron.measure.standing.joint import (
    NoJointStep,
    case_prefix,
    embargo_end,
    joint_step,
    vendor_numbers,
)
from vultron.measure.standing.margins import (
    DesideratumMargin,
    MarginForm,
    MissingEntry,
    desiderata_margins,
    desideratum_margin,
    missing_entries,
    scored_vendors,
)
from vultron.measure.standing.model import (
    ActionAdvice,
    CaseStanding,
    DesideratumChange,
    ParticipantStanding,
    ScoredMove,
    StandingGap,
    StandingRecord,
    action_advice,
)
from vultron.measure.standing.moves import (
    CSMove,
    EMMove,
    RMMove,
    cs_moves,
    em_moves,
    rm_moves,
)
from vultron.measure.standing.read import case_standing, scored_move

__all__ = [
    "ActionAdvice",
    "CSMove",
    "CaseStanding",
    "DesideratumChange",
    "DesideratumMargin",
    "DesideratumStanding",
    "DesideratumStatus",
    "EMMove",
    "MarginForm",
    "MissingEntry",
    "NoJointStep",
    "ParticipantStanding",
    "RMMove",
    "ScoredMove",
    "StandingGap",
    "StandingRecord",
    "action_advice",
    "case_prefix",
    "embargo_end",
    "case_standing",
    "cs_moves",
    "desiderata_margins",
    "desiderata_standing",
    "desideratum_margin",
    "em_moves",
    "joint_step",
    "missing_entries",
    "rm_moves",
    "scored_move",
    "scored_vendors",
    "vendor_numbers",
]
