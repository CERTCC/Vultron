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

"""How a duration becomes a case's embargo interval (DUR-06, DUR-07-001).

The CASE_MANAGER creates the case when it accepts the report receiver's
``Create(CaseProposal)``, and the same act gives the case its default
embargo: the receiver's actor default (its policy's ``preferred_duration``)
or, with no policy, the protocol default (EP-04-005).  The act runs at an
instant a year past the wall clock, so an end measured from a clock read, or
from anything but the creation instant, would miss.
"""

import json
import re
from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from test.support.case_creation import (
    ACTOR_DEFAULT,
    PROTOCOL_DEFAULT,
    CaseCreation,
    accept_case_proposal,
)
from test.support.future_dates import from_now
from test.support.objects import make
from vultron.core.models._helpers import _as_id
from vultron.core.models._helpers.clock import deadline_from
from vultron.core.models.embargo_event import EmbargoEvent


def _created_embargo(creation: CaseCreation) -> EmbargoEvent:
    """The embargo the creation act made active on the case."""
    embargo_id = _as_id(creation.case().active_embargo)
    assert embargo_id is not None
    embargo = creation.dl.read(embargo_id)
    assert isinstance(embargo, EmbargoEvent)
    return embargo


@pytest.mark.spec("DUR-06-001")
@pytest.mark.spec("DUR-06-002")
@pytest.mark.parametrize(
    ("with_policy", "duration"),
    [(True, ACTOR_DEFAULT), (False, PROTOCOL_DEFAULT)],
    ids=["actor-default-policy", "protocol-default"],
)
def test_a_policy_duration_is_an_offset_from_the_case_creation_time(
    with_policy: bool, duration: timedelta
) -> None:
    """The embargo starts at the case's creation instant and ends the
    duration after it: ``end = start + duration``, with nothing added."""
    at = from_now(timedelta(days=365))

    creation = accept_case_proposal(with_policy=with_policy, at=at)

    case = creation.case()
    embargo = _created_embargo(creation)
    assert case.published == at
    assert embargo.start_time == case.published
    assert embargo.end_time == at + duration


@pytest.mark.spec("DUR-06-002")
@pytest.mark.parametrize(
    "duration",
    [timedelta(days=90), timedelta(hours=36), timedelta(seconds=1)],
    ids=str,
)
def test_the_end_is_the_start_plus_the_duration(duration: timedelta) -> None:
    """The one deadline helper adds the duration and nothing else: no
    rounding to a day, and no calendar offset (CS-13-004)."""
    start = datetime(2026, 1, 31, 23, 59, 59, 123456, tzinfo=UTC)

    assert deadline_from(start, duration) == start + duration


#: RFC 3339 ``date-time``: a full date, a ``T``, a full time and an offset.
_RFC_3339 = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"
)


@pytest.mark.spec("DUR-06-003")
def test_an_instant_without_an_offset_is_refused_for_composition() -> None:
    """A timestamp with no offset is not RFC 3339 and names no single
    instant, so the deadline helper refuses it rather than read it in some
    zone."""
    with pytest.raises(ValueError, match="timezone-aware"):
        deadline_from(
            datetime.fromisoformat("2026-03-01T12:00:00"), timedelta(days=1)
        )


@pytest.mark.spec("DUR-06-003")
@pytest.mark.parametrize(
    "stamp",
    [
        "2026-03-01T10:00:00Z",
        "2026-03-01T10:00:00+00:00",
        "2026-03-01T12:00:00+02:00",
        "2026-03-01T05:30:00-04:30",
    ],
)
def test_an_rfc_3339_start_composes_to_one_instant(stamp: str) -> None:
    """Each spelling of one instant, at any offset, composes to the same
    end, and that end is written back as an RFC 3339 ``date-time``."""
    start = datetime.fromisoformat(stamp)
    assert _RFC_3339.match(stamp)

    end = deadline_from(start, timedelta(days=1))

    assert end == datetime(2026, 3, 2, 10, 0, tzinfo=UTC)
    assert end.utcoffset() == timedelta(0)
    written = make(
        EmbargoEvent, context="https://example.org/cases/c", end_time=end
    )
    dumped = json.loads(written.model_dump_json(by_alias=True))
    assert _RFC_3339.match(dumped["endTime"]), dumped["endTime"]


@pytest.mark.spec("DUR-06-003")
def test_the_created_embargo_interval_is_written_in_rfc_3339() -> None:
    """The start and end of the embargo a case is created with, the two
    ends of the composed interval, are RFC 3339 ``date-time`` strings."""
    at = from_now(timedelta(days=365)).astimezone(timezone(timedelta(hours=2)))

    creation = accept_case_proposal(with_policy=True, at=at)

    dumped = json.loads(
        _created_embargo(creation).model_dump_json(by_alias=True)
    )
    assert _RFC_3339.match(dumped["startTime"]), dumped["startTime"]
    assert _RFC_3339.match(dumped["endTime"]), dumped["endTime"]


@pytest.mark.spec("DUR-07-001")
def test_the_case_embargo_is_declared_by_its_start_and_end_instants() -> None:
    """The embargo a case is created with names its start and end as
    aware instants, end after start, and carries no duration of its own: the
    policy's duration is used up in computing the end."""
    creation = accept_case_proposal(
        with_policy=True, at=from_now(timedelta(days=365))
    )

    embargo = _created_embargo(creation)
    assert embargo.start_time is not None
    assert embargo.start_time.utcoffset() is not None
    assert embargo.end_time.utcoffset() is not None
    assert embargo.end_time > embargo.start_time
    assert embargo.duration is None


@pytest.mark.spec("DUR-07-001")
def test_an_embargo_stated_as_a_duration_alone_is_refused() -> None:
    """An embargo that gives only a duration, and no end time, is not a
    valid embargo: the end instant is required (EP-04-023)."""
    with pytest.raises(ValidationError, match=r"end_time|endTime"):
        EmbargoEvent.model_validate(
            {
                "id": "https://example.org/embargoes/duration-only",
                "context": "https://example.org/cases/c",
                "published": "2026-03-01T10:00:00Z",
                "updated": "2026-03-01T10:00:00Z",
                "startTime": "2026-03-01T10:00:00Z",
                "duration": "P90D",
            }
        )
