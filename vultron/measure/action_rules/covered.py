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
"""The carried-over expectations that a desideratum ordering already states
(SHD-05-006, SHD-05-044).

An expectation claims that its option meets, or improves the odds of, each
desideratum it names (SHD-05-041).  Where the desideratum orderings already
say so, the rule tells a reader nothing they do not, so it is not in the
authored table (#7287).  Such a rule is **covered**: every desideratum it
names is one that its option, where the expectation check checks it, meets
or moves to a higher zone, and it adds no role, condition or reason that
the orderings lack.  A role here is only the role that can take the option,
and a condition only the state from which the option exists; a reason is a
bare category, such as "Defense".

Each covered rule is recorded here as it stood, with the desiderata that
cover it, so that:

* its ``CS_ACTION_RULES`` pair is still accounted for (SHD-05-006);
* the expectation check still runs on it (:func:`covered_results`), and a
  test fails when its desiderata stop covering it (:func:`is_covered`,
  SHD-05-044), so a change to case advice that breaks the claim brings the
  rule back;
* the docs list it with its desiderata (:mod:`.pages`).

The code checks the desiderata half of "covered".  Whether a rule adds a
role, a condition or a reason is a person's judgement, made rule by rule.
A rule that cites an open blind-spot issue is never covered: its failure is
a known gap, not a repetition.  Nor is a rule that asserts a desideratum
under a premise (ADR-0240): no check reads it, so none can show it covered.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import cache

from pydantic import BaseModel, ConfigDict, model_validator

from vultron.core.scoring.potential_actions import Actions
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules.authored import NON_VENDOR, VENDOR_ROLE
from vultron.measure.action_rules.carry import carry
from vultron.measure.action_rules.expectations import (
    ExpectationResult,
    Outcome,
    check_expectations,
)
from vultron.measure.action_rules.kinds import RuleKind, rule_kind
from vultron.measure.action_rules.model import AuthoredRule, SourcePair
from vultron.measure.action_rules.walk import walk_prefixes


class CoveredRule(BaseModel):
    """A carried-over expectation that the desiderata it names already state.

    Fields:
        rule: The expectation as it stood in the authored table; its
            desiderata are the ones that cover it.

    Refused unless *rule* is a carried-over expectation that names a
    desideratum, and names no path preference, asserted desideratum or
    blind-spot issue.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    rule: AuthoredRule

    @model_validator(mode="after")
    def _a_carried_over_expectation_with_desiderata(self) -> CoveredRule:
        rule = self.rule
        problems = []
        if rule.source is None:
            problems.append("it records no CS_ACTION_RULES pair")
        if not rule.desiderata:
            problems.append("it names no desideratum to be covered by")
        if rule.asserted:
            problems.append(
                "it asserts a desideratum, which no check can show covers it"
            )
        if rule.preference is not None:
            problems.append("it names a path preference")
        if rule.blind_spot is not None:
            problems.append(
                f"it cites the open blind-spot issue #{rule.blind_spot}"
            )
        if rule_kind(rule) is not RuleKind.EXPECTATION:
            problems.append("it is a good practice")
        if problems:
            raise ValueError(
                f"{rule.pattern.label} {rule.action_label} is not a covered"
                f" rule: {'; '.join(problems)}"
            )
        return self

    @property
    def source(self) -> SourcePair:
        """The ``CS_ACTION_RULES`` pair the rule carried over."""
        assert self.rule.source is not None, "refused at construction"
        return self.rule.source

    @property
    def desiderata(self) -> tuple[str, ...]:
        """The desiderata that cover the rule."""
        return self.rule.desiderata


_DEPLOYER = frozenset({CVDRole.DEPLOYER})
_FIX_GATE = frozenset({RM.ACCEPTED, RM.DEFERRED})


def _covered(rule: AuthoredRule) -> CoveredRule:
    return CoveredRule(rule=rule)


