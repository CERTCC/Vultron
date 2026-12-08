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
"""The case event record and the case event history (CEH-03).

One :class:`CaseEvent` reports one CVD event: what happened, whom it belongs
to, which ledger entry recorded it, both clocks of that entry, and the data
gaps that bound what a measure built on it can claim.  The record refuses a
missing or misplaced field at construction (CEH-03-001).

The six case-state events (``V``, ``F``, ``D``, ``P``, ``X``, ``A``) are named
by :class:`~vultron.core.states.cs_invariants.CSEvent`, the vocabulary the
case-state history validator reads; :class:`EventKind` names every other
event, so no case-state event has a second name.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    computed_field,
    model_validator,
)

from vultron.core.models._helpers import timestamp_serializer
from vultron.core.models.embargo_termination import TerminationCauseKind
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.public_state_basis import (
    MadePublicBy,
    PublicStateBasis,
)
from vultron.core.states.cs_invariants import CSEvent
from vultron.core.states.rm import RM
from vultron.measure.ledger import Dimension, LedgerSource, UnusableRow
from vultron.primitives import NonEmptyString


class EventKind(StrEnum):
    """Every CVD event a case records that is not a case-state event.

    Together with :class:`CSEvent` this is the closed enumeration of event
    kinds (CEH-03-002); :data:`CaseEventKind` is the union.
    """

    #: A participant's report management enters ``RM.RECEIVED``.
    REPORT_RECEIVED = "report_received"
    #: ... enters ``RM.INVALID``.
    REPORT_INVALID = "report_invalid"
    #: ... enters ``RM.VALID``.
    REPORT_VALID = "report_valid"
    #: ... enters ``RM.DEFERRED``.
    REPORT_DEFERRED = "report_deferred"
    #: ... enters ``RM.ACCEPTED``.
    REPORT_ACCEPTED = "report_accepted"
    #: ... enters ``RM.CLOSED``.
    REPORT_CLOSED = "report_closed"
    #: A participant accepted its invitation to the case (CEH-04-010).
    JOINED = "joined"
    #: A participant was sent an embargo Invite to one embargo register
    #: entry: its consent row became ``INVITED`` with an RSVP deadline
    #: (CEH-04-017).  The first stub Invite's row records no deadline and
    #: is none; a re-issued stub's row records one (CM-11-016).
    CONSENT_INVITED = "consent_invited"
    #: A participant agreed to one embargo register entry (CEH-04-008).
    CONSENT_AGREED = "consent_agreed"
    #: A participant declined one embargo register entry.
    CONSENT_DECLINED = "consent_declined"
    #: A participant's invitation to one embargo register entry timed out.
    CONSENT_TIMED_OUT = "consent_timed_out"
    #: An embargo register entry went into force on the case (CEH-04-005).
    EMBARGO_START = "embargo_start"
    #: The embargo in force ended (CEH-04-005, CEH-04-006).
    EMBARGO_EXIT = "embargo_exit"
    #: The Case Owner closed the case with its ``Leave(VulnerabilityCase)``
    #: (CEH-04-018, CM-23-002).
    CASE_CLOSED = "case_closed"


#: The closed enumeration of event kinds (CEH-03-002).
CaseEventKind = EventKind | CSEvent

#: The report-management event each RM state entered yields (CEH-04-002).
#: ``RM.START`` is the state before any report, so entering it is no event.
RM_EVENT_KINDS: dict[RM, EventKind] = {
    RM.RECEIVED: EventKind.REPORT_RECEIVED,
    RM.INVALID: EventKind.REPORT_INVALID,
    RM.VALID: EventKind.REPORT_VALID,
    RM.DEFERRED: EventKind.REPORT_DEFERRED,
    RM.ACCEPTED: EventKind.REPORT_ACCEPTED,
    RM.CLOSED: EventKind.REPORT_CLOSED,
}

CONSENT_KINDS: frozenset[EventKind] = frozenset(
    {
        EventKind.CONSENT_INVITED,
        EventKind.CONSENT_AGREED,
        EventKind.CONSENT_DECLINED,
        EventKind.CONSENT_TIMED_OUT,
    }
)
EMBARGO_KINDS: frozenset[EventKind] = frozenset(
    {EventKind.EMBARGO_START, EventKind.EMBARGO_EXIT}
)

#: The kinds that belong to the case rather than to one participant: the
#: public state, the embargo and the case's close (SDO-03-001, ADR-0122).
CASE_KINDS: frozenset[CaseEventKind] = frozenset(
    {CSEvent.P, CSEvent.X, CSEvent.A, *EMBARGO_KINDS, EventKind.CASE_CLOSED}
)


class EventScope(StrEnum):
    """Whom an event belongs to (CEH-03-003, CEH-03-004)."""

    PARTICIPANT = "participant"
    CASE = "case"


def scope_of(kind: CaseEventKind) -> EventScope:
    """Return whether events of *kind* belong to the case or a participant."""
    return EventScope.CASE if kind in CASE_KINDS else EventScope.PARTICIPANT


class GapLabel(StrEnum):
    """A data gap that changes what an event's time means (CEH-03-010).

    ``docs/topics/measuring_cvd/what_a_case_records.md`` § "Data gaps"
    describes each one.
    """

    #: The creation sequence committed the status, so its stamp is the
    #: creation time, not the event's (CEH-03-011, CM-14-009, CM-14-012).
    SEATED_AT_CREATION = "seated_at_creation"
    #: The case's public state changed when the CASE_MANAGER adopted it, not
    #: when a participant first reported it (CEH-03-012).
    STAMPED_AT_ADOPTION = "stamped_at_adoption"
    #: A passing deadline caused the change, so the stamp may lag the
    #: deadline, which the event carries (CEH-03-013, CEH-03-015, EMB-13-003,
    #: CM-28-015).
    STAMPED_WHEN_NEXT_HANDLED = "stamped_when_next_handled"
    #: The event happened outside the protocol, and the delay before it was
    #: reported is not recorded (CEH-03-014).
    REPORTED_OUT_OF_BAND = "reported_out_of_band"


class CaseEvent(BaseModel):
    """One CVD event, derived from one case ledger entry (CEH-03).

    Fields:
        kind: What happened (CEH-03-002).
        participant: The actor the event belongs to; ``None`` exactly when
            the event belongs to the case (CEH-03-003, CEH-03-004).
        semantic_type: The semantic type of the entry that caused the event
            (CEH-03-009).
        log_index: The causing entry's log index (CEH-03-005).
        committed_at: The entry's commit stamp, from the CASE_MANAGER's
            clock (CEH-03-006, CLP-14-002).
        claimed_at: The time the entry's activity claims, from its sender's
            clock, or ``None`` when the activity states none.  Never a copy
            of the commit stamp (CEH-03-007, CEH-03-008).
        gaps: Every data gap that applies, in enumeration order
            (CEH-03-010).
        deadline: A deadline the ledger states that bounds the event's real
            time better than its stamp (CEH-03-015).
        rsvp_deadline: For an embargo Invite, the RSVP deadline its consent
            row carries.  Required there and absent on every other kind
            (CEH-04-017).
        embargo_id: The embargo register entry a consent answer answers, or
            the embargo that started or ended (CEH-04-009).  Required on
            those kinds and absent on every other.
        replaces_embargo_id: For an embargo start, the embargo that was in
            force until this one replaced it, as a revision does.
        exit_cause: For an embargo exit, the structured cause the entry
            records, as recorded (CEH-04-007): ``END_TIME_REACHED`` when the
            embargo reached its end time, and absent or any other kind when
            it ended early (CEH-04-006, :attr:`ended_at_end_time`).  Absent
            on every other kind.
        bases: For a case-level public awareness, public exploit or
            observed attacks event, every public-state basis the case status
            that raised it states for its flag, as stated and in order; empty
            when that status states none (CEH-04-021).  Empty on every other
            kind.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: CaseEventKind
    participant: NonEmptyString | None = None
    semantic_type: MessageSemantics
    log_index: int = Field(ge=0)
    committed_at: datetime
    claimed_at: datetime | None = None
    gaps: list[GapLabel] = Field(default_factory=list)
    deadline: datetime | None = None
    rsvp_deadline: datetime | None = None
    embargo_id: NonEmptyString | None = None
    replaces_embargo_id: NonEmptyString | None = None
    exit_cause: dict[str, JsonValue] | None = None
    bases: list[PublicStateBasis] = Field(default_factory=list)

    #: Every time serializes in the one fixed form (CS-13-007, ADR-0167).
    _serialize_times = timestamp_serializer(
        "committed_at", "claimed_at", "deadline", "rsvp_deadline"
    )

    @computed_field
    @property
    def scope(self) -> EventScope:
        """Whether the event belongs to the case or to :attr:`participant`."""
        return scope_of(self.kind)

    @property
    def ended_at_end_time(self) -> bool:
        """Whether an embargo exit reached its end time (CEH-04-006).

        ``False`` for an exit that ended early, its cause absent or any
        kind but ``END_TIME_REACHED``, and for every other kind of event.
        """
        kind = (self.exit_cause or {}).get("kind")
        return kind == TerminationCauseKind.END_TIME_REACHED.value

    @model_validator(mode="after")
    def _fields_match_kind(self) -> CaseEvent:
        """Refuse a field missing for, or foreign to, the event's kind."""
        problems = [
            *self._subject_problems(),
            *self._embargo_problems(),
            *self._basis_problems(),
        ]
        if len(set(self.gaps)) != len(self.gaps):
            problems.append("a gap label is listed twice")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def _subject_problems(self) -> list[str]:
        """A participant event names its participant; a case event none."""
        if scope_of(self.kind) is EventScope.PARTICIPANT:
            if self.participant is None:
                return ["a participant event must name its participant"]
        elif self.participant is not None:
            return ["a case event must not name a participant"]
        return []

    def _basis_problems(self) -> list[str]:
        """Only a P, X or A event carries bases, each for its own flag."""
        if not self.bases:
            return []
        if self.kind not in THREAT_SIGNALS:
            return [f"a {self.kind} event carries no public-state basis"]
        if any(not is_basis_for(basis, self.kind) for basis in self.bases):
            return [f"a {self.kind} event carries a basis for another flag"]
        return []

    def _embargo_problems(self) -> list[str]:
        """The embargo fields appear exactly on the kinds that carry them."""
        kind = self.kind
        problems: list[str] = []
        needs_embargo = kind in CONSENT_KINDS or kind in EMBARGO_KINDS
        if needs_embargo and self.embargo_id is None:
            problems.append(f"a {kind} event must name its embargo")
        if not needs_embargo and self.embargo_id is not None:
            problems.append(f"a {kind} event names no embargo")
        if kind is not EventKind.EMBARGO_EXIT and self.exit_cause is not None:
            problems.append("only an embargo exit carries a cause")
        if (
            kind is not EventKind.EMBARGO_START
            and self.replaces_embargo_id is not None
        ):
            problems.append("only an embargo start replaces an embargo")
        invitation = kind is EventKind.CONSENT_INVITED
        if invitation and self.rsvp_deadline is None:
            problems.append("an invitation must carry its RSVP deadline")
        if not invitation and self.rsvp_deadline is not None:
            problems.append("only an invitation carries an RSVP deadline")
        return problems


