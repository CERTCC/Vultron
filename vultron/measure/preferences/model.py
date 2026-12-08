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
"""The path-preference counts of one case (ADR-0182).

Each count describes the case and compares it with nothing, so none is a
score (ADR-0182).  The chance values a count can be compared with are in
:mod:`vultron.measure.baselines.consent`, which reads no case.  A preference
about a participant's own acts is counted for each participant, every role
included, so a reporter or a coordinator has counts though it has no score
(:class:`ParticipantPathCounts`).  A preference about the embargo is counted
for the case, because the embargo belongs to the case
(:class:`CasePathCounts`).  How long an embargo outlived public awareness, a
public exploit or observed attacks is read for the case too
(:class:`EmbargoOutlive`): a path preference, since the chance models hold no
time, so case advice does not band it (ADR-0226).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum
from fractions import Fraction

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    model_validator,
)

from vultron.core.models._helpers import timestamp_serializer
from vultron.core.models.case_reference import CaseReference
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history import (
    THREAT_SIGNALS,
    CaseEvent,
    EventKind,
    GapLabel,
    IntervalForm,
    PublicStateObservation,
    SignalReport,
)
from vultron.primitives import NonEmptyString

_TICK = timedelta(microseconds=1)


def _ratio(part: timedelta, whole: timedelta) -> Fraction:
    """*part* over *whole*, exactly, counted in microseconds."""
    return Fraction(part // _TICK, whole // _TICK)


#: The protocol default allowance: an embargo in force when public awareness,
#: a public exploit or observed attacks are first reported meets the outlive
#: goal when it ends within this time after the report (ADR-0226,
#: CEH-08-002).  A caller passes another to
#: :func:`~vultron.measure.preferences.path_preferences`.
EMBARGO_OUTLIVE_ALLOWANCE = timedelta(hours=24)


class ParticipantPathCounts(BaseModel):
    """One participant's embargo Invites, by how each ended.

    An Invite is counted when it puts an RSVP deadline on the participant's
    consent row (CEH-04-017).  The first stub Invite to the case records
    none on the row, so it is not counted (CM-23-014).  A stub Invite
    re-issued after the embargo changed records its deadline on the row for
    the embargo now in force, so it is counted (CM-11-016).  An
    Invite whose embargo was rejected, cancelled, replaced or ended before
    the participant answered is in no count: no Invite was left to answer.

    Fields:
        participant: The participant's actor.
        answered: Invites answered before any timeout of them.  A late
            answer, or a changed one, adds nothing: each Invite counts once,
            by how it first ended.
        timed_out: Invites that timed out at their RSVP deadline: a pocket
            veto.
        timed_out_by_close: Invites the Case Owner's close timed out before
            their RSVP deadline (CM-23-014).  The participant still had time
            to answer, so they are reported here and left out of the ratio.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    participant: NonEmptyString
    answered: int = Field(default=0, ge=0)
    timed_out: int = Field(default=0, ge=0)
    timed_out_by_close: int = Field(default=0, ge=0)

    @computed_field
    @property
    def answered_ratio(self) -> Fraction | None:
        """The Invites answered out of those answered or timed out at their
        deadline; ``None`` with neither."""
        counted = self.answered + self.timed_out
        return Fraction(self.answered, counted) if counted else None


class DurationUndefined(StrEnum):
    """Why a case has no embargo-duration ratio."""

    #: The case had no embargo.
    NO_EMBARGO = "no_embargo"
    #: The embargo has not ended yet.
    NOT_ENDED = "not_ended"
    #: The case is still open, and a vendor whose report reached Valid has
    #: no fix ready yet: the last fix is still to come.
    FIX_PENDING = "fix_pending"
    #: No vendor has a fix ready.
    NO_FIX = "no_fix"
    #: Every fix was ready by the embargo's start, so the time until the
    #: last fix is not above zero.
    FIXES_BEFORE_EMBARGO = "fixes_before_embargo"


