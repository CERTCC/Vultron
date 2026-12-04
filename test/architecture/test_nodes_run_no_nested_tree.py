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
"""A BT node runs no tree of its own (BT-25-001, ADR-0207).

The walk (:mod:`test.architecture._nested_tree_runs`) starts at every
``update()`` and ``tick()`` of a class under ``vultron/core/behaviors/`` and
follows calls through ``vultron/core/``, as the CLP-10-005 one-tree ratchet
follows them from ``execute()``.  A run is an ``execute_with_setup()`` call, a
``BehaviourTree`` construction, or ``tick()``/``tick_once()`` on a behaviour
other than the node's own children.  A site is each function or method on a
path from a node to a run, named ``<path>::<qualname>``; a function that
writes a run the walk did not reach is a site too, unless it is a runner of
the act's own tree, named in the pinned exemption set
:data:`TREE_RUNNER_EXEMPTIONS`.

:data:`KNOWN_NESTED_TREE_RUN_SITES` lists the sites still to convert, each
tagged with the Task of Epic #6644 that converts it.  The list is exact: a
site it does not hold fails, and so does an entry the walk no longer finds.
A Task deletes its entries in the commit that converts them and never adds
one; an entry reached through more than one Task's sites carries the Task
expected to land last, and whichever PR stops it reaching a run deletes it.
#6554 empties the list.

Editing the list: one entry per line, grouped by Task, sorted by path inside
each group, a blank line between groups, so parallel PRs edit separate lines.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType

import pytest

from test.architecture import _corpus
from test.architecture._nested_tree_runs import (
    BEHAVIORS_ROOT,
    CORE_ROOT,
    Sites,
    build_nested_run_corpus,
    synthetic_corpus,
)

#: The Tasks of Epic #6644 that convert the remaining sites.
_OWNERS = frozenset({6551, 6552, 6553, 6700})

# Keyed ``<path>::<qualname>``.  Delete an entry in the commit that converts
# it; never add one.
# owner: #6554
KNOWN_NESTED_TREE_RUN_SITES: Mapping[str, int] = MappingProxyType(
    {
        # #6551: the single-entry ledger commits.
        "vultron/core/behaviors/case/nodes/content_offer.py::ApplyAdmittedCaseContentNode.update": 6551,
        "vultron/core/behaviors/case/nodes/content_offer.py::_AnswerCaseContentOfferNode._record_sent": 6551,
        "vultron/core/behaviors/case/nodes/embargo_revision_relay.py::RelayCreationTimeRevisionNode.update": 6551,
        "vultron/core/behaviors/case/nodes/full_case_invite.py::EmitInviteActorToFullCaseNode._record_sent": 6551,
        "vultron/core/behaviors/case/nodes/full_case_invite.py::EmitInviteActorToFullCaseNode.update": 6551,
        "vultron/core/behaviors/case/nodes/invite_revision_relay.py::RelayOpenProposalsToJoinerNode.update": 6551,
        "vultron/core/behaviors/case/nodes/lifecycle.py::CommitCaseLedgerEntryNode.update": 6551,
        "vultron/core/behaviors/case/nodes/stub_reissue.py::ReissueStubInvitesNode._commit_with_invitee_row": 6551,
        "vultron/core/behaviors/case/nodes/suggest_actor/emit.py::EmitNoteDuplicateRecommendationToOwnerNode.update": 6551,
        "vultron/core/behaviors/case_manager_commit.py::_CommitCaseManagerActivityBase._update_in_act": 6551,
        "vultron/core/behaviors/case_manager_commit.py::_CommitCaseManagerActivityBase.update": 6551,
        "vultron/core/behaviors/case_status_snapshot.py::EmitCaseStatusUpdateNode.update": 6551,
        "vultron/core/behaviors/embargo/copy_commit.py::consent_row_entry": 6551,
        "vultron/core/behaviors/embargo/decided_entries.py::commit_and_apply_decision": 6551,
        "vultron/core/behaviors/embargo/decided_entries.py::decide_commit_and_apply": 6551,
        "vultron/core/behaviors/embargo/nodes/abandon.py::AbandonEmbargoProposalsLifecycleNode.update": 6551,
        "vultron/core/behaviors/embargo/nodes/expiry_commit.py::_CommitConsentRowDecisionNode.update": 6551,
        "vultron/core/behaviors/embargo/nodes/lifecycle.py::_EmbargoLifecycleNode._decide": 6551,
        "vultron/core/behaviors/embargo/nodes/lifecycle.py::_EmbargoLifecycleNode.update": 6551,
        "vultron/core/behaviors/embargo/nodes/manager_commit.py::CommitEmbargoDecisionNode._record": 6551,
        "vultron/core/behaviors/embargo/nodes/manager_commit.py::CommitOwnConsentDecisionNode._row_entry": 6551,
        "vultron/core/behaviors/embargo/nodes/manager_commit.py::CommitOwnConsentDecisionNode.update": 6551,
        "vultron/core/behaviors/embargo/nodes/manager_consent.py::RecordManagerEmbargoConsentNode.update": 6551,
        "vultron/core/behaviors/embargo/nodes/proposal.py::RecordParticipantAcceptanceNode.update": 6551,
        "vultron/core/behaviors/embargo/nodes/proposal.py::RecordParticipantRejectionNode.update": 6551,
        "vultron/core/behaviors/embargo/nodes/proposal.py::_RecordReceivedConsentNode._record": 6551,
        "vultron/core/behaviors/embargo/nodes/reinvite.py::ReinviteStaleAccepterNode.update": 6551,
        "vultron/core/behaviors/embargo/nodes/relay.py::RelayEmbargoInviteToEachNode._commit_emission": 6551,
        "vultron/core/behaviors/embargo/nodes/relay.py::RelayEmbargoInviteToEachNode._invite_where_legal": 6551,
        "vultron/core/behaviors/embargo/nodes/relay.py::RelayEmbargoInviteToEachNode._relay_to": 6551,
        "vultron/core/behaviors/embargo/nodes/relay.py::RelayEmbargoInviteToEachNode.update": 6551,
        "vultron/core/behaviors/embargo/nodes/termination_commit.py::CommitAndApplyEmbargoTerminationNode._commit_update": 6551,
        "vultron/core/behaviors/embargo/nodes/termination_commit.py::CommitAndApplyEmbargoTerminationNode.update": 6551,
        "vultron/core/behaviors/embargo/nodes/withdrawal.py::RecordParticipantWithdrawalNode.update": 6551,
        "vultron/core/behaviors/note/case_manager_note.py::_CommitCaseManagerNoteBase.update": 6551,
        # #6552: the multi-entry ledger commits (work-list loop).
        "vultron/core/behaviors/case/nodes/invite_inert_participant.py::_SeatInertInviteeBase.update": 6552,
        "vultron/core/behaviors/case/nodes/invite_participant_persist.py::CommitInviteeAcceptEntriesNode.update": 6552,
        "vultron/core/behaviors/case/nodes/invite_reject_participant.py::_commit_latest_status": 6552,
        "vultron/core/behaviors/case/nodes/participant/status_entries.py::CommitParticipantStatusEntriesNode._commit_status": 6552,
        "vultron/core/behaviors/case/nodes/participant/status_entries.py::CommitParticipantStatusEntriesNode._record": 6552,
        "vultron/core/behaviors/case/nodes/participant/status_entries.py::CommitParticipantStatusEntriesNode.update": 6552,
        "vultron/core/behaviors/case/nodes/proposal_ledger.py::CommitNativeLedgerEntriesNode._commit_add_reports": 6552,
        "vultron/core/behaviors/case/nodes/proposal_ledger.py::CommitNativeLedgerEntriesNode._commit_case_statuses": 6552,
        "vultron/core/behaviors/case/nodes/proposal_ledger.py::CommitNativeLedgerEntriesNode._commit_creation_embargoes": 6552,
        "vultron/core/behaviors/case/nodes/proposal_ledger.py::CommitNativeLedgerEntriesNode._commit_genesis": 6552,
        "vultron/core/behaviors/case/nodes/proposal_ledger.py::CommitNativeLedgerEntriesNode._commit_one": 6552,
        "vultron/core/behaviors/case/nodes/proposal_ledger.py::CommitNativeLedgerEntriesNode._commit_participant_records": 6552,
        "vultron/core/behaviors/case/nodes/proposal_ledger.py::CommitNativeLedgerEntriesNode.update": 6552,
        "vultron/core/behaviors/case/participant_ledger.py::commit_case_participant_added": 6552,
        "vultron/core/behaviors/case/participant_ledger.py::commit_participant_status_added": 6552,
        "vultron/core/behaviors/embargo/nodes/invitation_expiry.py::ExpireInvitationsNode._expire": 6552,
        "vultron/core/behaviors/embargo/nodes/invitation_expiry.py::ExpireInvitationsNode.update": 6552,
        # #6553: the state-writer nodes.
        "vultron/core/behaviors/case/nodes/invite_inert_participant.py::AdvanceInviteeVFToVendorAwareNode.update": 6553,
        "vultron/core/behaviors/case/nodes/invite_reject_participant.py::ApplyInviteRejectToParticipantNode.update": 6553,
        "vultron/core/behaviors/case/nodes/participant/rm_closure.py::RMClosureWriter.close": 6553,
        "vultron/core/behaviors/case/nodes/proposal_participants.py::AddCaseActorParticipantNode._register_participant": 6553,
        "vultron/core/behaviors/case/nodes/proposal_participants.py::AddCaseActorParticipantNode.update": 6553,
        "vultron/core/behaviors/case/nodes/proposal_participants.py::AddOwnerParticipantNode.update": 6553,
        "vultron/core/behaviors/case/nodes/proposal_reporter.py::AddReporterParticipantNode.update": 6553,
        "vultron/core/behaviors/report/nodes/deploy_fix.py::TransitionCStoFixDeployed.update": 6553,
        "vultron/core/behaviors/report/nodes/develop_fix.py::TransitionCStoFixReady._ensure_vendor_aware": 6553,
        "vultron/core/behaviors/report/nodes/develop_fix.py::TransitionCStoFixReady._run_status_write": 6553,
        "vultron/core/behaviors/report/nodes/develop_fix.py::TransitionCStoFixReady.update": 6553,
        "vultron/core/behaviors/report/nodes/rm_transitions/valid.py::TransitionRMtoValid._advance_participant": 6553,
        "vultron/core/behaviors/report/nodes/rm_transitions/valid.py::TransitionRMtoValid.update": 6553,
        # #6700: ownership transfer, actor suggestion, the stub Invite, and
        # commit_emitted_activity() itself.
        "vultron/core/behaviors/case/nodes/invite_actor_emit.py::_StubInviteEmitBase._record_sent": 6700,
        "vultron/core/behaviors/case/nodes/invite_actor_emit.py::commit_stub_invite": 6700,
        "vultron/core/behaviors/case/nodes/owner_invite_stub.py::EmitOwnerDecidedStubInviteNode._record_sent": 6700,
        "vultron/core/behaviors/case/nodes/ownership_transfer.py::MakeOwnershipTransferOfferNode._record_sent": 6700,
        "vultron/core/behaviors/case/nodes/ownership_transfer.py::MakeOwnershipTransferOfferNode.update": 6700,
        "vultron/core/behaviors/case/nodes/ownership_transfer_apply.py::_TransferCaseOwnershipNode._commit": 6700,
        "vultron/core/behaviors/case/nodes/ownership_transfer_apply.py::_TransferCaseOwnershipNode._record_consequences": 6700,
        "vultron/core/behaviors/case/nodes/ownership_transfer_apply.py::_TransferCaseOwnershipNode._transfer": 6700,
        "vultron/core/behaviors/case/nodes/ownership_transfer_apply.py::_TransferCaseOwnershipNode.update": 6700,
        "vultron/core/behaviors/case/nodes/stub_reissue.py::ReissueStubInvitesNode._build_send_and_commit": 6700,
        "vultron/core/behaviors/case/nodes/stub_reissue.py::ReissueStubInvitesNode._reissue": 6700,
        "vultron/core/behaviors/case/nodes/stub_reissue.py::ReissueStubInvitesNode.update": 6700,
        "vultron/core/behaviors/case/nodes/suggest_actor/emit.py::EmitOfferCaseParticipantToOwnerNode._record_sent": 6700,
        "vultron/core/behaviors/case/nodes/suggest_actor/emit_response.py::EmitAcceptActorRecommendationNode.update": 6700,
        "vultron/core/behaviors/case/nodes/suggest_actor/emit_response.py::_AnswerRecommenderNode._record_sent": 6700,
        "vultron/core/behaviors/case/nodes/suggest_actor/recorded_offer.py::RecordedOfferAnswerInputMixin.update": 6700,
        "vultron/core/behaviors/helpers/emit.py::_EmitSingleActivityBase.update": 6700,
        "vultron/core/behaviors/sync/commit_tree.py::commit_emitted_activity": 6700,
    }
)

# A pinned exemption set, not a ratchet: the functions that run the act's one
# tree (the bridge's entry point and its setup and execute steps, the
# received-tree runner a use case calls, and the inbox pipeline).  A node
# reaching one is a site, so each is exempt only while no node reaches it.
# permanent: ADR-0207
TREE_RUNNER_EXEMPTIONS: frozenset[str] = frozenset(
    {
        "vultron/core/behaviors/bridge/bt_bridge.py::BTBridge.execute_with_setup",
        "vultron/core/behaviors/bridge/tree_execution.py::_BridgeExecution.execute_tree",
        "vultron/core/behaviors/bridge/tree_setup.py::_BridgeSetup.setup_tree",
        "vultron/core/behaviors/case/received_run/runner.py::run_received_tree",
        "vultron/core/behaviors/inbox/_process_payload.py::_run_bt_pipeline",
    }
)

#: A root the walk must enter: the loop that replaces nested runs, whose
#: ``tick()`` ticks its own child and so is no site.
_LOOP_TICK = "vultron/core/behaviors/work_list_loop.py::WorkListLoop.tick"


@dataclass(frozen=True)
class _Walk:
    """The real corpus's walk, taken once for the module."""

    #: Sites reached from a node, each with what it reaches.
    reached: Sites
    #: Every definition the walk entered.
    entered: frozenset[str]
    #: Every function under ``vultron/core/`` that writes a run itself.
    writers: Sites

    @property
    def found(self) -> Sites:
        """Every site: reached from a node, or an unreached non-runner writer."""
        found = {site: set(why) for site, why in self.reached.items()}
        for writer, runs in self.writers.items():
            if writer not in found and writer not in TREE_RUNNER_EXEMPTIONS:
                found[writer] = runs
        return found


