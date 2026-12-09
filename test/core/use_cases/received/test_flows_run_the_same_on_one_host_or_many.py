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
actor, as when each actor runs on its own host, where no sibling store can
be opened.  A flow is the Owner's trigger, its delivery to the CASE_MANAGER,
and the delivery of everything the CASE_MANAGER then queued to each replica.

The flow must end the same in both runs, every replica holding the
CASE_MANAGER's case (PCR-01-003), and no actor may open another actor's
store in either run, so whatever reached a replica reached it as a
delivered message (PCR-01-004).
"""

from typing import Any, cast

import pytest

from test.support.act_runner import run_in_act
from test.support.ledger import ledger_entries
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors import store_scope
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.em import EM
from vultron.errors import VultronUnhostedActorError

from ._ledger_network import (
    BYSTANDER,
    MANAGER,
    NETWORKS,
    OWNER,
    REPLICAS,
    LedgerNetwork,
    rebuild_every_network,
)
from ._owner_triggers import (
    OwnerTrigger,
    Setup,
    accept_embargo,
    add_note,
    add_object,
    add_report,
    add_status,
    bystander_removed,
    case_has_a_summary,
    defer,
    engage,
    invite_actor,
    nothing,
    offer_participant_role,
    owner_network,
    owner_validated,
    propose_embargo,
    proposer_revises,
    reinstate_participant,
    reject_embargo,
    remove_participant,
    revise_embargo,
    terminate_embargo,
)

#: The two deployments a flow runs in.
ONE_HOST = "one-host"
HOST_PER_ACTOR = "host-per-actor"


def _summary(net: LedgerNetwork, holder: str) -> dict[str, Any]:
    """*holder*'s case file, reduced to what the flow decides.

    Every id a run mints (an activity, a note, a ledger entry) differs from
    run to run, so the summary keeps the facts and counts, not the ids.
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
    }


def _ledger_types(net: LedgerNetwork, holder: str) -> list[str]:
    """The semantic types of *holder*'s ledger entries for the case, in
    chain order."""
    return [
        entry.semantic_type
        for entry in ledger_entries(net.stores[holder], net.case_id)
    ]


def _run_flow(
    trigger: OwnerTrigger, em_state: EM, setup: Setup, deployment: str
) -> dict[str, Any]:
    """Run the Owner's flow once; return how it ended."""
    net = owner_network(
        f"https://example.org/cases/{deployment}-{trigger.__name__}",
        em_state,
    )
    setup(net)
    run_in_act(trigger(net.stores[OWNER], net.case_id))
    verdicts = [
        (type_, verdict.disposition)
        for type_, verdict in net.deliver(OWNER, to=MANAGER)
    ]
    for replica in REPLICAS:
        verdicts.extend(
            (type_, verdict.disposition)
            for type_, verdict in net.deliver(MANAGER, to=replica)
        )
    ended = {
        "verdicts": verdicts,
        "cases": {
            holder: _summary(net, holder) for holder in (MANAGER, *REPLICAS)
        },
        "ledgers": {
            holder: _ledger_types(net, holder)
            for holder in (MANAGER, *REPLICAS)
        },
    }
    # In-memory stores for one actor share one engine (DL-07-004), so the
    # next run's stores would open this run's records: check this network
    # now, as the suite's rebuild check would at the end, then drop it.
    rebuild_every_network([net])
    NETWORKS.remove(net)
    for dl in net.stores.values():
        dl.close()
    return ended


