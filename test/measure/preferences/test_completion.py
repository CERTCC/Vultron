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

"""Each report closure judged against the closer's completion events (ADR-0229)."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from test.measure.history.builders import (
    REPORTER,
    VENDOR,
    Ledger,
    add_reference,
    answer_reference_offer,
    case_reference,
    offer_reference,
    status,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history import (
    CaseEvent,
    CaseEventHistory,
    CaseEventKind,
    EventKind,
)
from vultron.measure.history.reached import ParticipantRoles
from vultron.measure.ledger import LedgerSource
from vultron.measure.preferences import (
    CloseCompletion,
    CompletionEventKind,
    close_completions,
    completion_kinds,
    path_preferences,
)

_K = EventKind
_C = CompletionEventKind
_START = datetime(2026, 1, 1, tzinfo=UTC)
_VENDOR = "https://example.org/actors/vendor"
_OTHER_VENDOR = "https://example.org/actors/vendor-2"
_DEPLOYER = "https://example.org/actors/deployer"
_REPORTER = "https://example.org/actors/reporter"
_COORDINATOR = "https://example.org/actors/coordinator"
_OWNER = "https://example.org/actors/owner"
_MANAGER = "https://example.org/actors/case-actor"
_EMBARGO = "urn:uuid:embargo-1"
_REVISION = "urn:uuid:embargo-2"


def _event(
    index: int,
    kind: CaseEventKind,
    participant: str | None = None,
    **fields: Any,
) -> CaseEvent:
    return CaseEvent(
        kind=kind,
        participant=participant,
        semantic_type=MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT,
        log_index=index,
        committed_at=_START + timedelta(seconds=index),
        **fields,
    )


def _start(index: int, embargo: str = _EMBARGO, **fields: Any) -> CaseEvent:
    return _event(index, _K.EMBARGO_START, embargo_id=embargo, **fields)


def _exit(index: int, embargo: str = _EMBARGO) -> CaseEvent:
    return _event(index, _K.EMBARGO_EXIT, embargo_id=embargo)


def _closed(index: int, participant: str) -> CaseEvent:
    return _event(index, _K.REPORT_CLOSED, participant)


_ROLES = {
    _VENDOR: ("VENDOR",),
    _OTHER_VENDOR: ("VENDOR",),
    _DEPLOYER: ("DEPLOYER",),
    _REPORTER: ("REPORTER",),
    _COORDINATOR: ("COORDINATOR",),
    _OWNER: ("CASE_OWNER", "COORDINATOR"),
    _MANAGER: ("CASE_MANAGER",),
}


def _history(
    *events: CaseEvent, roles: dict[str, tuple[str, ...]] | None = None
) -> CaseEventHistory:
    held = _ROLES if roles is None else roles
    return CaseEventHistory(
        case_id="urn:uuid:case-1",
        source=LedgerSource.COMPLETE_COPY,
        end_confirmed=True,
        events=list(events),
        participant_roles=[
            ParticipantRoles(participant=p, log_index=0, roles=r)
            for p, r in held.items()
        ],
    )


def _judged(history: CaseEventHistory, participant: str) -> CloseCompletion:
    (found,) = [
        c for c in close_completions(history) if c.participant == participant
    ]
    return found


def _broken_by(
    history: CaseEventHistory, participant: str
) -> list[CompletionEventKind]:
    return [b.kind for b in _judged(history, participant).breaks]


def _vendor_to_fix(first: int = 1) -> list[CaseEvent]:
    """The vendor aware, its report valid and accepted, its fix ready."""
    return [
        _event(first, _K.REPORT_RECEIVED, _VENDOR),
        _event(first, CSEvent.V, _VENDOR),
        _event(first + 1, _K.REPORT_VALID, _VENDOR),
        _event(first + 2, _K.REPORT_ACCEPTED, _VENDOR),
        _event(first + 3, CSEvent.F, _VENDOR),
    ]


# ---------------------------------------------------------------------------
# AC-1: one history of each kind
# ---------------------------------------------------------------------------


def test_a_close_after_every_completion_event_meets_the_goal() -> None:
    history = _history(
        _start(0),
        *_vendor_to_fix(),
        _event(5, CSEvent.D, _VENDOR),
        _exit(6),
        _event(7, CSEvent.P),
        _closed(8, _VENDOR),
    )
    judged = _judged(history, _VENDOR)
    assert judged.breaks == []
    assert judged.breaks_goal is False


def test_a_close_before_a_completion_event_that_comes_later_breaks_it() -> (
    None
):
    history = _history(
        *_vendor_to_fix(), _closed(5, _VENDOR), _event(6, CSEvent.P)
    )
    judged = _judged(history, _VENDOR)
    assert judged.breaks_goal is True
    assert [b.kind for b in judged.breaks] == [_C.PUBLIC_AWARENESS]
    assert judged.breaks[0].event.log_index == 6


def test_a_close_before_an_optional_event_that_never_occurs_meets_it() -> None:
    """The vendor closes with no fix and nothing public: neither comes, so
    the close breaks nothing."""
    history = _history(
        _event(1, _K.REPORT_RECEIVED, _VENDOR),
        _event(1, CSEvent.V, _VENDOR),
        _event(2, _K.REPORT_INVALID, _VENDOR),
        _closed(3, _VENDOR),
    )
    assert _broken_by(history, _VENDOR) == []


@pytest.mark.parametrize(
    "consent",
    [False, True],
    ids=["silent close", "announced close, consent continues"],
)
def test_a_close_while_an_embargo_is_active_breaks_it(consent: bool) -> None:
    """A close under an embargo in force is broken by the embargo's exit,
    also when the closer announced it and its consent continues, as
    RMB-14-003 asks: the announcement keeps the close conforming, not the
    closer informed (ADR-0229)."""
    agreed = (
        [_event(4, _K.CONSENT_AGREED, _DEPLOYER, embargo_id=_EMBARGO)]
        if consent
        else []
    )
    history = _history(
        _start(0),
        _event(3, _K.REPORT_RECEIVED, _DEPLOYER),
        *agreed,
        _event(5, CSEvent.D, _DEPLOYER),
        _closed(6, _DEPLOYER),
        _exit(7),
    )
    assert _broken_by(history, _DEPLOYER) == [_C.EMBARGO_EXIT]


@pytest.mark.spec("CEH-13-003")
def test_a_close_before_an_exploit_or_attacks_meets_it() -> None:
    history = _history(
        *_vendor_to_fix(),
        _event(5, CSEvent.D, _VENDOR),
        _event(6, CSEvent.P),
        _closed(7, _VENDOR),
        _event(8, CSEvent.X),
        _event(9, CSEvent.A),
    )
    assert _broken_by(history, _VENDOR) == []


def test_a_report_never_closed_meets_it() -> None:
    history = _history(*_vendor_to_fix(), _event(6, CSEvent.P))
    assert close_completions(history) == []


def test_an_event_in_the_close_entry_ties_and_breaks_nothing() -> None:
    history = _history(
        *_vendor_to_fix(), _event(5, CSEvent.P), _closed(5, _VENDOR)
    )
    assert _broken_by(history, _VENDOR) == []


# ---------------------------------------------------------------------------
# AC-2: each closer's completion events follow its roles
# ---------------------------------------------------------------------------


def _busy_case() -> CaseEventHistory:
    """Everyone closes at 5, before the work of the rest of the case.

    The first vendor is aware at 1; then everyone closes; then the other
    vendor becomes aware, the first vendor's fix is ready, the deployer
    deploys and the public becomes aware.
    """
    return _history(
        _event(1, CSEvent.V, _VENDOR),
        _event(2, _K.REPORT_ACCEPTED, _VENDOR),
        _closed(5, _VENDOR),
        _closed(5, _DEPLOYER),
        _closed(5, _REPORTER),
        _closed(5, _COORDINATOR),
        _event(6, CSEvent.V, _OTHER_VENDOR),
        _event(7, CSEvent.F, _VENDOR),
        _event(8, CSEvent.D, _DEPLOYER),
        _event(9, CSEvent.P),
    )


@pytest.mark.spec("CEH-13-002")
@pytest.mark.parametrize(
    ("closer", "kinds"),
    [
        (_VENDOR, [_C.FIX_READY, _C.PUBLIC_AWARENESS]),
        (_DEPLOYER, [_C.DEPLOYED]),
        (_REPORTER, [_C.VENDOR_AWARE, _C.PUBLIC_AWARENESS]),
        (
            _COORDINATOR,
            [_C.VENDOR_AWARE, _C.FIX_READY, _C.DEPLOYED, _C.PUBLIC_AWARENESS],
        ),
    ],
    ids=["vendor", "deployer", "reporter", "coordinator"],
)
def test_each_closer_is_judged_against_its_roles_completion_events(
    closer: str, kinds: list[CompletionEventKind]
) -> None:
    assert _broken_by(_busy_case(), closer) == kinds


def test_a_vendor_is_judged_against_its_own_fix_and_deployment_only() -> None:
    history = _history(
        _event(1, CSEvent.V, _VENDOR),
        _closed(2, _VENDOR),
        _event(3, CSEvent.F, _OTHER_VENDOR),
        _event(4, CSEvent.D, _OTHER_VENDOR),
    )
    assert _broken_by(history, _VENDOR) == []


@pytest.mark.spec("CEH-13-002")
@pytest.mark.parametrize(
    ("roles", "kinds"),
    [
        (("VENDOR",), [_C.FIX_READY]),
        (("DEPLOYER", "VENDOR"), [_C.FIX_READY, _C.DEPLOYED]),
    ],
    ids=["vendor", "vendor-and-deployer"],
)
def test_a_vendors_own_deployment_counts_only_when_it_also_deploys(
    roles: tuple[str, ...], kinds: list[CompletionEventKind]
) -> None:
    """A vendor closes before its own fix and deployment.  Only a vendor
    that is also a deployer is judged against the deployment."""
    history = _history(
        _event(1, CSEvent.V, _VENDOR),
        _closed(2, _VENDOR),
        _event(3, CSEvent.F, _VENDOR),
        _event(4, CSEvent.D, _VENDOR),
        roles={_VENDOR: roles},
    )
    assert _broken_by(history, _VENDOR) == kinds


@pytest.mark.spec("CEH-13-002")
def test_a_participant_with_several_roles_takes_the_union() -> None:
    roles = {_VENDOR: ("REPORTER", "VENDOR")}
    history = _history(
        _event(1, CSEvent.V, _VENDOR),
        _closed(2, _VENDOR),
        _event(3, CSEvent.V, _OTHER_VENDOR),
        _event(4, CSEvent.F, _VENDOR),
        roles=roles,
    )
    assert _broken_by(history, _VENDOR) == [_C.VENDOR_AWARE, _C.FIX_READY]
    assert completion_kinds(roles[_VENDOR]) == (
        completion_kinds(("REPORTER",)) | completion_kinds(("VENDOR",))
    )


def test_the_roles_at_the_close_decide_the_set() -> None:
    history = CaseEventHistory(
        case_id="urn:uuid:case-1",
        source=LedgerSource.COMPLETE_COPY,
        end_confirmed=True,
        events=[_closed(2, _REPORTER), _event(3, CSEvent.V, _VENDOR)],
        participant_roles=[
            ParticipantRoles(participant=_REPORTER, log_index=0, roles=()),
            ParticipantRoles(
                participant=_REPORTER, log_index=5, roles=("REPORTER",)
            ),
        ],
    )
    judged = _judged(history, _REPORTER)
    assert judged.roles == ()
    assert judged.breaks == []


def test_every_closer_has_the_embargo_exit() -> None:
    roles = {_DEPLOYER: ("OBSERVER",)}
    history = _history(_start(0), _closed(3, _DEPLOYER), _exit(4), roles=roles)
    assert _broken_by(history, _DEPLOYER) == [_C.EMBARGO_EXIT]


@pytest.mark.spec("CEH-13-005")
def test_the_case_owner_and_the_case_manager_are_not_judged() -> None:
    history = _history(
        _event(1, CSEvent.V, _VENDOR),
        _closed(2, _VENDOR),
        _event(3, _K.CASE_CLOSED),
        _closed(3, _OWNER),
        _closed(4, _MANAGER),
    )
    assert [c.participant for c in close_completions(history)] == [_VENDOR]


# ---------------------------------------------------------------------------
# AC-4: which events broke a close
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-13-005")
def test_a_break_names_the_event_and_whose_it_is() -> None:
    (judged,) = [
        c
        for c in close_completions(_busy_case())
        if c.participant == _COORDINATOR
    ]
    assert [(b.event.log_index, b.participant) for b in judged.breaks] == [
        (6, _OTHER_VENDOR),
        (7, _VENDOR),
        (8, _DEPLOYER),
        (9, None),
    ]


def test_public_awareness_comes_no_later_than_a_public_exploit() -> None:
    """An exploit made public brings public awareness in the same write
    (CSB-13-001), so the history's ``X`` breaks the close as ``P`` would."""
    history = _history(
        *_vendor_to_fix(), _closed(5, _VENDOR), _event(6, CSEvent.X)
    )
    (broke,) = _judged(history, _VENDOR).breaks
    assert (broke.kind, broke.event.kind) == (_C.PUBLIC_AWARENESS, CSEvent.X)


