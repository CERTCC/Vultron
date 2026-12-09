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

"""The single trigger request-model family and its result binding (ADR-0110).

- Every concrete ``*TriggerRequest`` binds ``TriggerRequest[ResultT_co]`` to
  the ``TriggerResult`` subtype its verb returns, resolvable statically through
  one ``trigger(request) -> ResultT_co`` signature with no cast (UCORG-05-006
  groundwork) and at runtime through :func:`result_type_of`.
- Every core request derives from its verb's body model, which owns the
  fields; ``actor_id`` is the one field the core adds (TRIG-06-001).
- The body models are the OpenAPI component schemas the routers import by
  name, and ``CaseTriggerRequest`` is one class.
- The ``end_time`` rule is declared once and covers both the initial proposal
  and the revision (CS-22-001); the revision copy had no test before #3831.
"""

import importlib
import inspect
import pkgutil
from datetime import UTC, datetime
from typing import assert_type

import pytest
from pydantic import BaseModel, ValidationError

from test.support.act_clock import no_clock
from test.support.objects import with_times
from vultron.core.models.use_case_result import (
    ActivityResult,
    CaseResult,
    NoteResult,
    OfferResult,
    RoleOfferResult,
    StatusResult,
    SyncLogEntryResult,
    TriggerResult,
)
from vultron.core.use_cases.triggers import request_bodies, requests
from vultron.core.use_cases.triggers.request_bodies import (
    CaseTriggerRequest,
    CreateCaseRequest,
    InviteActorToCaseRequest,
    OfferCaseParticipantRoleRequest,
    ProposeEmbargoRequest,
    ProposeEmbargoRevisionRequest,
    SuggestActorToCaseRequest,
)
from vultron.core.use_cases.triggers.requests import (
    AddNoteToCaseTriggerRequest,
    AddParticipantStatusTriggerRequest,
    CreateCaseTriggerRequest,
    EngageCaseTriggerRequest,
    OfferCaseParticipantRoleTriggerRequest,
    ProposeEmbargoRevisionTriggerRequest,
    ProposeEmbargoTriggerRequest,
    ResultT_co,
    SubmitReportTriggerRequest,
    SyncLogEntryTriggerRequest,
    TriggerRequest,
    result_type_of,
)
from vultron.enums.roles import CVDRole

_ACTOR = "https://example.org/actors/vendor"
_CASE = "https://example.org/api/v2/VulnerabilityCases/abc"
_FUTURE = datetime(2099, 12, 1, tzinfo=UTC)


def _concrete_requests() -> list[type[TriggerRequest[TriggerResult]]]:
    """Every ``TriggerRequest`` subclass ``requests`` exports."""
    found = [
        obj
        for name in requests.__all__
        if isinstance(obj := getattr(requests, name), type)
        and issubclass(obj, TriggerRequest)
        and obj is not TriggerRequest
    ]
    return found


def test_the_request_family_kept_every_member() -> None:
    """27 verbs plus the ``OfferTriggerRequest`` intermediate, none lost."""
    assert len(_concrete_requests()) >= 28


# ---------------------------------------------------------------------------
# Result binding (AC-5)
# ---------------------------------------------------------------------------


def _trigger(request: TriggerRequest[ResultT_co]) -> ResultT_co:
    """The one-method driving port's shape (UCORG-05-006), minus the port.

    Returns an instance of the bound result type so the runtime check below
    exercises the same binding pyright resolves statically.
    """
    result_cls = result_type_of(type(request))
    sample: dict[str, dict[str, object]] = {
        "ActivityResult": {"emitting_actor_id": _ACTOR},
        "NoteResult": {"emitting_actor_id": _ACTOR},
        "CaseResult": {"emitting_actor_id": _ACTOR},
        "StatusResult": {},
        "OfferResult": {},
        "RoleOfferResult": {"activity_id": "urn:uuid:1", "activity": {}},
        "SyncLogEntryResult": {
            "log_entry_id": "urn:uuid:2",
            "entry_hash": "ab" * 32,
            "log_index": 0,
            "emitting_actor_id": _ACTOR,
        },
    }
    result = result_cls.model_validate(
        with_times(result_cls, sample[result_cls.__name__])
    )
    # ``result_type_of`` returns ``type[TriggerResult]``; the static binding
    # is what the call sites below assert with ``assert_type``.
    return result  # type: ignore[return-value]


