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

"""``store_carried_embargo``: a received case's embargo is held first (EMB-18-003)."""

from collections.abc import Generator
from datetime import UTC, datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from test.support.case_owner import CASE_OWNER_ID
from test.support.embargo_register import register
from test.support.future_dates import days_from_now
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.core.behaviors.embargo.nodes.relay_effect import (
    _store_carried_embargo,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.report import VulnerabilityReport
from vultron.core.services.carried_embargo import (
    carried_entry_embargo,
    create_held_embargo,
    entry_embargo,
    start_held_embargo,
    start_held_embargoes_as_registered,
    store_carried_embargo,
)
from vultron.core.services.embargo_lifecycle.creation import (
    persist_creation_time_embargo,
)
from vultron.core.services.embargo_ordering import read_embargo_event
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.errors import VultronNotFoundError, VultronValidationError

_ACTOR = "https://example.org/actors/receiver"
_CASE = "https://example.org/cases/carried"


def _embargo() -> EmbargoEvent:
    return make(
        EmbargoEvent,
        id_=f"{_CASE}/embargo_events/e1",
        context=_CASE,
        end_time=days_from_now(45),
    )


@pytest.fixture
def dl() -> Generator[SqliteDataLayer]:
    reset_datalayer(_ACTOR)
    store = SqliteDataLayer("sqlite:///:memory:", actor_id=_ACTOR)
    store.clear_all()
    try:
        yield store
    finally:
        store.close()
        reset_datalayer(_ACTOR)


def test_a_case_with_no_embargo_needs_nothing(dl: SqliteDataLayer) -> None:
    store_carried_embargo(
        make(
            VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=_CASE, name="c"
        ),
        dl,
    )

    assert dl.list_objects("EmbargoEvent") == []


@pytest.mark.spec("EMB-18-003")
def test_an_inline_embargo_is_stored_as_its_own_record(
    dl: SqliteDataLayer,
) -> None:
    embargo = _embargo()
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=_CASE,
        name="c",
        embargo_register=register(active=embargo),
    )

    store_carried_embargo(case, dl)

    assert isinstance(dl.read(embargo.id_), EmbargoEvent)


def test_the_held_record_is_the_embargos_terms_without_register_state(
    dl: SqliteDataLayer,
) -> None:
    """The register's copy is ``ACTIVE``; the held record carries no state,
    so every store holds the same record (ADR-0202)."""
    embargo = _embargo()
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=_CASE,
        name="c",
        embargo_register=register(active=embargo),
    )
    active = case.active_embargo
    assert active is not None
    assert active.status is EmbargoRegisterStatus.ACTIVE

    store_carried_embargo(case, dl)

    assert dl.read(embargo.id_) == active.with_register_state()


def _active_copy() -> EmbargoEvent:
    """An embargo as the register holds it: ``ACTIVE``."""
    active = _embargo().with_register_state(EmbargoRegisterStatus.ACTIVE)
    assert active.status is EmbargoRegisterStatus.ACTIVE
    return active


def test_a_held_record_is_created_without_register_state(
    dl: SqliteDataLayer,
) -> None:
    """The one writer of a held record strips the register state, so a
    register copy carried by a ledger entry never lands in the store
    (ADR-0202)."""
    active = _active_copy()

    create_held_embargo(dl, active)

    assert dl.read(active.id_) == active.with_register_state()


def test_the_creation_time_embargo_is_held_without_register_state(
    dl: SqliteDataLayer,
) -> None:
    """``persist_creation_time_embargo`` holds the terms only (ADR-0202)."""
    active = _active_copy()

    persist_creation_time_embargo(dl, active, _CASE)

    assert dl.read(active.id_) == active.with_register_state()


def test_a_relayed_embargo_is_held_without_register_state(
    dl: SqliteDataLayer,
) -> None:
    """A replica copying a ledger entry holds the terms only (ADR-0202)."""
    active = _active_copy()

    _store_carried_embargo(dl, active)

    assert dl.read(active.id_) == active.with_register_state()