@pytest.fixture
def opened_stores(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every store some actor opened for another actor, as ``a -> b``."""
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
    ("trigger", "em_state", "setup"),
    [
        pytest.param(add_note, EM.ACTIVE, nothing, id="add-note"),
        pytest.param(
            add_status, EM.ACTIVE, nothing, id="add-participant-status"
        ),
        pytest.param(add_report, EM.ACTIVE, nothing, id="add-report"),
        pytest.param(add_object, EM.ACTIVE, nothing, id="add-object"),
        pytest.param(
            remove_participant, EM.ACTIVE, nothing, id="remove-participant"
        ),
        pytest.param(
            reinstate_participant,
            EM.ACTIVE,
            bystander_removed,
            id="reinstate-participant",
        ),
        pytest.param(
            invite_actor, EM.ACTIVE, case_has_a_summary, id="invite-actor"
        ),
        pytest.param(
            offer_participant_role,
            EM.ACTIVE,
            nothing,
            id="offer-participant-role",
        ),
        pytest.param(engage, EM.ACTIVE, owner_validated, id="engage"),
        pytest.param(defer, EM.ACTIVE, owner_validated, id="defer"),
        pytest.param(propose_embargo, EM.NONE, nothing, id="propose-embargo"),
        pytest.param(revise_embargo, EM.ACTIVE, nothing, id="revise-embargo"),
        pytest.param(
            accept_embargo, EM.ACTIVE, proposer_revises, id="accept-embargo"
        ),
        pytest.param(
            reject_embargo, EM.ACTIVE, proposer_revises, id="reject-embargo"
        ),
        pytest.param(
            terminate_embargo, EM.ACTIVE, nothing, id="terminate-embargo"
        ),
    ],
)
def test_a_flow_ends_the_same_on_one_host_or_one_host_per_actor(
    trigger: OwnerTrigger,
    em_state: EM,
    setup: Setup,
    monkeypatch: pytest.MonkeyPatch,
    opened_stores: list[str],
) -> None:
    """The flow's deliveries are applied alike and leave every store with
    the same case in both deployments; each replica holds the CASE_MANAGER's
    case and ledger; and no actor opened another actor's store.

    The co-located run comes first, so a flow that worked only by reading a
    sibling's store, or that left something only a shared host could carry,
    ends differently in the second run, where each actor is on a host of its
    own (PCR-01-003).  The store spy covers both runs: what a replica holds
    came to it in a delivered message (PCR-01-004).
    """
    runs: dict[str, dict[str, Any]] = {
        ONE_HOST: _run_flow(trigger, em_state, setup, ONE_HOST)
    }
    with monkeypatch.context() as patched:
        _host_per_actor(patched)
        runs[HOST_PER_ACTOR] = _run_flow(
            trigger, em_state, setup, HOST_PER_ACTOR
        )

    assert opened_stores == []
    assert runs[ONE_HOST] == runs[HOST_PER_ACTOR]
    ended = runs[ONE_HOST]
    assert ended["verdicts"][0] == (_owner_act_type(ended), APPLIED), ended[
        "verdicts"
    ]
    # A replica may already hold what a later message repeats, such as the
    # termination notice after the termination's own ledger entry.
    assert all(
        disposition in (APPLIED, SKIPPED)
        for _, disposition in ended["verdicts"]
    ), ended["verdicts"]
    for replica in REPLICAS:
        assert ended["cases"][replica] == ended["cases"][MANAGER], replica
        assert ended["ledgers"][replica] == ended["ledgers"][MANAGER], replica
    assert ended["ledgers"][MANAGER], "the CASE_MANAGER recorded nothing"


#: The disposition of a delivery the receiver acted on.
APPLIED = HandlerDisposition.APPLIED
#: The disposition of a delivery that repeats what the receiver holds.
SKIPPED = HandlerDisposition.SKIPPED


def _owner_act_type(ended: dict[str, Any]) -> str:
    """The type of the first delivery, the Owner's own act."""
    return cast(str, ended["verdicts"][0][0])


def test_the_host_per_actor_deployment_refuses_a_sibling_store(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The second deployment is the one it claims to be: with an authority
    per actor, opening another actor's store for a tree is refused, while
    the co-located deployment opens it (BT-05-005)."""
    owner_dl = SqliteDataLayer("sqlite:///:memory:", actor_id=OWNER)
    sibling = store_scope.store_for_actor(
        owner_dl, BYSTANDER, require_same_authority=True
    )
    assert sibling.actor_id == BYSTANDER

    _host_per_actor(monkeypatch)

    with pytest.raises(VultronUnhostedActorError):
        store_scope.store_for_actor(
            owner_dl, BYSTANDER, require_same_authority=True
        )