#: The times each reason, or a ratio (``None``), implies: ``True`` present,
#: ``False`` absent, ``None`` either.
_TIMES_NEEDED: dict[DurationUndefined | None, dict[str, bool | None]] = {
    None: {"start": True, "end": True, "last fix": True},
    DurationUndefined.NO_EMBARGO: {
        "start": False,
        "end": False,
        "last fix": False,
    },
    DurationUndefined.NOT_ENDED: {
        "start": True,
        "end": False,
        "last fix": None,
    },
    DurationUndefined.FIX_PENDING: {
        "start": True,
        "end": True,
        "last fix": None,
    },
    DurationUndefined.NO_FIX: {"start": True, "end": True, "last fix": False},
    DurationUndefined.FIXES_BEFORE_EMBARGO: {
        "start": True,
        "end": True,
        "last fix": True,
    },
}

#: The reasons read before the case's vendors are, so none names a vendor
#: without a fix: a vendor lacks one only once the case has closed.
_BEFORE_THE_LAST_FIX = frozenset(
    {
        DurationUndefined.NO_EMBARGO,
        DurationUndefined.NOT_ENDED,
        DurationUndefined.FIX_PENDING,
    }
)


def _named(reason: DurationUndefined | None) -> str:
    return "with a ratio" if reason is None else f"undefined as {reason}"


