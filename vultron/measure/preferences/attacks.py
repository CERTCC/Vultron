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
"""Attacks observed after a report closure, and after every deployer of
the case had deployed: two hindsight indicators, not desiderata (ADR-0229).

An attack succeeds only on a system without the fix, so either shows a
vulnerable system somewhere, and neither is a fault of the closer.  Both
read the history; the deployers come from the states the same walk reached,
since the history records no roles (:func:`case_deployers`).
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, computed_field, model_validator

from vultron.core.states.cs_invariants import CSEvent
from vultron.enums.roles import CVDRole
from vultron.measure.history import (
    CaseEvent,
    CaseEventHistory,
    EventKind,
    ReachedState,
)
from vultron.primitives import NonEmptyString


class AttackTiming(StrEnum):
    """Where the first observed attacks fall against one point of a case.

    The first observation of attacks is the first status that reports them,
    or the case's ``A`` if that is earlier.  Only the first is recorded, so
    an attack observed again later is not seen.
    """

    #: No attacks were observed.
    NO_ATTACK = "no_attack"
    #: Attacks were first observed in an earlier entry or the same one.
    BEFORE = "before"
    #: Attacks were first observed in a later entry.
    AFTER = "after"


class AttacksAfterClose(BaseModel):
    """Whether attacks were observed after one participant's report closure.

    A hindsight indicator, not a desideratum (ADR-0229): an attack succeeds
    only on a system without the fix, so attacks after the close show that
    deployment was not complete somewhere then, inside the case or outside
    it.  They are no fault of the closer.

    Fields:
        close: The participant's report-closed event.
        attack: Where the case's first observed attacks fall against it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    close: CaseEvent
    attack: AttackTiming

    @model_validator(mode="after")
    def _a_report_closure(self) -> AttacksAfterClose:
        if self.close.kind is not EventKind.REPORT_CLOSED:
            raise ValueError("the close is not a report closure")
        return self

    @computed_field
    @property
    def observed_after(self) -> bool:
        """Whether attacks were observed after the close."""
        return self.attack is AttackTiming.AFTER


class DeploymentUndefined(StrEnum):
    """Why a case has no moment at which every deployer had deployed."""

    #: The case has no deployer, so no deployment can be complete.  It is
    #: not read as every deployer having deployed.
    NO_DEPLOYER = "no_deployer"
    #: Some deployer of the case has no fix-deployed event.
    NOT_ALL_DEPLOYED = "not_all_deployed"


