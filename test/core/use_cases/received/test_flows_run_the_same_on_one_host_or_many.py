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
"""Each case flow ends the same whether its actors share a host or not.

Every actor in a :class:`LedgerNetwork` is under one authority
(``example.org``), so they are co-located: a tree may open a sibling
actor's store (``store_for_actor``, ``clone_for_actor``).  Each test here
runs one Case Owner flow twice, once that way and once with an authority per
actor, as when each actor runs on its own host.  A flow is the Owner's
trigger, then every message the actors then send each other, delivered
until none is left; an invitation flow goes on with the invitee's answer,
delivered the same way.

The check that a flow does not depend on a shared host is a spy on
``SqliteDataLayer.clone_for_actor``, through which every sibling store is
opened: no actor may open another actor's store in either run, so whatever
reached a replica reached it as a delivered message (PCR-01-004).  The
authority per actor of the second run refuses only an open that asks
``require_same_authority``, and the flows make none for a sibling, so the
two runs agree as long as the spy stays empty; comparing them guards that
seam.  Within each run every replica must hold exactly the CASE_MANAGER's
case file and ledger (PCR-01-003).
"""

from collections.abc import Callable
from typing import Any, cast

import pytest

from test.support.act_runner import run_in_act
from test.support.ledger import ledger_entries
from test.support.ledger_rebuild import case_file_differences
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.core.behaviors import store_scope
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers.actor import (
    SvcAcceptCaseInviteUseCase,
    SvcRejectCaseInviteUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseInviteTriggerRequest,
    RejectCaseInviteTriggerRequest,
)
from vultron.errors import VultronUnhostedActorError
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from ._ledger_network import (
    BYSTANDER,
    MANAGER,
    NETWORKS,
    OWNER,
    LedgerNetwork,
    ledger_chain,
    rebuild_every_network,
)
from ._owner_triggers import (
    NEWCOMER,
    OwnerTrigger,
    OwnerTriggerUseCase,
    Setup,
    accept_embargo,
    accept_recommendation,
    add_note,
    add_object,
    add_on_behalf_status,
    add_product_status,
    add_report,
    add_status,
    bystander_is_a_vendor,
    bystander_recommends,
    bystander_removed,
    case_has_a_summary,
    defer,
    engage,
    invite_actor,
    leave_case,
    nothing,
    offer_case_reference,
    offer_item_update,
    offer_ownership_transfer,
    offer_participant_role,
    offer_product,
    offer_product_update,
    offer_vulnerability_item,
    owner_is_a_vendor_of_the_item,
    owner_network,
    owner_validated,
    ownership_transfer_offered,
    propose_embargo,
    proposer_revises,
    received_activity_id,
    reinstate_participant,
    reject_embargo,
    reject_recommendation,
    remove_participant,
    revise_embargo,
    terminate_embargo,
    trigger_ports,
    withdraw_ownership_transfer,
)

#: The two deployments a flow runs in.
ONE_HOST = "one-host"
HOST_PER_ACTOR = "host-per-actor"

#: The disposition of a delivery the receiver acted on.
APPLIED = HandlerDisposition.APPLIED

#: What an actor does once the Owner's flow has settled, such as the
#: invitee's answer to its Invite.
type Answer = Callable[[LedgerNetwork], None]


def _no_answer(net: LedgerNetwork) -> None:
    """The Owner's trigger is the whole flow."""


def _newcomer_answers(accept: bool) -> Answer:
    """The invitee, on a store of its own, answers the Invite the
    CASE_MANAGER sent it."""

    def answer(net: LedgerNetwork) -> None:
        dl = SqliteDataLayer(fresh_memory_url("newcomer"), actor_id=NEWCOMER)
        dl.save(make(as_Service, id_=NEWCOMER, name="Newcomer"))
        net.stores[NEWCOMER] = dl
        _settle(net)
        invite_id = received_activity_id(dl, "Invite", "VulnerabilityCase")
        if accept:
            use_case: OwnerTriggerUseCase = SvcAcceptCaseInviteUseCase(
                dl,
                AcceptCaseInviteTriggerRequest(
                    actor_id=NEWCOMER, invite_id=invite_id
                ),
                **trigger_ports(dl),
            )
        else:
            use_case = SvcRejectCaseInviteUseCase(
                dl,
                RejectCaseInviteTriggerRequest(
                    actor_id=NEWCOMER, invite_id=invite_id
                ),
                **trigger_ports(dl),
            )
        run_in_act(use_case)

    answer.__name__ = "accepts" if accept else "rejects"
    return answer


