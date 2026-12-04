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
"""The records the review queue keeps (#6832 decisions 8, 10 and 13; #6838).

The store is an append-only log of three kinds of record. A
:class:`QueuedItem` is a decision an agent filled in and queued for the
maintainer. An :class:`Answer` is the maintainer's verdict on one item, with
the reason they gave in their own words; a later answer to the same item
replaces the earlier one, and both stay in the log. A :class:`Miss` is a
consequential choice the maintainer found later that never reached the queue.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    model_validator,
)

from vultron.primitives import NonEmptyString


def _require_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("a review-queue time must carry its time zone")
    return value.astimezone(UTC)


#: A time with a zone, stored as UTC, so the containers' clocks compare.
UtcTime = Annotated[datetime, AfterValidator(_require_utc)]


class Stakes(StrEnum):
    """How much rides on the item; the review opens with the highest (#6876)."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @property
    def rank(self) -> int:
        """Higher means more at stake."""
        return list(Stakes).index(self)


class AnswerOutcome(StrEnum):
    """What the maintainer's answer did to the agent's choice (decision 13).

    Only ``kept`` leaves the choice as built; the other three count toward the
    queue yield.
    """

    KEPT = "kept"
    CHANGED = "changed"
    REFRAMED = "reframed"
    ADDED = "added"

    @property
    def engaged(self) -> bool:
        """Whether the maintainer changed, reframed or added to the choice."""
        return self is not AnswerOutcome.KEPT


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class QueuedItem(_Record):
    """One decision an agent filled in and queued, with the choice it built."""

    record: Literal["queued"] = "queued"
    id: NonEmptyString
    queued_at: UtcTime
    slot: NonEmptyString = Field(
        description="The container that queued it (its host name)."
    )
    skill: NonEmptyString = Field(
        description="The skill the agent was running."
    )
    topic: NonEmptyString = Field(
        description="What the review groups the item under."
    )
    stakes: Stakes
    holds_pr: bool = Field(
        description="Whether the item holds its PR in draft (decision 7)."
    )
    pr: PositiveInt | None = Field(
        description="The PR it belongs to; none when queued before one opens."
    )
    text: NonEmptyString = Field(
        description="The item, as the maintainer reads it."
    )
    choice: NonEmptyString = Field(
        description="What the agent chose and built."
    )

    def for_maintainer(self) -> str:
        """The text the maintainer reads, and so the text ``ask-check`` checks."""
        return f"{self.text}\n\nThe agent's choice: {self.choice}"


class Answer(_Record):
    """The maintainer's answer to one item, with their reason (decision 8)."""

    record: Literal["answered"] = "answered"
    item_id: NonEmptyString
    answered_at: UtcTime
    answer: NonEmptyString = Field(
        description="The answer, in the maintainer's words."
    )
    reason: NonEmptyString | None = Field(
        description=(
            "The reason, in the maintainer's words; none when they gave none,"
            " which is not the same as an empty reason."
        )
    )
    outcome: AnswerOutcome


class Miss(_Record):
    """A consequential choice found later that never reached the queue."""

    record: Literal["miss"] = "miss"
    id: NonEmptyString
    logged_at: UtcTime
    slot: NonEmptyString
    topic: NonEmptyString
    description: NonEmptyString = Field(
        description="The choice, and why it should have been queued."
    )
    pr: PositiveInt | None = Field(
        description="Where the choice landed, if known."
    )


#: One line of the store.
Record = Annotated[QueuedItem | Answer | Miss, Field(discriminator="record")]


class ItemView(BaseModel):
    """An item with every answer it has had, the latest last."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    item: QueuedItem
    answers: tuple[Answer, ...] = ()

    @property
    def answer(self) -> Answer | None:
        """The answer in force: the latest one."""
        return self.answers[-1] if self.answers else None


class DateRange(BaseModel):
    """Whole days, both ends included, in UTC; an open end has no limit."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    since: date | None = None
    until: date | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.since and self.until and self.since > self.until:
            raise ValueError("the range ends before it starts")
        return self

    def holds(self, when: datetime) -> bool:
        day = when.astimezone(UTC).date()
        if self.since is not None and day < self.since:
            return False
        return self.until is None or day <= self.until

    def describe(self) -> str:
        start = self.since.isoformat() if self.since else "the start"
        end = self.until.isoformat() if self.until else "now"
        return f"{start} to {end}"