def test_a_public_signal_ends_the_embargo_as_the_scoring_places_it() -> None:
    """Public awareness leaves no room for an embargo (CSB-18-002), so a
    close after it is not under the embargo, though the ledger records its
    exit later; a close before it is broken at the signal."""
    roles = {_DEPLOYER: ("DEPLOYER",), _OTHER_VENDOR: ("DEPLOYER",)}
    history = _history(
        _start(0),
        _closed(2, _OTHER_VENDOR),
        _event(3, CSEvent.P),
        _closed(4, _DEPLOYER),
        _exit(5),
        roles=roles,
    )
    (broke,) = _judged(history, _OTHER_VENDOR).breaks
    assert (broke.kind, broke.event.log_index) == (_C.EMBARGO_EXIT, 3)
    assert _broken_by(history, _DEPLOYER) == []


def test_a_revision_continues_the_embargo_it_replaces() -> None:
    history = _history(
        _start(0),
        _closed(2, _DEPLOYER),
        _start(3, _REVISION, replaces_embargo_id=_EMBARGO),
        _exit(4, _REVISION),
    )
    (broke,) = _judged(history, _DEPLOYER).breaks
    assert broke.event.log_index == 4


def test_an_embargo_that_starts_after_the_close_is_not_the_closers() -> None:
    """Only the exit of an embargo in force while the closer took part
    counts; one that starts after the close was never in force for it."""
    history = _history(_closed(1, _DEPLOYER), _start(2), _exit(3))
    assert _broken_by(history, _DEPLOYER) == []


