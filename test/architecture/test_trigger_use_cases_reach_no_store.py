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
"""A trigger use case sets up its tree and hands it and the store to the bridge.

The rule (BT-25-009, ADR-0195, ADR-0207): a trigger use case reads no store
outside its tree.  What its request names by id — the executing actor, the
case, a stored object — is found by a lookup node at the front of the tree
(:mod:`vultron.core.behaviors.trigger_lookups`); the driving adapter has
already promoted the request's references to full ids (ADR-0032).

The scan is :mod:`test.architecture._store_reach`'s, shared with the
received-side check, under :data:`_RULE`: a store under
``vultron/core/use_cases/triggers/`` may be kept, handed to ``BTBridge`` (the
runner, in ``_base/bt.py``), to ``super().__init__``, or to a callable defined
in the scanned modules whose own store parameters are checked in turn.  Every
other use is a site.  ``_helpers.py`` is not scanned: it is the triggers'
reading library, so a store handed to one of its readers is a site of the
caller, never of the helper.  The request models (``requests/``,
``request_bodies/``) hold no store.

Store *writes* are not this check's: moving a trigger's writes into its tree
is #6607's, which adds its own check (AC-1 there), so a write method called on
a store is left to it (:data:`_WRITES`).

:data:`KNOWN_TRIGGER_STORE_REACHES` lists the sites still to convert, each
tagged with the Task that converts it, and only those Tasks may own one
(:data:`_OWNERS`).  The list is exact: a site it does not hold fails, and so
does an entry the scan no longer finds, so a Task deletes its entries as it
converts them and the emptied list keeps every trigger converted.
"""

import ast
from collections.abc import Iterator, Mapping
from pathlib import Path
from types import MappingProxyType

import pytest

from test.architecture import _corpus
from test.architecture._store_reach import (
    StoreRule,
    corpus_store_attributes,
    definitions_in,
    store_uses,
)

_TRIGGERS_ROOT = (
    _corpus.REPO_ROOT / "vultron" / "core" / "use_cases" / "triggers"
)

#: The modules under ``triggers/`` that hold no trigger use case: the reading
#: library and the request models.
_NOT_SCANNED = ("_helpers.py", "requests", "request_bodies")

#: The store methods that write; #6607 owns moving them into the tree.
_WRITES = frozenset(
    {
        "clear_all",
        "clear_table",
        "create",
        "delete",
        "inbox_append",
        "inbox_pop",
        "outbox_append",
        "outbox_pop",
        "save",
        "save_if_unchanged",
        "save_many",
        "update",
    }
)

#: A trigger use case hands its store to the bridge, which runs its tree.
_RULE = StoreRule(
    package="vultron.core.use_cases.triggers",
    runner="BTBridge",
    unchecked_methods=_WRITES,
)

#: The Tasks that convert the remaining sites (Epic #6549).
_OWNERS = frozenset({6606, 6701, 6939})

