#!/usr/bin/env python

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

"""The receiver's published default is a proposal the report accepts.

The Case Owner (the Receiver) publishes a default embargo on its profile.
That default is the standing proposal a Reporter submits against
(VP-07-002); a Reporter who submits with no terms of its own has accepted
it (VP-07-003), and the submission itself is the Reporter's acceptance of
those pending terms (VP-06-007).  Each test runs the CASE_MANAGER's
``Create(CaseProposal)`` received tree for a report that carries no terms,
with the owner's profile carrying a default.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from test.core.behaviors.case.test_case_proposal_received_tree import (
    _CASE_ACTOR_URI,
    _REPORTER_URI,
    _run_full_bt,
    _seed_report,
    _vendor_profile,
)
from test.support.received import MakePayload, received_event
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_register import RegisterChange
from vultron.core.services.embargo_lifecycle import EmbargoLifecycle
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import RegisterTrigger
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)

#: The owner's published default.  The protocol default lies between 72 hours
#: and 5 days (EP-04-018), so an embargo of this length can only be the default.
_DEFAULT = timedelta(days=30)
_SLACK = timedelta(seconds=1)


@pytest.fixture
def make_payload() -> MakePayload:
    """Return a helper that extracts the received event for an AS2 activity."""
    return received_event


def _store() -> SqliteDataLayer:
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_URI)
    _seed_report(dl)
    return dl


def _the_case(dl: SqliteDataLayer) -> VulnerabilityCase:
    (case,) = [
        c
        for c in dl.list_objects("VulnerabilityCase")
        if isinstance(c, VulnerabilityCase)
    ]
    return case


def _active_embargo(
    dl: SqliteDataLayer, case: VulnerabilityCase
) -> EmbargoEvent:
    assert case.active_embargo_id is not None
    embargo = dl.read(case.active_embargo_id)
    assert isinstance(embargo, EmbargoEvent)
    return embargo


@pytest.mark.spec("VP-07-002")
@pytest.mark.spec("VP-07-003")
def test_the_owners_default_is_proposed_then_accepted(
    make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """VP-07-002, VP-07-003: the default enters the case as a proposal.

    The register step that brings the default into the case is ``PROPOSE``,
    as for any proposal (VP-07-002).  With no terms from the Reporter
    against it, the next step on it is ``ACTIVATE``: the proposal is taken
    as accepted, and the case is ``EM.ACTIVE`` at the default's length
    (VP-07-003).  The intermediate ``PROPOSED`` is never stored (EP-04-002),
    so the steps are read as the lifecycle applies them.
    """
    applied: list[tuple[RegisterTrigger, str]] = []
    apply_step = EmbargoLifecycle._apply_register_step

    def _recording(
        self: EmbargoLifecycle,
        case: VulnerabilityCase,
        changes: list[RegisterChange],
        **kwargs: Any,
    ) -> bool:
        applied.extend((c.trigger, c.embargo_id) for c in changes)
        return apply_step(self, case, changes, **kwargs)

    monkeypatch.setattr(EmbargoLifecycle, "_apply_register_step", _recording)
    dl = _store()
    before = datetime.now(tz=UTC)
    _run_full_bt(make_payload, dl, actor=_vendor_profile(_DEFAULT))
    after = datetime.now(tz=UTC)

    case = _the_case(dl)
    embargo = _active_embargo(dl, case)
    assert before + _DEFAULT - _SLACK <= embargo.end_time
    assert embargo.end_time <= after + _DEFAULT + _SLACK
    assert [t for t, eid in applied if eid == embargo.id_] == [
        RegisterTrigger.PROPOSE,
        RegisterTrigger.ACTIVATE,
    ]
    assert case.em_state == EM.ACTIVE
    assert case.proposed_embargo_ids == []


@pytest.mark.spec("VP-06-007")
def test_submitting_the_report_is_the_reporters_acceptance_of_the_default(
    make_payload: Callable[..., Any],
) -> None:
    """VP-06-007: the submission, not an Accept, makes the Reporter agree.

    The owner's default was pending when the Reporter submitted its report
    with no terms.  The Reporter sent nothing but the report, yet its
    consent row for the default the case now runs under reads ``AGREED``.
    """
    dl = _store()
    _run_full_bt(make_payload, dl, actor=_vendor_profile(_DEFAULT))

    case = _the_case(dl)
    embargo = _active_embargo(dl, case)
    reporter = dl.read(case.actor_participant_index[_REPORTER_URI])
    assert isinstance(reporter, CaseParticipant)
    assert reporter.consent_for(embargo.id_) == EmbargoConsentState.AGREED
    assert [
        accept
        for accept in dl.list_objects("Accept")
        if _as_id(getattr(accept, "actor", None)) == _REPORTER_URI
    ] == []
