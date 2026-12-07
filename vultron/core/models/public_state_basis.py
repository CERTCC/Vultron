#!/usr/bin/env python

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

"""The basis a case status states for a public-state flag it raises.

A ``CaseStatus`` that raises public awareness (P), a public exploit (X) or
observed attacks (A) may say why, one :class:`PublicStateBasis` per raised
flag (ADR-0226, SDO-03-011).  For P and X the basis says who made the
information public (:class:`MadePublicBy`); A is observed, not published, so
its basis carries evidence only.  Each basis may carry a human ``summary``
and evidence in the case's reference format (:class:`CaseReference`).

The measures read only the structured values; the ``summary`` is for people,
as a termination's ``summary`` is (EMB-13-004).  A raised flag with no basis
reads as made public by an unknown party (:func:`basis_for`), so a peer that
sends none is not refused.
"""

from collections.abc import Sequence
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from vultron.core.models.base import (
    PropertyValueKind,
    ValidatedAssignmentMixin,
    vultron_property,
)
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.embargo_termination import (
    ThreatSignal,
    threat_signals_of,
)
from vultron.core.states.cs import CS_pxa
from vultron.primitives import NonEmptyString, NormalisedActorId, same_actor_id


class MadePublicBy(StrEnum):
    """Who made the information behind a P or X public (SDO-03-012)."""

    #: The status's sender made it public.
    SENDER = "SENDER"
    #: Another participant of the case, which the basis names.
    PARTICIPANT = "PARTICIPANT"
    #: Someone outside the case.
    OUTSIDE = "OUTSIDE"
    #: Not known.  A raised P or X with no basis reads as this (RSH-09-015).
    UNKNOWN = "UNKNOWN"


#: The signals whose basis states who made them public: attacks are
#: observed, not published, so A has no "who" (SDO-03-013).
SIGNALS_MADE_PUBLIC: frozenset[ThreatSignal] = frozenset(
    {ThreatSignal.P, ThreatSignal.X}
)