# Keyed ``<path>::<qualname>::<the expression that uses the store>``.  Delete
# an entry in the commit that converts it; never add one.
# owner: #6606, #6701, #6939
KNOWN_TRIGGER_STORE_REACHES: Mapping[str, int] = MappingProxyType(
    {
        # #6606: the actor, embargo, sync and note triggers and the shared base.
        "vultron/core/use_cases/triggers/_base/bt.py::SvcBTTriggerBase._with_case_clock_decisions::resolve_case(request.case_id, self._dl)": 6606,
        "vultron/core/use_cases/triggers/actor/_peers.py::_record_named_peer::dl.read": 6606,
        "vultron/core/use_cases/triggers/actor/invite_answer.py::SvcAcceptCaseInviteUseCase._prepare::resolve_actor(request.actor_id, self._dl)": 6606,
        "vultron/core/use_cases/triggers/actor/invite_answer.py::SvcAcceptCaseInviteUseCase._prepare::holds_received_activity(self._dl, request.invite_id)": 6606,
        "vultron/core/use_cases/triggers/actor/invite_answer.py::SvcRejectCaseInviteUseCase._prepare::resolve_actor(request.actor_id, self._dl)": 6606,
        "vultron/core/use_cases/triggers/actor/invite_answer.py::SvcRejectCaseInviteUseCase._prepare::holds_received_activity(self._dl, request.invite_id)": 6606,
        "vultron/core/use_cases/triggers/actor/participant_role.py::SvcOfferCaseParticipantRoleUseCase._execute_act::resolve_case(req.case_id, self._dl)": 6606,
        "vultron/core/use_cases/triggers/actor/participant_role.py::SvcOfferCaseParticipantRoleUseCase._execute_act::resolve_case_manager_id(case, self._dl)": 6606,
        "vultron/core/use_cases/triggers/actor/participant_role.py::SvcOfferCaseParticipantRoleUseCase._execute_act::dl=self._dl": 6606,
        "vultron/core/use_cases/triggers/embargo/_terms.py::SvcOfferEmbargoTermsBase._prepare::resolve_actor(request.actor_id, self._dl)": 6606,
        "vultron/core/use_cases/triggers/embargo/_terms.py::SvcOfferEmbargoTermsBase._prepare::resolve_case(request.case_id, self._dl)": 6606,
        "vultron/core/use_cases/triggers/embargo/accept.py::SvcAcceptEmbargoUseCase._prepare::dl = self._dl": 6606,
        "vultron/core/use_cases/triggers/embargo/reject.py::SvcRejectEmbargoUseCase._prepare::dl = self._dl": 6606,
        "vultron/core/use_cases/triggers/embargo/terminate.py::SvcTerminateEmbargoUseCase._prepare::dl = self._dl": 6606,
        "vultron/core/use_cases/triggers/embargo/withdraw.py::SvcWithdrawEmbargoUseCase._prepare::dl = self._dl": 6606,
        "vultron/core/use_cases/triggers/full_case_invite.py::_SvcFullCaseInviteReplyBase._prepare::resolve_actor(request.actor_id, self._dl)": 6606,
        "vultron/core/use_cases/triggers/full_case_invite.py::_SvcFullCaseInviteReplyBase._prepare::is_ledger_fresh_for_case(case_id, self._dl)": 6606,
        "vultron/core/use_cases/triggers/full_case_invite.py::_SvcFullCaseInviteReplyBase._prepare::ledger_tail_position(case_id, self._dl)": 6606,
        "vultron/core/use_cases/triggers/note.py::SvcAddNoteToCaseUseCase._prepare::resolve_actor(request.actor_id, self._dl)": 6606,
        "vultron/core/use_cases/triggers/note.py::SvcAddNoteToCaseUseCase._prepare::resolve_case(request.case_id, self._dl)": 6606,
        "vultron/core/use_cases/triggers/note.py::SvcAddNoteToCaseUseCase._prepare::has_role(self._actor_id, self._case_id, CVDRole.CASE_MANAGER, self._dl)": 6606,
        "vultron/core/use_cases/triggers/sync_log_entry.py::SvcSyncLogEntryUseCase._prepare::resolve_actor(request.actor_id, self._dl)": 6606,
        "vultron/core/use_cases/triggers/sync_log_entry.py::SvcSyncLogEntryUseCase._prepare::_find_case_actor_id(self._dl, self._case_id)": 6606,
        "vultron/core/use_cases/triggers/sync_log_entry.py::SvcSyncLogEntryUseCase._prepare::hosts_actor(self._dl, self._actor_id)": 6606,
        "vultron/core/use_cases/triggers/sync_log_entry.py::SvcSyncLogEntryUseCase._handle_result::commit_dl: CasePersistence = self._dl": 6606,
        "vultron/core/use_cases/triggers/sync_log_entry.py::SvcSyncLogEntryUseCase._handle_result::self._dl.actor_id": 6606,
        "vultron/core/use_cases/triggers/sync_log_entry.py::SvcSyncLogEntryUseCase._handle_result::self._dl.clone_for_actor": 6606,
        # #6701: the ownership and recommendation triggers (rewritten by #6466, #6697).
        "vultron/core/use_cases/triggers/actor/ownership.py::SvcOfferCaseOwnershipTransferUseCase._prepare::resolve_actor(request.actor_id, self._dl)": 6701,
        "vultron/core/use_cases/triggers/actor/ownership.py::SvcOfferCaseOwnershipTransferUseCase._prepare::resolve_case(request.case_id, self._dl)": 6701,
        "vultron/core/use_cases/triggers/actor/ownership.py::SvcOfferCaseOwnershipTransferUseCase._prepare::resolve_case_manager_id(self._case, self._dl)": 6701,
        "vultron/core/use_cases/triggers/actor/ownership.py::SvcOfferCaseOwnershipTransferUseCase._prepare::why_may_not_act_on_case(self._case, self._dl, normalise_actor_id(request.transferee_id))": 6701,
        "vultron/core/use_cases/triggers/actor/ownership.py::_SvcOwnershipAnswerBase._prepare::resolve_actor(request.actor_id, self._dl)": 6701,
        "vultron/core/use_cases/triggers/actor/ownership.py::SvcWithdrawCaseOwnershipTransferUseCase._held_case_id::read_held_activity(self._received_activities, self._dl, offer_id, 'Offer(VulnerabilityCase)')": 6701,
        "vultron/core/use_cases/triggers/actor/ownership.py::SvcWithdrawCaseOwnershipTransferUseCase._prepare::resolve_case(self._case_id, self._dl)": 6701,
        "vultron/core/use_cases/triggers/actor/ownership.py::SvcWithdrawCaseOwnershipTransferUseCase._prepare::resolve_case_manager_id(case, self._dl)": 6701,
        "vultron/core/use_cases/triggers/actor/recommendation.py::_SvcRecommendActorBase._prepare_recommendation::resolve_actor(actor_id, self._dl)": 6701,
        "vultron/core/use_cases/triggers/actor/recommendation.py::_SvcRecommendActorBase._prepare_recommendation::resolve_case(case_id, self._dl)": 6701,
        "vultron/core/use_cases/triggers/actor/recommendation.py::SvcSuggestActorToCaseUseCase._prepare::has_role(self._actor_id, self._case.id_, CVDRole.CASE_OWNER, self._dl)": 6701,
        "vultron/core/use_cases/triggers/actor/recommendation.py::SvcInviteActorToCaseUseCase._prepare::has_role(self._actor_id, self._case.id_, CVDRole.CASE_MANAGER, self._dl)": 6701,
        "vultron/core/use_cases/triggers/actor/recommendation.py::SvcInviteActorToCaseUseCase._refuse_unaskable_invite::has_role(self._actor_id, case_id, CVDRole.CASE_OWNER, self._dl)": 6701,
        "vultron/core/use_cases/triggers/actor/recommendation.py::SvcInviteActorToCaseUseCase._refuse_unaskable_invite::has_role(invitee_id, case_id, CVDRole.CASE_MANAGER, self._dl)": 6701,
        "vultron/core/use_cases/triggers/actor/recommendation.py::SvcInviteActorToCaseUseCase._refuse_unaskable_invite::removed_participant_refusal(self._dl, self._case, invitee_id, case_id)": 6701,
        "vultron/core/use_cases/triggers/actor/recommendation.py::SvcInviteActorToCaseUseCase._refuse_unaskable_invite::not_invitable_refusal(self._dl, self._case, invitee_id)": 6701,
        "vultron/core/use_cases/triggers/actor/recommendation.py::SvcInviteActorToCaseUseCase._invitee_report_statements::listed_item(self._dl, case, _as_id(ref) or '')": 6701,
        "vultron/core/use_cases/triggers/actor/recommendation.py::SvcInviteActorToCaseUseCase._invitee_report_statements::original_report(self._dl, case)": 6701,
        "vultron/core/use_cases/triggers/actor/recommendation.py::SvcInviteActorToCaseUseCase._invitee_report_statements::report_statement_refusals(self._dl, case, statements, invitee_roles=request.roles or [])": 6701,
        "vultron/core/use_cases/triggers/actor/recommendation.py::_SvcActorRecommendationAnswerBase._prepare::resolve_actor(request.actor_id, self._dl)": 6701,
        # #6939: the content-offer, product and participant-move triggers.
        "vultron/core/use_cases/triggers/case/content_offer.py::_SvcOfferCaseContentBase._prepare::resolve_actor(request.actor_id, self._dl)": 6939,
        "vultron/core/use_cases/triggers/case/content_offer.py::_SvcOfferCaseContentBase._prepare::resolve_case(request.case_id, self._dl)": 6939,
        "vultron/core/use_cases/triggers/case/content_offer.py::_SvcOfferCaseContentBase._prepare::may_act_on_case(case, self._dl, self._actor_id)": 6939,
        "vultron/core/use_cases/triggers/case/content_offer.py::SvcOfferVulnerabilityItemUpdateUseCase._build_record::listed_item(self._dl, case, request.item_id)": 6939,
        "vultron/core/use_cases/triggers/case/content_offer.py::_SvcCaseContentOfferDecisionBase._prepare::resolve_actor(request.actor_id, self._dl)": 6939,
        "vultron/core/use_cases/triggers/case/content_offer.py::_SvcCaseContentOfferDecisionBase._prepare::resolve_case(request.case_id, self._dl)": 6939,
        "vultron/core/use_cases/triggers/case/content_offer.py::_SvcCaseContentOfferDecisionBase._prepare::has_role(self._actor_id, self._case_id, CVDRole.CASE_MANAGER, self._dl)": 6939,
        "vultron/core/use_cases/triggers/case/content_offer.py::_SvcCaseContentOfferDecisionBase._prepare::recorded_content_offer(self._dl, self._case_id, request.offer_id)": 6939,
        "vultron/core/use_cases/triggers/case/content_offer.py::SvcAcceptCaseContentOfferUseCase._check_decidable::require_admissible(self._dl, case, self._offer, self._trigger_activity.held_offered_content(self._offer.offer_id))": 6939,
        "vultron/core/use_cases/triggers/case/participant_move.py::_SvcParticipantMoveUseCase._prepare::resolve_actor(request.actor_id, self._dl)": 6939,
        "vultron/core/use_cases/triggers/case/participant_move.py::_SvcParticipantMoveUseCase._prepare::resolve_case(request.case_id, self._dl)": 6939,
        "vultron/core/use_cases/triggers/case/product_offer.py::_require_combinable::combination_refusal(dl, case, product, holder_id)": 6939,
        "vultron/core/use_cases/triggers/case/product_offer.py::SvcOfferProductToParticipantUseCase._build_record::vendor_record(self._dl, case, request.participant_id)": 6939,
        "vultron/core/use_cases/triggers/case/product_offer.py::SvcOfferProductUpdateUseCase._build_record::product_holder(self._dl, case, request.product_id)": 6939,
        "vultron/core/use_cases/triggers/case/product_offer.py::SvcOfferProductUpdateUseCase._build_record::held_product(self._dl, case, request.product_id)": 6939,
        "vultron/core/use_cases/triggers/case/product_status.py::SvcAddProductStatusUseCase._prepare::resolve_actor(request.actor_id, self._dl)": 6939,
        "vultron/core/use_cases/triggers/case/product_status.py::SvcAddProductStatusUseCase._prepare::resolve_case(request.case_id, self._dl)": 6939,
        "vultron/core/use_cases/triggers/case/product_status.py::SvcAddProductStatusUseCase._prepare::product_status_refusals(self._dl, case, status, self._participant_id, self._actor_id)": 6939,
    }
)