@pytest.fixture(scope="module")
def walk() -> Iterator[_Walk]:
    corpus = build_nested_run_corpus()
    reached, entered = corpus.nested_run_sites(BEHAVIORS_ROOT)
    yield _Walk(reached, entered, corpus.run_writers(CORE_ROOT))
    _corpus.release_trees()


def _diff(found: Sites, known: Mapping[str, int]) -> str:
    lines: list[str] = []
    new = sorted(found.keys() - known.keys())
    gone = sorted(known.keys() - found.keys())
    if new:
        lines.append(
            "NEW nested tree runs reached from a BT node — compose the"
            " subtree as a child, or a run-time count as a WorkListLoop"
            " (BT-25-001, BT-25-002); never add an entry:"
        )
        lines += [f"  + {s}  ({'; '.join(sorted(found[s]))})" for s in new]
    if gone:
        lines.append(
            "CONVERTED sites (delete these entries from"
            " KNOWN_NESTED_TREE_RUN_SITES):"
        )
        lines += [f"  - {s}  (#{known[s]})" for s in gone]
    return "\n".join(lines)


@pytest.mark.spec("BT-25-001")
def test_no_node_reaches_a_nested_tree_run_outside_the_known_sites(
    walk: _Walk,
) -> None:
    found = walk.found
    assert found.keys() == KNOWN_NESTED_TREE_RUN_SITES.keys(), "\n" + _diff(
        found, KNOWN_NESTED_TREE_RUN_SITES
    )