@pytest.mark.spec("EMB-18-003")
@pytest.mark.spec("EMB-18-004")
@pytest.mark.spec("EMB-18-012")
def test_an_inline_embargo_of_another_case_is_refused_unstored(
    dl: SqliteDataLayer,
) -> None:
    """A sender cannot plant another case's embargo under its id."""
    other_case = "https://example.org/cases/other"
    foreign = make(
        EmbargoEvent,
        id_=f"{other_case}/embargo_events/e1",
        context=other_case,
        end_time=days_from_now(45),
    )
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=_CASE,
        name="c",
        embargo_register=register(active=foreign),
    )

    with pytest.raises(VultronValidationError, match=other_case):
        store_carried_embargo(case, dl)

    assert dl.read(foreign.id_) is None


@pytest.mark.spec("EMB-18-003")
def test_read_embargo_event_returns_the_held_record(
    dl: SqliteDataLayer,
) -> None:
    embargo = _embargo()
    dl.create(embargo)

    assert read_embargo_event(dl, embargo.id_).id_ == embargo.id_


@pytest.mark.spec("EMB-18-003")
def test_read_embargo_event_refuses_an_unheld_id(dl: SqliteDataLayer) -> None:
    with pytest.raises(VultronNotFoundError):
        read_embargo_event(dl, f"{_CASE}/embargo_events/missing")


def _snapshot(**overrides: object) -> dict[str, object]:
    embargo = _embargo()
    return {
        "type": "EmbargoEvent",
        "published": "2026-01-01T00:00:00+00:00",
        "id": embargo.id_,
        "context": _CASE,
        "endTime": embargo.end_time.isoformat(),
        **overrides,
    }


@pytest.mark.spec("EMB-18-003")
@pytest.mark.parametrize("key", ["id", "id_"])
def test_an_entrys_inline_embargo_is_returned_unstored(
    dl: SqliteDataLayer, key: str
) -> None:
    snapshot = _snapshot()
    embargo_id = _embargo().id_
    del snapshot["id"]
    snapshot[key] = embargo_id

    embargo = carried_entry_embargo(dl, _CASE, snapshot)

    assert isinstance(embargo, EmbargoEvent)
    assert embargo.id_ == embargo_id
    assert dl.read(embargo_id) is None


@pytest.mark.spec("EMB-18-003")
@pytest.mark.parametrize("as_reference", [True, False])
def test_an_entrys_embargo_the_store_holds_needs_nothing(
    dl: SqliteDataLayer, as_reference: bool
) -> None:
    embargo = _embargo()
    dl.create(embargo)
    data: object = embargo.id_ if as_reference else _snapshot()

    assert carried_entry_embargo(dl, _CASE, data) is None


@pytest.mark.spec("EMB-18-003")
@pytest.mark.parametrize("data", [None, "", {}, {"id": ""}, {"type": "x"}])
def test_an_entry_naming_no_embargo_is_refused(
    dl: SqliteDataLayer, data: object
) -> None:
    with pytest.raises(VultronValidationError, match="names no embargo"):
        carried_entry_embargo(dl, _CASE, data)


@pytest.mark.spec("EMB-18-003")
def test_an_entrys_bare_reference_the_store_lacks_is_refused(
    dl: SqliteDataLayer,
) -> None:
    missing = f"{_CASE}/embargo_events/missing"

    with pytest.raises(VultronNotFoundError) as excinfo:
        carried_entry_embargo(dl, _CASE, missing)

    assert excinfo.value.resource_id == missing


@pytest.mark.spec("EMB-18-003")
def test_an_entrys_malformed_inline_embargo_is_refused(
    dl: SqliteDataLayer,
) -> None:
    with pytest.raises(VultronValidationError, match="malformed"):
        carried_entry_embargo(dl, _CASE, _snapshot(endTime="not a time"))


@pytest.mark.spec("EMB-18-003")
@pytest.mark.spec("EMB-18-004")
def test_an_entrys_inline_embargo_of_another_case_is_refused(
    dl: SqliteDataLayer,
) -> None:
    other_case = "https://example.org/cases/other"

    with pytest.raises(VultronValidationError, match=other_case):
        carried_entry_embargo(dl, _CASE, _snapshot(context=other_case))


