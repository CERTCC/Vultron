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

"""``EmbargoEvent`` — the core embargo object (ARCH-25-003, ADR-0099).

Covers the fail-fast field contract (``context`` and ``end_time`` required,
no default duration — EP-04-023, #3404) and the UTC contract on its time
fields (CS-13-001, #3784), including the inbound path where a nested
``EmbargoEvent`` inside an ``Invite`` validates straight into this class.
"""

import json
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest
from pydantic import ValidationError

from test.support.future_dates import FAR_FUTURE
from test.support.objects import authored_at, make
from vultron.core.models.base import CoreObject
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.registry import CORE_VOCABULARY
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.wire.as2.factories.embargo import em_propose_embargo_activity
from vultron.wire.as2.parser import parse_activity

_FUTURE_DT = datetime(2099, 12, 31, tzinfo=UTC)
_NAIVE_DT = datetime(2099, 12, 31, 12, 30)  # noqa: DTZ001 — deliberately naive
_CONTEXT = "urn:uuid:case-123"


class TestCoreEmbargoEventBasics:
    """EmbargoEvent is a CoreObject with Literal type_ — core migration."""

    def test_inherits_core_object(self) -> None:
        assert issubclass(EmbargoEvent, CoreObject)

    def test_type_literal(self) -> None:
        e = make(EmbargoEvent, context=_CONTEXT, end_time=_FUTURE_DT)
        assert e.type_ == "EmbargoEvent"

    def test_context_required(self) -> None:
        with pytest.raises(ValidationError):
            make(EmbargoEvent, end_time=_FUTURE_DT)

    def test_start_time_has_default(self) -> None:
        e = make(EmbargoEvent, context=_CONTEXT, end_time=_FUTURE_DT)
        assert e.start_time is not None

    def test_explicit_end_time_accepted(self) -> None:
        e = make(EmbargoEvent, context=_CONTEXT, end_time=_FUTURE_DT)
        assert e.end_time == _FUTURE_DT


