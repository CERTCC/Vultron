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


"""The terms-goal rules on the page, each judged on its terms mark
(SHD-06-009; ADR-0230).

:func:`rule_comparisons` checks each terms-goal rule at each vendor's
position in a standing (:func:`~vultron.measure.action_rules.check_case`):
on the terms mark of the decision it names made from the point, read from
the whole case's dates (:func:`terms_at`).  A standing at a picked point
gives that point's positions, so the rules follow the pick.  The mark does
not depend on the vendor, but like every EM option the rule bears on each
vendor, so it gets one row per vendor.  :func:`action_rule_rows` lays the
results out as two tables:

* the judged rules: each agreement, rule disagreement and misplaced rule; a
  rule disagreement and a misplaced rule are flagged (SHD-06-009);
* the rules with no mark: each unscored rule, with why it has no mark, and
  each undecided rule, shown as undecided (SHD-06-008).

Every other authored rule is a good practice, listed with each participant's
next actions, or an expectation, checked on the expectations page
(ADR-0235).  Nothing here drops an option or changes a rule (SHD-05-013).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from pydantic import BaseModel, ConfigDict

from vultron.measure.action_rules import (
    FLAGGED,
    TERMS_UNDECIDED,
    AuthoredRule,
    PointComparison,
    ResultKind,
    RuleNumbers,
    RuleResult,
    TermsReading,
    authored_rules,
    check_case,
    rule_label,
)
from vultron.measure.standing import StandingRecord
from vultron.shadow.dashboard.view.labels import Row, actor_label

#: Each result as the page marks it: a rule disagreement and a misplaced
#: rule are flagged (SHD-06-009).
RESULT_FLAGS: Mapping[ResultKind, str] = {
    ResultKind.AGREEMENT: "✅ agreement",
    ResultKind.RULE_DISAGREEMENT: "⚠️ rule disagreement",
    ResultKind.MISPLACED_RULE: "⚠️ misplaced rule",
    ResultKind.UNSCORED_RULE: "➖ unscored rule",
}

#: How the page marks a rule undecided at a position (SHD-06-008).
UNDECIDED_FLAG = "❔ undecided"

#: The caption above the terms-goal rules.
ACTION_RULES_NOTE = (
    "Each authored action rule that names the terms goal and matches a"
    " vendor's position at this point, judged on the terms mark of the"
    " decision it names made from this point. A rule disagreement means the"
    " terms check marks that decision bad; a misplaced rule names an option"
    " its roles cannot make here. Neither the rule nor the mark is ground"
    " truth, so the analyst judges which is wrong."
)

#: What the page says when no rule lacks a mark.
NO_UNNUMBERED_RULE = "None: every matching terms-goal rule has a mark."

#: What the page says when no terms-goal rule is judged.
NO_CHECKED_RULE = "No matching terms-goal rule is judged on a mark here."


class RuleRows(BaseModel):
    """The terms-goal rules as the page lays them out.

    Fields:
        checked: One row for each agreement, rule disagreement and misplaced
            rule, in vendor order, then rule order.
        unnumbered: One row for each unscored rule, then each undecided
            rule, in vendor order.
        flagged: How many rows of *checked* are flagged.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    checked: tuple[Row, ...] = ()
    unnumbered: tuple[Row, ...] = ()
    flagged: int = 0


def rule_comparisons(
    standing: StandingRecord,
    rules: Sequence[AuthoredRule] | None = None,
    terms: TermsReading | None = None,
) -> tuple[PointComparison, ...]:
    """Each terms-goal rule of *rules*, by default the authored table,
    judged at each vendor's position in *standing* on *terms*
    (SHD-06-009)."""
    table = authored_rules() if rules is None else rules
    return check_case(standing, table, terms)


def terms_at(case: StandingRecord, after: int) -> TermsReading | None:
    """The terms marks of *case*, the whole case's standing, read at the
    point just after the entry *after*; ``None`` for a record with a gap,
    which holds no path preferences."""
    if case.path_preferences is None:
        return None
    return TermsReading(counts=case.path_preferences.case, after=after)