def test_an_embargo_still_in_force_breaks_the_close_only_once_it_exits() -> (
    None
):
    """Only the completion events the history contains count: an exit not
    yet recorded breaks nothing yet."""
    history = _history(_start(0), _closed(2, _DEPLOYER))
    assert _broken_by(history, _DEPLOYER) == []


def test_the_path_preferences_hold_each_judged_close() -> None:
    history = _busy_case()
    assert path_preferences(history).closures == close_completions(history)


def test_observed_attacks_end_the_embargo_but_make_nothing_public() -> None:
    """Attacks leave no room for an embargo (CSB-18-004), so they end it,
    but they are not public awareness."""
    history = _history(
        _start(0),
        _event(1, CSEvent.V, _VENDOR),
        _closed(2, _VENDOR),
        _event(3, CSEvent.A),
    )
    (broke,) = _judged(history, _VENDOR).breaks
    assert (broke.kind, broke.event.kind) == (_C.EMBARGO_EXIT, CSEvent.A)


def test_an_embargo_start_after_a_public_signal_starts_no_embargo() -> None:
    history = _history(
        _event(1, CSEvent.P), _start(2), _closed(3, _DEPLOYER), _exit(4)
    )
    assert _broken_by(history, _DEPLOYER) == []


def test_an_exit_of_another_embargo_leaves_the_one_in_force_open() -> None:
    history = _history(
        _start(0), _closed(1, _DEPLOYER), _exit(2, _REVISION), _exit(3)
    )
    (broke,) = _judged(history, _DEPLOYER).breaks
    assert broke.event.log_index == 3


