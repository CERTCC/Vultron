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
"""Carrying a pair of ``CS_ACTION_RULES`` over as authored rules
(SHD-05-006, SHD-05-022): the building blocks :mod:`.authored` composes."""

from __future__ import annotations

from vultron.core.scoring.potential_actions import Actions
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.measure.action_rules.desiderata import defense_goals
from vultron.measure.action_rules.goals import PathPreference
from vultron.measure.action_rules.model import (
    ANY_ROLE,
    AuthoredRule,
    Roles,
    RulePattern,
    SourcePair,
)
from vultron.measure.action_rules.options import ACTION_OPTIONS
from vultron.measure.action_rules.premises import AssertedGoal


def carry(
    source: str,
    source_action: Actions,
    *,
    reason: str,
    action: Actions | str | None = None,
    roles: Roles = ANY_ROLE,
    desiderata: tuple[str, ...] = (),
    asserted: tuple[AssertedGoal, ...] = (),
    breaks_none: tuple[str, ...] = (),
    preference: PathPreference | None = None,
    cs: str | None = None,
    rm: frozenset[RM] | None = None,
    em: frozenset[EM] | None = None,
    proposal: frozenset[EmbargoConsentState] | None = None,
    blind_spot: int | None = None,
) -> AuthoredRule:
    """One carried-over rule from the pair *source*, *source_action*.

    *action* defaults to *source_action*, and the CS part *cs* to the
    source pattern.  *desiderata* are checked; *asserted* are taken as given
    under their premises (ADR-0240).
    """
    return AuthoredRule(
        pattern=RulePattern(cs=cs or source, rm=rm, em=em, proposal=proposal),
        roles=roles,
        action=source_action if action is None else action,
        reason=reason,
        desiderata=desiderata,
        asserted=asserted,
        breaks_none=breaks_none,
        preference=preference,
        source=SourcePair(pattern=source, action=source_action),
        blind_spot=blind_spot,
    )


def carry_defense(
    source: str,
    source_action: Actions,
    *,
    reason: str = "Defense",
    em: frozenset[EM] | None = None,
) -> AuthoredRule:
    """The pair *source*, *source_action*, a publication of a mitigation or a
    detection, naming the desiderata its defense option's fact serves
    (ADR-0228, :func:`~.desiderata.defense_goals`)."""
    served = defense_goals(ACTION_OPTIONS[source_action])
    return carry(
        source, source_action, reason=reason, em=em, desiderata=served
    )


def split_at_p(
    source: str,
    source_action: Actions,
    *,
    reason: str,
    desiderata: tuple[str, ...] = (),
) -> tuple[AuthoredRule, AuthoredRule]:
    """The publication pair *source*, *source_action* as two rules: before P,
    where the publication is ``cs.public_becomes_aware``, the rule an
    expectation naming *desiderata*, and once P has happened, where it
    changes no state and the rule is a good practice (SHD-05-040)."""
    before, after = (
        carry(
            source,
            source_action,
            cs=source[:3] + public + source[4:],
            reason=reason,
            desiderata=served,
        )
        for public, served in (("p", desiderata), ("P", ()))
    )
    return before, after


__all__ = ["carry", "carry_defense", "split_at_p"]
