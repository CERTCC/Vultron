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
"""The owner's embargo decision names the proposal it decides (MSM-07-040).

The Case Owner's ``Update(EmbargoEvent)`` setting the status to ``ACTIVE``
or ``REJECTED`` names, in ``inReplyTo``, the Invite that proposed the
embargo.  The CASE_MANAGER refuses one that names nothing or anything else
before the commit: nothing is ledgered, the register and the consent rows
are unchanged, and the owner gets one refusal notice (CLP-05-001).  The
other refusals of the decision are pinned in
``test_embargo_owner_decision.py``.
"""

from collections.abc import Callable
from typing import Any, cast

import pytest

from test.core.use_cases.received._ledger_network import MANAGER, OWNER
from test.core.use_cases.received._owner_triggers import (
    accept_embargo,
    reject_embargo,
)
from test.core.use_cases.received.conftest import assert_only_refusal_notice
from test.core.use_cases.received.test_embargo_owner_decision import (
    _CASE_ID,
    _DECISIONS,
    _MANAGER,
    _OWNER,
    _case,
    _ledger,
    _owner,
    _store,
)
from test.core.use_cases.received.test_embargo_proposal_answer_copy import (
    _net,
    _participant_proposes,
    _propose,
)
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act
from test.support.embargo_register import propose
from test.support.future_dates import days_from_now
from test.support.objects import make
from test.support.owner_decision import SEEDED_PROPOSAL_ID, decided_proposal_id
from test.support.received import MakePayload
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.states.em import EM
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

_OTHER_EMBARGO_ID = f"{_CASE_ID}/embargo_events/other"
_OTHER_INVITE_ID = f"{_CASE_ID}/embargo_proposals/other"


def _decide(
    dl: SqliteDataLayer,
    make_payload: MakePayload,
    factory: Callable[..., as_Activity],
    use_case: Callable[..., Any],
    embargo: as_EmbargoEvent,
    in_reply_to: str | None,
) -> tuple[str, HandlerResult]:
    """The owner's decision on *embargo*, naming *in_reply_to*, received.

    Returns the decision's id and the handler's verdict.
    """
    built = factory(embargo, context=_CASE_ID, actor=_OWNER, to=[_MANAGER])
    # The factory cannot build a decision without inReplyTo (RF-08-003); a
    # peer's can still arrive without one.
    activity = built.model_copy(update={"in_reply_to": in_reply_to})
    event = make_payload(activity, receiving_actor_id=_MANAGER, at=dl)
    assert event.in_reply_to == in_reply_to
    result = run_in_act(
        use_case(
            dl,
            event,
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
        )
    )
    return activity.id_, result


def _with_another_open_proposal(dl: SqliteDataLayer) -> None:
    """A second open proposal on the case, with its own Invite recorded."""
    other = make(
        as_EmbargoEvent,
        id_=_OTHER_EMBARGO_ID,
        context=_CASE_ID,
        end_time=days_from_now(60),
    )
    dl.create(other)
    case = _case(dl)
    propose(case, other)
    case.pending_embargo_proposal_index = {
        **case.pending_embargo_proposal_index,
        _OTHER_EMBARGO_ID: _OTHER_INVITE_ID,
    }
    dl.save(case)


_NAMING = [
    pytest.param(None, False, id="no-in-reply-to"),
    pytest.param(decided_proposal_id(_CASE_ID), False, id="another-activity"),
    pytest.param(_OTHER_INVITE_ID, True, id="another-proposals-invite"),
]