@pytest.mark.spec("EMB-18-003")
def test_an_entry_naming_a_held_non_embargo_record_is_refused(
    dl: SqliteDataLayer,
) -> None:
    report = make(
        VulnerabilityReport,
        id_="https://example.org/reports/r2",
        name="r",
        content="c",
    )
    dl.create(report)

    with pytest.raises(VultronValidationError):
        carried_entry_embargo(dl, _CASE, report.id_)


@pytest.mark.spec("EMB-18-003")
@pytest.mark.spec("CM-23-016")
def test_an_entrys_inline_embargo_is_copied_as_carried_not_as_held(
    dl: SqliteDataLayer,
) -> None:
    """The register copies the CASE_MANAGER's record, not a local copy."""
    held = _embargo()
    dl.create(held)

    embargo = entry_embargo(dl, _CASE, _snapshot(content="Terms"))

    assert embargo.content == "Terms"
    assert held.content is None


@pytest.mark.spec("EMB-18-003")
def test_an_entrys_bare_reference_reads_the_held_embargo(
    dl: SqliteDataLayer,
) -> None:
    held = _embargo()
    dl.create(held)

    assert entry_embargo(dl, _CASE, held.id_).id_ == held.id_


@pytest.mark.spec("EMB-18-003")
def test_an_entrys_unheld_bare_reference_is_not_found(
    dl: SqliteDataLayer,
) -> None:
    with pytest.raises(VultronNotFoundError):
        entry_embargo(dl, _CASE, f"{_CASE}/embargo_events/missing")


@pytest.mark.spec("EMB-18-004")
def test_an_entrys_copied_embargo_of_another_case_is_refused(
    dl: SqliteDataLayer,
) -> None:
    other_case = "https://example.org/cases/other"

    with pytest.raises(VultronValidationError, match=other_case):
        entry_embargo(dl, _CASE, _snapshot(context=other_case))


_OTHER_CASE = "https://example.org/cases/other"


def _held_for_other_case(dl: SqliteDataLayer) -> EmbargoEvent:
    """Store, under this case's embargo id, a record of another case."""
    foreign = make(
        EmbargoEvent,
        id_=_embargo().id_,
        context=_OTHER_CASE,
        end_time=days_from_now(45),
    )
    dl.create(foreign)
    return foreign


@pytest.mark.spec("EMB-18-004")
@pytest.mark.spec("EMB-18-012")
def test_a_case_naming_a_held_embargo_of_another_case_is_refused_unwritten(
    dl: SqliteDataLayer,
) -> None:
    """A registered embargo whose held record is another case's."""
    foreign = _held_for_other_case(dl)
    active = _embargo()
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=_CASE,
        name="c",
        embargo_register=register(active=active),
    )

    with pytest.raises(VultronValidationError, match=_OTHER_CASE):
        store_carried_embargo(case, dl)

    assert read_embargo_event(dl, foreign.id_).context == _OTHER_CASE
    assert len(dl.list_objects("EmbargoEvent")) == 1


@pytest.mark.spec("EMB-18-004")
@pytest.mark.parametrize("as_reference", [True, False])
def test_an_entry_naming_a_held_embargo_of_another_case_is_refused(
    dl: SqliteDataLayer, as_reference: bool
) -> None:
    foreign = _held_for_other_case(dl)
    data: object = foreign.id_ if as_reference else _snapshot()

    with pytest.raises(VultronValidationError, match=_OTHER_CASE):
        carried_entry_embargo(dl, _CASE, data)


@pytest.mark.spec("EMB-18-004")
@pytest.mark.parametrize("as_reference", [True, False])
def test_an_entrys_copied_held_embargo_of_another_case_is_refused(
    dl: SqliteDataLayer, as_reference: bool
) -> None:
    foreign = _held_for_other_case(dl)
    data: object = foreign.id_ if as_reference else _snapshot()

    with pytest.raises(VultronValidationError, match=_OTHER_CASE):
        entry_embargo(dl, _CASE, data)