def test_only_a_participants_first_close_is_judged() -> None:
    history = _history(
        _event(1, CSEvent.V, _VENDOR),
        _closed(2, _VENDOR),
        _event(3, CSEvent.F, _VENDOR),
        _closed(4, _VENDOR),
    )
    (judged,) = close_completions(history)
    assert judged.close.log_index == 2
    assert [b.kind for b in judged.breaks] == [_C.FIX_READY]


def test_a_fix_implies_its_vendor_was_aware() -> None:
    """A vendor's fix implies it was aware, observed or not, so the
    awareness is read at the fix's entry."""
    history = _history(_closed(1, _REPORTER), _event(2, CSEvent.F, _VENDOR))
    (broke,) = _judged(history, _REPORTER).breaks
    assert (broke.kind, broke.event.log_index, broke.participant) == (
        _C.VENDOR_AWARE,
        2,
        _VENDOR,
    )


def test_an_implied_event_recorded_earlier_is_read_where_recorded() -> None:
    history = _history(
        _event(1, CSEvent.V, _OTHER_VENDOR),
        _closed(2, _REPORTER),
        _event(3, CSEvent.F, _OTHER_VENDOR),
    )
    assert _broken_by(history, _REPORTER) == []


# ---------------------------------------------------------------------------
# The publication events (#6918)
# ---------------------------------------------------------------------------


