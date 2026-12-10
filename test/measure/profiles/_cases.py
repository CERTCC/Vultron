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
"""Case event histories for the benchmark-profile tests: one event per log index,
committed that many hours into day 0; and :data:`PROGRAM`, a test-only
profile."""

from datetime import UTC, datetime, timedelta

from vultron.core.models.embargo_termination import TerminationCauseKind
from vultron.core.models.events.base import MessageSemantics
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history import (
    CaseEvent,
    CaseEventHistory,
    CaseEventKind,
    EventKind,
    ParticipantRoles,
)
from vultron.measure.ledger import LedgerSource
from vultron.measure.profiles import Profile

VENDOR = "https://example.org/actors/vendor"
OTHER_VENDOR = "https://example.org/actors/other-vendor"
REPORTER = "https://example.org/actors/reporter"
CASE_ID = "https://example.org/cases/case"

DAY0 = datetime(2026, 1, 1, tzinfo=UTC)


def at(hours: float) -> datetime:
    """*hours* into day 0."""
    return DAY0 + timedelta(hours=hours)


def event(
    kind: CaseEventKind,
    log_index: int,
    *,
    participant: str | None = None,
    hours: float | None = None,
    **fields: object,
) -> CaseEvent:
    """An event at *log_index*, committed *hours* (default *log_index*)
    hours into day 0."""
    return CaseEvent.model_validate(
        {
            "kind": kind,
            "participant": participant,
            "semantic_type": (
                MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT
            ),
            "log_index": log_index,
            "committed_at": at(log_index if hours is None else hours),
            **fields,
        }
    )


def aware(log_index: int, participant: str = VENDOR) -> CaseEvent:
    return event(CSEvent.V, log_index, participant=participant)


def accepted(log_index: int, participant: str = VENDOR) -> CaseEvent:
    return event(EventKind.REPORT_ACCEPTED, log_index, participant=participant)


def deferred(log_index: int, participant: str = VENDOR) -> CaseEvent:
    return event(EventKind.REPORT_DEFERRED, log_index, participant=participant)


def fix(
    log_index: int, participant: str = VENDOR, *, hours: float | None = None
) -> CaseEvent:
    return event(CSEvent.F, log_index, participant=participant, hours=hours)


def deployed(log_index: int, participant: str = VENDOR) -> CaseEvent:
    return event(CSEvent.D, log_index, participant=participant)


def public(log_index: int, *, hours: float | None = None) -> CaseEvent:
    return event(CSEvent.P, log_index, hours=hours)


def attacks(log_index: int, *, hours: float | None = None) -> CaseEvent:
    return event(CSEvent.A, log_index, hours=hours)


def embargo_start(log_index: int) -> CaseEvent:
    return event(
        EventKind.EMBARGO_START,
        log_index,
        embargo_id="urn:uuid:embargo",
        end_time=at(1_000),
    )


def embargo_exit(
    log_index: int,
    cause: TerminationCauseKind = TerminationCauseKind.END_TIME_REACHED,
) -> CaseEvent:
    return event(
        EventKind.EMBARGO_EXIT,
        log_index,
        embargo_id="urn:uuid:embargo",
        exit_cause={"kind": cause.value},
    )


def report_closed(log_index: int, participant: str = VENDOR) -> CaseEvent:
    return event(EventKind.REPORT_CLOSED, log_index, participant=participant)


def case_closed(log_index: int) -> CaseEvent:
    return event(EventKind.CASE_CLOSED, log_index)


def history(
    *events: CaseEvent,
    roles: dict[str, tuple[str, ...]] | None = None,
) -> CaseEventHistory:
    """A history of *events*, *roles* naming each participant's case roles
    from entry 0 (default: :data:`VENDOR` is a vendor)."""
    held = {VENDOR: ("VENDOR",)} if roles is None else roles
    return CaseEventHistory(
        case_id=CASE_ID,
        source=LedgerSource.COMPLETE_COPY,
        end_confirmed=False,
        events=list(events),
        participant_roles=[
            ParticipantRoles(participant=actor, log_index=0, roles=names)
            for actor, names in held.items()
        ],
    )


#: A test-only profile: a CVD program's own policy, as plain data.
PROGRAM = Profile.model_validate(
    {
        "key": "program",
        "title": "A CVD program's disclosure policy",
        "source": "A test-only policy",
        "entries": [
            {
                "key": "time-to-fix",
                "summary": "The vendor's fix is ready within 10 hours.",
                "role": "vendor",
                "sources": [
                    {
                        "citation": "Policy 1",
                        "legal_force": "binding provision",
                    }
                ],
                "check": {
                    "type": "limit",
                    "start": "V",
                    "end": "F",
                    "at_most": "PT10H",
                },
            },
            {
                "key": "warning-time",
                "summary": "Publication follows the fix by 5 hours or more.",
                "role": "vendor",
                "sources": [
                    {"citation": "Policy 2", "legal_force": "recital"}
                ],
                "check": {
                    "type": "limit",
                    "start": "F",
                    "end": "P",
                    "at_least": "PT5H",
                },
            },
            {
                "key": "publication-window",
                "summary": "Publication follows the fix by 1 to 10 hours.",
                "role": "vendor",
                "sources": [
                    {
                        "citation": "Policy 3",
                        "legal_force": "binding provision",
                    }
                ],
                "check": {
                    "type": "limit",
                    "start": "F",
                    "end": "P",
                    "at_least": "PT1H",
                    "at_most": "PT10H",
                },
            },
            {
                "key": "fix-before-public",
                "summary": "The fix is ready before the public learns.",
                "role": "vendor",
                "sources": [
                    {
                        "citation": "Policy 4",
                        "legal_force": "binding provision",
                    }
                ],
                "check": {
                    "type": "ordering",
                    "desideratum": r"$\evF_i \prec \evP$",
                },
            },
        ],
    }
)