def test_static_binding_resolves_each_verbs_result_without_a_cast() -> None:
    """pyright resolves ``ResultT_co`` through ``_trigger`` alone.

    ``assert_type`` is checked by both type checkers and is a no-op at runtime;
    the ``isinstance`` lines confirm the runtime value agrees with the type.
    """
    engage = _trigger(EngageCaseTriggerRequest(actor_id=_ACTOR, case_id=_CASE))
    assert_type(engage, ActivityResult)
    assert isinstance(engage, ActivityResult)

    note = _trigger(
        AddNoteToCaseTriggerRequest(
            actor_id=_ACTOR, case_id=_CASE, note_name="n", note_content="c"
        )
    )
    assert_type(note, NoteResult)
    assert isinstance(note, NoteResult)

    created = _trigger(
        CreateCaseTriggerRequest(actor_id=_ACTOR, name="n", content="c")
    )
    assert_type(created, CaseResult)
    assert isinstance(created, CaseResult)

    status = _trigger(
        AddParticipantStatusTriggerRequest(actor_id=_ACTOR, case_id=_CASE)
    )
    assert_type(status, StatusResult)
    assert isinstance(status, StatusResult)

    offer = _trigger(
        SubmitReportTriggerRequest(
            actor_id=_ACTOR,
            report_name="r",
            report_content="c",
            recipient_id=_ACTOR,
        )
    )
    assert_type(offer, OfferResult)
    assert isinstance(offer, OfferResult)

    role = _trigger(
        OfferCaseParticipantRoleTriggerRequest(
            actor_id=_ACTOR,
            case_id=_CASE,
            target_actor_id=_ACTOR,
            role=CVDRole.VENDOR,
        )
    )
    assert_type(role, RoleOfferResult)
    assert isinstance(role, RoleOfferResult)

    synced = _trigger(
        SyncLogEntryTriggerRequest(
            actor_id=_ACTOR,
            case_id=_CASE,
            object_id=_CASE,
            committing_actor_id=_ACTOR,
        )
    )
    assert_type(synced, SyncLogEntryResult)
    assert isinstance(synced, SyncLogEntryResult)


@pytest.mark.parametrize(
    "request_cls", _concrete_requests(), ids=lambda cls: cls.__name__
)
def test_every_concrete_request_binds_a_trigger_result_subtype(
    request_cls: type[TriggerRequest[TriggerResult]],
) -> None:
    """AC-5: no request is left bound to the fieldless root."""
    bound = result_type_of(request_cls)
    assert issubclass(bound, TriggerResult)
    assert bound is not TriggerResult


def test_result_type_of_refuses_an_unbound_request() -> None:
    """The base itself binds nothing; asking for its result is an error."""
    with pytest.raises(TypeError, match="does not bind"):
        result_type_of(TriggerRequest)


def test_result_type_var_is_covariant_and_bound() -> None:
    """``ResultT_co`` is the ADR-0110 type variable, not a fresh one."""
    assert ResultT_co.__covariant__ is True
    assert ResultT_co.__bound__ is TriggerResult


# ---------------------------------------------------------------------------
# One request-model family (AC-4)
# ---------------------------------------------------------------------------


def _is_body_module(module: str) -> bool:
    """Whether *module* is the request-body package or one of its submodules."""
    name = request_bodies.__name__
    return module == name or module.startswith(f"{name}.")