class AttacksAfterDeployment(BaseModel):
    """Whether attacks were observed after every deployer of the case had
    deployed.

    A hindsight indicator, not a desideratum (ADR-0229): attacks after that
    point are direct evidence of vulnerable systems outside the case, since
    the case's own deployers all had the fix.  They can inform which large
    deployers a case brings in before publication.

    Fields:
        deployers: Every deployer of the case, in the order the ledger
            first records each.
        not_deployed: The deployers with no fix-deployed event.
        all_deployed: The last deployer's first fix-deployed event: when
            every deployer had deployed.  Set exactly when :attr:`undefined`
            is ``None``.
        attack: Where the case's first observed attacks fall against
            :attr:`all_deployed`; set exactly when it is.
        undefined: Why there is no such moment; ``None`` exactly when there
            is one.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    deployers: tuple[NonEmptyString, ...] = ()
    not_deployed: tuple[NonEmptyString, ...] = ()
    all_deployed: CaseEvent | None = None
    attack: AttackTiming | None = None
    undefined: DeploymentUndefined | None = None

    @model_validator(mode="after")
    def _a_moment_or_why_not(self) -> AttacksAfterDeployment:
        """Each reason, or the moment, holds exactly what it implies."""
        problems: list[str] = []
        expected = (
            DeploymentUndefined.NO_DEPLOYER
            if not self.deployers
            else DeploymentUndefined.NOT_ALL_DEPLOYED
            if self.not_deployed
            else None
        )
        if self.undefined is not expected:
            problems.append(
                f"a reading with {len(self.deployers)} deployers, "
                f"{len(self.not_deployed)} not deployed, is "
                f"{expected or 'defined'}, not {self.undefined or 'defined'}"
            )
        if not set(self.not_deployed) <= set(self.deployers):
            problems.append("a deployer not deployed is not a deployer")
        for name, listed in (
            ("deployer", self.deployers),
            ("deployer not deployed", self.not_deployed),
        ):
            if len(set(listed)) != len(listed):
                problems.append(f"a {name} is listed twice")
        if (
            self.all_deployed is not None
            and self.all_deployed.participant not in self.deployers
        ):
            problems.append("the moment is not a deployer's deployment")
        defined = self.undefined is None
        if defined != (self.all_deployed is not None):
            problems.append(
                "the moment every deployer had deployed is set exactly"
                " when the reading is defined"
            )
        if defined != (self.attack is not None):
            problems.append(
                "the attack timing is set exactly when the reading is defined"
            )
        if (
            self.all_deployed is not None
            and self.all_deployed.kind is not CSEvent.D
        ):
            problems.append("the moment is not a fix-deployed event")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @computed_field
    @property
    def observed_after(self) -> bool | None:
        """Whether attacks were observed after every deployer had deployed;
        ``None`` when :attr:`undefined` says why there is no such moment."""
        if self.attack is None:
            return None
        return self.attack is AttackTiming.AFTER


def first_events(
    history: CaseEventHistory, kind: CSEvent | EventKind
) -> dict[str, CaseEvent]:
    """Each participant's first event of *kind*, in the order the history
    first names each."""
    firsts: dict[str, CaseEvent] = {}
    for event in history.of_kind(kind):
        if event.participant is not None:
            firsts.setdefault(event.participant, event)
    return firsts


def first_attack(history: CaseEventHistory) -> int | None:
    """The log index of the entry that first observed attacks, or ``None``
    when none did.

    The earlier of the first status reporting ``A`` and the case's ``A``
    event: the event is stamped when the CASE_MANAGER adopts it, which can
    follow a participant's report (CEH-03-012).
    """
    seen = [e.log_index for e in history.of_kind(CSEvent.A)]
    seen.extend(
        r.log_index for r in history.signal_reports if r.signal is CSEvent.A
    )
    return min(seen, default=None)


def _attack_timing(attack: int | None, point: CaseEvent) -> AttackTiming:
    """Where the first observed attacks, at log index *attack*, fall against
    *point*.  Attacks in *point*'s own entry are not after it: the entry
    does not order them."""
    if attack is None:
        return AttackTiming.NO_ATTACK
    if attack > point.log_index:
        return AttackTiming.AFTER
    return AttackTiming.BEFORE


def _deployers(
    reached: ReachedState, deployed: dict[str, CaseEvent]
) -> list[str]:
    """The deployers, given each participant's first fix-deployed event."""
    holders = [
        p.participant
        for p in reached.participants
        if p.participant in deployed
        or (p.joined and CVDRole.DEPLOYER.name in p.roles)
    ]
    # A participant that deployed is a deployer even when *reached* does not
    # list it; it follows those that *reached* orders, in history order.
    return holders + [d for d in deployed if d not in holders]


def case_deployers(
    history: CaseEventHistory, reached: ReachedState
) -> list[str]:
    """Every deployer of the case: in the order *reached* lists each, which
    is the order the ledger first records each, then any deployer *reached*
    omits, in history order.  A *reached* from the same walk omits none.

    A deployer is a participant that has joined and holds the Deployer role,
    or that has a fix-deployed event: the history emits that event only for
    a deployer, or for a participant whose records name no role
    (CEH-04-004).  An invitee that has not joined is outside the case.
    """
    return _deployers(reached, first_events(history, CSEvent.D))


def attacks_after_deployment(
    history: CaseEventHistory, reached: ReachedState, attack: int | None
) -> AttacksAfterDeployment:
    """Whether attacks were observed after every deployer had deployed."""
    deployed = first_events(history, CSEvent.D)
    deployers = tuple(_deployers(reached, deployed))
    if not deployers:
        return AttacksAfterDeployment(
            undefined=DeploymentUndefined.NO_DEPLOYER
        )
    not_deployed = tuple(d for d in deployers if d not in deployed)
    if not_deployed:
        return AttacksAfterDeployment(
            deployers=deployers,
            not_deployed=not_deployed,
            undefined=DeploymentUndefined.NOT_ALL_DEPLOYED,
        )
    last = max((deployed[d] for d in deployers), key=lambda e: e.log_index)
    return AttacksAfterDeployment(
        deployers=deployers,
        all_deployed=last,
        attack=_attack_timing(attack, last),
    )


def attacks_after_close(
    report_closed: CaseEvent | None, attack: int | None
) -> AttacksAfterClose | None:
    """Whether attacks, first observed at log index *attack*, came after one
    participant's report closure *report_closed*; ``None`` when its report
    never closed."""
    if report_closed is None:
        return None
    return AttacksAfterClose(
        close=report_closed, attack=_attack_timing(attack, report_closed)
    )