class TestCoreEmbargoEventNoDefaultDuration:
    """``end_time`` carries no implicit duration (EP-04-023, ADR-0096, #3404).

    The protocol default is the single fallback duration in the system and is
    resolved at case creation; an object built without stating its end is a
    construction error, not a 45-day embargo.
    """

    @pytest.mark.spec("EP-04-023")
    def test_end_time_is_required(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            make(EmbargoEvent, context=_CONTEXT)
        assert any(
            err["loc"] == ("endTime",) and err["type"] == "missing"
            for err in exc_info.value.errors()
        )

    @pytest.mark.spec("EP-04-023")
    def test_end_time_field_has_no_default(self) -> None:
        """Inspection clause of EP-04-023: no default, no default_factory."""
        field = EmbargoEvent.model_fields["end_time"]
        assert field.is_required()
        assert field.default_factory is None

    @pytest.mark.spec("EP-04-005")
    @pytest.mark.spec("EP-04-007")
    def test_any_stated_duration_is_honoured(self) -> None:
        """The model bounds no duration: a 12-hour or 400-day end is the
        sender's claim (EP-04-007).  The bounded value is the protocol default
        alone, enforced on ``ActorConfig`` (EP-04-018, test_actor_config)."""
        start = FAR_FUTURE  # far-future; tests duration, not the absolute date
        for delta in (timedelta(hours=12), timedelta(days=400)):
            e = make(
                EmbargoEvent,
                context=_CONTEXT,
                start_time=start,
                end_time=start + delta,
            )
            assert e.end_time - start == delta


class TestCoreEmbargoEventTimesAreUtc:
    """Both time fields are UTC-aware after construction (CS-13-001, #3784).

    ``EmbargoEvent`` redeclares ``start_time`` and ``end_time``; these tests
    confirm the ``CoreObject`` validator still applies to the overriding
    fields, not only to the inherited ``published``/``updated``.
    """

    @pytest.mark.spec("CS-13-001")
    def test_naive_end_time_is_read_as_utc(self) -> None:
        e = make(EmbargoEvent, context=_CONTEXT, end_time=_NAIVE_DT)
        assert e.end_time.tzinfo == UTC
        assert e.end_time == _NAIVE_DT.replace(tzinfo=UTC)

    @pytest.mark.spec("CS-13-001")
    def test_aware_end_time_is_kept(self) -> None:
        plus_five = timezone(timedelta(hours=5))
        aware = _NAIVE_DT.replace(tzinfo=plus_five)
        e = make(EmbargoEvent, context=_CONTEXT, end_time=aware)
        assert e.end_time == aware
        assert e.end_time.utcoffset() is not None

    @pytest.mark.spec("CS-13-001")
    def test_naive_start_time_is_read_as_utc(self) -> None:
        e = make(
            EmbargoEvent,
            context=_CONTEXT,
            start_time=_NAIVE_DT,
            end_time=_FUTURE_DT,
        )
        assert e.start_time is not None
        assert e.start_time.tzinfo == UTC

    @pytest.mark.spec("CLP-15-007")
    def test_absent_start_time_stays_none(self) -> None:
        """Normalisation never fabricates a time."""
        e = make(
            EmbargoEvent,
            context=_CONTEXT,
            start_time=None,
            end_time=_FUTURE_DT,
        )
        assert e.start_time is None

    @pytest.mark.spec("CM-28-006")
    @pytest.mark.spec("CS-13-001")
    def test_inbound_invite_with_offset_less_end_time_parses_to_utc(
        self,
    ) -> None:
        """A nested ``endTime`` with no offset reaches core UTC-aware.

        The wire validator on ``as_Object`` never runs for the nested object
        (it validates straight into ``EmbargoEvent``), so this is the path
        #3784 exists for.
        """
        embargo = make(EmbargoEvent, context=_CONTEXT, end_time=_FUTURE_DT)
        invite = em_propose_embargo_activity(
            embargo,
            actor="https://example.org/actors/vendor",
            invitee="https://example.org/actors/vendor",
            at=authored_at(),
        )
        body = json.loads(invite.model_dump_json(by_alias=True))
        body["object"]["endTime"] = "2099-12-31T12:30:00"

        parsed = parse_activity(body)

        nested = getattr(parsed, "object_", None)
        assert isinstance(nested, EmbargoEvent)
        assert nested.end_time.tzinfo == UTC
        assert nested.end_time == datetime(2099, 12, 31, 12, 30, tzinfo=UTC)


class TestCoreEmbargoEventRegistration:
    """EmbargoEvent auto-registers in CORE_VOCABULARY — ADR-0017."""

    def test_registered_in_core_vocabulary(self) -> None:
        assert "EmbargoEvent" in CORE_VOCABULARY
        assert CORE_VOCABULARY["EmbargoEvent"] is EmbargoEvent


@pytest.mark.spec("EP-04-004")
def test_with_subject_relabels_a_derived_name_for_the_new_subject() -> None:
    """The label ``_set_name`` derived for the report is not a sender's name;
    the case-scoped copy is labelled by the case."""
    event = make(
        EmbargoEvent,
        context="https://example.org/reports/r-1",
        end_time=datetime(2099, 6, 1, tzinfo=UTC),
    )
    moved = event.with_subject("https://example.org/cases/c-1")
    assert moved.id_ == event.id_
    assert moved.end_time == event.end_time
    assert moved.context == "https://example.org/cases/c-1"
    assert moved.name is not None
    assert "cases/c-1" in moved.name
    assert "reports/r-1" not in moved.name


@pytest.mark.spec("EP-04-004")
def test_with_subject_keeps_a_name_the_sender_chose() -> None:
    event = make(
        EmbargoEvent,
        name="Widget parser embargo",
        context="https://example.org/reports/r-1",
        end_time=datetime(2099, 6, 1, tzinfo=UTC),
    )
    moved = event.with_subject("https://example.org/cases/c-1")
    assert moved.name == "Widget parser embargo"
    assert moved.context == "https://example.org/cases/c-1"


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason=(
        "VP-05-021: an embargo over 90 days needs a documented justification "
        "all Participants agree to; EmbargoEvent has no justification yet. "
        "Tracked by #5637."
    ),
)
@pytest.mark.spec("VP-05-021")
def test_an_embargo_over_90_days_carries_a_justification() -> None:
    """An embargo longer than P90D has a justification field to carry."""
    start = datetime(2099, 1, 1, tzinfo=UTC)
    event = make(
        EmbargoEvent,
        context=_CONTEXT,
        start_time=start,
        end_time=start + timedelta(days=120),
    )
    assert "justification" in type(event).model_fields


# ---------------------------------------------------------------------------
# changed_terms: an Update of an embargo changes its register state only
# (ADR-0199, ADR-0202)
# ---------------------------------------------------------------------------


def _held_terms() -> EmbargoEvent:
    return make(
        EmbargoEvent,
        id_="https://example.org/cases/c1/embargo_events/terms",
        context=_CONTEXT,
        end_time=_FUTURE_DT,
    )


