"""Tests for the shared ``as_Base`` timestamp validator (ISSUE-3217).

``start_time``, ``end_time``, ``published`` and ``updated`` share one
``mode="before"`` validator, so the "if present, then non-empty" invariant
(CS-08-001) is expressed there once rather than as four per-field stubs
(CS-08-002).
"""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from test.support.blank_strings import BLANKS
from test.support.objects import make, with_times
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.base import as_Object

_TIMESTAMP_FIELDS = ("start_time", "end_time", "published", "updated")


@pytest.mark.spec("CS-08-001")
@pytest.mark.parametrize("field", _TIMESTAMP_FIELDS)
@pytest.mark.parametrize("blank", BLANKS)
def test_blank_timestamp_is_read_as_absent(field: str, blank: str) -> None:
    """A blank timestamp string carries no time, so it is absence, not garbage.

    Rejecting it outright is not an option for a *nested* object: a nested
    validation failure is refused by the parser, which would turn a cosmetic
    blank into a rejected message.  Reading it as absent keeps the object's
    own type intact.

    Absence here means ``None``, **not** the field default — see
    ``test_blank_timestamp_is_not_the_same_as_an_omitted_key``.
    """
    obj = as_Object.model_validate(
        with_times(as_Object, {"type": "Object", **{field: blank}})
    )

    assert getattr(obj, field) is None


@pytest.mark.spec("CS-08-001")
@pytest.mark.parametrize("field", _TIMESTAMP_FIELDS)
def test_unparseable_timestamp_is_still_rejected(field: str) -> None:
    """Blank is absence; garbage is malformed, and stays an error.

    Pins the boundary the blank check must not cross.  A guard broad enough to
    absorb ``"not-a-date"`` would report a corrupt timestamp as a missing one.
    """
    with pytest.raises(ValidationError):
        as_Object.model_validate(
            with_times(as_Object, {"type": "Object", **{field: "not-a-date"}})
        )


@pytest.mark.spec("CS-08-001")
@pytest.mark.parametrize("field", _TIMESTAMP_FIELDS)
def test_supplied_timestamp_survives_verbatim(field: str) -> None:
    """Non-vacuity: the blank handling must not disturb a real value."""
    obj = as_Object.model_validate(
        with_times(
            as_Object,
            {"type": "Object", **{field: "2026-03-04T05:06:07+00:00"}},
        )
    )

    assert getattr(obj, field) == datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC)


@pytest.mark.spec("CS-08-001")
@pytest.mark.spec("CLP-15-008")
def test_blank_timestamp_is_not_the_same_as_an_omitted_key() -> None:
    """Blank reads as an explicit ``null``, not as omission — the two differ.

    ``published`` and ``updated`` carry ``default_factory=now_utc``, so an
    omitted key yields the *receiver's* clock while a blank yields ``None``.
    Pinning the difference matters because ``None`` is the honest answer: it
    records that the sender supplied no time, where the default fabricates one
    and presents it as the sender's claim.  ``start_time`` and ``end_time``
    default to ``None``, so for those two the spellings do coincide.
    """
    omitted = as_Object.model_validate(
        with_times(as_Object, {"type": "Object"})
    )
    blank = as_Object.model_validate(
        with_times(
            as_Object, {"type": "Object", "published": "", "updated": ""}
        )
    )

    # Defaulted fields: omission fabricates, blank does not.
    assert isinstance(omitted.published, datetime)
    assert isinstance(omitted.updated, datetime)
    assert blank.published is None
    assert blank.updated is None

    # None-defaulted fields: the two spellings genuinely coincide.
    assert omitted.start_time is None
    assert omitted.end_time is None


@pytest.mark.spec("CLP-15-006")
def test_a_built_activity_carries_published_by_default() -> None:
    """Every activity a sender builds is stamped ``published`` (CLP-15-006).

    The stamp is the ``as_Object`` field default, which every activity class
    inherits, so no factory can emit an activity without one.
    """
    before = datetime.now(UTC).replace(microsecond=0)
    activity = make(as_Activity, actor="https://example.org/actors/alice")

    assert activity.published is not None
    assert activity.published >= before
    wire = activity.model_dump(by_alias=True, exclude_none=True, mode="json")
    assert wire["published"]
    assert issubclass(as_Activity, as_Object)