def _body_models() -> list[type[BaseModel]]:
    """Every body model defined in the package, private bases included.

    The package re-exports only the public models, so each submodule is
    walked to reach the shared private bases as well.
    """
    modules = [request_bodies] + [
        importlib.import_module(f"{request_bodies.__name__}.{info.name}")
        for info in pkgutil.iter_modules(request_bodies.__path__)
    ]
    found: dict[str, type[BaseModel]] = {}
    for module in modules:
        for _, obj in inspect.getmembers(module, inspect.isclass):
            if (
                issubclass(obj, BaseModel)
                and obj is not BaseModel
                and _is_body_module(obj.__module__)
            ):
                found[f"{obj.__module__}.{obj.__qualname__}"] = obj
    return [found[key] for key in sorted(found)]


def test_case_trigger_request_is_defined_once() -> None:
    assert requests.CaseTriggerRequest is CaseTriggerRequest
    assert request_bodies.CaseTriggerRequest is CaseTriggerRequest


@pytest.mark.parametrize("body", _body_models(), ids=lambda cls: cls.__name__)
def test_body_models_never_carry_actor_id(body: type[BaseModel]) -> None:
    """TRIG-06-001: the actor is the URL path, never a body field."""
    assert "actor_id" not in body.model_fields


@pytest.mark.parametrize(
    "request_cls", _concrete_requests(), ids=lambda cls: cls.__name__
)
def test_every_core_request_adds_actor_id_to_a_body_model(
    request_cls: type[TriggerRequest[TriggerResult]],
) -> None:
    """Each core request derives from a body model and adds only ``actor_id``.

    The intermediate ``OfferTriggerRequest`` derives from
    ``ReportTriggerRequest``; the self-report status request and
    ``RejectReport`` derive from the ``CaseTriggerRequest`` /
    ``ReportTriggerRequest`` bases and add the fields no HTTP body supplies.
    The on-behalf request adds nothing: its body model owns
    ``target_actor_id`` and the state fields, so the HTTP boundary refuses
    f→F itself (PRM-06-005).
    """
    bodies = [
        base
        for base in request_cls.__mro__
        if issubclass(base, BaseModel) and _is_body_module(base.__module__)
    ]
    assert bodies, f"{request_cls.__name__} derives from no body model"
    assert "actor_id" in request_cls.model_fields
    body_fields = set().union(*(b.model_fields for b in bodies))
    own = set(request_cls.model_fields) - body_fields - {"actor_id"}
    allowed_extras = {
        "AddParticipantStatusTriggerRequest": {
            "rm_state",
            "vf_state",
            "d_state",
            "pxa_state",
            # A demo route's second step names its first (RSH-08-006).
            "follows_status_id",
            # The bases a demo route's P, X or A states, read from its body
            # (``NotifyPublishedRequest``, RSH-07-008).
            "public_state_basis",
        },
        # The edge's reading of the body's JSON object, so core judges the
        # CSAF document without importing wire (CSAF-04-009, ARCH-01-001).
        "SubmitReportTriggerRequest": {"csaf_document"},
        # The edge's reading of the case's original report, so core builds
        # the invitee's report statements without importing wire
        # (CSAF-02-008, ARCH-01-001).
        "InviteActorToCaseTriggerRequest": {"claims_readings"},
        # The edge's lookup of the actor the commit runs as, which the runner
        # needs before the tree runs (BT-25-009, ADR-0032).
        "SyncLogEntryTriggerRequest": {"committing_actor_id"},
    }
    assert own <= allowed_extras.get(request_cls.__name__, set()), (
        f"{request_cls.__name__} declares fields its body model does not:"
        f" {sorted(own)}"
    )


# ---------------------------------------------------------------------------
# The end_time rule, declared once (AC-4, CS-22-001)
# ---------------------------------------------------------------------------

_END_TIME_MODELS: list[type[BaseModel]] = [
    ProposeEmbargoRequest,
    ProposeEmbargoRevisionRequest,
    ProposeEmbargoTriggerRequest,
    ProposeEmbargoRevisionTriggerRequest,
]


def _end_time_payload(model: type[BaseModel], end_time: datetime) -> dict:
    payload: dict[str, object] = {"case_id": _CASE, "end_time": end_time}
    if "actor_id" in model.model_fields:
        payload["actor_id"] = _ACTOR
    return payload