def _published(
    index: int, kind: EventKind, published_by: str | None = None
) -> CaseEvent:
    """A defensive fact read from an admitted reference whose resource
    *published_by* published, as the reference states (CEH-04-035)."""
    return CaseEvent(
        kind=kind,
        semantic_type=MessageSemantics.ADD_CASE_REFERENCE_TO_CASE,
        log_index=index,
        committed_at=_START + timedelta(seconds=index),
        reference_id=f"urn:uuid:ref-{index}",
        published_by=published_by,
    )


@pytest.mark.spec("CEH-13-002")
def test_a_vendor_close_before_its_fix_is_published_breaks_the_goal() -> None:
    history = _history(
        *_vendor_to_fix(),
        _event(5, CSEvent.P),
        _closed(6, _VENDOR),
        _published(7, _K.FIX_PUBLISHED, _VENDOR),
    )
    (found,) = _judged(history, _VENDOR).breaks
    assert found.kind is _C.FIX_PUBLISHED
    assert found.participant is None


@pytest.mark.spec("CEH-13-002")
def test_a_published_fix_is_the_vendors_whoever_its_reference_names() -> None:
    """The history emits one published fix per case, and its patch
    reference names no vendor whose fix it is, so a patch whose reference
    names the reporter still counts for the vendor."""
    history = _history(
        *_vendor_to_fix(),
        _event(5, CSEvent.P),
        _closed(6, _VENDOR),
        _published(7, _K.FIX_PUBLISHED, _REPORTER),
    )
    assert _broken_by(history, _VENDOR) == [_C.FIX_PUBLISHED]


@pytest.mark.spec("CEH-13-002")
def test_a_close_where_no_mitigation_was_ever_published_meets_the_goal() -> (
    None
):
    """A mitigation that was never needed breaks nothing (ADR-0229); the
    same close before the vendor's own later mitigation breaks the goal."""
    events = [
        *_vendor_to_fix(),
        _event(5, CSEvent.P),
        _published(6, _K.FIX_PUBLISHED, _VENDOR),
        _closed(7, _VENDOR),
    ]
    assert _judged(_history(*events), _VENDOR).breaks == []
    later = _history(*events, _published(8, _K.MITIGATION_PUBLISHED, _VENDOR))
    assert _broken_by(later, _VENDOR) == [_C.MITIGATION_PUBLISHED]


@pytest.mark.spec("CEH-13-002")
def test_a_vendor_close_after_its_fix_is_published_meets_the_goal() -> None:
    history = _history(
        *_vendor_to_fix(),
        _event(5, CSEvent.P),
        _published(6, _K.FIX_PUBLISHED, _REPORTER),
        _closed(7, _VENDOR),
    )
    assert _judged(history, _VENDOR).breaks == []


@pytest.mark.spec("CEH-13-002")
@pytest.mark.parametrize(
    ("fact", "kind"),
    [
        (_K.MITIGATION_PUBLISHED, _C.MITIGATION_PUBLISHED),
        (_K.DETECTION_PUBLISHED, _C.DETECTION_PUBLISHED),
    ],
    ids=["mitigation", "detection"],
)
@pytest.mark.parametrize(
    "closer", [_VENDOR, _DEPLOYER, _REPORTER], ids=lambda c: c.rsplit("/")[-1]
)
def test_a_published_mitigation_or_detection_is_its_publishers(
    closer: str, fact: EventKind, kind: CompletionEventKind
) -> None:
    """Whatever its roles, a closer is judged against the mitigation or
    detection it published, and not against another participant's."""
    own = _history(_closed(2, closer), _published(3, fact, closer))
    (found,) = _judged(own, closer).breaks
    assert (found.kind, found.participant) == (kind, closer)
    other = _history(_closed(2, closer), _published(3, fact, _OTHER_VENDOR))
    assert _broken_by(other, closer) == []