def test_every_known_site_names_a_converting_task() -> None:
    stray = {
        site: owner
        for site, owner in KNOWN_NESTED_TREE_RUN_SITES.items()
        if owner not in _OWNERS
    }
    assert not stray, stray


def test_every_runner_exemption_still_runs_a_tree_unreached(
    walk: _Walk,
) -> None:
    """A pinned runner that no longer runs a tree, or is reached from a node,
    is no longer what the exemption says it is."""
    sites, writers = walk.reached, walk.writers
    assert writers.keys() >= TREE_RUNNER_EXEMPTIONS, sorted(
        TREE_RUNNER_EXEMPTIONS - writers.keys()
    )
    assert not TREE_RUNNER_EXEMPTIONS & sites.keys(), sorted(
        TREE_RUNNER_EXEMPTIONS & sites.keys()
    )


def test_the_walk_enters_the_work_list_loop_and_finds_no_run_there(
    walk: _Walk,
) -> None:
    """Keeps the ratchet from passing because the walk stopped seeing roots."""
    assert _LOOP_TICK in walk.entered
    assert _LOOP_TICK not in walk.reached


# ---------------------------------------------------------------------------
# Detector self-tests on synthetic sources
# ---------------------------------------------------------------------------

_NODES = "behaviors/synthetic.py"
_PATH = "vultron/core/behaviors/synthetic.py"