_REPORT = "https://example.org/reports/carried-report"
_OTHER_REPORT = "https://example.org/reports/other-report"


def _held_for_report(dl: SqliteDataLayer, report_id: str) -> EmbargoEvent:
    """Store a Reporter's pre-case proposal, about *report_id* (EP-04-009)."""
    proposal = make(
        EmbargoEvent,
        id_=_embargo().id_,
        context=report_id,
        end_time=days_from_now(45),
    )
    dl.create(proposal)
    return proposal


def _case_with_report(
    active: EmbargoEvent | str, *, inline_report: bool = False
) -> VulnerabilityCase:
    """This case, holding ``_REPORT`` by id or as an inline report."""
    report: VulnerabilityReport | str = (
        make(VulnerabilityReport, id_=_REPORT, name="r", content="c")
        if inline_report
        else _REPORT
    )
    return make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=_CASE,
        name="c",
        vulnerability_reports=[report],
        embargo_register=register(active=active),
    )


@pytest.mark.spec("EMB-18-004")
@pytest.mark.spec("EP-04-009")
@pytest.mark.spec("EP-04-021")
@pytest.mark.parametrize("inline_report", [False, True])
def test_a_held_proposal_about_the_cases_own_report_is_accepted(
    dl: SqliteDataLayer, inline_report: bool
) -> None:
    """The Reporter holds its proposal about the report the case holds."""
    proposal = _held_for_report(dl, _REPORT)

    store_carried_embargo(
        _case_with_report(
            _embargo(),
            inline_report=inline_report,
        ),
        dl,
    )

    assert read_embargo_event(dl, proposal.id_).context == _REPORT


@pytest.mark.spec("EMB-18-004")
def test_a_held_proposal_about_another_cases_report_is_refused(
    dl: SqliteDataLayer,
) -> None:
    _held_for_report(dl, _OTHER_REPORT)

    with pytest.raises(VultronValidationError, match=_OTHER_REPORT):
        store_carried_embargo(
            _case_with_report(_embargo()),
            dl,
        )

    assert len(dl.list_objects("EmbargoEvent")) == 1


@pytest.mark.spec("EMB-18-004")
def test_an_inline_embargo_about_another_cases_report_is_refused_unstored(
    dl: SqliteDataLayer,
) -> None:
    foreign = make(
        EmbargoEvent,
        id_=f"{_CASE}/embargo_events/e1",
        context=_OTHER_REPORT,
        end_time=days_from_now(45),
    )

    with pytest.raises(VultronValidationError, match=_OTHER_REPORT):
        store_carried_embargo(_case_with_report(foreign), dl)

    assert dl.read(foreign.id_) is None


@pytest.mark.spec("EMB-18-004")
@pytest.mark.spec("EP-04-009")
@pytest.mark.parametrize("as_reference", [True, False])
def test_an_entry_naming_a_held_proposal_about_the_cases_report_is_accepted(
    dl: SqliteDataLayer, as_reference: bool
) -> None:
    """The ledger helpers read the report ids from the stored case."""
    dl.create(_case_with_report(_embargo().id_))
    proposal = _held_for_report(dl, _REPORT)
    data: object = proposal.id_ if as_reference else _snapshot()

    assert carried_entry_embargo(dl, _CASE, data) is None
    assert entry_embargo(dl, _CASE, data).id_ == proposal.id_


@pytest.mark.spec("EMB-18-004")
@pytest.mark.parametrize("as_reference", [True, False])
def test_an_entry_naming_a_held_proposal_about_another_report_is_refused(
    dl: SqliteDataLayer, as_reference: bool
) -> None:
    dl.create(_case_with_report(_embargo().id_))
    proposal = _held_for_report(dl, _OTHER_REPORT)
    data: object = proposal.id_ if as_reference else _snapshot()

    with pytest.raises(VultronValidationError, match=_OTHER_REPORT):
        carried_entry_embargo(dl, _CASE, data)
    with pytest.raises(VultronValidationError, match=_OTHER_REPORT):
        entry_embargo(dl, _CASE, data)


