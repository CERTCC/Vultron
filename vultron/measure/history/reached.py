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
"""The states a case's ledger has reached at its last entry.

The derivation compares each entry's state with the state already reached
(CEH-04-001), so when the walk ends it holds what each dimension has reached.
:class:`ReachedState` keeps that, for a measure that reads where a case
stands rather than how it got there, and the walk can keep it after each
entry, for a reader that asks which states an entry changed.

It is the walk's own record, not a second reading of the ledger: a state an
entry names behind the one reached is excluded here as it is from the events
(CEH-04-015).  It also holds what the events cannot show: an inert
participant's report management, which yields no event until it joins
(CEH-04-010), and the embargo register entries still proposed, from which the
case's EM state is derived (ADR-0122).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    model_validator,
)

from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import (
    EmbargoRegisterStatus,
    derive_em,
)
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.primitives import NonEmptyString

#: Serialize a state enum by its member name: the ``CS`` and ``CS_pxa``
#: values are tuples, which say nothing to a reader.
BY_NAME = PlainSerializer(lambda state: state.name, return_type=str)

#: A public state, serialized by its ``pxa`` notation.
PxaName = Annotated[CS_pxa, BY_NAME]


class ReachedParticipant(BaseModel):
    """What one participant has reached at an entry of the ledger.

    Fields:
        participant: The participant's actor.
        rm: Its report-management state.  An inert participant's state is
            the one its records name, though it is no case event yet
            (CEH-04-010).
        vf: Its vendor fix path, read only while it holds the Vendor role
            or no role at all, as its vendor-awareness and fix-readiness
            events are (CEH-04-003).
        d: Its fix deployment, read only while it holds the Deployer role
            or no role at all, as its fix-deployed event is (CEH-04-004).
        roles: Its case roles, upper-cased and sorted: those the latest
            participant record stating them names, or, when none does, every
            role its records name.
        joined: ``False`` while the participant is an inert invitee that has
            not accepted its invitation.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    participant: NonEmptyString
    rm: RM = RM.START
    vf: CS_vf = CS_vf.vf
    d: CS_d = CS_d.d
    roles: tuple[NonEmptyString, ...] = ()
    joined: bool = True

    @model_validator(mode="after")
    def _roles_are_sorted_once(self) -> ReachedParticipant:
        if list(self.roles) != sorted(set(self.roles)):
            raise ValueError("roles must be sorted and listed once each")
        return self


class ParticipantRoles(BaseModel):
    """A participant's case roles and joined flag from one entry on.

    The history keeps one each time either changes (CEH-04-028), so a
    measure can read who held which role at a decision, as the terms check
    reads who may make an extension quorum-agreed (CEH-09-025).

    Fields:
        participant: The participant's actor.
        log_index: The entry after which it holds these roles.
        roles: Its case roles, as :attr:`ReachedParticipant.roles` gives
            them.
        joined: ``False`` while it is an inert invitee that has not
            accepted its invitation.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    participant: NonEmptyString
    log_index: int = Field(ge=0)
    roles: tuple[NonEmptyString, ...] = ()
    joined: bool = True


def roles_at(
    records: Iterable[ParticipantRoles], log_index: int
) -> dict[str, ParticipantRoles]:
    """Each participant's roles record in force after the entry *log_index*
    (CEH-04-028), in the order *records* first names each participant."""
    held: dict[str, ParticipantRoles] = {}
    for record in records:
        if record.log_index <= log_index:
            held[record.participant] = record
    return held


#: The roles of a participant whose only role is CASE_MANAGER: it relays
#: and records the case, and acts as no party to it.
_MANAGER_ONLY = frozenset({CVDRole.CASE_MANAGER.name})


def holds_deployer_role(roles: Iterable[str]) -> bool:
    """Whether *roles* hold the Deployer role.

    A vendor that holds it also deploys, so its own deployment is one of
    its completion events (ADR-0229).  A participant with no role at all,
    whose deployment the history also reads (CEH-04-004), is no vendor.
    """
    return CVDRole.DEPLOYER.name in frozenset(roles)


def is_owner_or_relay(roles: Iterable[str]) -> bool:
    """Whether *roles* are the Case Owner's, who decides for the case, or a
    CASE_MANAGER-only participant's, who relays: neither is counted in a
    quorum (CEH-09-025) nor judged on its close (CEH-11-005)."""
    held = frozenset(roles)
    return CVDRole.CASE_OWNER.name in held or held == _MANAGER_ONLY


class ReachedState(BaseModel):
    """The states a case's ledger has reached at one of its entries: its last
    one from :func:`~vultron.measure.history.derive_case`, or each one in
    turn from :func:`~vultron.measure.history.derive_case_steps`.

    Fields:
        participants: Every participant the ledger records, in the order
            the walk first met each.
        pxa: The case's public state, as the CASE_MANAGER adopted it
            (CEH-03-012).
        embargo_register: Each embargo register entry the ledger names, by embargo
            id, with the status the ledger's steps leave it in.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    participants: list[ReachedParticipant] = Field(default_factory=list)
    pxa: PxaName = CS_pxa.pxa
    embargo_register: dict[str, EmbargoRegisterStatus] = Field(
        default_factory=dict
    )

    @model_validator(mode="after")
    def _one_record_per_participant(self) -> ReachedState:
        names = [p.participant for p in self.participants]
        if len(set(names)) != len(names):
            raise ValueError("a participant is listed more than once")
        return self

    def em(self) -> EM:
        """The case's EM state, derived from :attr:`embargo_register` (ADR-0122).

        Raises:
            VultronInvalidStateTransitionError: the register breaks one of its
                invariants, so no EM state applies (:func:`derive_em`).
        """
        return derive_em(self.embargo_register.values())

    def for_participant(self, participant: str) -> ReachedParticipant | None:
        """What *participant* has reached, or ``None`` when it is unknown."""
        for reached in self.participants:
            if reached.participant == participant:
                return reached
        return None
