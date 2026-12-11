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
"""A profile read against one participant's case: one verdict per entry
(ADR-0239, CEH-11).

:func:`evaluate_profile` reads one case event history, at an as-of time the
caller passes, for one participant, and gives each entry of the profile one
:class:`EntryVerdict`.  It stores nothing and reads no clock (ADR-0176).
"""

from __future__ import annotations

from collections.abc import Set as AbstractSet
from datetime import datetime

from pydantic import BaseModel, ConfigDict, model_validator

from vultron.core.models._helpers import timestamp_serializer
from vultron.enums.roles import CVDRole, cvd_roles_named
from vultron.measure.history import (
    CaseEventHistory,
    CaseEventKind,
    EventScope,
    scope_of,
)
from vultron.measure.profiles.model import (
    LimitCheck,
    OrderingCheck,
    PresenceByCloseCheck,
    Profile,
    ProfileEntry,
    UnrecordedEvent,
    history_kind,
)
from vultron.measure.profiles.verdicts import (
    Verdict,
    limit_verdict,
    ordering_verdict,
    presence_by_close_verdict,
)
from vultron.measure.standing import (
    DesideratumMargin,
    close_index,
    cut_off,
    desideratum_margin,
    event_margin,
    first_recorded,
    recorded_kind,
)
from vultron.primitives import NonEmptyString


class EntryVerdict(BaseModel):
    """One entry's verdict for one participant's case.

    Fields:
        key: The entry.
        verdict: Its verdict; ``None`` exactly when it needs an event no
            case holds (CEH-11-007), or limits an interval its sources set
            no number for (CEH-11-010).
        needs: Each event the entry needs that no case holds.
        unlimited: Whether its sources set no number for its limit.
        margin: The signed margin the verdict was read from, or, for a
            limit its sources set no number for, the interval the case
            measured, which is evidence a reader can argue from with no
            verdict; ``None`` when no margin was read: an entry needing an
            event no case holds, one decided by role or condition alone, or
            a presence-by-close check's, read from the log.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: NonEmptyString
    verdict: Verdict | None = None
    needs: tuple[UnrecordedEvent, ...] = ()
    unlimited: bool = False
    margin: DesideratumMargin | None = None

    @model_validator(mode="after")
    def _no_verdict_exactly_when_it_cannot_judge(self) -> EntryVerdict:
        """Refuse a verdict beside a reason for none, or neither."""
        if (self.verdict is None) != (bool(self.needs) or self.unlimited):
            raise ValueError(
                "an entry has no verdict exactly when it needs an event no "
                "case holds or its sources set no number for its limit"
            )
        return self


class ProfileReading(BaseModel):
    """A profile's verdicts for one participant's case.

    Fields:
        profile: The profile's key.
        case_id: The case.
        participant: The participant the case was read for.
        as_of: The as-of time the caller passed.
        verdicts: One per entry, in the profile's order.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    profile: NonEmptyString
    case_id: NonEmptyString
    participant: NonEmptyString
    as_of: datetime
    verdicts: tuple[EntryVerdict, ...]

    _serialize_times = timestamp_serializer("as_of")

    def verdict(self, key: str) -> EntryVerdict:
        """The verdict of the entry named *key*.

        Raises:
            KeyError: No entry is named *key*.
        """
        for verdict in self.verdicts:
            if verdict.key == key:
                return verdict
        raise KeyError(f"profile {self.profile} has no entry {key}")


def held_roles(history: CaseEventHistory, participant: str) -> set[CVDRole]:
    """Every CVD role *participant* holds at an entry of *history* after it
    joined the case.  An invitee that never accepted its invitation holds
    no role an entry attaches to (CEH-11-005)."""
    return {
        role
        for record in history.participant_roles
        if record.participant == participant and record.joined
        for role in cvd_roles_named(record.roles)
    }


def _role_holders(history: CaseEventHistory, role: CVDRole) -> int:
    """How many participants hold *role* in *history* after joining."""
    return sum(
        role in held_roles(history, participant)
        for participant in {r.participant for r in history.participant_roles}
    )


def _presence_by_close(
    history: CaseEventHistory,
    entry: ProfileEntry,
    check: PresenceByCloseCheck,
    participant: str,
    unobservable: AbstractSet[CaseEventKind],
) -> Verdict:
    """*check*'s verdict for *participant*'s case (CEH-11-011).

    A case-level *then* names no participant, so it is credited to
    *participant* only when no other participant holds the entry's role.
    """
    kinds = {history_kind(check.once), history_kind(check.then)}
    if kinds & unobservable:
        return Verdict.UNKNOWN
    events = history.events
    shared = scope_of(history_kind(check.then)) is EventScope.CASE
    return presence_by_close_verdict(
        once_at=first_recorded(events, check.once, participant),
        once_cut_off=cut_off(events, check.once, participant),
        then_at=first_recorded(events, check.then, participant),
        close_at=close_index(events, check.then, participant),
        attributable=not shared or _role_holders(history, entry.role) <= 1,
    )