def test_end_time_validator_is_declared_once() -> None:
    """CS-22-001: one function object serves the proposal and the revision."""
    owner = ProposeEmbargoRequest.__dict__["end_time_must_be_tz_aware"]
    assert "end_time_must_be_tz_aware" not in (
        ProposeEmbargoRevisionRequest.__dict__
    )
    for model in _END_TIME_MODELS:
        assert (
            # Typed ``type[BaseModel]``; getattr keeps the type checker out.
            getattr(model, "end_time_must_be_tz_aware").__func__  # noqa: B009
            is owner.__func__
        )


@pytest.mark.parametrize("model", _END_TIME_MODELS, ids=lambda m: m.__name__)
def test_end_time_rejects_a_naive_datetime(model: type[BaseModel]) -> None:
    naive = datetime(2099, 12, 1)  # noqa: DTZ001 — deliberately naive
    payload = with_times(model, _end_time_payload(model, naive))
    with pytest.raises(ValidationError, match="timezone-aware"):
        model.model_validate(payload)


@pytest.mark.spec("CS-13-002")
@pytest.mark.parametrize("model", _END_TIME_MODELS, ids=lambda m: m.__name__)
def test_end_time_leaves_the_future_check_to_the_trigger(
    model: type[BaseModel],
) -> None:
    """A body reads no clock: "in the future" is judged at the act's instant.

    The trigger that runs the request refuses an end before its act's
    instant (``test_propose_embargo_refuses_an_end_not_after_the_act``);
    the body checks only that the end is aware (ADR-0176).
    """
    past = datetime(
        2020, 1, 1, tzinfo=UTC
    )  # idiom 3: a deliberately past date
    with no_clock():
        built = model.model_validate(
            with_times(model, _end_time_payload(model, past))
        )
    # Typed ``BaseModel``; getattr keeps the type checker out.
    assert getattr(built, "end_time") == past  # noqa: B009


@pytest.mark.parametrize("model", _END_TIME_MODELS, ids=lambda m: m.__name__)
def test_end_time_accepts_an_aware_future_datetime(
    model: type[BaseModel],
) -> None:
    built = model.model_validate(
        with_times(model, _end_time_payload(model, _FUTURE))
    )
    # Typed ``BaseModel``; getattr keeps the type checker out.
    assert getattr(built, "end_time") == _FUTURE  # noqa: B009


@pytest.mark.parametrize("to", [[""], ["https://example.org/actors/a", ""]])
def test_create_case_refuses_a_blank_recipient(to: list[str]) -> None:
    """A blank ``to`` entry is refused at the edge (CS-08-002), not queued."""
    with pytest.raises(ValidationError):
        CreateCaseRequest.model_validate(
            {"name": "case", "content": "content", "to": to}
        )


@pytest.mark.parametrize("to", [None, [], ["https://example.org/actors/a"]])
def test_create_case_accepts_absent_empty_or_named_recipients(
    to: list[str] | None,
) -> None:
    built = CreateCaseRequest.model_validate(
        {"name": "case", "content": "content", "to": to}
    )
    assert built.to == to


_CASE = "https://example.org/cases/c1"
_ACTOR = "https://example.org/actors/a"
_ROLE_LIST_BODIES: list[tuple[type[BaseModel], str]] = [
    (SuggestActorToCaseRequest, "suggested_actor_id"),
    (InviteActorToCaseRequest, "invitee_id"),
]


@pytest.mark.parametrize(("model", "actor_field"), _ROLE_LIST_BODIES)
@pytest.mark.parametrize("roles", [["finder"], ["vendor", "FINDER"]])
def test_role_list_bodies_refuse_finder_as_an_invalid_value(
    model: type[BaseModel], actor_field: str, roles: list[str]
) -> None:
    """A trigger body offering the former 'finder' role is refused (ADR-0175)."""
    with pytest.raises(ValidationError) as excinfo:
        model.model_validate(
            with_times(
                model, {"case_id": _CASE, actor_field: _ACTOR, "roles": roles}
            )
        )
    assert [e["msg"] for e in excinfo.value.errors()] == [
        "Value error, 'finder' is not a valid CVDRole"
    ]