def _trigger_modules() -> Iterator[tuple[Path, ast.AST]]:
    for path, tree in _corpus.all_trees(_TRIGGERS_ROOT):
        rel = path.relative_to(_TRIGGERS_ROOT)
        if rel.parts[0] not in _NOT_SCANNED:
            yield path, tree


def _site_keys(modules: list[tuple[Path, ast.AST]]) -> set[str]:
    definitions = definitions_in(tree for _, tree in modules)
    attributes = corpus_store_attributes((tree for _, tree in modules), _RULE)
    return {
        f"{path.relative_to(_corpus.REPO_ROOT).as_posix()}"
        f"::{use.function}::{use.shown}"
        for path, tree in modules
        for use in store_uses(
            tree,
            _corpus.package_of(path),
            _RULE,
            definitions=definitions,
            known_attributes=attributes,
        )
    }


@pytest.fixture(scope="module")
def sites() -> set[str]:
    modules = list(_trigger_modules())
    assert modules, f"corpus drifted: no module under {_TRIGGERS_ROOT}"
    assert any(
        isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == _RULE.runner
        for _, tree in modules
        for n in ast.walk(tree)
    ), f"corpus drifted: no trigger module calls {_RULE.runner}"
    return _site_keys(modules)


@pytest.mark.spec("BT-25-009")
def test_no_trigger_use_case_reaches_the_store_outside_its_tree(
    sites: set[str],
) -> None:
    """Every site the scan finds is one a Task already owns."""
    new = sorted(sites - KNOWN_TRIGGER_STORE_REACHES.keys())
    assert not new, (
        "trigger use cases reaching the store outside their tree: find the"
        " value with a lookup node at the front of the tree (BT-25-009,"
        " vultron/core/behaviors/trigger_lookups.py) instead of adding an"
        " entry:\n" + "\n".join(f"  {s}" for s in new)
    )