@pytest.mark.spec("CEH-13-002")
def test_a_publication_with_no_known_publisher_is_no_closers_own() -> None:
    history = _history(
        _closed(2, _REPORTER), _published(3, _K.MITIGATION_PUBLISHED)
    )
    assert _broken_by(history, _REPORTER) == []


@pytest.mark.spec("CEH-13-002")
def test_a_coordinator_waits_for_every_publication_in_the_case() -> None:
    history = _history(
        _closed(2, _COORDINATOR),
        _published(3, _K.MITIGATION_PUBLISHED, _VENDOR),
        _published(4, _K.DETECTION_PUBLISHED),
        _published(5, _K.FIX_PUBLISHED, _REPORTER),
    )
    found = _judged(history, _COORDINATOR).breaks
    assert [(b.kind, b.participant) for b in found] == [
        (_C.MITIGATION_PUBLISHED, _VENDOR),
        (_C.DETECTION_PUBLISHED, None),
        (_C.FIX_PUBLISHED, None),
    ]


@pytest.mark.spec("CEH-13-002")
def test_only_a_vendor_and_a_coordinator_wait_for_the_published_fix() -> None:
    history = _history(
        _closed(2, _DEPLOYER),
        _closed(2, _REPORTER),
        _published(3, _K.FIX_PUBLISHED, _VENDOR),
    )
    assert _broken_by(history, _DEPLOYER) == []
    assert _broken_by(history, _REPORTER) == []


@pytest.mark.spec("CEH-13-002")
def test_a_coordinators_own_publication_is_held_once() -> None:
    """A Coordinator waits for every participant's mitigation, its own
    among them, so its set holds the kind once."""
    kinds = completion_kinds(("COORDINATOR",))
    mitigation = [k for k in kinds if k[0] is _C.MITIGATION_PUBLISHED]
    assert len(mitigation) == 1
    history = _history(
        _closed(2, _COORDINATOR),
        _published(3, _K.MITIGATION_PUBLISHED, _COORDINATOR),
    )
    assert _broken_by(history, _COORDINATOR) == [_C.MITIGATION_PUBLISHED]


@pytest.mark.spec("CEH-13-002")
def test_a_publication_before_the_close_breaks_nothing() -> None:
    history = _history(
        _published(1, _K.MITIGATION_PUBLISHED, _VENDOR),
        _closed(2, _VENDOR),
    )
    assert _broken_by(history, _VENDOR) == []


@pytest.mark.spec("CEH-13-002", "CEH-04-035")
def test_a_close_waits_for_the_mitigation_its_closer_published_in_the_ledger() -> (
    None
):
    """From the ledger: a vendor publishes a workaround and a reporter
    offers a reference to it.  The vendor and the reporter close first, so
    the publication comes after both closes; it holds back the vendor's
    close, the publisher the reference states, and not the reporter's, the
    participant that offered it."""
    ledger = Ledger()
    ledger.standard_genesis()
    ledger.add_status(REPORTER, status("reporter-c", REPORTER, "CLOSED"))
    ledger.add_status(
        VENDOR,
        status("vendor-c", VENDOR, "CLOSED", roles=("VENDOR",)),
    )
    reference = case_reference(
        "urn:uuid:ref-m",
        "mitigation",
        visibility="public_not_disclosing",
        publisher=VENDOR,
    )
    offer = offer_reference(ledger, REPORTER, reference)
    answer_reference_offer(ledger, offer, admit=True)
    add_reference(ledger, reference)
    history = ledger.history()

    vendor = [(b.kind, b.participant) for b in _judged(history, VENDOR).breaks]
    reporter = [
        (b.kind, b.participant) for b in _judged(history, REPORTER).breaks
    ]

    assert (_C.MITIGATION_PUBLISHED, VENDOR) in vendor
    assert _C.MITIGATION_PUBLISHED not in [kind for kind, _ in reporter]
