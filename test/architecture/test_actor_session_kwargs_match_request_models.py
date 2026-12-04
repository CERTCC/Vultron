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

"""Architecture invariant: an ``ActorSession`` verb method cannot accept a keyword
the trigger endpoint would silently drop (DEMOMA-26-012).

Each ``ActorSession`` trigger method builds a request body and posts it to a
trigger endpoint whose body is validated by a request model with
``extra="ignore"`` (TRIG-03-002).  A keyword the method accepts but the model does
not declare would be dropped without error — the exact silent-no-op class
``ActorSession`` exists to make unrepresentable.  This test pins each method's
keyword parameters to a subset of its request model's fields (minus ``actor_id``,
which the URL path supplies), so adding a stray or misspelled keyword to a method
fails here rather than at demo runtime.

``case_id`` is deliberately *not* a method keyword — it is bound with
``with_case`` — so a method whose model requires ``case_id`` simply omits it from
its parameters; a subset check (not equality) is therefore the right relation.
"""

import inspect
from collections.abc import Callable
from typing import Any

import pytest

from test.support.signatures import signature_of
from vultron.core.use_cases.triggers.request_bodies import (
    AcceptActorRecommendationRequest,
    AcceptCaseInviteRequest,
    AcceptCaseOwnershipTransferRequest,
    AcceptEmbargoRequest,
    AckReportRequest,
    AddNoteToCaseRequest,
    CaseTriggerRequest,
    CreateCaseRequest,
    FullCaseInviteReplyRequest,
    InvalidateReportRequest,
    InviteActorToCaseRequest,
    LeaveCaseRequest,
    NotifyFixDeployedRequest,
    NotifyFixReadyRequest,
    NotifyPublishedRequest,
    OfferCaseOwnershipTransferRequest,
    ProposeEmbargoRequest,
    ProposeEmbargoRevisionRequest,
    ReinstateParticipantRequest,
    RejectActorRecommendationRequest,
    RejectCaseInviteRequest,
    RejectCaseOwnershipTransferRequest,
    RemoveParticipantRequest,
    SetStubSummaryRequest,
    SubmitReportRequest,
    SuggestActorToCaseRequest,
    SyncLogEntryRequest,
    TerminateEmbargoRequest,
    ValidateReportRequest,
    WithdrawCaseOwnershipTransferRequest,
)
from vultron.demo.actor_session import ActorSession

#: One entry per ``ActorSession`` trigger verb: method name → request model whose
#: body the endpoint validates.  Every public verb method MUST appear here (the
#: coverage test below fails if a method is added without an entry), which forces
#: a new verb to declare which model bounds its keywords.
METHOD_TO_MODEL = {
    "submit_report": SubmitReportRequest,
    "ack_report": AckReportRequest,
    "validate_report": ValidateReportRequest,
    "invalidate_report": InvalidateReportRequest,
    "create_case": CreateCaseRequest,
    "engage_case": CaseTriggerRequest,
    "invite_actor_to_case": InviteActorToCaseRequest,
    "suggest_actor_to_case": SuggestActorToCaseRequest,
    "accept_case_invite": AcceptCaseInviteRequest,
    "accept_full_case_invite": FullCaseInviteReplyRequest,
    "reject_case_invite": RejectCaseInviteRequest,
    "remove_participant": RemoveParticipantRequest,
    "reinstate_participant": ReinstateParticipantRequest,
    "accept_actor_recommendation": AcceptActorRecommendationRequest,
    "reject_actor_recommendation": RejectActorRecommendationRequest,
    "offer_case_ownership_transfer": OfferCaseOwnershipTransferRequest,
    "accept_case_ownership_transfer": AcceptCaseOwnershipTransferRequest,
    "reject_case_ownership_transfer": RejectCaseOwnershipTransferRequest,
    "withdraw_case_ownership_transfer": WithdrawCaseOwnershipTransferRequest,
    "add_note_to_case": AddNoteToCaseRequest,
    "notify_fix_ready": NotifyFixReadyRequest,
    "notify_fix_deployed": NotifyFixDeployedRequest,
    "notify_published": NotifyPublishedRequest,
    "leave_case": LeaveCaseRequest,
    "set_stub_summary": SetStubSummaryRequest,
    "sync_log_entry": SyncLogEntryRequest,
    "propose_embargo": ProposeEmbargoRequest,
    "propose_embargo_revision": ProposeEmbargoRevisionRequest,
    "accept_embargo": AcceptEmbargoRequest,
    "terminate_embargo": TerminateEmbargoRequest,
}

