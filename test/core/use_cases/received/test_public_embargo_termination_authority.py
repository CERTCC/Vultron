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
"""Who may end the case-level embargo once the vul or an exploit is public.

VP-11-002 gives that authority to the Case Owner when the case carries P or
X.  These tests send an explicit embargo termination to the CASE_MANAGER on
a case that carries P or X beside an embargo still in force (the state a
failed teardown leaves, CSB-18): the Case Owner's termination is applied,
and a participant's is refused with the embargo untouched.  The adoption
path, where an adopted P or X report ends the embargo, is checked in
``test/core/behaviors/status/test_add_participant_status_bt.py``.
"""

from collections.abc import Callable
from typing import Any

import pytest

from test.core.use_cases.received.conftest import (
    seed_store_owner_as_case_manager,
)
from test.core.use_cases.received.test_sender_entitlement import (
    _BYSTANDER_ID,
    _CASE_MANAGER_ID,
    _OWNER_ID,
    _assert_embargo_untouched,
    _embargo_case,
    _embargo_ports,
    _reload_case,
)
from test.support.act_runner import run_in_act
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.use_cases.received.embargo import (
    TerminateEmbargoOnCaseReceivedUseCase,
)
from vultron.wire.as2.factories import terminate_embargo_activity
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

#: The case is public: the vul is publicly known (P) or an exploit is
#: public (X implies P, CSB-17-003).
_PUBLIC = pytest.mark.parametrize(
    "pxa", [CS_pxa.Pxa, CS_pxa.PXa], ids=["public", "exploit-public"]
)


@pytest.fixture
def cm_store() -> SqliteDataLayer:
    """The CASE_MANAGER's own store (the case is seeded by each test)."""
    return SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_MANAGER_ID)


@pytest.fixture
def owned_case(cm_store: SqliteDataLayer) -> VulnerabilityCase:
    """A case owned by ``_OWNER_ID`` and managed by the store's owner."""
    case = make(
        as_VulnerabilityCase,
        id_="https://example.org/cases/public-termination-authority",
        name="Public termination authority",
        attributed_to=_OWNER_ID,
    )
    seed_store_owner_as_case_manager(cm_store, case)
    return case


def _terminate_as(
    cm_store: SqliteDataLayer,
    case: VulnerabilityCase,
    make_payload: Callable[..., Any],
    *,
    sender: str,
    pxa: CS_pxa,
) -> tuple[str, HandlerDisposition, str | None]:
    """Seed *case* public under an active embargo; *sender* terminates it.

    Returns the embargo id and the handler's disposition and reason.
    """
    case.current_status.pxa.state = pxa
    embargo = _embargo_case(cm_store, case, em_state=EM.ACTIVE, active=True)
    event = make_payload(
        terminate_embargo_activity(
            embargo,
            EmbargoTermination.other(),
            context=case.id_,
            actor=sender,
            to=[_CASE_MANAGER_ID],
            at=authored_at(),
        ),
        receiving_actor_id=_CASE_MANAGER_ID,
        at=cm_store,
    )
    result = run_in_act(
        TerminateEmbargoOnCaseReceivedUseCase(
            cm_store,
            event,
            # The CASE_MANAGER announces the end (ADR-0203), so it can emit.
            trigger_activity=TriggerActivityAdapter(cm_store),
            **_embargo_ports(cm_store),
        )
    )
    return embargo.id_, result.disposition, result.reason


@pytest.mark.spec("VP-11-002")
@_PUBLIC
def test_the_case_owner_ends_the_embargo_on_a_public_case(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
    pxa: CS_pxa,
) -> None:
    """VP-11-002: with P or X on the case, the Case Owner's termination is
    applied: the CASE_MANAGER ends the embargo on the Owner's authority."""
    _, disposition, reason = _terminate_as(
        cm_store, owned_case, make_payload, sender=_OWNER_ID, pxa=pxa
    )

    assert disposition is HandlerDisposition.APPLIED, reason
    case = _reload_case(cm_store, owned_case.id_)
    assert case.current_status.em.state == EM.EXITED
    assert case.active_embargo_id is None


@pytest.mark.spec("VP-11-002")
@_PUBLIC
def test_a_participant_cannot_end_the_embargo_on_a_public_case(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
    pxa: CS_pxa,
) -> None:
    """VP-11-002: with P or X on the case, a participant that is not the Case
    Owner has no authority to end the embargo: its termination is refused
    and the embargo stays in force, with nothing committed.  The sender is
    told why, and nothing else is sent (CLP-05-006)."""
    embargo_id, disposition, reason = _terminate_as(
        cm_store, owned_case, make_payload, sender=_BYSTANDER_ID, pxa=pxa
    )

    assert disposition is HandlerDisposition.REFUSED
    assert "CASE_OWNER" in (reason or "")
    _assert_embargo_untouched(
        cm_store,
        owned_case.id_,
        em_state=EM.ACTIVE,
        embargo_id=embargo_id,
        active=True,
        notified=_BYSTANDER_ID,
    )