def _sites(source: str, others: Mapping[str, str] | None = None) -> Sites:
    sites, _ = synthetic_corpus(
        {_NODES: source, **(others or {})}
    ).nested_run_sites(BEHAVIORS_ROOT)
    return sites


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        return self._b.execute_with_setup(tree=t)\n",
            {"N.update"},
            id="direct-execute-with-setup",
        ),
        pytest.param(
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        py_trees.trees.BehaviourTree(root=t)\n",
            {"N.update"},
            id="behaviour-tree-construction",
        ),
        pytest.param(
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        self._held.tick_once()\n",
            {"N.update"},
            id="tick-once-on-a-held-behaviour",
        ),
        pytest.param(
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        for _ in other.tick():\n"
            "            pass\n",
            {"N.update"},
            id="tick-on-another-behaviour",
        ),
        pytest.param(
            "def helper(b):\n"
            "    return b.execute_with_setup(tree=t)\n"
            "class N(Behaviour):\n"
            "    def _record(self):\n"
            "        helper(self._b)\n"
            "    def update(self):\n"
            "        self._record()\n"
            "        self._record()\n",
            {"N.update", "N._record", "helper"},
            id="helper-reached-twice",
        ),
        pytest.param(
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        def _later():\n"
            "            self._b.execute_with_setup(tree=t)\n"
            "        return defer(_later)\n",
            {"N.update"},
            id="uncalled-nested-function",
        ),
        pytest.param(
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        return defer(lambda: self._b.execute_with_setup(t))\n",
            {"N.update"},
            id="lambda",
        ),
        pytest.param(
            "class Base(Behaviour):\n"
            "    def update(self):\n"
            "        self._hook()\n"
            "    def _hook(self):\n"
            "        pass\n"
            "class Quiet(Base):\n"
            "    pass\n"
            "class Loud(Base):\n"
            "    def _hook(self):\n"
            "        self._b.execute_with_setup(tree=t)\n",
            {"Base.update", "Loud._hook"},
            id="subclass-hook",
        ),
        pytest.param(
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        return execute_with_setup(t)\n",
            {"N.update"},
            id="bare-execute-with-setup",
        ),
        pytest.param(
            "from py_trees.trees import BehaviourTree\n"
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        BehaviourTree(root=t)\n",
            {"N.update"},
            id="bare-behaviour-tree",
        ),
        pytest.param(
            "from py_trees.trees import BehaviourTree as Tree\n"
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        Tree(root=t)\n",
            {"N.update"},
            id="aliased-behaviour-tree",
        ),
        pytest.param(
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        self._tree.tick_tock(period_ms=1)\n",
            {"N.update"},
            id="tick-tock",
        ),
        pytest.param(
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        bt = self._bridge.setup_tree(t)\n"
            "        return self._bridge.execute_tree(bt)\n",
            {"N.update"},
            id="bridge-steps-through-an-attribute",
        ),
        pytest.param(
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        return self._runner.run_received_tree(t)\n",
            {"N.update"},
            id="received-runner-through-an-attribute",
        ),
        pytest.param(
            "class Base(Behaviour):\n"
            "    def _commit(self):\n"
            "        self._b.execute_with_setup(tree=t)\n"
            "class N(Base):\n"
            "    def _commit(self):\n"
            "        return super()._commit()\n"
            "    def update(self):\n"
            "        self._commit()\n",
            {"N.update", "N._commit", "Base._commit"},
            id="super-call",
        ),
        pytest.param(
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        return Status.SUCCESS\n",
            set(),
            id="no-run",
        ),
        pytest.param(
            "def unreached(b):\n"
            "    return b.execute_with_setup(tree=t)\n"
            "class N(Behaviour):\n"
            "    def update(self):\n"
            "        return Status.SUCCESS\n",
            set(),
            id="helper-no-node-calls",
        ),
    ],
)
def test_the_walk_finds_each_run_shape(
    source: str, expected: set[str]
) -> None:
    assert set(_sites(source)) == {f"{_PATH}::{q}" for q in expected}


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("yield from super().tick()", id="super"),
        pytest.param("yield from self.decorated.tick()", id="decorated"),
        pytest.param("yield from self.children[0].tick()", id="child-index"),
        pytest.param(
            "for child in self.children:\n            yield from child.tick()",
            id="for-over-children",
        ),
        pytest.param(
            "first = self.children[0]\n        yield from first.tick()",
            id="bound-child",
        ),
        pytest.param("yield from self.guards.tick()", id="child-property"),
        pytest.param(
            "yield from [n for c in self.children for n in c.tick()]",
            id="comprehension-over-children",
        ),
    ],
)
def test_ticking_own_children_is_no_run(body: str) -> None:
    source = (
        "class C(Composite):\n"
        "    @property\n"
        "    def guards(self):\n"
        "        return self.children[0]\n"
        "    def tick(self):\n"
        f"        {body}\n"
    )
    assert _sites(source) == {}