@pytest.mark.spec("MSM-07-040")
@pytest.mark.spec("CLP-05-001")
@pytest.mark.spec("CLP-10-009")
@pytest.mark.parametrize(("factory", "use_case"), _DECISIONS)
@pytest.mark.parametrize(("in_reply_to", "second_proposal"), _NAMING)
def test_a_decision_not_naming_its_proposal_is_refused_uncommitted(
    make_payload: MakePayload,
    factory: Callable[..., as_Activity],
    use_case: Callable[..., Any],
    in_reply_to: str | None,
    second_proposal: bool,
) -> None:
    """Nothing is ledgered, the register and consents stand, one notice goes.

    A decision naming another open proposal's Invite would otherwise decide
    the embargo its object names, which the owner may not have meant.
    """
    dl, _case_obj, embargo = _store()
    if second_proposal:
        _with_another_open_proposal(dl)
    register_before = _case(dl).embargo_register
    proposed_before = _case(dl).proposed_embargo_ids
    consents_before = _owner(dl).embargo_consents

    refused_id, result = _decide(
        dl, make_payload, factory, use_case, embargo, in_reply_to
    )

    assert result.disposition is HandlerDisposition.REFUSED, result.reason
    assert "MSM-07-040" in (result.reason or "")
    case = _case(dl)
    assert case.em_state == EM.PROPOSED
    assert case.proposed_embargo_ids == proposed_before
    assert case.embargo_register == register_before
    assert _owner(dl).embargo_consents == consents_before
    assert _ledger(dl) == []
    notice = assert_only_refusal_notice(dl, refused_id, _OWNER)
    assert "MSM-07-040" in str(notice["summary"])