@pytest.mark.parametrize(("model", "actor_field"), _ROLE_LIST_BODIES)
def test_role_list_bodies_parse_roles_like_every_other_path(
    model: type[BaseModel], actor_field: str
) -> None:
    """Omitted roles stay None; role strings parse in any case."""
    absent = model.model_validate(
        with_times(model, {"case_id": _CASE, actor_field: _ACTOR})
    )
    assert absent.model_dump()["roles"] is None
    built = model.model_validate(
        with_times(
            model, {"case_id": _CASE, actor_field: _ACTOR, "roles": ["VENDOR"]}
        )
    )
    assert built.model_dump()["roles"] == [CVDRole.VENDOR]


@pytest.mark.parametrize("role", ["finder", "Finder"])
def test_offer_role_body_refuses_finder_as_an_invalid_value(role: str) -> None:
    """The offer-role trigger body refuses 'finder' like any invalid value."""
    with pytest.raises(ValidationError) as excinfo:
        OfferCaseParticipantRoleRequest.model_validate(
            {"case_id": _CASE, "target_actor_id": _ACTOR, "role": role}
        )
    assert [e["msg"] for e in excinfo.value.errors()] == [
        "Value error, 'finder' is not a valid CVDRole"
    ]


@pytest.mark.spec("CM-33-014")
def test_offer_role_body_requires_a_role() -> None:
    """No role is read as a default, so the body must name one."""
    with pytest.raises(ValidationError, match="role"):
        OfferCaseParticipantRoleRequest.model_validate(
            {"case_id": _CASE, "target_actor_id": _ACTOR}
        )


def test_offer_role_body_parses_role_case_insensitively() -> None:
    built = OfferCaseParticipantRoleRequest.model_validate(
        {"case_id": _CASE, "target_actor_id": _ACTOR, "role": "VENDOR"}
    )
    assert built.role is CVDRole.VENDOR


@pytest.mark.spec("CM-20-009")
@pytest.mark.parametrize(("model", "actor_field"), _ROLE_LIST_BODIES)
@pytest.mark.parametrize(
    "roles", [["coordinator", "case_manager"], ["CASE_OWNER"]]
)
def test_role_list_bodies_refuse_an_authority_role(
    model: type[BaseModel], actor_field: str, roles: list[str]
) -> None:
    """No suggestion or invitation offers CASE_MANAGER or CASE_OWNER.

    The CASE_MANAGER would refuse the Offer (CM-20-008), so the trigger
    never builds it (CM-20-009).
    """
    with pytest.raises(ValidationError, match="CM-20-009"):
        model.model_validate(
            with_times(
                model, {"case_id": _CASE, actor_field: _ACTOR, "roles": roles}
            )
        )


@pytest.mark.spec("CM-20-009")
@pytest.mark.parametrize("role", ["case_manager", "Case_Owner"])
def test_offer_role_body_refuses_an_authority_role(role: str) -> None:
    """The offer-role trigger never offers CASE_MANAGER or CASE_OWNER.

    The CASE_MANAGER would refuse the Offer (CM-33-003), so the trigger
    never builds it (CM-20-009).
    """
    with pytest.raises(ValidationError, match="CM-20-009"):
        OfferCaseParticipantRoleRequest.model_validate(
            {"case_id": _CASE, "target_actor_id": _ACTOR, "role": role}
        )


def test_submit_report_needs_a_name_or_a_csaf_document() -> None:
    with pytest.raises(ValidationError, match="report_name is required"):
        SubmitReportTriggerRequest(
            actor_id=_ACTOR, report_content="c", recipient_id=_ACTOR
        )


@pytest.mark.spec("OX-08-005")
def test_create_case_refuses_more_than_one_recipient() -> None:
    """The genesis ``Create`` is one activity to one actor (ADR-0232)."""
    with pytest.raises(ValidationError, match="at most 1 item"):
        CreateCaseRequest.model_validate(
            {
                "name": "case",
                "content": "content",
                "to": [
                    "https://example.org/actors/a",
                    "https://example.org/actors/b",
                ],
            }
        )