@cache
def covered_rules() -> tuple[CoveredRule, ...]:
    """Each carried-over expectation the desiderata already state, in the
    order of its source pair in ``CS_ACTION_RULES`` (#7287)."""
    a = Actions
    return tuple(
        _covered(rule)
        for rule in (
            # R15 ...p.A: publish before an exploit, once attacks are seen
            carry(
                "...p.A",
                a.PUBLISH_VULNERABILITY,
                reason="Defense",
                desiderata=("P≺X",),
            ),
            # ... and publish a mitigation before P or an exploit: its
            # fact, not P (ADR-0228)
            carry(
                "...p.A",
                a.PUBLISH_MITIGATION,
                reason="Defense",
                desiderata=("(F∨M)≺P", "(F∨M)≺X", "(Fpub∨Mpub)≺X"),
            ),
            # R17 Vfd...: the vendor makes its fix ready
            carry(
                "Vfd...",
                a.CREATE_FIX,
                action="cs.fix_is_ready",
                roles=VENDOR_ROLE,
                cs="Vfdpx.",
                rm=_FIX_GATE,
                reason="Defense",
                desiderata=("F≺P", "F≺X", "F≺A", "F_i≺ExOwn"),
            ),
            carry(
                "Vfd...",
                a.CREATE_FIX,
                action="cs.fix_is_ready",
                roles=VENDOR_ROLE,
                cs="VfdP..",
                rm=_FIX_GATE,
                reason="Defense",
                desiderata=("F≺X", "F≺A"),
            ),
            # R18 VFd...: the vendor or a deployer deploys the fix
            carry(
                "VFd...",
                a.DEPLOY_FIX,
                action="cs.fix_is_deployed",
                roles=VENDOR_ROLE,
                cs="VFdpx.",
                rm=_FIX_GATE,
                reason="Defense",
                desiderata=("D≺P", "D≺X", "D≺A"),
            ),
            carry(
                "VFd...",
                a.DEPLOY_FIX,
                action="cs.fix_is_deployed",
                roles=_DEPLOYER,
                cs="VFdpx.",
                rm=_FIX_GATE,
                reason="Defense",
                desiderata=("D≺P", "D≺X", "D≺A"),
            ),
            carry(
                "VFd...",
                a.DEPLOY_FIX,
                action="cs.fix_is_deployed",
                roles=_DEPLOYER,
                cs="VFdP..",
                rm=_FIX_GATE,
                reason="Defense",
                desiderata=("D≺X", "D≺A"),
            ),
            # R21 vfd...: a participant other than the vendor notifies it
            # before anything is public; at vfdP.. the step is forced, and
            # that rule stays in the authored table
            carry(
                "vfd...",
                a.NOTIFY_VENDOR,
                action="cs.vendor_becomes_aware",
                roles=NON_VENDOR,
                cs="vfdpx.",
                reason="Coordination",
                desiderata=("V≺P", "V≺X", "V≺A"),
            ),
        )
    )


def covered_pairs() -> frozenset[tuple[str, Actions]]:
    """The ``CS_ACTION_RULES`` pairs that a covered rule records."""
    return frozenset(
        (c.source.pattern, c.source.action) for c in covered_rules()
    )


#: The outcomes that break a covered rule's claim.
_BREAKS = frozenset({Outcome.FAILED, Outcome.BLIND_SPOT})


def is_covered(
    desiderata: Iterable[str], results: Iterable[ExpectationResult]
) -> bool:
    """Whether *results*, one rule's expectation results, show that the
    *desiderata* it names cover it: its option meets, or moves to a higher
    zone, each of them at one position at least, and the rule fails at no
    position (SHD-05-044).  A position where the check is not made, such as
    a forced step, neither shows nor breaks it."""
    found = tuple(results)
    if any(r.outcome in _BREAKS for r in found):
        return False
    passed = {
        g.desideratum
        for r in found
        if r.outcome is Outcome.MET
        for g in r.goals
        if g.checked and g.passes
    }
    named = set(desiderata)
    return bool(named) and named <= passed


@cache
def covered_results() -> tuple[ExpectationResult, ...]:
    """Each covered rule checked, as the expectation check checks an
    authored expectation, at every valid position of one vendor that its
    pattern matches (SHD-05-041, SHD-05-044)."""
    return check_expectations(
        (c.rule for c in covered_rules()), walk_prefixes()
    )


__all__ = [
    "CoveredRule",
    "covered_pairs",
    "covered_results",
    "covered_rules",
    "is_covered",
]
