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

"""The basis a case status states for a public-state flag.

A ``CaseStatus`` that raises public awareness (P), a public exploit (X) or
observed attacks (A) may say why, in :class:`PublicStateBasis` values
(ADR-0226, SDO-03-011).  For P and X a basis says who made the information
public (:class:`MadePublicBy`); A is observed, not published, so its basis
carries evidence.  Beside "who", a basis for P or X may say how it was made
public: deliberately, unintentionally, or in a way not known
(:class:`MadePublicHow`, ADR-0236).  The two are independent: "who" says
whose act it was, "how" whether that act meant to publish.  Each basis may
carry a human ``summary`` and evidence in the case's reference format
(:class:`CaseReference`).

A basis is its sender's observation of the world, so a receiver records every
basis it can read, as stated: several for one flag, one for a flag the status
does not raise, and one whose "who" or "how" a reader might doubt
(RSH-09-017, RSH-09-020).  What
the observations mean is the Case Manager's or Case Owner's call, and no rule
here judges them.  Only a basis that cannot be read is refused: an unknown
value, or a participant named against its "who" (RSH-09-014).  A raised flag
with no basis reads as made public by an unknown party, in a way not known
(:func:`bases_for`), and so does a basis for P or X that states no "who" or
no "how" (:meth:`PublicStateBasis.read_made_public_by`,
:meth:`PublicStateBasis.read_made_public_how`).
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
from vultron.core.models.embargo_termination import ThreatSignal
from vultron.primitives import NonEmptyString, NormalisedActorId


class MadePublicBy(StrEnum):
    """Who made the information behind a P or X public (SDO-03-012)."""

    #: The status's sender made it public.
    SENDER = "SENDER"
    #: Another participant of the case, which the basis names.
    PARTICIPANT = "PARTICIPANT"
    #: Someone outside the case.
    OUTSIDE = "OUTSIDE"
    #: Not known.  A raised P or X with no basis, or a basis for P or X that
    #: states no "who", reads as this (RSH-09-015).
    UNKNOWN = "UNKNOWN"


class MadePublicHow(StrEnum):
    """How the information behind a P or X was made public (SDO-03-016).

    Independent of :class:`MadePublicBy`: whether the act meant to publish,
    whoever's act it was (ADR-0236).
    """

    #: Made public on purpose, such as a released advisory.
    DELIBERATE = "DELIBERATE"
    #: Made public by mistake, such as a leak.
    UNINTENTIONAL = "UNINTENTIONAL"
    #: Not known.  A raised P or X with no basis, or a basis for P or X that
    #: states no "how", reads as this (RSH-09-019).
    UNKNOWN = "UNKNOWN"


#: The signals whose basis says who made them public: attacks are observed,
#: not published, so a sender states no "who" for A (SDO-03-013).
SIGNALS_MADE_PUBLIC: frozenset[ThreatSignal] = frozenset(
    {ThreatSignal.P, ThreatSignal.X}
)


class PublicStateBasis(ValidatedAssignmentMixin, BaseModel):
    """Why a status raises one of P, X or A (SDO-03-011 to SDO-03-017).

    ``made_public_by`` ("who") is what a sender states for P and X
    (SDO-03-012) and leaves out for A (SDO-03-013); ``made_public_how``
    ("how") likewise (SDO-03-016, SDO-03-017).  A receiver records each as
    stated either way, and neither constrains the other.  ``participant``
    names, by actor id, the participant that made it public, and only a
    ``PARTICIPANT`` basis names one (SDO-03-015).  ``summary`` is a human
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
    made_public_how: MadePublicHow | None = Field(
        default=None,
        json_schema_extra=vultron_property(
            (
                "How a vulnerability or its exploit was made public: "
                "DELIBERATE, UNINTENTIONAL or UNKNOWN"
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
    def _participant_fits_the_who(self) -> PublicStateBasis:
        """Refuse a basis that cannot be read: a participant named against
        its "who" (SDO-03-015, RSH-09-014).

        A ``PARTICIPANT`` basis with no participant names no one, and any
        other basis with one names someone its "who" says it does not.
        Nothing else is judged: a basis is its sender's observation, so its
        "how" is recorded whatever its "who" or signal (RSH-09-020).
        """
        names_one = self.made_public_by is MadePublicBy.PARTICIPANT
        if names_one and self.participant is None:
            raise ValueError(
                "a PARTICIPANT basis must name the participant by actor id"
            )
        if not names_one and self.participant is not None:
            raise ValueError(
                "only a PARTICIPANT basis names a participant; this one is"
                f" {self.made_public_by or 'for ' + self.signal}"
            )
        return self

    @classmethod
    def unknown(cls, signal: ThreatSignal) -> PublicStateBasis:
        """The basis a raised *signal* with none stated reads as.

        Made public by an unknown party (RSH-09-015), in a way not known
        (RSH-09-019); for A, which is observed, neither (SDO-03-013,
        SDO-03-017).
        """
        made_public = signal in SIGNALS_MADE_PUBLIC
        return cls(
            signal=signal,
            made_public_by=MadePublicBy.UNKNOWN if made_public else None,
            made_public_how=MadePublicHow.UNKNOWN if made_public else None,
        )

    def read_made_public_by(self) -> MadePublicBy | None:
        """Who this basis says made the information public, as read.

        ``None`` for A, which is observed, not published (SDO-03-013);
        ``UNKNOWN`` for a basis for P or X that states no "who"
        (RSH-09-015); otherwise the "who" as stated.
        """
        if self.signal not in SIGNALS_MADE_PUBLIC:
            return None
        return self.made_public_by or MadePublicBy.UNKNOWN

    def read_made_public_how(self) -> MadePublicHow | None:
        """How this basis says the information was made public, as read.

        ``None`` for A, which is observed, not published (SDO-03-017);
        ``UNKNOWN`` for a basis for P or X that states no "how"
        (RSH-09-019); otherwise the "how" as stated.
        """
        if self.signal not in SIGNALS_MADE_PUBLIC:
            return None
        return self.made_public_how or MadePublicHow.UNKNOWN

    def naming_sender(self, sender_id: str) -> PublicStateBasis:
        """This basis with a ``SENDER`` "who" written as *sender_id*.

        The CASE_MANAGER carries a received basis onto the case status it
        adopts, where it, not the reporter, is the sender, so "the sender"
        becomes the reporter named by actor id (RSH-09-018).  Its "how" is
        the reporter's and is kept as stated (RSH-09-021).  Any other basis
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
            made_public_how=self.made_public_how,
            summary=self.summary,
            evidence=self.evidence,
        )


def bases_for(
    bases: Sequence[PublicStateBasis], signal: ThreatSignal
) -> list[PublicStateBasis]:
    """Every basis *bases* state for *signal*, in order, as stated.

    Several are kept, because each is an observation (RSH-09-016).  With
    none stated, the unknown basis (RSH-09-015, RSH-09-019): the caller asks
    about a flag its status raises.
    """
    stated = [basis for basis in bases if basis.signal is signal]
    return stated or [PublicStateBasis.unknown(signal)]


__all__ = [
    "MadePublicBy",
    "MadePublicHow",
    "PublicStateBasis",
    "SIGNALS_MADE_PUBLIC",
    "bases_for",
]