@pytest.mark.spec("EMB-18-004")
@pytest.mark.spec("EP-04-009")
def test_an_inline_embargo_about_the_cases_report_is_stored(
    dl: SqliteDataLayer,
) -> None:
    """With nothing held, an inline copy about the case's report is stored."""
    carried = make(
        EmbargoEvent,
        id_=_embargo().id_,
        context=_REPORT,
        end_time=days_from_now(45),
    )

    store_carried_embargo(_case_with_report(carried), dl)

    assert read_embargo_event(dl, carried.id_).context == _REPORT


@pytest.mark.spec("EMB-18-004")
@pytest.mark.spec("EP-04-009")
def test_an_entrys_inline_embargo_about_the_cases_report_is_accepted(
    dl: SqliteDataLayer,
) -> None:
    """The entry helpers read the report from the stored case."""
    dl.create(_case_with_report(_embargo().id_))
    data = _snapshot(context=_REPORT)

    carried = carried_entry_embargo(dl, _CASE, data)
    assert carried is not None
    assert carried.context == _REPORT
    assert entry_embargo(dl, _CASE, data).context == _REPORT


@pytest.mark.spec("EMB-18-004")
@pytest.mark.parametrize("as_reference", [True, False])
def test_an_entry_on_a_case_not_held_accepts_no_report_context(
    dl: SqliteDataLayer, as_reference: bool
) -> None:
    """A store without the case knows none of its reports."""
    proposal = _held_for_report(dl, _REPORT)
    data: object = proposal.id_ if as_reference else _snapshot(context=_REPORT)

    with pytest.raises(VultronValidationError, match=_REPORT):
        carried_entry_embargo(dl, _CASE, data)
    with pytest.raises(VultronValidationError, match=_REPORT):
        entry_embargo(dl, _CASE, data)


@pytest.mark.spec("EMB-18-004")
@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"context": _OTHER_CASE}, id="another-case"),
        pytest.param({"endTime": "not a time"}, id="malformed"),
    ],
)
def test_an_entrys_bad_inline_copy_is_refused_though_the_record_is_held(
    dl: SqliteDataLayer, overrides: dict[str, object]
) -> None:
    """The inline copy is checked even when this case's record is held."""
    dl.create(_embargo())

    with pytest.raises(VultronValidationError):
        carried_entry_embargo(dl, _CASE, _snapshot(**overrides))
    with pytest.raises(VultronValidationError):
        entry_embargo(dl, _CASE, _snapshot(**overrides))


def _case_naming(embargo: EmbargoEvent | str) -> VulnerabilityCase:
    return make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=_CASE,
        name="c",
        embargo_register=register(active=embargo),
    )


@pytest.mark.spec("EMB-18-003")
@pytest.mark.spec("EMB-18-004")
@pytest.mark.parametrize(
    ("named", "error"),
    [
        pytest.param(
            make(
                EmbargoEvent,
                id_="https://example.org/cases/other/embargo_events/e1",
                context="https://example.org/cases/other",
                end_time=days_from_now(45),
            ),
            VultronValidationError,
            id="inline-of-another-case",
        ),
    ],
)
def test_the_hold_refuses_and_writes_nothing(
    dl: SqliteDataLayer,
    named: EmbargoEvent | str,
    error: type[Exception],
) -> None:
    case = _case_naming(named)

    with pytest.raises(error):
        store_carried_embargo(case, dl)

    assert dl.list_objects("EmbargoEvent") == []


def _held_proposal(dl: SqliteDataLayer, start: datetime) -> EmbargoEvent:
    """Store the embargo's record as proposed, starting at *start*."""
    embargo = make(
        EmbargoEvent,
        id_=f"{_CASE}/embargo_events/e1",
        context=_CASE,
        start_time=start,
        end_time=days_from_now(45),
    )
    dl.save(embargo)
    return embargo