def _settle(net: LedgerNetwork) -> list[tuple[str, HandlerDisposition]]:
    """Deliver every queued message between the network's actors, in
    rounds, until a round delivers nothing; return each delivery's type
    and disposition, in order."""
    verdicts: list[tuple[str, HandlerDisposition]] = []
    while True:
        delivered = [
            (str(type_), verdict.disposition)
            for sender in list(net.stores)
            for receiver in list(net.stores)
            if receiver != sender
            for type_, verdict in net.deliver(sender, to=receiver)
        ]
        if not delivered:
            return verdicts
        verdicts.extend(delivered)


def _summary(net: LedgerNetwork, holder: str) -> dict[str, Any]:
    """*holder*'s case file, reduced to what the flow decides.

    Every id a run mints (an activity, a note, a ledger entry) differs from
    run to run, so the summary keeps the facts and counts, not the ids; it
    compares the two runs.  Within one run, :func:`_assert_converged`
    compares each replica with the CASE_MANAGER exactly.
    """
    dl = net.stores[holder]
    case = cast(VulnerabilityCase, dl.read(net.case_id))
    roster: dict[str, Any] = {}
    for actor_id, participant_id in case.actor_participant_index.items():
        record = cast(CaseParticipant, dl.read(str(participant_id)))
        status = record.participant_status
        roster[actor_id] = {
            "roles": sorted(str(role) for role in record.case_roles),
            "rm": None if status is None else str(status.rm.state),
            "consents": sorted(
                str(row.state) for row in record.embargo_consents
            ),
            "removed": record.removed,
        }
    return {
        "em": str(case.em_state),
        "embargo_entries": len(case.embargo_register),
        "proposals": len(case.proposed_embargo_ids),
        "active_embargo": case.active_embargo_id is not None,
        "notes": len(case.notes),
        "reports": len(case.vulnerability_reports),
        "roster": roster,
        "stub_summary": case.stub_summary,
        "ledger": [
            entry.semantic_type for entry in ledger_entries(dl, net.case_id)
        ],
    }


def _replicas(net: LedgerNetwork) -> list[str]:
    """Every actor the CASE_MANAGER still sends the case to: on its roster,
    holding the case, and not gone (its own RM ``CLOSED``).

    An invitee that declined never held the case, and a Case Owner that
    left is sent nothing after its Leave, so neither copy keeps up.
    """
    roster = net.case(MANAGER).actor_participant_index
    return [
        actor
        for actor in _holders(net)
        if actor != MANAGER
        and actor in roster
        and net.rm(MANAGER, actor) is not RM.CLOSED
    ]


def _assert_converged(net: LedgerNetwork) -> None:
    """Each replica holds exactly the CASE_MANAGER's case file and ledger."""
    manager_dl = net.stores[MANAGER]
    manager_chain = ledger_chain(net.stores[MANAGER], net.case_id)
    assert manager_chain, "the CASE_MANAGER recorded nothing"
    for replica in _replicas(net):
        assert (
            case_file_differences(manager_dl, net.stores[replica], net.case_id)
            == []
        ), replica
        assert (
            ledger_chain(net.stores[replica], net.case_id) == manager_chain
        ), replica


def _run_flow(
    trigger: OwnerTrigger,
    em_state: EM,
    setup: Setup,
    answer: Answer,
    deployment: str,
) -> dict[str, Any]:
    """Run the Owner's flow once; return how it ended."""
    net = owner_network(
        f"https://example.org/cases/{deployment}-{trigger.__name__}"
        f"-{answer.__name__}",
        em_state,
    )
    setup(net)
    run_in_act(trigger(net.stores[OWNER], net.case_id))
    verdicts = _settle(net)
    answer(net)
    verdicts.extend(_settle(net))
    _assert_converged(net)
    ended = {
        "verdicts": verdicts,
        "cases": {holder: _summary(net, holder) for holder in _holders(net)},
    }
    # In-memory stores for one actor share one engine (DL-07-004), so the
    # next run's stores would open this run's records: check this network
    # now, as the suite's rebuild check would at the end, then drop it.
    rebuild_every_network([net])
    NETWORKS.remove(net)
    for dl in net.stores.values():
        dl.close()
    return ended