def _unmet_condition(
    history: CaseEventHistory,
    entry: ProfileEntry,
    participant: str,
    unobservable: AbstractSet[CaseEventKind],
) -> Verdict | None:
    """Unknown when a condition is unobservable, does not apply when one is
    not in the case, else ``None``."""
    for kind in entry.all_conditions:
        if recorded_kind(kind) in unobservable:
            return Verdict.UNKNOWN
        if first_recorded(history.events, kind, participant) is None:
            return Verdict.DOES_NOT_APPLY
    return None


def _judge(
    history: CaseEventHistory,
    entry: ProfileEntry,
    participant: str,
    *,
    as_of: datetime,
    unobservable: AbstractSet[CaseEventKind],
) -> EntryVerdict:
    """*entry*'s verdict for *participant*'s case.

    The role is read first: a rule of another role does not apply to the
    participant, whatever events it needs.  Then an entry gives no verdict
    when it needs an event no case holds (CEH-11-007) or its sources set
    no number for its limit (CEH-11-010); the second still measures its
    interval, as evidence with no verdict.
    """
    if entry.role not in held_roles(history, participant):
        return EntryVerdict(key=entry.key, verdict=Verdict.DOES_NOT_APPLY)
    if entry.needs:
        return EntryVerdict(
            key=entry.key, needs=entry.needs, unlimited=entry.unlimited
        )
    unmet = _unmet_condition(history, entry, participant, unobservable)
    if unmet is not None:
        if entry.unlimited:
            return EntryVerdict(key=entry.key, unlimited=True)
        return EntryVerdict(key=entry.key, verdict=unmet)
    check = entry.check
    if isinstance(check, OrderingCheck):
        margin = desideratum_margin(
            history.events,
            check.ordered,
            participant,
            as_of=as_of,
            unobservable=unobservable,
        )
        _, after = check.ends
        verdict = ordering_verdict(
            margin,
            after_cut_off=cut_off(history.events, after.kind, participant),
        )
    elif isinstance(check, LimitCheck):
        start, end = check.start, check.end
        if isinstance(start, UnrecordedEvent) or isinstance(
            end, UnrecordedEvent
        ):  # pragma: no cover - such an end is in ``needs``, handled above
            raise TypeError(f"entry {entry.key} limits an unrecorded event")
        margin = event_margin(
            history.events,
            start,
            end,
            participant,
            notation=entry.key,
            as_of=as_of,
            clock=check.clock,
            unobservable=unobservable,
        )
        if entry.unlimited:
            return EntryVerdict(key=entry.key, unlimited=True, margin=margin)
        verdict = limit_verdict(
            margin,
            check,
            start_cut_off=cut_off(history.events, start, participant),
        )
    elif isinstance(check, PresenceByCloseCheck):
        return EntryVerdict(
            key=entry.key,
            verdict=_presence_by_close(
                history, entry, check, participant, unobservable
            ),
        )
    else:  # pragma: no cover - an entry with no check needs an event
        raise TypeError(f"entry {entry.key} has nothing to judge")
    return EntryVerdict(key=entry.key, verdict=verdict, margin=margin)


def evaluate_profile(
    profile: Profile,
    history: CaseEventHistory,
    participant: str,
    *,
    as_of: datetime,
    unobservable: AbstractSet[CaseEventKind] = frozenset(),
) -> ProfileReading:
    """*profile* read against *participant*'s view of *history*: one verdict
    per entry, in the profile's order (CEH-11-001).

    *as_of* measures an open limit, on each limit's own clock; it is never a
    clock read (ADR-0176), and on commit stamps it is no earlier than the
    history's last entry.  *unobservable* is the set of event kinds the
    source cannot observe, as ``CaseReading.unobservable_events`` declares
    it: an entry that reads one is unknown.

    Raises:
        ValueError: The interval query refuses *as_of*.
    """
    return ProfileReading(
        profile=profile.key,
        case_id=history.case_id,
        participant=participant,
        as_of=as_of,
        verdicts=tuple(
            _judge(
                history,
                entry,
                participant,
                as_of=as_of,
                unobservable=unobservable,
            )
            for entry in profile.entries
        ),
    )


__all__ = [
    "EntryVerdict",
    "ProfileReading",
    "evaluate_profile",
    "held_roles",
]