#: Session-management helpers that are not trigger verbs and carry no request
#: model.  Kept explicit so the coverage test can subtract them and still catch a
#: genuinely new verb that forgot its ``METHOD_TO_MODEL`` entry.
_NON_VERB_METHODS = {"with_case", "quiet"}


def _keyword_params(method: Callable[..., Any]) -> set[str]:
    """Return the keyword parameter names of *method*, excluding ``self``."""
    params = signature_of(method).parameters
    return {
        name
        for name, p in params.items()
        if name != "self"
        and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
    }


def _public_verb_methods() -> set[str]:
    """Public ``ActorSession`` methods that are trigger verbs (not helpers)."""
    return {
        name
        for name, _ in inspect.getmembers(ActorSession, inspect.isfunction)
        if not name.startswith("_") and name not in _NON_VERB_METHODS
    }


@pytest.mark.parametrize("method_name", sorted(METHOD_TO_MODEL))
def test_method_keywords_are_a_subset_of_request_model_fields(
    method_name: str,
) -> None:
    """Every verb keyword must be a declared field of its request model."""
    model = METHOD_TO_MODEL[method_name]
    method = getattr(ActorSession, method_name)
    kwargs = _keyword_params(method)
    allowed = set(model.model_fields) - {"actor_id"}
    extra = kwargs - allowed
    assert not extra, (
        f"ActorSession.{method_name} accepts keyword(s) {sorted(extra)} that"
        f" {model.__name__} does not declare — the trigger endpoint would drop"
        f" them silently (TRIG-03-002). Allowed: {sorted(allowed)}."
    )


def test_every_public_verb_method_is_mapped() -> None:
    """A new trigger verb must declare its request model (guard the guard)."""
    unmapped = _public_verb_methods() - set(METHOD_TO_MODEL)
    assert not unmapped, (
        f"ActorSession verb method(s) {sorted(unmapped)} have no entry in"
        " METHOD_TO_MODEL; add one so their keywords are ratcheted against the"
        " request model (DEMOMA-26-004, DEMOMA-26-012)."
    )


def _var_keyword_params(method: Callable[..., Any]) -> set[str]:
    """Return the name of *method*'s ``**kwargs`` parameter, if it has one."""
    params = signature_of(method).parameters
    return {name for name, p in params.items() if p.kind is p.VAR_KEYWORD}


@pytest.mark.spec("DEMOMA-26-011")
@pytest.mark.parametrize("method_name", sorted(METHOD_TO_MODEL))
def test_method_takes_no_var_keyword(method_name: str) -> None:
    """A ``**kwargs`` parameter would bypass the subset check above."""
    method = getattr(ActorSession, method_name)
    catch_all = _var_keyword_params(method)
    assert not catch_all, (
        f"ActorSession.{method_name} takes **{sorted(catch_all)[0]}, so any"
        " keyword reaches the request body and a misspelled one is dropped"
        " silently (TRIG-03-002). Declare each keyword by name (DEMOMA-26-011)."
    )


def test_var_keyword_detector_sees_a_catch_all() -> None:
    """Non-vacuity: the detector finds a ``**kwargs`` parameter."""

    def with_catch_all(self: object, note: str, **extra: str) -> None: ...

    def without_catch_all(self: object, note: str) -> None: ...

    assert _var_keyword_params(with_catch_all) == {"extra"}
    assert _var_keyword_params(without_catch_all) == set()
