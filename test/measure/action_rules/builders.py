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

"""Authored-rule builders the action-rule tests share."""

from __future__ import annotations

from typing import Any

import pytest

from vultron.core.scoring.potential_actions import Actions
from vultron.core.states.em import EM
from vultron.measure.action_rules import (
    ANY_ROLE,
    AuthoredRule,
    RulePattern,
    authored_rules,
)

TEST_BLIND_SPOT = 6492
"""The issue a test opens as a blind spot (the ``open_blind_spot`` fixture): no blind
spot is open in the authored table today."""

#: One worker runs every action-rule test.  The first test on a worker pays
#: the cold walks (the scope desiderata, then each one-vendor point) inside
#: its own timeout, about 13 s at idle; grouped, one worker pays it once
#: rather than each worker that draws one of these tests (TB-14-011).
ACTION_RULES_GROUP = pytest.mark.xdist_group("measure-action-rules")


def rule_fields(**fields: Any) -> dict[str, Any]:
    """A valid authored rule's fields, with *fields* replacing them: any
    role, monitoring for attacks, for SA, naming ``D≺P``, carried from no
    source pair."""
    base: dict[str, Any] = {
        "pattern": RulePattern(),
        "roles": ANY_ROLE,
        "action": Actions.MONITOR_FOR_ATTACKS,
        "reason": "SA",
        "desiderata": ("D≺P",),
        "source": None,
    }
    base.update(fields)
    return base


def make_rule(**fields: Any) -> AuthoredRule:
    """The authored rule of :func:`rule_fields`."""
    return AuthoredRule(**rule_fields(**fields))


def is_extension(rule: AuthoredRule) -> bool:
    """Whether *rule* is the extension rule: a proposal while an embargo is
    active, which asserts ``D≺P`` under premises the chance model leaves out
    (ADR-0240)."""
    return rule.action == "em.propose" and rule.pattern.em == {EM.ACTIVE}


def extension_rule() -> AuthoredRule:
    """The authored table's extension rule (:func:`is_extension`)."""
    (rule,) = [r for r in authored_rules() if is_extension(r)]
    return rule


def checking(rule: AuthoredRule, **fields: Any) -> AuthoredRule:
    """*rule*, built again with each desideratum it asserts checked instead,
    and *fields* replacing its fields: the rule as it would stand without its
    premises, which the chance model cannot judge."""
    data = {name: getattr(rule, name) for name in AuthoredRule.model_fields}
    data["desiderata"] = (
        *rule.desiderata,
        *(goal.desideratum for goal in rule.asserted),
    )
    data["asserted"] = ()
    data.update(fields)
    return AuthoredRule(**data)