@pytest.mark.spec("VP-05-003")
def test_a_held_record_that_already_starts_then_is_not_written(
    dl: SqliteDataLayer,
) -> None:
    """A redelivered activation writes nothing: the record starts then."""
    start = datetime(2026, 4, 5, 6, 7, 8, tzinfo=UTC)
    embargo = _held_proposal(dl, start)
    spy = MagicMock(wraps=dl)

    start_held_embargo(spy, embargo.id_, start)

    spy.save.assert_not_called()


@pytest.mark.spec("CS-13-005")
@pytest.mark.spec("CS-13-007")
def test_a_held_record_at_the_same_instant_at_another_offset_is_restarted(
    dl: SqliteDataLayer,
) -> None:
    """The record takes the start at the offset the activation was sent
    with, so every node stores one string for it."""
    sent = datetime(2026, 4, 5, 7, 0, tzinfo=timezone(timedelta(hours=-5)))
    embargo = _held_proposal(dl, sent.astimezone(UTC))

    start_held_embargo(dl, embargo.id_, sent)

    held = read_embargo_event(dl, embargo.id_).start_time
    assert held is not None
    assert held.isoformat() == sent.isoformat()


@pytest.mark.spec("VP-05-003")
@pytest.mark.spec("CM-23-016")
@pytest.mark.parametrize(
    "status",
    [
        EmbargoRegisterStatus.ACTIVE,
        EmbargoRegisterStatus.SUPERSEDED,
        EmbargoRegisterStatus.TERMINATED,
    ],
)
def test_a_case_copy_restarts_the_held_record_of_an_activated_embargo(
    dl: SqliteDataLayer, status: EmbargoRegisterStatus
) -> None:
    """A replica holding the proposal's record adopts a copy whose register
    shows the embargo activated later: the record starts with its entry,
    whether it is still in force or was since replaced or ended."""
    proposed_at = datetime(2026, 4, 5, 6, 7, 8, tzinfo=UTC)
    accepted_at = proposed_at + timedelta(days=1)
    embargo = _held_proposal(dl, proposed_at)
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=_CASE,
        name="c",
        embargo_register=_register_with(embargo, status, accepted_at),
    )

    start_held_embargoes_as_registered(dl, case)

    assert read_embargo_event(dl, embargo.id_).start_time == accepted_at


def _register_with(
    embargo: EmbargoEvent, status: EmbargoRegisterStatus, start: datetime
) -> list[EmbargoEvent]:
    """A register holding *embargo* at *status*, activated at *start*.

    A ``SUPERSEDED`` entry needs the ``ACTIVE`` one that replaced it.
    """
    if status is EmbargoRegisterStatus.SUPERSEDED:
        successor = make(
            EmbargoEvent,
            id_=f"{_CASE}/embargo_events/successor",
            context=_CASE,
            end_time=days_from_now(30),
        ).with_register_state(
            EmbargoRegisterStatus.ACTIVE,
            replaces=embargo.id_,
            start_time=start + timedelta(days=1),
        )
        return [
            embargo.with_register_state(status, start_time=start),
            successor,
        ]
    termination = (
        EmbargoTermination.other()
        if status is EmbargoRegisterStatus.TERMINATED
        else None
    )
    return [
        embargo.with_register_state(
            status, start_time=start, termination=termination
        )
    ]


def test_a_case_copy_leaves_proposals_and_unheld_records_alone(
    dl: SqliteDataLayer,
) -> None:
    """Only an activation sets a start, and an unheld record stays absent."""
    proposed_at = datetime(2026, 4, 5, 6, 7, 8, tzinfo=UTC)
    held = _held_proposal(dl, proposed_at)
    unheld = make(
        EmbargoEvent,
        id_=f"{_CASE}/embargo_events/e2",
        context=_CASE,
        end_time=days_from_now(30),
    )
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=_CASE,
        name="c",
        embargo_register=register(active=unheld, proposed=[held]),
    )

    start_held_embargoes_as_registered(dl, case)

    assert read_embargo_event(dl, held.id_).start_time == proposed_at
    assert dl.read(unheld.id_) is None
