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

"""What scoring a vendor's scope yields (ADR-0182, ADR-0200, ADR-0234).

Every desideratum of a vendor's scope, the twelve original ones included,
is scored on the vendor's one-vendor walk from where the case stands.  A
:class:`TermScore` is one desideratum for its vendor, with the chance it is
met from where the case stands; a :class:`WalkScore` is the terms one walk
scores, with the best and worst they can still reach together; a
:class:`ScopeScore` is a vendor's two walks, its end part and its embargo
part (ADR-0200).  A vendor the joint model cannot walk from is an
:class:`UnscoredScope`, with its reason.

A :class:`VendorScore` is one vendor's case-state sequence and its
:class:`ScopeScore`, the unit a case-level summary reads (#6069): its end
part and its embargo part, each a :class:`PartScore`, and their total.
"""

from __future__ import annotations

from collections.abc import Iterable
from fractions import Fraction

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    model_validator,
)

from vultron.measure.baselines import ChanceReading, Theme, conditional_value
from vultron.measure.sequences import CaseStatePrefix
from vultron.primitives import NonEmptyString


class TermScore(BaseModel):
    """One desideratum for its vendors, scored from where the case stands.

    Fields:
        notation: The desideratum as the catalog of
            ``what_makes_a_case_go_well.md`` writes it.
        theme: The protection it puts before an exposure.
        vendors: The vendors its vendor numbers stand for, vendor 1 first;
            empty when it names only the case's events.
        weight: What meeting it adds to the score, ``1 - f_d`` for its
            baseline ``f_d`` (ADR-0182).
        met: The walk's expected outcome for it, from where the case
            stands, a scope never entered counting as met
            (:func:`~vultron.measure.baselines.expected_outcome`): 1 once
            the record meets it or leaves its scope for good, 0 once the
            record fails it.
        entered: The chance, from where the case stands, that the walk
            enters its scope: 1 for a desideratum with no scope, 0 once no
            end the walk can reach enters it.
        settled: What the record has already decided: ``True`` once it
            meets the desideratum's ordering, ``False`` once it breaks it,
            ``None`` while it has decided neither
            (:class:`~vultron.measure.baselines.ChanceReading`).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    notation: NonEmptyString
    theme: Theme
    vendors: tuple[NonEmptyString, ...] = ()
    weight: Fraction
    met: Fraction
    entered: Fraction
    settled: bool | None

    @model_validator(mode="after")
    def _is_a_weighted_chance(self) -> TermScore:
        problems: list[str] = []
        if not 0 <= self.weight <= 1:
            problems.append(f"weight {self.weight} is not in [0, 1]")
        if not 0 <= self.met <= 1:
            problems.append(f"probability {self.met} is not in [0, 1]")
        if not 0 <= self.entered <= 1:
            problems.append(
                f"chance of entering the scope {self.entered} is not in [0, 1]"
            )
        elif self.met < 1 - self.entered:
            problems.append(
                f"probability {self.met} is less than the chance"
                f" {1 - self.entered} that the scope is never entered,"
                " which counts as met"
            )
        if self.settled is True and self.met != 1:
            problems.append(
                f"probability {self.met} is not 1, though the record meets it"
            )
        if self.settled is False and self.met != 1 - self.entered:
            problems.append(
                f"probability {self.met} is not {1 - self.entered}, the chance"
                " the scope is never entered, though the record breaks it"
            )
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @property
    def reading(self) -> ChanceReading:
        """The walk's reading the term was scored from.

        Its conditional value is the chance the desideratum is met among
        the ends that enter its scope, ``None`` when none does: the expected
        outcome :attr:`met` with the never-entered share taken out
        (:func:`~vultron.measure.baselines.conditional_value`).
        """
        return ChanceReading(
            value=conditional_value(self.entered, self.met),
            entered=self.entered,
            outcome=self.met,
            settled=self.settled,
        )

    @computed_field
    @property
    def expected(self) -> Fraction:
        """What the term is expected to add, if the case goes on by chance."""
        return self.weight * self.met


def _sum(values: Iterable[Fraction]) -> Fraction:
    return sum(values, Fraction(0))


class WalkScore(BaseModel):
    """The terms one walk scores, from one joint state (ADR-0182).

    The best and worst are what the terms can still reach together, at one
    end of the walk, so they can be closer together than the terms' own
    extremes added up.

    Fields:
        terms: The terms, in catalog order.
        best: The highest sum of the terms' weights met at one reachable
            end.
        worst: The lowest such sum.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    terms: tuple[TermScore, ...] = Field(min_length=1)
    best: Fraction
    worst: Fraction

    @model_validator(mode="after")
    def _ends_bound_the_expectation(self) -> WalkScore:
        """Refuse a best or worst no end could have, or out of order."""
        problems: list[str] = []
        reachable = _sum(t.weight for t in self.terms if t.met > 0)
        certain = _sum(t.weight for t in self.terms if t.met == 1)
        if not self.worst <= self.expected <= self.best:
            problems.append(
                f"the expected score {self.expected} is not between the"
                f" worst {self.worst} and the best {self.best}"
            )
        if self.best > reachable:
            problems.append(
                f"the best {self.best} is more than the terms that can still"
                f" be met add up to, {reachable}"
            )
        if self.worst < certain:
            problems.append(
                f"the worst {self.worst} is less than the terms already met"
                f" add up to, {certain}"
            )
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @computed_field
    @property
    def expected(self) -> Fraction:
        """The score expected if the case went on by chance from here."""
        return _sum(t.expected for t in self.terms)


