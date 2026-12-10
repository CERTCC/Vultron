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
"""Benchmark profiles: lists of rules from one source over case events, and
their verdicts for a case (ADR-0239, CEH-11).

A profile is data (:mod:`.model`).  Its entries judge an ordering desideratum,
a limit on the interval between two kinds of case event, or whether one event
is on the record by the case's close once another is, and each gives a
participant's case one :class:`~.verdicts.Verdict` (:mod:`.evaluate`).  An
entry that needs an event no case holds names it and gives no verdict, as does
a limit its sources set no number for.  A verdict says the case evidence is
consistent with an entry, never that a maker is compliant with its source.

:data:`~.cra.CRA`, the EU CRA Profile, is the one profile today.
:mod:`.pages` generates each profile's docs fragment.
"""

from vultron.measure.profiles.cra import CRA
from vultron.measure.profiles.evaluate import (
    EntryVerdict,
    ProfileReading,
    evaluate_profile,
    held_roles,
)
from vultron.measure.profiles.model import (
    Assumption,
    Check,
    End,
    LegalForce,
    Limit,
    LimitCheck,
    OrderingCheck,
    PresenceByCloseCheck,
    Profile,
    ProfileEntry,
    Source,
    UnrecordedEvent,
)
from vultron.measure.profiles.verdicts import (
    Verdict,
    limit_verdict,
    ordering_verdict,
    presence_by_close_verdict,
)

__all__ = [
    "CRA",
    "Assumption",
    "PresenceByCloseCheck",
    "Check",
    "End",
    "EntryVerdict",
    "LegalForce",
    "Limit",
    "LimitCheck",
    "OrderingCheck",
    "Profile",
    "ProfileEntry",
    "ProfileReading",
    "Source",
    "UnrecordedEvent",
    "Verdict",
    "presence_by_close_verdict",
    "evaluate_profile",
    "held_roles",
    "limit_verdict",
    "ordering_verdict",
]