class PublicStateBasis(ValidatedAssignmentMixin, BaseModel):
    """Why a status raises one of P, X or A (SDO-03-011 to SDO-03-013).

    ``made_public_by`` is required for P and X and absent for A.
    ``participant`` names, by actor id, the participant that made it public,
    and only a ``PARTICIPANT`` basis names one.  ``summary`` is a human
    account the protocol does not read; ``evidence`` holds the sender's
    evidence links as case references.  A value: it has no id of its own.
    """

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
        frozen=True,
    )

    signal: ThreatSignal = Field(
        json_schema_extra=vultron_property(
            (
                "The public-state flag (P, X or A) a case status raises that "
                "a public-state basis explains"
            ),
            PropertyValueKind.PLAIN,
        ),
    )
    made_public_by: MadePublicBy | None = Field(
        default=None,
        json_schema_extra=vultron_property(
            (
                "Who made a vulnerability or its exploit public: SENDER, "
                "PARTICIPANT, OUTSIDE or UNKNOWN"
            ),
            PropertyValueKind.PLAIN,
        ),
    )
    participant: NormalisedActorId | None = Field(
        default=None,
        json_schema_extra=vultron_property(
            (
                "The actor id of the case participant a public-state basis "
                "names as having made the information public"
            ),
            PropertyValueKind.IRI,
        ),
    )
    #: A human account of the basis; the protocol does not read it.
    summary: NonEmptyString | None = None
    evidence: list[CaseReference] = Field(
        default_factory=list,
        json_schema_extra=vultron_property(
            (
                "The evidence for a public-state basis, as case references "
                "in the CVE reference format"
            ),
            PropertyValueKind.SET,
            items=PropertyValueKind.IRI,
        ),
    )

    @model_validator(mode="after")
    def _who_fits_the_signal(self) -> PublicStateBasis:
        """Refuse a "who" that does not fit the signal, naming every fault.

        P and X state who made them public; A states no one.  A participant
        is named exactly when ``made_public_by`` is ``PARTICIPANT``
        (EH-07-001).
        """
        faults: list[str] = []
        if self.signal in SIGNALS_MADE_PUBLIC:
            if self.made_public_by is None:
                faults.append(
                    f"a basis for {self.signal} must state who made it"
                    " public (madePublicBy)"
                )
        elif self.made_public_by is not None:
            faults.append(
                f"a basis for {self.signal} states no madePublicBy: attacks"
                " are observed, not published"
            )
        names_one = self.made_public_by is MadePublicBy.PARTICIPANT
        if names_one and self.participant is None:
            faults.append(
                "a PARTICIPANT basis must name the participant by actor id"
            )
        if not names_one and self.participant is not None:
            faults.append(
                "only a PARTICIPANT basis names a participant; this one is"
                f" {self.made_public_by or 'for ' + self.signal}"
            )
        if faults:
            raise ValueError("; ".join(faults))
        return self

    @classmethod
    def unknown(cls, signal: ThreatSignal) -> PublicStateBasis:
        """The basis a raised *signal* with none stated reads as (RSH-09-015)."""
        return cls(
            signal=signal,
            made_public_by=(
                MadePublicBy.UNKNOWN if signal in SIGNALS_MADE_PUBLIC else None
            ),
        )

    def naming_sender(self, sender_id: str) -> PublicStateBasis:
        """This basis with a ``SENDER`` "who" written as *sender_id*.

        The CASE_MANAGER carries a received basis onto the case status it
        adopts, where it, not the reporter, is the sender, so "the sender"
        becomes the reporter named by actor id (RSH-09-016).  Any other basis
        is returned unchanged.

        Raises:
            pydantic.ValidationError: *sender_id* is not a normalised actor id.
        """
        if self.made_public_by is not MadePublicBy.SENDER:
            return self
        # Built, not ``model_copy``-ed, so *sender_id* is validated as a
        # normalised actor id like any named participant (OID-01-006).
        return type(self)(
            signal=self.signal,
            made_public_by=MadePublicBy.PARTICIPANT,
            participant=sender_id,
            summary=self.summary,
            evidence=self.evidence,
        )


def public_state_basis_violations(
    bases: Sequence[PublicStateBasis],
    pxa: CS_pxa,
    sender_id: str | None,
) -> list[str]:
    """Why *bases* cannot be stated by a status at *pxa* from *sender_id*.

    A status states at most one basis per flag, only for a flag it raises,
    and a ``PARTICIPANT`` basis never names the sender (SDO-03-011,
    SDO-03-012).  With no *sender_id* known the last rule is not checked.
    Every fault is named (EH-07-001); an empty list means they fit.
    """
    faults: list[str] = []
    raised = set(threat_signals_of(pxa))
    signals = [basis.signal for basis in bases]
    repeated = sorted({str(s) for s in signals if signals.count(s) > 1})
    if repeated:
        faults.append(f"a status states one basis per flag; {repeated} repeat")
    unraised = sorted({str(s) for s in signals if s not in raised})
    if unraised:
        faults.append(
            f"a basis for {unraised} names a flag the status at {pxa.name}"
            " does not raise"
        )
    if sender_id is not None:
        faults.extend(
            f"the basis for {basis.signal} names its own sender"
            f" {sender_id!r} as a participant; it states SENDER"
            for basis in bases
            if basis.participant is not None
            and same_actor_id(basis.participant, sender_id)
        )
    return faults


def basis_for(
    bases: Sequence[PublicStateBasis], signal: ThreatSignal
) -> PublicStateBasis:
    """The basis *bases* state for *signal*, else the unknown one (RSH-09-015).

    The caller asks only about a flag its status raises.
    """
    for basis in bases:
        if basis.signal is signal:
            return basis
    return PublicStateBasis.unknown(signal)


__all__ = [
    "MadePublicBy",
    "PublicStateBasis",
    "SIGNALS_MADE_PUBLIC",
    "basis_for",
    "public_state_basis_violations",
]