@pytest.mark.spec("VAM-05-010")
@pytest.mark.parametrize(
    "status",
    [
        EmbargoRegisterStatus.ACTIVE,
        EmbargoRegisterStatus.REJECTED,
        EmbargoRegisterStatus.SUPERSEDED,
    ],
)
def test_an_update_setting_only_the_status_changes_no_term(
    status: EmbargoRegisterStatus,
) -> None:
    held = _held_terms()

    assert held.with_register_state(status).changed_terms(held) == ()


def test_register_state_is_no_term() -> None:
    """``replaces`` and ``termination`` are register state, not terms.

    The receiver decides the register step from its own register, so the
    held copy of a revision that replaced another, and a termination the
    ``Update`` carries, are both still the same terms (ADR-0202).
    """
    held = _held_terms()
    replaced = held.with_register_state(
        EmbargoRegisterStatus.ACTIVE,
        replaces="https://example.org/cases/c1/embargo_events/prior",
    )
    terminated = held.with_register_state(
        EmbargoRegisterStatus.TERMINATED,
        termination=EmbargoTermination.other(),
    )

    assert terminated.changed_terms(replaced) == ()


@pytest.mark.spec("VP-05-003")
def test_the_start_is_register_state_not_a_term() -> None:
    """An activation sets the start to the moment it was accepted.

    So the ``Update`` that carries the activated embargo, and every later
    copy of it, holds the proposal's terms with another start (#6985).
    """
    held = _held_terms()
    assert held.start_time is not None
    accepted_at = held.start_time + timedelta(days=1)

    activated = held.with_register_state(
        EmbargoRegisterStatus.ACTIVE, start_time=accepted_at
    )

    assert activated.start_time == accepted_at
    assert activated.end_time == held.end_time
    assert activated.name == held.name
    assert activated.changed_terms(held) == ()
    assert held.changed_terms(activated) == ()


def _unnamed_copy(embargo: EmbargoEvent, **change: Any) -> EmbargoEvent:
    """*embargo* as a sender carrying no ``name`` sends it, with *change*."""
    data = {**embargo.model_dump(), **change}
    data.pop("name")
    return EmbargoEvent.model_validate(data)


@pytest.mark.spec("VP-05-003")
@pytest.mark.spec("EMB-18-015")
def test_an_unnamed_copy_differing_only_in_its_start_changes_no_term() -> None:
    """An unnamed embargo's label names its start, so it is not compared.

    Both the record as proposed and the record its activation restarted
    keep a label derived from the proposal's start; an unnamed copy
    starting at the acceptance derives another, and neither is a name a
    sender chose (#6985).
    """
    held = _held_terms()
    assert held.start_time is not None
    accepted_at = held.start_time + timedelta(days=1)
    restarted = held.with_register_state(start_time=accepted_at)

    incoming = _unnamed_copy(held, start_time=accepted_at)

    assert incoming.name != held.name
    assert incoming.changed_terms(held) == ()
    assert incoming.changed_terms(restarted) == ()
    assert restarted.changed_terms(incoming) == ()


def test_an_unnamed_copy_with_another_end_names_only_the_end() -> None:
    """A label is still not a term when the end, which is one, changes."""
    held = _held_terms()

    incoming = _unnamed_copy(held, end_time=_FUTURE_DT + timedelta(days=1))

    assert incoming.changed_terms(held) == ("end_time",)


def test_a_chosen_name_is_still_compared_with_a_label() -> None:
    """A sender's own name differs from an unnamed embargo's label."""
    held = _held_terms()

    incoming = EmbargoEvent.model_validate(
        {**held.model_dump(), "name": "Embargo for the summer"}
    )

    assert incoming.changed_terms(held) == ("name",)


def test_register_state_keeps_the_start_unless_one_is_given() -> None:
    """With no start given, a register-state copy keeps the embargo's own."""
    held = _held_terms()

    assert held.with_register_state().start_time == held.start_time
    assert (
        held.with_register_state(EmbargoRegisterStatus.REJECTED).start_time
        == held.start_time
    )


@pytest.mark.spec("VAM-05-010")
@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"end_time": _FUTURE_DT + timedelta(days=1)}, "end_time"),
        ({"name": "Other terms"}, "name"),
    ],
)
def test_an_update_changing_a_term_names_it(
    change: dict[str, Any], field: str
) -> None:
    held = _held_terms()
    changed = EmbargoEvent.model_validate(
        {**held.model_dump(), **change, "status": EmbargoRegisterStatus.ACTIVE}
    )

    assert changed.changed_terms(held) == (field,)
