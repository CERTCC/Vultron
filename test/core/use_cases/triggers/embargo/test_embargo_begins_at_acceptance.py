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

"""An embargo begins at the moment it is accepted (VP-05-003).

A proposal authored at one instant and accepted by the Case Owner a day later
starts binding participants at the acceptance, so the embargo in force must
say it began then.  Today an embargo's ``start_time`` is stamped when it is
authored (``embargo_authored_times``) and an activation keeps every term as
proposed, so the embargo in force reads as begun at its proposal.
"""

from datetime import datetime, timedelta
from typing import cast

import pytest

from test.support.act_runner import FixedClock, run_in_act
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.case import VulnerabilityCase
from vultron.core.states.em import EM
from vultron.core.use_cases.triggers.embargo import SvcAcceptEmbargoUseCase
from vultron.core.use_cases.triggers.requests import (
    AcceptEmbargoTriggerRequest,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from .conftest import _case_with_open_proposal


def _start_of(case: VulnerabilityCase, embargo_id: str) -> datetime:
    """The registered embargo's start, raising ``LookupError`` when the case
    holds no such entry or it has no start.

    The test's preconditions use this rather than ``assert``, so a broken
    setup cannot pass as the strict xfail's expected ``AssertionError``.
    """
    entry = case.registered_embargo(embargo_id)
    if entry is None or entry.start_time is None:
        raise LookupError(
            f"{embargo_id} has no registered start in {case.id_}"
        )
    return entry.start_time


def _require_em(case: VulnerabilityCase, expected: EM) -> None:
    """Raise ``LookupError`` unless the case's EM state is *expected*."""
    if case.em_state != expected:
        raise LookupError(f"{case.id_} is at {case.em_state}, not {expected}")


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason=(
        "VP-05-003: an embargo's start_time is the instant it was authored,"
        " and activation keeps it as proposed, so an embargo accepted after"
        " its proposal reads as begun before it was accepted."
        " Tracked by #6985."
    ),
)
@pytest.mark.spec("VP-05-003")
def test_an_embargo_accepted_after_its_proposal_begins_at_the_acceptance(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """The Case Owner accepts a proposal one day after it was authored; the
    embargo in force begins at that acceptance, not at the proposal."""
    owner, dl = owner_actor_and_dl
    case, proposal_id = _case_with_open_proposal(dl, owner.id_)
    embargo_id = case.proposed_embargo_ids[0]
    accepted_at = _start_of(case, embargo_id) + timedelta(days=1)

    run_in_act(
        SvcAcceptEmbargoUseCase(
            dl,
            AcceptEmbargoTriggerRequest(
                actor_id=owner.id_, case_id=case.id_, proposal_id=proposal_id
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=FixedClock(accepted_at),
        )
    )

    updated = cast(VulnerabilityCase, dl.read(case.id_))
    _require_em(updated, EM.ACTIVE)
    assert _start_of(updated, embargo_id) == accepted_at
