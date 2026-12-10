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

"""A participant's own deliberate publication of the vul, and whether the
embargo in force then bound it (ADR-0236, SHD-09).

The step that makes the public aware (P) is graded as a participant's choice
only when that participant's own status states that it made the information
public itself, deliberately: a ``SENDER`` basis stating ``DELIBERATE``, on a
status it sent (:func:`own_publication`).  Another participant's account of
it, the case status the CASE_MANAGER adopts, and a "how" that is
unintentional or not known never mark the step.  It is fine to say "public
before embargo, here's the evidence, and what who said about it"
(maintainer, 2026-12-08, #7109), but no participant's account of another
marks the other's step (CEH-08-009, ADR-0236).

Whether the publisher was bound is read at its own statement, the
publication's record: the embargo in force before that entry
(:attr:`~vultron.measure.history.PublicStateObservation.embargo_id`), and the
publisher's consent rows as the history has them by then (CEH-04-008,
CM-18-016).
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vultron.core.models.public_state_basis import (
    MadePublicBy,
    MadePublicHow,
)
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history import (
    CaseEventHistory,
    CaseEventKind,
    EventKind as HistoryKind,
    PublicStateObservation,
)
from vultron.measure.history.kinds import CONSENT_KINDS
from vultron.primitives import NonEmptyString


class PublisherStanding(StrEnum):
    """How the embargo in force at a participant's own deliberate
    publication stood to that participant."""

    #: It had agreed to the embargo in force: a signatory (CM-18-001).
    SIGNATORY = "signatory"
    #: It had agreed to an earlier version that the embargo in force
    #: revises, and has not answered the revision: lapsed from it.  A
    #: revision continues the embargo it replaces (CEH-08-007).
    LAPSED = "lapsed"
    #: An embargo was in force that it had neither agreed to nor lapsed
    #: from.
    NOT_BOUND = "not bound"
    #: No embargo was in force.
    NO_EMBARGO = "no embargo"


#: The standings in which the embargo in force bound the publisher.
BOUND: frozenset[PublisherStanding] = frozenset(
    {PublisherStanding.SIGNATORY, PublisherStanding.LAPSED}
)


class OwnPublication(BaseModel):
    """A participant's own statement that it made the vul public,
    deliberately (SHD-09-027, ADR-0236).

    Fields:
        publisher: The participant whose own status states it.
        log_index: The entry recording that status.
        embargo_id: The embargo in force before that entry, or ``None``.
        standing: How that embargo stood to the publisher.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    publisher: NonEmptyString
    log_index: int = Field(ge=0)
    embargo_id: NonEmptyString | None = None
    standing: PublisherStanding

    @model_validator(mode="after")
    def _an_embargo_for_its_standing(self) -> OwnPublication:
        no_embargo = self.standing is PublisherStanding.NO_EMBARGO
        if no_embargo != (self.embargo_id is None):
            raise ValueError(
                "a publication names the embargo in force exactly when one was"
            )
        return self


def _is_own_deliberate(observation: PublicStateObservation) -> bool:
    """Whether *observation* is a participant's own status stating that it
    made the vul public itself, deliberately."""
    basis = observation.basis
    return (
        observation.signal is CSEvent.P
        and observation.own_account
        and observation.reporter is not None
        and basis is not None
        and basis.made_public_by is MadePublicBy.SENDER
        and basis.made_public_how is MadePublicHow.DELIBERATE
    )


#: The consent rows' answers that settle a participant's place on one
#: embargo of a revision chain (CM-18-001).
_ANSWERED: frozenset[HistoryKind] = frozenset(
    {HistoryKind.CONSENT_AGREED, HistoryKind.CONSENT_DECLINED}
)


def standing_of(
    history: CaseEventHistory,
    participant: str,
    embargo_id: str | None,
    log_index: int,
) -> PublisherStanding:
    """How *embargo_id*, in force at the entry at *log_index*, stood to
    *participant*, by its consent rows as the history has them by then.

    A signatory's row for the embargo is ``AGREED``.  A participant has
    lapsed when its row for it is neither ``AGREED`` nor ``DECLINED`` and,
    following the revisions back, the first embargo it answered is one it
    agreed to: a ``DECLINED`` answer on the chain is a withdrawal, which no
    later revision undoes (as core's ``CaseParticipant.has_lapsed`` reads
    the rows, CM-18-016).

    Raises:
        ValueError: the revision chain from *embargo_id* loops, as core's
            reading refuses it too.
    """
    if embargo_id is None:
        return PublisherStanding.NO_EMBARGO
    answers: dict[str, CaseEventKind] = {}
    replaces: dict[str, str] = {}
    for event in history.events:
        if event.log_index > log_index or event.embargo_id is None:
            continue
        if event.kind in CONSENT_KINDS and event.participant == participant:
            answers[event.embargo_id] = event.kind
        elif (
            event.kind is HistoryKind.EMBARGO_START
            and event.replaces_embargo_id is not None
        ):
            replaces[event.embargo_id] = event.replaces_embargo_id
    if answers.get(embargo_id) is HistoryKind.CONSENT_AGREED:
        return PublisherStanding.SIGNATORY
    seen: set[str] = set()
    current: str | None = embargo_id
    while current is not None:
        if current in seen:
            raise ValueError(
                f"the revision chain of {embargo_id} comes back to {current};"
                " the publisher's standing cannot be read"
            )
        seen.add(current)
        answer = answers.get(current)
        if answer in _ANSWERED:
            agreed = answer is HistoryKind.CONSENT_AGREED
            return (
                PublisherStanding.LAPSED
                if agreed
                else PublisherStanding.NOT_BOUND
            )
        current = replaces.get(current)
    return PublisherStanding.NOT_BOUND


def own_publication(
    history: CaseEventHistory, log_index: int
) -> OwnPublication | None:
    """The first participant's own statement, at or before the entry at
    *log_index*, that it made the vul public, deliberately; ``None`` when
    no participant's own status states one.

    Only a ``SENDER`` basis on a status its sender sent counts, never the
    case status the CASE_MANAGER adopts, whose author is the CASE_MANAGER
    and whose basis names the sender as another participant (RSH-09-018).
    A statement about another participant, or one that the information was
    made public unintentionally or in a way not known, is none.

    Raises:
        ValueError: the publisher's standing cannot be read
            (:func:`standing_of`).
    """
    for observation in history.observations:
        if observation.log_index > log_index:
            break
        if not _is_own_deliberate(observation):
            continue
        publisher = observation.reporter
        if publisher is None:  # _is_own_deliberate refuses it; for typing
            continue
        return OwnPublication(
            publisher=publisher,
            log_index=observation.log_index,
            embargo_id=observation.embargo_id,
            standing=standing_of(
                history,
                publisher,
                observation.embargo_id,
                observation.log_index,
            ),
        )
    return None


__all__ = [
    "BOUND",
    "OwnPublication",
    "PublisherStanding",
    "own_publication",
    "standing_of",
]