@pytest.mark.spec("MSM-07-040")
@pytest.mark.spec("MSM-07-008")
@pytest.mark.spec("MSM-07-009")
@pytest.mark.parametrize(("factory", "use_case"), _DECISIONS)
def test_a_decision_naming_its_proposals_invite_is_applied(
    make_payload: MakePayload,
    factory: Callable[..., as_Activity],
    use_case: Callable[..., Any],
) -> None:
    """Beside another open proposal, the decision decides only its own."""
    dl, _case_obj, embargo = _store()
    _with_another_open_proposal(dl)

    _, result = _decide(
        dl, make_payload, factory, use_case, embargo, SEEDED_PROPOSAL_ID
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    case = _case(dl)
    assert embargo.id_ not in case.proposed_embargo_ids
    assert case.proposed_embargo_ids == [_OTHER_EMBARGO_ID]


def _ledger_delegated_proposal(
    dl: SqliteDataLayer, embargo_id: str, request_id: str
) -> str:
    """Record the CASE_MANAGER's Invite of *embargo_id* on the proposer's behalf.

    The creation-time revision's proposal entry: the CASE_MANAGER's own
    Invite, naming the proposer in ``attributedTo`` and the request it
    carries out in ``inReplyTo`` (EP-04-011, CM-24-020).  It is the case's
    first entry.  Returns the Invite's id.
    """
    case = cast(VulnerabilityCase, dl.read(_CASE_ID))
    invite_id = f"{_CASE_ID}/embargo_invites/creation-revision"
    entry = HashChainLedgerRecord(
        case_id=_CASE_ID,
        log_index=0,
        object_id=invite_id,
        semantic_type=MessageSemantics.INVITE_TO_EMBARGO_ON_CASE.value,
        payload_snapshot={
            "id": invite_id,
            "type": "Invite",
            "actor": _MANAGER,
            "attributedTo": "https://example.org/users/finder",
            "inReplyTo": request_id,
            "object": {"type": "EmbargoEvent", "id": embargo_id},
            "context": _CASE_ID,
        },
        prev_log_hash=case.genesis_hash,
        received_at=ACT_AT,
    ).to_ledger_entry()
    dl.create(entry)
    return invite_id


@pytest.mark.spec("MSM-07-040")
@pytest.mark.spec("CM-24-020")
@pytest.mark.parametrize(("factory", "use_case"), _DECISIONS)
@pytest.mark.parametrize("names", ["request", "invite"])
@pytest.mark.parametrize("indexed", [True, False], ids=["indexed", "ledgered"])
def test_a_delegated_proposal_is_named_by_its_invite_or_its_request(
    make_payload: MakePayload,
    factory: Callable[..., as_Activity],
    use_case: Callable[..., Any],
    names: str,
    indexed: bool,
) -> None:
    """The CASE_MANAGER's own Invite of a revision, or the case proposal it
    carries out, each names the proposal it decides.

    The committed Invite names it whether or not the open-proposal record
    still holds it, so the ledger is read when the record does not match.
    """
    dl, _case_obj, embargo = _store()
    request_id = "https://example.org/case_proposals/creation"
    invite_id = _ledger_delegated_proposal(dl, embargo.id_, request_id)
    case = _case(dl)
    # The CASE_MANAGER records its own Invite for the revision (EP-08-002).
    case.pending_embargo_proposal_index = (
        {embargo.id_: invite_id} if indexed else {}
    )
    dl.save(case)

    _, result = _decide(
        dl,
        make_payload,
        factory,
        use_case,
        embargo,
        request_id if names == "request" else invite_id,
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    assert embargo.id_ not in _case(dl).proposed_embargo_ids


@pytest.mark.spec("MSM-07-040")
@pytest.mark.spec("CLP-05-001")
@pytest.mark.parametrize(("factory", "use_case"), _DECISIONS)
def test_a_proposal_of_which_no_invite_is_held_cannot_be_named(
    make_payload: MakePayload,
    factory: Callable[..., as_Activity],
    use_case: Callable[..., Any],
) -> None:
    """With no Invite of the proposal held, any name is refused, not ours.

    An owner that reported to itself is sent no Invite of the creation-time
    revision (EP-04-027), so the CASE_MANAGER can hold none.  The decision
    names nothing the CASE_MANAGER can match, so it is refused with a
    notice, as any other unmatched name is.
    """
    dl, _case_obj, embargo = _store()
    case = _case(dl)
    case.pending_embargo_proposal_index = {}
    dl.save(case)

    refused_id, result = _decide(
        dl, make_payload, factory, use_case, embargo, SEEDED_PROPOSAL_ID
    )

    assert result.disposition is HandlerDisposition.REFUSED, result.reason
    assert "holds no Invite that proposed it" in (result.reason or "")
    assert _case(dl).proposed_embargo_ids == [embargo.id_]
    assert _ledger(dl) == []
    assert_only_refusal_notice(dl, refused_id, _OWNER)


@pytest.mark.spec("MSM-07-040")
@pytest.mark.spec("MSM-07-008")
@pytest.mark.spec("MSM-07-009")
@pytest.mark.parametrize("decide", [accept_embargo, reject_embargo])
@pytest.mark.parametrize("proposer", ["case-manager", "participant"])
def test_the_owners_own_decision_names_its_proposal(
    decide: Callable[..., Any], proposer: str
) -> None:
    """The decision the owner's trigger sends is admitted, whoever proposed.

    The CASE_MANAGER sends the owner its own copy of the Invite, under an id
    of its own (ADR-0232), and the owner names the Invite it holds, or the
    request a delegated one carries out (#6626).  Each names the proposal,
    so the decision decides it.
    """
    net = _net(f"names-{proposer}-{decide.__name__}")
    net.stores[OWNER].save(make(as_Service, id_=OWNER, name="Case Owner"))
    if proposer == "case-manager":
        _propose(net)
    else:
        _participant_proposes(net, "p", 30)
    (embargo_id,) = net.case(MANAGER).proposed_embargo_ids
    for _type, verdict in net.deliver(MANAGER, to=OWNER, type_="Invite"):
        assert verdict.disposition is HandlerDisposition.APPLIED, (
            verdict.reason
        )
    net.replay_ledger(OWNER)

    run_in_act(decide(net.stores[OWNER], net.case_id))
    verdicts = net.deliver(OWNER, to=MANAGER, type_="Update")

    assert verdicts, "the owner sent no decision"
    for _type, verdict in verdicts:
        assert verdict.disposition is HandlerDisposition.APPLIED, (
            verdict.reason
        )
    assert embargo_id not in net.case(MANAGER).proposed_embargo_ids