def _holders(net: LedgerNetwork) -> list[str]:
    """Every actor in the network that holds the case."""
    return [
        actor
        for actor, dl in net.stores.items()
        if dl.read(net.case_id) is not None
    ]


@pytest.fixture
def opened_stores(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every store some actor opened for another actor through
    ``SqliteDataLayer.clone_for_actor``, the one way a tree opens a
    sibling's store, as ``a -> b``."""
    opened: list[str] = []
    clone = SqliteDataLayer.clone_for_actor

    def _spy(self: SqliteDataLayer, actor_id: str) -> SqliteDataLayer:
        if actor_id != self.actor_id:
            opened.append(f"{self.actor_id} -> {actor_id}")
        return clone(self, actor_id)

    monkeypatch.setattr(SqliteDataLayer, "clone_for_actor", _spy)
    return opened


def _host_per_actor(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give every actor an authority of its own: no actor's node hosts any
    other actor, so no tree can open another actor's store."""
    monkeypatch.setattr(
        store_scope, "same_authority", lambda a, b: bool(a) and a == b
    )


@pytest.mark.spec("PCR-01-003")
@pytest.mark.spec("PCR-01-004")
@pytest.mark.parametrize(
    ("trigger", "em_state", "setup", "answer"),
    [
        pytest.param(add_note, EM.ACTIVE, nothing, _no_answer, id="add-note"),
        pytest.param(
            add_status,
            EM.ACTIVE,
            nothing,
            _no_answer,
            id="add-participant-status",
        ),
        pytest.param(
            add_report, EM.ACTIVE, nothing, _no_answer, id="add-report"
        ),
        pytest.param(
            add_object, EM.ACTIVE, nothing, _no_answer, id="add-object"
        ),
        pytest.param(
            remove_participant,
            EM.ACTIVE,
            nothing,
            _no_answer,
            id="remove-participant",
        ),
        pytest.param(
            reinstate_participant,
            EM.ACTIVE,
            bystander_removed,
            _no_answer,
            id="reinstate-participant",
        ),
        pytest.param(
            invite_actor,
            EM.ACTIVE,
            case_has_a_summary,
            _no_answer,
            id="invite-actor",
        ),
        pytest.param(
            invite_actor,
            EM.ACTIVE,
            case_has_a_summary,
            _newcomer_answers(accept=True),
            id="invitee-accepts",
        ),
        pytest.param(
            invite_actor,
            EM.ACTIVE,
            case_has_a_summary,
            _newcomer_answers(accept=False),
            id="invitee-rejects",
        ),
        pytest.param(
            offer_participant_role,
            EM.ACTIVE,
            nothing,
            _no_answer,
            id="offer-participant-role",
        ),
        pytest.param(
            engage, EM.ACTIVE, owner_validated, _no_answer, id="engage"
        ),
        pytest.param(
            defer, EM.ACTIVE, owner_validated, _no_answer, id="defer"
        ),
        pytest.param(
            propose_embargo, EM.NONE, nothing, _no_answer, id="propose-embargo"
        ),
        pytest.param(
            revise_embargo, EM.ACTIVE, nothing, _no_answer, id="revise-embargo"
        ),
        pytest.param(
            accept_embargo,
            EM.ACTIVE,
            proposer_revises,
            _no_answer,
            id="accept-embargo",
        ),
        pytest.param(
            reject_embargo,
            EM.ACTIVE,
            proposer_revises,
            _no_answer,
            id="reject-embargo",
        ),
        pytest.param(
            terminate_embargo,
            EM.ACTIVE,
            nothing,
            _no_answer,
            id="terminate-embargo",
        ),
        pytest.param(
            accept_recommendation,
            EM.ACTIVE,
            bystander_recommends,
            _no_answer,
            id="accept-recommendation",
        ),
        pytest.param(
            reject_recommendation,
            EM.ACTIVE,
            bystander_recommends,
            _no_answer,
            id="reject-recommendation",
        ),
        pytest.param(
            offer_ownership_transfer,
            EM.ACTIVE,
            nothing,
            _no_answer,
            id="offer-ownership-transfer",
        ),
        pytest.param(
            leave_case, EM.NONE, nothing, _no_answer, id="leave-case"
        ),
        pytest.param(
            add_on_behalf_status,
            EM.ACTIVE,
            bystander_is_a_vendor,
            _no_answer,
            id="on-behalf-status",
        ),
        pytest.param(
            add_product_status,
            EM.ACTIVE,
            owner_is_a_vendor_of_the_item,
            _no_answer,
            id="product-status",
        ),
        pytest.param(
            offer_vulnerability_item,
            EM.ACTIVE,
            nothing,
            _no_answer,
            id="offer-vulnerability-item",
        ),
        pytest.param(
            offer_case_reference,
            EM.ACTIVE,
            nothing,
            _no_answer,
            id="offer-case-reference",
        ),
        pytest.param(
            offer_item_update,
            EM.ACTIVE,
            owner_is_a_vendor_of_the_item,
            _no_answer,
            id="offer-item-update",
        ),
        pytest.param(
            offer_product,
            EM.ACTIVE,
            owner_is_a_vendor_of_the_item,
            _no_answer,
            id="offer-product",
        ),
        pytest.param(
            offer_product_update,
            EM.ACTIVE,
            owner_is_a_vendor_of_the_item,
            _no_answer,
            id="offer-product-update",
        ),
        pytest.param(
            withdraw_ownership_transfer,
            EM.ACTIVE,
            ownership_transfer_offered,
            _no_answer,
            id="withdraw-ownership-transfer",
        ),
    ],
)
def test_a_flow_ends_the_same_on_one_host_or_one_host_per_actor(
    trigger: OwnerTrigger,
    em_state: EM,
    setup: Setup,
    answer: Answer,
    monkeypatch: pytest.MonkeyPatch,
    opened_stores: list[str],
) -> None:
    """No actor opened another actor's store in either deployment; in
    each run every replica holds exactly the CASE_MANAGER's case file and
    ledger; and the flow's deliveries are applied alike and leave every
    store with the same case in both deployments.

    The store spy covers both runs and is what fails for a flow that reads
    a sibling's store: what a replica holds came to it in a delivered
    message (PCR-01-004).  A store opened with ``require_same_authority``
    is refused in the second run, so a flow that came to rely on one would
    end differently there (PCR-01-003).
    """
    runs: dict[str, dict[str, Any]] = {
        ONE_HOST: _run_flow(trigger, em_state, setup, answer, ONE_HOST)
    }
    with monkeypatch.context() as patched:
        _host_per_actor(patched)
        runs[HOST_PER_ACTOR] = _run_flow(
            trigger, em_state, setup, answer, HOST_PER_ACTOR
        )

    assert opened_stores == []
    assert runs[ONE_HOST] == runs[HOST_PER_ACTOR]
    verdicts = runs[ONE_HOST]["verdicts"]
    # The first delivery is the Owner's own act, to the CASE_MANAGER.  A
    # later one may be skipped as a repeat, or refused, as a participant's
    # Accept of an embargo revision the Owner has already rejected is: the
    # two runs agree on each.
    assert verdicts[0][1] is APPLIED, verdicts


def test_the_host_per_actor_deployment_refuses_a_sibling_store(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The second deployment is the one it claims to be: with an authority
    per actor, opening another actor's store for a tree is refused, while
    the co-located deployment opens it (BT-05-005)."""
    owner_dl = SqliteDataLayer(
        fresh_memory_url("sibling-store"), actor_id=OWNER
    )
    try:
        sibling = store_scope.store_for_actor(
            owner_dl, BYSTANDER, require_same_authority=True
        )
        assert sibling.actor_id == BYSTANDER

        _host_per_actor(monkeypatch)

        with pytest.raises(VultronUnhostedActorError):
            store_scope.store_for_actor(
                owner_dl, BYSTANDER, require_same_authority=True
            )
    finally:
        owner_dl.close()