class EmbargoDuration(BaseModel):
    """The embargo's duration against the time until the last fix.

    The ratio is the embargo duration divided by the time from the embargo's
    start until the last vendor's fix is ready.  Near 1 is the preference;
    above 1 the embargo outlasted the last fix, below 1 it ended before it.

    Fields:
        start: When the case's first embargo started.
        end: When that embargo, across every revision, ended: the end time
            of an embargo that reached it, otherwise the exit's commit stamp.
        last_fix: When the last vendor's fix was ready.
        vendors_without_fix: Each vendor of a closed case whose report
            reached Valid and that has no fix.  The ratio is over the vendors
            with one.
        undefined: Why there is no ratio; ``None`` exactly when there is one.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    start: datetime | None = None
    end: datetime | None = None
    last_fix: datetime | None = None
    vendors_without_fix: tuple[NonEmptyString, ...] = ()
    undefined: DurationUndefined | None = None

    _serialize_times = timestamp_serializer("start", "end", "last_fix")

    @model_validator(mode="after")
    def _a_ratio_or_why_not(self) -> EmbargoDuration:
        """Each reason, or the ratio, holds exactly the times it implies."""
        problems: list[str] = []
        reason = self.undefined
        has = {
            "start": self.start is not None,
            "end": self.end is not None,
            "last fix": self.last_fix is not None,
        }
        needs = _TIMES_NEEDED[reason]
        problems.extend(
            f"a duration {_named(reason)} {'has' if need else 'has no'} {name}"
            for name, need in needs.items()
            if need is not None and has[name] != need
        )
        if self.vendors_without_fix and reason in _BEFORE_THE_LAST_FIX:
            problems.append(
                f"a duration {_named(reason)} names no vendor without a fix"
            )
        if not problems and has["last fix"] and has["start"]:
            assert self.last_fix is not None
            assert self.start is not None
            after = self.last_fix > self.start
            if reason is None and not after:
                problems.append(
                    "a duration with a ratio has its last fix after its start"
                )
            if reason is DurationUndefined.FIXES_BEFORE_EMBARGO and after:
                problems.append(
                    "a duration whose fixes were all ready before the"
                    " embargo has no last fix after its start"
                )
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @computed_field
    @property
    def ratio(self) -> Fraction | None:
        """The embargo duration over the time until the last fix; ``None``
        when :attr:`undefined` says why."""
        if (
            self.undefined is not None
            or self.start is None
            or self.end is None
            or self.last_fix is None
        ):
            return None
        return _ratio(self.end - self.start, self.last_fix - self.start)


class EmbargoOutlive(BaseModel):
    """How long an embargo in force at a public-state signal outlived it.

    Read from the ledger as it happened (ADR-0226): the time delta runs on
    commit stamps from the entry recording the first status that reports
    the signal to the embargo's exit (done), to the case's close when the
    close came with no exit (cut off), or to the ledger's last entry while
    the embargo is still in force (open), the forms of the case event
    interval query (CEH-07-002).  A revision continues the embargo, so the
    exit is the first at or after the report that ends it or a revision
    replacing it.  An embargo that starts after the report is not read.

    Fields:
        report: The first status reporting the signal.
        form: Done, cut off or open; never unknown, since every commit
            stamp is known.
        exit: The embargo exit; set exactly when done.
        close: The case close that cut the reading off; set exactly then.
        as_of: The ledger's last commit stamp, which an open delta runs to.
        delta: The time from the report to the exit, the close or
            :attr:`as_of`.  Open, it is a lower bound.
        time_left: The time the embargo had left at the report, its end
            time less the report's commit stamp; ``None`` when the ledger
            states no end time.  Negative when the end time had already
            passed with the embargo still in force.
        allowance: The allowance the goal is judged against, the same for
            every signal (CEH-08-005).
        gaps: The data-gap labels of the exit or close, in enumeration
            order (CEH-07-008).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    report: SignalReport
    form: IntervalForm
    exit: CaseEvent | None = None
    close: CaseEvent | None = None
    as_of: datetime
    delta: timedelta
    time_left: timedelta | None = None
    allowance: timedelta
    gaps: tuple[GapLabel, ...] = ()

    _serialize_times = timestamp_serializer("as_of")

    @model_validator(mode="after")
    def _fields_match_form(self) -> EmbargoOutlive:
        """Refuse a field missing for, or foreign to, the reading's form."""
        problems: list[str] = []
        if self.report.embargo_id is None:
            problems.append("the report names no embargo in force")
        shape = {
            IntervalForm.DONE: (True, False),
            IntervalForm.CUT_OFF: (False, True),
            IntervalForm.OPEN: (False, False),
        }.get(self.form)
        if shape is None:
            problems.append(f"an outlive reading is never {self.form}")
        elif shape != (self.exit is not None, self.close is not None):
            problems.append(
                f"a {self.form} reading names "
                f"{'its exit' if shape[0] else 'no exit'} and "
                f"{'its close' if shape[1] else 'no close'}"
            )
        problems.extend(self._end_problems())
        if self.delta < timedelta(0):
            problems.append("the delta is negative")
        if self.allowance < timedelta(0):
            problems.append("the allowance is negative")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def _end_problems(self) -> list[str]:
        """The exit and close are what they stand for, after the report."""
        problems: list[str] = []
        if self.exit is not None:
            if self.exit.kind is not EventKind.EMBARGO_EXIT:
                problems.append("the exit is not an embargo exit")
            if self.exit.log_index < self.report.log_index:
                problems.append("the exit comes before the report")
        if (
            self.close is not None
            and self.close.kind is not EventKind.CASE_CLOSED
        ):
            problems.append("the close is not the case close")
        return problems

    @computed_field
    @property
    def signal(self) -> CSEvent:
        """The signal: ``P``, ``X`` or ``A``."""
        return self.report.signal

    @computed_field
    @property
    def met(self) -> bool:
        """Whether the embargo ended within the allowance after the report.

        ``False`` while it is still in force or a close cut it off, however
        short the delta (CEH-08-005).
        """
        return self.form is IntervalForm.DONE and self.delta <= self.allowance

    @computed_field
    @property
    def share_of_time_left(self) -> Fraction | None:
        """The delta over the time the embargo had left at the report.

        Near 1, the embargo ran on as scheduled; near 0, the signal cut it
        short: for observed attacks, whether their discovery meaningfully
        shortened the embargo (CEH-08-004).  ``None`` when no
        time was left or none is known.
        """
        if self.time_left is None or self.time_left <= timedelta(0):
            return None
        return _ratio(self.delta, self.time_left)


#: The signals that break an embargo: each makes the information public, so
#: the embargo has nothing left to protect (VP-09-001).  Observed attacks do
#: not (VP-09-003).
BREACH_SIGNALS: tuple[CSEvent, ...] = (CSEvent.P, CSEvent.X)


