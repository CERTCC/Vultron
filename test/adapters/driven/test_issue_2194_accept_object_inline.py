#!/usr/bin/env python
"""Ratchet signal for ISSUE-2194: outbound Accept ``object_`` emitted as a bare
URN string instead of a fully-inline typed object.

Symptom (confirmed across rcv / rcvcv / rvv / rccv-extension / rvcv-extension
demo scenarios): a participant validates a report (the RM.RECEIVED -> VALID /
ACCEPTED transition). The participant builds the validate-report ``Accept(Offer)``
exactly as the production ``TriggerActivityAdapter.validate_report()`` does — via
:func:`rm_validate_report_activity`, whose ``object_`` is a *fully inline* typed
``_RmSubmitReportActivity`` (the Offer). The adapter then persists the activity
(``self._dl.create(activity)``).

The DataLayer dehydrates ``as_ObjectRef``-typed fields (``object_``) to a bare ID
string on store (``vultron/adapters/driven/db_record/codec.py::_dehydrate_data``). When
the activity was read back for delivery (the pre-#2655 outbox path; delivery now
relays the sealed body instead), ``_rehydrate_fields`` tried to resolve that ID
via ``dl.read(offer_id)``. The submit-report Offer the receiver answers is
not held as a standalone record under ``offer_id`` (a received Offer is
held only as received, DL-06-006), so rehydration finds nothing, logs
"Could not rehydrate field 'object_' ... keeping string reference", and
leaves ``object_`` a bare string. The outbox gate
``_validate_inline_object`` then rejects it: "Outbound initiating
activities must carry fully inline typed objects (AKM-03-003)". The
Accept is never delivered, the participant stays at RM.RECEIVED, and
``engage-case`` later returns 422 ``TransitionParticipantRMtoAccepted``.

Location rationale: the true emission site is the driven adapter layer — the
validate-report factory (``vultron/wire/as2/factories/report.py``) plus the
dehydrate-on-store / rehydrate-on-read cycle in
``vultron/adapters/driven/``. This test reproduces the gap at that layer with a
real :class:`SqliteDataLayer` and no Docker: it builds the Accept exactly as the
adapter does, persists it with ``dl.create``, reads it back the way the outbox
does, and asserts the outbound ``object_`` is a fully-inline typed object.
"""

import uuid
from collections.abc import Iterator

import pytest

from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driving.fastapi.outbox_delivery import (
    _validate_inline_object,
)
from vultron.errors import VultronOutboxObjectIntegrityError
from vultron.wire.as2.factories import (
    rm_submit_report_activity,
    rm_validate_report_activity,
)
from vultron.wire.as2.vocab.base.links import as_Link
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Accept
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

REPORTER_ID = "https://example.org/actors/reporter"
RECEIVER_ID = "https://example.org/actors/receiver"


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    layer = SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id="https://test.example/api/v2/actors/test-actor",
    )
    yield layer
    layer.close()


def _build_validate_report_accept() -> tuple[as_Accept, str]:
    """Build the validate-report ``Accept(Offer)`` exactly as production does.

    Mirrors ``TriggerActivityAdapter.validate_report()``:
    ``rm_validate_report_activity(offer=<fully typed Offer>, actor=..., to=...)``.
    """
    report_id = f"urn:uuid:{uuid.uuid4()}"
    offer_id = f"urn:uuid:{uuid.uuid4()}"
    report = make(
        as_VulnerabilityReport,
        id_=report_id,
        attributed_to=REPORTER_ID,
        content="test report",
    )
    # The offer the receiver is accepting, as received: fully typed and
    # inline, never held as a standalone record under offer_id (DL-06-006).
    offer = rm_submit_report_activity(
        report=report,
        to=RECEIVER_ID,
        actor=REPORTER_ID,
        id_=offer_id,
        at=authored_at(),
    )
    accept = rm_validate_report_activity(
        offer=offer, actor=RECEIVER_ID, to=[REPORTER_ID], at=authored_at()
    )
    return accept, offer_id


def test_validate_report_accept_is_inline_before_store(
    dl: SqliteDataLayer,
) -> None:
    """Sanity control: the factory output IS a fully-inline typed object.

    Confirms the bug is introduced by the store/read cycle, not by the
    construction path — so the xfail below is genuinely about emission.
    """
    accept, _offer_id = _build_validate_report_accept()
    assert not isinstance(accept.object_, (str, as_Link))
    # object_ is the fully typed Offer activity carrying the report inline.
    assert getattr(accept.object_, "id_", None) is not None


def test_outbox_gate_rejects_bare_string_object() -> None:
    """Control: a bare-string ``object_`` trips the AKM-03-003 outbox gate.

    Documents the downstream cause of the 422 TransitionParticipantRMtoAccepted
    (the Accept is rejected and never delivered).
    """
    with pytest.raises(VultronOutboxObjectIntegrityError):
        _validate_inline_object(
            {"type": "Accept", "object": "urn:uuid:bare-offer-ref"},
            "urn:uuid:some-accept",
            "Accept",
        )


def test_stored_validate_report_accept_carries_inline_typed_object(
    dl: SqliteDataLayer,
) -> None:
    """Outbound validate-report ``Accept.object_`` must be a fully-inline typed
    object (not a bare ``str`` / ``as_Link``) so it passes the AKM-03-003 outbox
    gate without a DataLayer expansion round-trip.

    Production adapter persists the Accept with ``dl.create(activity)`` and does
    NOT separately persist the Offer under ``offer_id``: a received Offer is
    held only as received (DL-06-006). Reading the activity back (as the
    pre-#2655 delivery path did) yielded
    ``object_`` as a bare string -> AKM-03-003 rejection.  Delivery now relays the
    sealed body, but the stored record's read-back is still what the domain side
    sees, so it stays inline-typed here.
    """
    accept, _offer_id = _build_validate_report_accept()

    # Production path: TriggerActivityAdapter.validate_report() -> dl.create.
    # The submit-report Offer is intentionally NOT stored under offer_id:
    # a received Offer is held only as received (DL-06-006).
    dl.create(accept)

    # Outbox delivery reads the queued activity back before the AKM-03-003 gate.
    stored = dl.read(accept.id_)
    outbound_object = getattr(stored, "object_", None)

    assert not isinstance(outbound_object, (str, as_Link)), (
        "Outbound validate-report Accept.object_ is a bare"
        f" {type(outbound_object).__name__} ({outbound_object!r}); it must be a"
        " fully-inline typed object to satisfy AKM-03-003 (#2194)."
    )
