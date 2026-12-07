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

"""An embargo's endpoint: always stated, always one instant.

- VP-04-001 — every embargo a participant accepts specifies an ``endTime``:
  an embargo with none cannot be built, and an Invite, a participant's Accept
  or the Case Owner's activation that carries one with none is refused at the
  parse edge, so no receiver ever holds an embargo to accept without an end.
- VP-05-001 — the endpoint is an unambiguous date and time: whatever form it
  arrives in, the embargo holds one timezone-aware instant, the same on every
  round trip, and a free-form endpoint is refused.
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from pydantic import ValidationError

from test.support.objects import authored_at, make
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.factories import (
    activate_embargo_activity,
    em_accept_embargo_activity,
    em_propose_embargo_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Invite,
)

_CASE_ID = "https://example.org/cases/case-endpoint"
_OWNER = "https://example.org/actors/owner"
_VENDOR = "https://example.org/actors/vendor"
_END = datetime(2099, 12, 31, 18, 30, tzinfo=UTC)


def _embargo() -> EmbargoEvent:
    return make(EmbargoEvent, context=_CASE_ID, end_time=_END)


def _invite() -> as_Invite:
    return em_propose_embargo_activity(
        _embargo(),
        context=_CASE_ID,
        actor=_OWNER,
        to=[_VENDOR],
        at=authored_at(),
    )


def _accept() -> as_Activity:
    return em_accept_embargo_activity(
        _invite(), context=_CASE_ID, actor=_VENDOR, at=authored_at()
    )


def _activation() -> as_Activity:
    invite = _invite()
    return activate_embargo_activity(
        _embargo(),
        in_reply_to=invite.id_,
        context=_CASE_ID,
        actor=_OWNER,
        at=authored_at(),
    )


def _body(activity: as_Activity) -> dict[str, Any]:
    return json.loads(activity.model_dump_json(by_alias=True))


def _embargo_in(body: dict[str, Any]) -> dict[str, Any]:
    """The embargo an embargo message carries: its object, or the object of
    the Invite an Accept embeds."""
    obj = body["object"]
    return obj["object"] if obj["type"] == "Invite" else obj


# ---------------------------------------------------------------------------
# VP-04-001 — every accepted embargo specifies an end time
# ---------------------------------------------------------------------------


@pytest.mark.spec("VP-04-001")
def test_an_embargo_with_no_end_time_cannot_be_built() -> None:
    """No construction site can make an embargo that leaves its end out."""
    with pytest.raises(ValidationError) as exc_info:
        make(EmbargoEvent, context=_CASE_ID)

    assert [err["loc"] for err in exc_info.value.errors()] == [("endTime",)]


@pytest.mark.spec("VP-04-001")
@pytest.mark.parametrize(
    "build",
    [_invite, _accept, _activation],
    ids=["proposal-invite", "participant-accept", "owner-activation"],
)
def test_an_embargo_message_with_no_end_time_is_refused_at_parse(
    build: Callable[[], as_Activity],
) -> None:
    """The proposal, a participant's acceptance and the Case Owner's
    activation are each refused when their embargo states no ``endTime``,
    so no receiver accepts or activates an embargo without one."""
    body = _body(build())
    del _embargo_in(body)["endTime"]

    with pytest.raises(VultronParseValidationError, match="endTime"):
        parse_activity(body)


@pytest.mark.spec("VP-04-001")
@pytest.mark.parametrize(
    "build",
    [_invite, _accept, _activation],
    ids=["proposal-invite", "participant-accept", "owner-activation"],
)
def test_an_embargo_message_keeps_its_end_time_through_parse(
    build: Callable[[], as_Activity],
) -> None:
    """The same messages, with their ``endTime``, parse to an embargo whose
    end is the one the sender stated."""
    carried = getattr(parse_activity(_body(build())), "object_", None)

    embargo = getattr(carried, "object_", carried)
    assert isinstance(embargo, EmbargoEvent)
    assert embargo.end_time == _END


# ---------------------------------------------------------------------------
# VP-05-001 — the endpoint is an unambiguous date and time
# ---------------------------------------------------------------------------


@pytest.mark.spec("VP-05-001")
@pytest.mark.parametrize(
    "stated",
    [
        _END,
        _END.astimezone(timezone(timedelta(hours=-5))),
        "2099-12-31T18:30:00Z",
        "2099-12-31T13:30:00-05:00",
        "2099-12-31T18:30:00",
    ],
    ids=["utc", "offset", "iso-z", "iso-offset", "iso-no-offset"],
)
def test_the_endpoint_is_one_timezone_aware_instant(
    stated: datetime | str,
) -> None:
    """However the end is written, the embargo holds a timezone-aware
    datetime naming one instant, and every form above names the same one
    (an offset-less time is read as UTC, CS-13-001)."""
    embargo = EmbargoEvent.model_validate(
        {**_embargo().model_dump(), "end_time": stated}
    )

    assert isinstance(embargo.end_time, datetime)
    assert embargo.end_time.utcoffset() is not None
    assert embargo.end_time == _END


@pytest.mark.spec("VP-05-001")
def test_the_endpoint_survives_the_wire_as_the_same_instant() -> None:
    """A received embargo's end is the instant the sender stated, not a
    re-reading of it in the receiver's time zone."""
    stated = _END.astimezone(timezone(timedelta(hours=9)))
    invite = em_propose_embargo_activity(
        make(EmbargoEvent, context=_CASE_ID, end_time=stated),
        context=_CASE_ID,
        actor=_OWNER,
        to=[_VENDOR],
        at=authored_at(),
    )

    embargo = getattr(parse_activity(_body(invite)), "object_", None)

    assert isinstance(embargo, EmbargoEvent)
    assert embargo.end_time.utcoffset() is not None
    assert embargo.end_time == _END


@pytest.mark.spec("VP-05-001")
@pytest.mark.parametrize(
    "stated",
    ["when the fix ships", "next Tuesday", "Q3 2099", ""],
)
def test_a_free_form_endpoint_is_refused(stated: str) -> None:
    """An endpoint that is no date and time is refused at construction."""
    with pytest.raises(ValidationError):
        EmbargoEvent.model_validate(
            {**_embargo().model_dump(), "end_time": stated}
        )
