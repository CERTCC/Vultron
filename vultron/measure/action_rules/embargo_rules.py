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
"""The embargo rules: ``..dpxa`` "negotiate or establish an embargo", split
by EM (D4, D14 on #6676).

The rules that propose or accept an embargo, or a revision of one, and the
vendor's agreement to a proposed embargo, assert ``D≺P`` under the premises
of :mod:`.premises` rather than check it: the chance model gives public
awareness one weight with or without an embargo and has no clock (ADR-0240,
SHD-05-051).  They stay checked on ``E≺P`` where they name it.  The Case
Owner's reject rules and the "propose shorter terms" rules name the terms
goal (ADR-0230); the vendor's ``pec.decline`` rule has its own reason and no
desideratum.
"""

from __future__ import annotations

from vultron.core.scoring.potential_actions import Actions
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules.carry import carry
from vultron.measure.action_rules.goals import PathPreference
from vultron.measure.action_rules.model import AuthoredRule
from vultron.measure.action_rules.premises import (
    EMBARGO_LOWERS_PUBLICATION,
    MORE_TIME_TO_DEPLOY,
    asserted,
)
from vultron.measure.action_rules.reasons import (
    CONSENT_ANSWER,
    REJECT_REASON,
    TERMS_ADVICE,
    decline_reason,
    shorten_reason,
)

OWNER: frozenset[CVDRole] = frozenset({CVDRole.CASE_OWNER})
"""The Case Owner alone."""

VENDOR_ROLE: frozenset[CVDRole] = frozenset({CVDRole.VENDOR})
"""The vendor alone."""

_INVITED = frozenset({EmbargoConsentState.INVITED})


def embargo_options(em: EM) -> list[AuthoredRule]:
    """``..dpxa`` "negotiate or establish an embargo" at *em* (D4, D14)."""
    protects_a_fix = (asserted("D≺P", EMBARGO_LOWERS_PUBLICATION),)
    gives_time = (
        asserted("D≺P", EMBARGO_LOWERS_PUBLICATION, MORE_TIME_TO_DEPLOY),
    )
    source = "..dpxa"
    negotiate = Actions.NEGOTIATE_OR_ESTABLISH_DISCLOSURE_EMBARGO
    at = frozenset({em})
    if em is EM.NONE:
        return [
            carry(
                source,
                negotiate,
                action="em.propose",
                em=at,
                reason="Coordination: propose an embargo",
                desiderata=("E≺P",),
                asserted=protects_a_fix,
            )
        ]
    if em is EM.ACTIVE:
        return [
            carry(
                source,
                negotiate,
                action="em.propose",
                em=at,
                reason=(
                    "Coordination: to extend the embargo, propose a revision"
                    " (docs/topics/process_models/em/defaults.md)"
                ),
                asserted=gives_time,
            )
        ]
    starts = em is EM.PROPOSED
    checked = ("E≺P",) if starts else ()
    taken = protects_a_fix if starts else gives_time
    what = "proposed embargo" if starts else "proposed revision"
    return [
        carry(
            source,
            negotiate,
            action="em.accept",
            roles=OWNER,
            em=at,
            reason=f"Coordination: accept the {what}; {TERMS_ADVICE}",
            desiderata=checked,
            asserted=taken,
        ),
        carry(
            source,
            negotiate,
            action="em.reject",
            roles=OWNER,
            em=at,
            reason=REJECT_REASON,
            preference=PathPreference.TERMS,
        ),
        carry(
            source,
            negotiate,
            action="em.propose",
            em=at,
            reason=shorten_reason(what),
            preference=PathPreference.TERMS,
        ),
        carry(
            source,
            negotiate,
            action="pec.agree",
            roles=VENDOR_ROLE,
            em=at,
            proposal=_INVITED,
            reason=f"Coordination: agree to the {what}; {CONSENT_ANSWER}",
            # At EM REVISE the agreement is a good practice, never checked,
            # so it names D≺P as a good practice names its desiderata.
            desiderata=checked if starts else ("D≺P",),
            asserted=taken if starts else (),
        ),
        carry(
            source,
            negotiate,
            action="pec.decline",
            roles=VENDOR_ROLE,
            em=at,
            proposal=_INVITED,
            reason=decline_reason(what),
        ),
    ]


__all__ = ["OWNER", "VENDOR_ROLE", "embargo_options"]