class ScopeScore(BaseModel):
    """A vendor's scope, in its two parts (ADR-0200).

    Each part is one walk of the one-vendor model from where the vendor
    stands, so each part's best and worst are exact.

    Fields:
        end: The desiderata of every theme but Embargo.
        embargo: The desiderata of the Embargo theme, ``F_i ≺ Ex_own``
            included.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    end: WalkScore
    embargo: WalkScore


class UnscoredScope(BaseModel):
    """A scope with no score, because the walk cannot go on from the case.

    Fields:
        reason: Why: the joint state the case stands in breaks a rule of the
            joint model, named.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    reason: NonEmptyString


class PartScore(BaseModel):
    """An expected, best and worst score, added up from scored parts.

    Fields:
        expected: The score expected if the case went on by chance.
        best: The highest score reachable, or, added from parts scored on
            different walks, a bound on it.
        worst: The lowest such score, or a bound on it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    expected: Fraction
    best: Fraction
    worst: Fraction

    @model_validator(mode="after")
    def _ends_bound_the_expectation(self) -> PartScore:
        if not self.worst <= self.expected <= self.best:
            raise ValueError(
                f"the expected score {self.expected} is not between the"
                f" worst {self.worst} and the best {self.best}"
            )
        return self

    @classmethod
    def of(cls, parts: Iterable[WalkScore | PartScore]) -> PartScore:
        """*parts*' expected, best and worst scores, each added up."""
        listed = list(parts)
        return cls(
            expected=_sum(p.expected for p in listed),
            best=_sum(p.best for p in listed),
            worst=_sum(p.worst for p in listed),
        )


class VendorScore(BaseModel):
    """One vendor, scored on every desideratum in its scope (ADR-0200).

    Its score has two parts (ADR-0200).  The end part adds up every
    desideratum of every theme but Embargo, the twelve original ones
    included; the embargo part is the Embargo theme's desiderata,
    ``F_i ≺ Ex_own`` included.  Every desideratum takes chance from the
    one-vendor model (ADR-0234), and each part is one walk of it, so each
    part's best and worst are exact.  The total adds up both parts: its best
    and worst bound what the vendor can still reach, because the two walks
    share the vendor's events and the case's.

    Fields:
        participant: The vendor the sequence belongs to.
        sequence: Its case-state sequence so far, a valid case-state history
            prefix (CSB-17-005); the walk's state is read from it.
        scope: Its scope scored on its one-vendor walk, or why the walk
            cannot go on from the case.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    participant: NonEmptyString
    sequence: CaseStatePrefix
    scope: ScopeScore | UnscoredScope

    @computed_field
    @property
    def end(self) -> PartScore | None:
        """The end part: every theme but Embargo; ``None`` with the scope
        unscored."""
        if isinstance(self.scope, UnscoredScope):
            return None
        return PartScore.of((self.scope.end,))

    @computed_field
    @property
    def embargo(self) -> PartScore | None:
        """The embargo part; ``None`` with the scope unscored."""
        if isinstance(self.scope, UnscoredScope):
            return None
        return PartScore.of((self.scope.embargo,))

    @computed_field
    @property
    def total(self) -> PartScore | None:
        """Both parts added up; ``None`` with the scope unscored."""
        if self.end is None or self.embargo is None:
            return None
        return PartScore.of((self.end, self.embargo))