#: The public-state signals a status can report (ADR-0226).
THREAT_SIGNALS: tuple[CSEvent, ...] = (CSEvent.P, CSEvent.X, CSEvent.A)


def is_basis_for(basis: PublicStateBasis, signal: CaseEventKind) -> bool:
    """Whether *basis* explains *signal*: the core names P, X and A as
    :class:`~vultron.core.models.embargo_termination.ThreatSignal`, the
    history as :class:`CSEvent`."""
    return basis.signal.value == signal.value


def bases_stated_for(
    bases: list[PublicStateBasis], signal: CaseEventKind
) -> list[PublicStateBasis]:
    """The bases in *bases* that explain *signal*, in order, as stated.

    Unlike core's ``bases_for``, an empty result stays empty: the history
    records that none was stated (CEH-04-021).
    """
    return [basis for basis in bases if is_basis_for(basis, signal)]


class SignalReport(BaseModel):
    """The first status that reports one public-state signal (ADR-0226).

    It is not an event: the case-level ``P``, ``X`` or ``A`` event is
    stamped when the CASE_MANAGER adopts it (CEH-03-012), while a
    participant's status reporting it is ledgered on receipt, possibly
    earlier.  The embargo-outlive path preference starts its allowance here
    (CEH-08-001).

    Fields:
        signal: ``P``, ``X`` or ``A``.
        participant: The participant whose status reported it; ``None``
            when the first to report it is a case status, as when the
            CASE_MANAGER adopts it with no participant status before.
        semantic_type: The semantic type of the reporting entry.
        log_index: The reporting entry's log index.
        committed_at: Its commit stamp (CEH-03-006).
        claimed_at: The time its activity claims, or ``None``; never a copy
            of the commit stamp (CEH-03-008).
        embargo_id: The embargo in force when the entry was read, or
            ``None`` when none was.
        embargo_end_time: That embargo's end time as the ledger stated it up
            to and including the reporting entry, or ``None`` when no
            embargo was in force or none is stated by then.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    signal: CSEvent
    participant: NonEmptyString | None = None
    semantic_type: MessageSemantics
    log_index: int = Field(ge=0)
    committed_at: datetime
    claimed_at: datetime | None = None
    embargo_id: NonEmptyString | None = None
    embargo_end_time: datetime | None = None

    _serialize_times = timestamp_serializer(
        "committed_at", "claimed_at", "embargo_end_time"
    )

    @model_validator(mode="after")
    def _a_signal_and_its_embargo(self) -> SignalReport:
        problems: list[str] = []
        if self.signal not in THREAT_SIGNALS:
            problems.append(f"{self.signal} is not a public-state signal")
        if self.embargo_id is None and self.embargo_end_time is not None:
            problems.append("an end time needs the embargo it belongs to")
        if problems:
            raise ValueError("; ".join(problems))
        return self


class PublicStateObservation(BaseModel):
    """One status's observation of why P, X or A is public (ADR-0226).

    A basis is its sender's observation of the world, so every one a status
    states is kept, side by side with any other for the same flag
    (RSH-09-016, SDO-03-014); what the observations mean is the reader's
    call, and no rule here attributes the flag to anyone (maintainer,
    #6898).  A status that newly raises a flag, by its author's earlier
    statuses, and states no basis for it is kept too, with ``basis``
    ``None``: a raised flag with no basis reads as made public by an
    unknown party (RSH-09-015).  The same basis restated by the same
    reporter is one observation, kept at its first entry.  It is not an
    event (CEH-04-022).

    Fields:
        signal: ``P``, ``X`` or ``A``.
        reporter: The status's author: the participant whose status it is,
            or the case status's ``attributedTo``; ``None`` when a case
            status names none.  "The sender" of a basis is this actor.  A
            case status the CASE_MANAGER adopts relays the reporter's bases,
            with "the sender" written as the reporter's actor id
            (RSH-09-018), so its observation is the reporter's, relayed.
        basis: The basis as stated, or ``None`` when the status raised the
            flag and stated none for it.
        log_index: The entry recording the status.
        semantic_type: That entry's semantic type.
        committed_at: Its commit stamp (CEH-03-006).
        claimed_at: The time its activity claims, or ``None``; never a copy
            of the commit stamp (CEH-03-008).
        embargo_id: The embargo in force before the entry, or ``None`` when
            none was: information already public when an embargo starts
            breaks none.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    signal: CSEvent
    reporter: NonEmptyString | None = None
    basis: PublicStateBasis | None = None
    semantic_type: MessageSemantics
    log_index: int = Field(ge=0)
    committed_at: datetime
    claimed_at: datetime | None = None
    embargo_id: NonEmptyString | None = None

    _serialize_times = timestamp_serializer("committed_at", "claimed_at")

    @model_validator(mode="after")
    def _a_signal_and_its_basis(self) -> PublicStateObservation:
        problems: list[str] = []
        if self.signal not in THREAT_SIGNALS:
            problems.append(f"{self.signal} is not a public-state signal")
        elif self.basis is not None and not is_basis_for(
            self.basis, self.signal
        ):
            problems.append(f"a {self.signal} observation has another basis")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @computed_field
    @property
    def made_public_by(self) -> MadePublicBy | None:
        """Who the observation says made the information public.

        ``None`` for observed attacks, which are observed, not published
        (SDO-03-013); ``UNKNOWN`` for P or X with no basis, or a basis that
        states no "who" (RSH-09-015).
        """
        if self.signal is CSEvent.A:
            return None
        if self.basis is None or self.basis.made_public_by is None:
            return MadePublicBy.UNKNOWN
        return self.basis.made_public_by


class ExcludedState(BaseModel):
    """A state an entry named behind the state already reached (CEH-04-016).

    No event is emitted for it (CEH-04-015); it is reported so a caller can
    judge the history, as a merge reports its holes.

    Fields:
        log_index: The entry naming the state.
        semantic_type: That entry's semantic type, as written.
        participant: The participant the state belongs to, or ``None`` for
            the case's public state.
        dimension: The state dimension.
        named: The state the entry named.
        reached: The state already reached, which the history keeps.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    log_index: int = Field(ge=0)
    semantic_type: NonEmptyString
    participant: NonEmptyString | None = None
    dimension: Dimension
    named: NonEmptyString
    reached: NonEmptyString


class UnreadableEntry(BaseModel):
    """A ledger entry, or a record in it, the history could not read.

    The entry's other records still yield their events; only what is named
    here is left out, and it is reported rather than dropped.

    Fields:
        log_index: The entry.
        reason: What is missing or unreadable: the entry's commit stamp or
            semantic type, an exit's reason or embargo, or a record's actor,
            state or embargo.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    log_index: int = Field(ge=0)
    reason: NonEmptyString


class CaseEventHistory(BaseModel):
    """One case's CVD events, in log-index order (CEH-04-011).

    Fields:
        case_id: The case.
        source: Whether the entries were one complete copy or a merge of
            replicas (CEH-02-004, CEH-02-005).
        end_confirmed: Whether the entries prove nothing follows the last
            one (``vultron.measure.ledger.ends``).
        missing_log_indices: Indices no copy supplied; a measure over a
            history with a hole is wrong, not imprecise (CEH-02-006).
        conflicting_log_indices: Indices at which the copies disagree.
        unusable_rows: Rows naming this case that could not be placed.
        events: The events, ordered by log index, and within one entry in
            the order the entry records them (CEH-04-011, CEH-04-012).
        excluded: Every state named behind the state already reached
            (CEH-04-016).
        unreadable_entries: Every entry, or record in one, left out because
            it lacked a field the derivation needs.
        signal_reports: The first status reporting each of ``P``, ``X`` and
            ``A``, in that order, for each signal some status reported
            (:class:`SignalReport`).
        observations: Every public-state observation a status made, in
            log-index order (:class:`PublicStateObservation`).
        last_committed_at: The commit stamp of the last stamped entry,
            read or reported unreadable, or ``None`` when no entry carried
            one: the ledger's end, which a reading of an embargo still in
            force measures to.  Set whenever :attr:`signal_reports` is not
            empty.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: NonEmptyString
    source: LedgerSource
    end_confirmed: bool
    missing_log_indices: list[int] = Field(default_factory=list)
    conflicting_log_indices: list[int] = Field(default_factory=list)
    unusable_rows: list[UnusableRow] = Field(default_factory=list)
    events: list[CaseEvent] = Field(default_factory=list)
    excluded: list[ExcludedState] = Field(default_factory=list)
    unreadable_entries: list[UnreadableEntry] = Field(default_factory=list)
    signal_reports: list[SignalReport] = Field(default_factory=list)
    observations: list[PublicStateObservation] = Field(default_factory=list)
    last_committed_at: datetime | None = None

    _serialize_times = timestamp_serializer("last_committed_at")

    @model_validator(mode="after")
    def _reports_have_a_ledger_end(self) -> CaseEventHistory:
        """Refuse a signal report with no ledger end to measure to."""
        if self.signal_reports and self.last_committed_at is None:
            raise ValueError(
                "a history with signal reports names its last commit stamp"
            )
        return self

    def of_kind(self, *kinds: CaseEventKind) -> list[CaseEvent]:
        """The events of any of *kinds*, in history order."""
        return [event for event in self.events if event.kind in kinds]

    def for_participant(self, participant: str) -> list[CaseEvent]:
        """The events that belong to *participant*, in history order."""
        return [e for e in self.events if e.participant == participant]

    def participants(self) -> list[str]:
        """Every participant an event names, in the order it first does."""
        return list(
            dict.fromkeys(
                e.participant for e in self.events if e.participant is not None
            )
        )


class CaseEventHistories(BaseModel):
    """The event history of every case in the ledger files a caller named.

    Fields:
        histories: One :class:`CaseEventHistory` per case id, in case-id
            order (CEH-02-007).
        unusable_rows: Every row that could not be parsed or placed in a
            case (CEH-02-008).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    histories: dict[str, CaseEventHistory] = Field(default_factory=dict)
    unusable_rows: list[UnusableRow] = Field(default_factory=list)