@pytest.mark.spec("BT-25-009")
def test_every_listed_site_is_still_there(sites: set[str]) -> None:
    """A converted site's entry is deleted with it."""
    stale = sorted(KNOWN_TRIGGER_STORE_REACHES.keys() - sites)
    assert not stale, (
        "KNOWN_TRIGGER_STORE_REACHES lists sites the scan no longer finds;"
        " delete them:\n" + "\n".join(f"  {s}" for s in stale)
    )


def test_every_listed_site_names_a_converting_task() -> None:
    """Only the Tasks converting the remaining triggers own an entry."""
    foreign = sorted(
        f"{site}: #{owner}"
        for site, owner in KNOWN_TRIGGER_STORE_REACHES.items()
        if owner not in _OWNERS
    )
    assert not foreign, "entries owned by no converting Task:\n" + "\n".join(
        f"  {f}" for f in foreign
    )


# ---------------------------------------------------------------------------
# Detector self-tests on synthetic sources
# ---------------------------------------------------------------------------

_PKG = f"{_RULE.package}.fault"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            "class Base:\n"
            "    def __init__(self, dl: CasePersistence, request):\n"
            "        self._dl = dl\n"
            "    def execute(self):\n"
            "        bridge = BTBridge(datalayer=self._dl)\n",
            [],
            id="kept-and-handed-to-the-bridge",
        ),
        pytest.param(
            "class UC(Base):\n"
            "    def __init__(self, dl: CasePersistence, request):\n"
            "        super().__init__(dl, request)\n"
            "class Base:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n",
            [],
            id="handed-to-a-base-in-the-package",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _prepare(self):\n"
            "        self._case = self._dl.read_case(self._request.case_id)\n",
            ["UC._prepare::self._dl.read_case"],
            id="read-before-the-run",
        ),
        pytest.param(
            "from vultron.core.use_cases.triggers._helpers import (\n"
            "    resolve_case,\n"
            ")\n"
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _prepare(self):\n"
            "        self._case = resolve_case(self._case_id, self._dl)\n",
            ["UC._prepare::resolve_case(self._case_id, self._dl)"],
            id="handed-to-a-reader-outside-the-scan",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _prepare(self):\n"
            "        dl = self._dl\n",
            ["UC._prepare::dl = self._dl"],
            id="aliased",
        ),
        pytest.param(
            "class UC:\n"
            "    def __init__(self, dl, request):\n"
            "        self._dl = dl\n"
            "    def _prepare(self):\n"
            "        self._dl.create(self._record)\n",
            [],
            id="a-write-is-left-to-6607",
        ),
        pytest.param(
            "class _Leaf(Node):\n"
            "    def __init__(self, case_id: str):\n"
            "        self._case_id = case_id\n"
            "    def update(self):\n"
            "        return self._case_id.strip()\n",
            [],
            id="a-constructor-first-parameter-is-no-store",
        ),
    ],
)
def test_detector(source: str, expected: list[str]) -> None:
    assert [
        f"{use.function}::{use.shown}"
        for use in store_uses(_corpus.parse_inline(source), _PKG, _RULE)
    ] == expected