def test_a_property_returning_another_behaviour_is_not_own() -> None:
    source = (
        "class C(Composite):\n"
        "    @property\n"
        "    def held(self):\n"
        "        return self._elsewhere\n"
        "    def tick(self):\n"
        "        yield from self.held.tick()\n"
    )
    assert set(_sites(source)) == {f"{_PATH}::C.tick"}


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(
            "class C(Composite):\n"
            "    @property\n"
            "    def loop(self):\n"
            "        return self.loop\n"
            "    def tick(self):\n"
            "        yield from self.loop.tick()\n",
            id="self-returning-property",
        ),
        pytest.param(
            "class C(Composite):\n"
            "    def tick(self):\n"
            "        first = self.children[0]\n"
            "        first = self._elsewhere\n"
            "        yield from first.tick()\n",
            id="name-also-bound-elsewhere",
        ),
        pytest.param(
            "class C(Composite):\n"
            "    def tick(self):\n"
            "        first = first\n"
            "        yield from first.tick()\n",
            id="name-bound-to-itself",
        ),
        pytest.param(
            "class C(Composite):\n"
            "    @property\n"
            "    def held(self):\n"
            "        pass\n"
            "    def tick(self):\n"
            "        yield from self.held.tick()\n",
            id="property-with-no-return",
        ),
        *(
            pytest.param(
                "class C(Composite):\n"
                f"    def tick(self{param}):\n"
                "        first = self.children[0]\n"
                f"        {rebind}\n"
                "        yield from first.tick()\n",
                id=f"rebound-by-{label}",
            )
            for label, param, rebind in [
                ("parameter", ", first=None", "pass"),
                ("annotation", "", "first: object = other"),
                ("unpacking", "", "first, second = pair"),
                ("walrus", "", "(first := other)"),
                ("with", "", "with ctx() as first:\n            pass"),
                (
                    "except",
                    "",
                    "try:\n            pass\n"
                    "        except Exception as first:\n            pass",
                ),
                ("augmented-assignment", "", "first += other"),
                ("import", "", "import first"),
                (
                    "nested-parameter",
                    "",
                    "def inner(first):\n            return first",
                ),
                ("lambda-parameter", "", "pick = lambda first: first"),
                ("nested-def", "", "def first():\n            pass"),
                ("nested-class", "", "class first:\n            pass"),
                (
                    "match-capture",
                    "",
                    "match x:\n            case first:\n                pass",
                ),
                (
                    "match-star",
                    "",
                    "match x:\n            case [*first]:\n"
                    "                pass",
                ),
                (
                    "match-mapping-rest",
                    "",
                    "match x:\n            case {**first}:\n"
                    "                pass",
                ),
                ("global", "", "global first"),
            ]
        ),
        pytest.param(
            "class C(Composite):\n"
            "    async def tick(self):\n"
            "        first = self.children[0]\n"
            "        async for first in other:\n"
            "            pass\n"
            "        first.tick()\n",
            id="rebound-by-async-for",
        ),
        pytest.param(
            "class C(Composite):\n"
            "    def tick(self):\n"
            "        self = other\n"
            "        yield from self.children[0].tick()\n",
            id="self-rebound",
        ),
        pytest.param(
            "class C(Composite):\n"
            "    def tick(this):\n"
            "        yield from self.children[0].tick()\n",
            id="self-not-the-first-parameter",
        ),
        pytest.param(
            "class C(Composite):\n"
            "    def tick(self):\n"
            "        yield from super(C, other).tick()\n",
            id="super-with-arguments",
        ),
        pytest.param(
            "class C(Composite):\n"
            "    def held(self):\n"
            "        return self.children[0]\n"
            "    def tick(self):\n"
            "        yield from self.held.tick()\n",
            id="method-not-property",
        ),
    ],
)
def test_a_receiver_not_proven_own_is_a_run(source: str) -> None:
    assert set(_sites(source)) == {f"{_PATH}::C.tick"}


def test_a_helper_in_another_core_package_is_followed() -> None:
    sites = _sites(
        "from vultron.core.services.runs import run\n"
        "class N(Behaviour):\n"
        "    def update(self):\n"
        "        run(self._b)\n",
        {
            "services/runs.py": "def run(b):\n    b.execute_with_setup(tree=t)\n"
        },
    )
    assert set(sites) == {
        f"{_PATH}::N.update",
        "vultron/core/services/runs.py::run",
    }
    assert sites[f"{_PATH}::N.update"] == {
        "calls vultron/core/services/runs.py::run"
    }


def test_run_writers_reads_every_function_without_a_root() -> None:
    corpus = synthetic_corpus(
        {
            _NODES: (
                "def unreached(b):\n"
                "    return b.execute_with_setup(tree=t)\n"
                "class W:\n"
                "    def close(self):\n"
                "        self._b.execute_with_setup(tree=t)\n"
                "    def own(self):\n"
                "        yield from self.children[0].tick()\n"
            )
        }
    )
    assert set(corpus.run_writers(CORE_ROOT)) == {
        f"{_PATH}::unreached",
        f"{_PATH}::W.close",
    }