def _rule_name(rule: AuthoredRule, number: RuleNumbers) -> str:
    """A rule by its place in the numbered table, as the docs number it.

    Raises:
        ValueError: *rule* is not one of the table's rules.
    """
    return rule_label(number(rule))


def _note(result: RuleResult) -> str:
    notes = []
    mark = result.terms_mark
    if mark is not None and result.reason is None:
        notes.append(f"terms mark {mark.mark} ({mark.rule})")
    if result.proposal is not None:
        notes.append(f"for proposal {result.proposal}")
    if result.reason is not None:
        notes.append(result.reason)
    return "; ".join(notes)


def _checked_row(
    result: RuleResult,
    names: Mapping[str, str],
    number: RuleNumbers,
) -> Row:
    rule = result.rule
    return {
        "Vendor": actor_label(result.vendor, names),
        "Result": RESULT_FLAGS[result.kind],
        "Rule": _rule_name(rule, number),
        "Roles": rule.roles_label,
        "Action": rule.action_label,
        "Option": result.option or "",
        "Who": (
            actor_label(result.participant, names)
            if result.participant is not None
            else ""
        ),
        "Note": _note(result),
    }


def _unnumbered_row(
    vendor: str,
    flag: str,
    rule: AuthoredRule,
    why: str,
    names: Mapping[str, str],
    number: RuleNumbers,
) -> Row:
    return {
        "Vendor": actor_label(vendor, names),
        "Result": flag,
        "Rule": _rule_name(rule, number),
        "Roles": rule.roles_label,
        "Action": rule.action_label,
        "Why no mark": why,
    }


def action_rule_rows(
    comparisons: Sequence[PointComparison],
    names: Mapping[str, str],
    rules: Sequence[AuthoredRule] | None = None,
) -> RuleRows:
    """The rows of *comparisons*: the judged results, then the rules with
    no mark (SHD-06-008, SHD-06-009).

    *rules* numbers each rule by its place, as the docs do; by default the
    authored table.  They are the rules *comparisons* compared.
    """
    numbers = RuleNumbers(authored_rules() if rules is None else rules)
    checked: list[Row] = []
    unnumbered: list[Row] = []
    flagged = 0
    for comparison in comparisons:
        vendor = comparison.position.vendor
        for result in comparison.results:
            if result.kind is ResultKind.UNSCORED_RULE:
                assert result.reason is not None
                unnumbered.append(
                    _unnumbered_row(
                        vendor,
                        RESULT_FLAGS[result.kind],
                        result.rule,
                        result.reason,
                        names,
                        numbers,
                    )
                )
                continue
            flagged += result.kind in FLAGGED
            checked.append(_checked_row(result, names, numbers))
        unnumbered.extend(
            _unnumbered_row(
                vendor,
                UNDECIDED_FLAG,
                rule,
                TERMS_UNDECIDED,
                names,
                numbers,
            )
            for rule in comparison.undecided
        )
    return RuleRows(
        checked=tuple(checked),
        unnumbered=tuple(unnumbered),
        flagged=flagged,
    )


def flagged_note(rows: RuleRows) -> str | None:
    """The warning above the rules when any is flagged; ``None`` when none
    is."""
    if not rows.flagged:
        return None
    noun = "result" if rows.flagged == 1 else "results"
    return (
        f"{rows.flagged} flagged {noun}: a rule disagreement or a misplaced"
        " rule marks a wrong rule or a decision its terms mark calls bad."
    )


__all__ = [
    "ACTION_RULES_NOTE",
    "NO_CHECKED_RULE",
    "NO_UNNUMBERED_RULE",
    "RESULT_FLAGS",
    "UNDECIDED_FLAG",
    "RuleRows",
    "action_rule_rows",
    "flagged_note",
    "rule_comparisons",
    "terms_at",
]
