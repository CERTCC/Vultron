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

"""Where a case stands: its states, its desiderata, its options (ADR-0190).

The first level of the shadow's insights reads a case ledger as it stands:
each participant's states, where each vendor's case stands on each
desideratum (met, broken, in play or no longer applies, or unknown where its
source cannot observe an event, or not scored where the vendor's walk cannot
go on), and the options the state machines allow from here.  It reads a
ledger through the layers below it and adds no rule of its own.

* :mod:`~vultron.measure.standing.options` — the allowed options, one typed
  class per machine and one for a published defense; a case-state option
  extends a history a measure can score.
* :mod:`~vultron.measure.standing.desiderata` — each desideratum of a
  vendor's scope and its status, read from the vendor's score.
* :mod:`~vultron.measure.standing.model` — the standing record, the CVD
  actions each participant's case state makes possible, and the gap a ledger
  with a hole yields in its place.
* :mod:`~vultron.measure.standing.joint` — the standing as a point of the
  case's joint walk, and the joint step each option takes there.
* :mod:`~vultron.measure.standing.margins` — each desideratum's margin,
  read from the interval query (CEH-07): how long, never whether that was
  good.
* :mod:`~vultron.measure.standing.recorded` — the recorded event each
  desideratum event reads as, its first record and whether a close stops
  it, for margins and benchmark profiles.
* :mod:`~vultron.measure.standing.read` — :func:`case_standing`, each
  allowed option with each vendor's change in expected outcome (#6449),
  and :func:`standing_prefix`, the joint-model point its options are
  scored from.
"""

from vultron.measure.standing.consent import (
    CaseConsent,
    ConsentRow,
    case_consent,
)
from vultron.measure.standing.defense import (
    COORDINATOR_ROLES,
    DEFENSE_OPTION_FACTS,
    DEFENSE_TRIGGER_EVENTS,
    DefenseOption,
    DefenseTrigger,
    defense_facts,
    defense_options,
)
from vultron.measure.standing.desiderata import (
    DesideratumStanding,
    DesideratumStatus,
    desiderata_standing,
    desideratum_status,
)
from vultron.measure.standing.joint import (
    NoJointStep,
    case_prefix,
    defense_step,
    embargo_end,
    joint_step,
    vendor_numbers,
    vendors_by_number,
)
from vultron.measure.standing.margins import (
    DesideratumMargin,
    MarginForm,
    MissingEntry,
    desiderata_margins,
    desideratum_margin,
    event_margin,
    missing_entries,
    scored_vendors,
)
from vultron.measure.standing.model import (
    ActionAdvice,
    CaseStanding,
    DesideratumChange,
    ParticipantStanding,
    ScoredOption,
    StandingGap,
    StandingRecord,
    action_advice,
)
from vultron.measure.standing.options import (
    ANSWER_TRIGGERS,
    AllowedOption,
    CSOption,
    EMOption,
    PECOption,
    RMOption,
    StepOption,
    answer_options,
    cs_options,
    em_options,
    rm_options,
)
from vultron.measure.standing.read import (
    CasePoint,
    case_point,
    case_standing,
    scored_option,
    standing_prefix,
)
from vultron.measure.standing.recorded import (
    RECORDED_KINDS,
    close_index,
    cut_off,
    first_recorded,
    recorded_kind,
)

__all__ = [
    "ANSWER_TRIGGERS",
    "COORDINATOR_ROLES",
    "DEFENSE_OPTION_FACTS",
    "DEFENSE_TRIGGER_EVENTS",
    "DefenseOption",
    "DefenseTrigger",
    "defense_facts",
    "defense_options",
    "ActionAdvice",
    "AllowedOption",
    "CSOption",
    "CaseConsent",
    "CasePoint",
    "ConsentRow",
    "CaseStanding",
    "DesideratumChange",
    "RECORDED_KINDS",
    "DesideratumMargin",
    "DesideratumStanding",
    "DesideratumStatus",
    "EMOption",
    "MarginForm",
    "MissingEntry",
    "NoJointStep",
    "PECOption",
    "ParticipantStanding",
    "RMOption",
    "ScoredOption",
    "StandingGap",
    "StandingRecord",
    "StepOption",
    "action_advice",
    "answer_options",
    "case_consent",
    "case_point",
    "case_prefix",
    "embargo_end",
    "case_standing",
    "cs_options",
    "desiderata_margins",
    "desiderata_standing",
    "close_index",
    "cut_off",
    "desideratum_margin",
    "event_margin",
    "first_recorded",
    "desideratum_status",
    "em_options",
    "defense_step",
    "joint_step",
    "missing_entries",
    "recorded_kind",
    "rm_options",
    "scored_option",
    "scored_vendors",
    "standing_prefix",
    "vendor_numbers",
    "vendors_by_number",
]
