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
"""Each authored rule's number: its place in the table, from 1, as the docs
and the pages give it (ADR-0216)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from vultron.measure.action_rules.model import AuthoredRule


def rule_number(rule: AuthoredRule, rules: Sequence[AuthoredRule]) -> int:
    """*rule*'s place in *rules*, from 1: the number the docs and the page
    give it.

    Raises:
        ValueError: *rule* is not one of *rules*.
    """
    return list(rules).index(rule) + 1


class RuleNumbers:
    """Each rule's place in one table, from 1, numbered once.

    :func:`rule_number` scans the table and compares whole rules, which a
    pass over every point repeats thousands of times.  This looks a rule up
    by identity instead: give it the rule objects the table holds, as a
    comparison's results do.  Two equal rules in the table keep their own
    numbers.
    """

    def __init__(self, rules: Sequence[AuthoredRule]) -> None:
        # The table is held so that no number's id is reused.
        self._rules = tuple(rules)
        self._numbers = {
            id(rule): number
            for number, rule in enumerate(self._rules, start=1)
        }

    def __call__(self, rule: AuthoredRule) -> int:
        """*rule*'s number.

        Raises:
            ValueError: *rule* is not one of the table's rule objects.
        """
        number = self._numbers.get(id(rule))
        if number is None:
            raise ValueError(
                "the rule is not one of the numbered table's rules"
            )
        return number


def rule_label(number: int) -> str:
    """A rule by its number: ``Rule 12``."""
    return f"Rule {number}"


__all__ = ["RuleNumbers", "rule_label", "rule_number"]