class EmbargoBreach(BaseModel):
    """One embargo that public awareness or a public exploit reached while
    it was in force (ADR-0226).

    A breach belongs to the case, never to a participant.  "I posted it"
    and "I saw it posted" are perspectives on one breach, not two
    breaches, and no participant is counted against (maintainer,
    2026-12-08, #6898).  So the record holds what happened, the evidence,
    and what each status said about it, side by side.

    A revision continues the embargo it replaces, so an embargo revised
    while the signal stood is one breach.

    Fields:
        embargo_id: The embargo in force at the first perspective.
        signals: ``P``, ``X`` or both, in that order: the signals the
            perspectives report.
        first_reported_at: The commit stamp of the first perspective's
            entry (CEH-03-006).
        first_log_index: That entry's log index.
        perspectives: Every observation of P or X received while the
            embargo was in force, in log-index order, each with its
            reporter and its basis as stated, or none (CEH-08-008).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    embargo_id: NonEmptyString
    signals: list[CSEvent] = Field(min_length=1)
    first_reported_at: datetime
    first_log_index: int = Field(ge=0)
    perspectives: list[PublicStateObservation] = Field(min_length=1)

    _serialize_times = timestamp_serializer("first_reported_at")

    @model_validator(mode="after")
    def _signals_match_perspectives(self) -> EmbargoBreach:
        problems: list[str] = []
        reported = [p.signal for p in self.perspectives]
        if any(s not in BREACH_SIGNALS for s in reported):
            problems.append("a perspective is of P or X only")
        if any(p.embargo_id is None for p in self.perspectives):
            problems.append("a perspective names the embargo then in force")
        if self.signals != [s for s in BREACH_SIGNALS if s in reported]:
            problems.append(
                "the signals are the perspectives' P and X, in that order"
            )
        first = self.perspectives[0]
        if (first.log_index, first.committed_at) != (
            self.first_log_index,
            self.first_reported_at,
        ):
            problems.append("the first report is the first perspective")
        indices = [p.log_index for p in self.perspectives]
        if indices != sorted(indices):
            problems.append("the perspectives are in log-index order")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @computed_field
    @property
    def evidence(self) -> list[CaseReference]:
        """Every evidence reference the perspectives' bases carry, in
        order, each link once."""
        seen: set[str] = set()
        out: list[CaseReference] = []
        for perspective in self.perspectives:
            if perspective.basis is None:
                continue
            for reference in perspective.basis.evidence:
                if reference.url.href not in seen:
                    seen.add(reference.url.href)
                    out.append(reference)
        return out


class CasePathCounts(BaseModel):
    """The case's embargo revisions, its embargo duration, how long its
    embargo outlived each public signal, and its embargo breaches.

    Fields:
        default_replaced: Whether a negotiated embargo replaced the default
            embargo the case's creation seated.  That replacement is the
            normal path, not churn, so it is not a revision here.
        revisions: The revisions the Case Owner activated while an embargo
            was in force, the replacement of a default embargo left out
            (EP-09-005).  A low count is the preference; a reader weighs it
            with :attr:`duration`, since a trailing vendor can need one.
        duration: The embargo duration against the time until the last fix.
        outlive: For each of public awareness, a public exploit and
            observed attacks whose first report found an embargo in force,
            how long that embargo outlived it, in that order (CEH-08-001).
        embargo_breaches: One record for each embargo that public awareness
            or a public exploit reached while it was in force, in the order
            each was first reported (CEH-08-007).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    default_replaced: bool = False
    revisions: int = Field(default=0, ge=0)
    duration: EmbargoDuration
    outlive: list[EmbargoOutlive] = Field(default_factory=list)
    embargo_breaches: list[EmbargoBreach] = Field(default_factory=list)

    @model_validator(mode="after")
    def _one_reading_per_signal(self) -> CasePathCounts:
        signals = [reading.signal for reading in self.outlive]
        if signals != [s for s in THREAT_SIGNALS if s in signals]:
            raise ValueError(
                "the outlive readings are one per signal, in P, X, A order"
            )
        return self


class PathPreferences(BaseModel):
    """The path-preference counts of one case.

    Fields:
        case_id: The case.
        participants: One record for each participant the history names, in
            the order it first names each.
        case: The counts for the case.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: NonEmptyString
    participants: list[ParticipantPathCounts] = Field(default_factory=list)
    case: CasePathCounts

    @model_validator(mode="after")
    def _one_record_per_participant(self) -> PathPreferences:
        names = [p.participant for p in self.participants]
        if len(set(names)) != len(names):
            raise ValueError("a participant is listed more than once")
        return self

    def for_participant(
        self, participant: str
    ) -> ParticipantPathCounts | None:
        """The counts of *participant*, or ``None`` when it has none."""
        for counts in self.participants:
            if counts.participant == participant:
                return counts
        return None
