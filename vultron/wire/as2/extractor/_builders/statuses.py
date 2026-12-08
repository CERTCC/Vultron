"""Builders for received ``CaseStatus`` and ``ParticipantStatus`` objects.

Each state dimension is coerced from its wire form to its core enum, and a
received status must carry its ``published`` (CLP-15-010).
"""

from enum import Enum
from typing import Any, TypeVar

from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import (
    DDimension,
    EmDimension,
    PxaDimension,
    RmDimension,
    VfDimension,
    dimension_state,
)
from vultron.core.models.participant_status import (
    ParticipantStatus,
    coerce_cvd_roles,
)
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.extractor._builders.fields import (
    _get_id,
    _get_timestamp,
    _required_published,
)

_E = TypeVar("_E", bound=Enum)


def _state_named(enum_cls: type[_E], raw: str) -> _E:
    """The *enum_cls* member a received state string names.

    The string is the sender's data, so a name the enum does not hold is the
    sender's fault: it raises :class:`VultronParseValidationError`, which the
    inbox rejects with this reason, not a bare ``KeyError`` or ``ValueError``
    it would read as the receiver's own crash (BTND-09-004).
    """
    if raw in enum_cls.__members__:
        return enum_cls[raw]
    raise VultronParseValidationError(
        f"Unknown {enum_cls.__name__} value: {raw!r}"
    )


def _coerce_em(raw: object) -> EM:
    if isinstance(raw, EM):
        return raw
    if isinstance(raw, str):
        return _state_named(EM, raw)
    return EM.NONE


def _coerce_pxa(raw: object) -> CS_pxa:
    if isinstance(raw, CS_pxa):
        return raw
    if isinstance(raw, str):
        return _state_named(CS_pxa, raw)
    return CS_pxa.pxa


def _coerce_rm(raw: object) -> RM:
    if isinstance(raw, RM):
        return raw
    if isinstance(raw, str):
        return _state_named(RM, raw)
    return RM.START


def _coerce_vf(raw: object) -> CS_vf | None:
    if raw is None:
        return None
    if isinstance(raw, CS_vf):
        return raw
    if isinstance(raw, str):
        return _state_named(CS_vf, raw)
    return None


def _coerce_d(raw: object) -> CS_d | None:
    if raw is None:
        return None
    if isinstance(raw, CS_d):
        return raw
    if isinstance(raw, str):
        return _state_named(CS_d, raw)
    return None


def _received_cvd_roles(raw: object) -> list[CVDRole]:
    """The roles a received status names, refusing a malformed value.

    ``coerce_cvd_roles`` raises ``ValueError`` for an unknown role string and
    ``TypeError`` for an unsupported shape.  Either is the sender's data, so
    it is refused as a parse error (BTND-09-004).
    """
    try:
        return coerce_cvd_roles(raw)
    except (TypeError, ValueError) as exc:
        raise VultronParseValidationError(
            f"Unreadable cvd_role value {raw!r}: {exc}"
        ) from exc


def _build_case_status_object(obj: object) -> dict[str, Any]:
    object_id = _get_id(obj)
    case_context = _get_id(getattr(obj, "context", None))
    if object_id and case_context and isinstance(obj, CaseStatus):
        # Already the core class (ARCH-25-003, ADR-0099): kept whole, so
        # every field its sender put on it reaches core (ARCH-25-009, #6565).
        _required_published(obj)
        return {"object_": obj.model_copy(deep=True)}
    attributed_to = _get_id(getattr(obj, "attributed_to", None))
    if object_id and case_context:
        return {
            "object_": CaseStatus(
                id_=object_id,
                name=getattr(obj, "name", None),
                context=case_context,
                attributed_to=attributed_to,
                em=EmDimension(state=_coerce_em(dimension_state(obj, "em"))),
                pxa=PxaDimension(
                    state=_coerce_pxa(dimension_state(obj, "pxa"))
                ),
                published=_required_published(obj),
                updated=_get_timestamp(obj, "updated"),
            )
        }
    return {}


def _build_participant_status_object(obj: object) -> dict[str, Any]:
    object_id = _get_id(obj)
    if object_id and isinstance(obj, ParticipantStatus):
        # Already the core class (ARCH-25-003, ADR-0099): kept whole, so a
        # field the rebuild below might not name is never replaced by the
        # model's default (AKM-02-006, #5265).
        return {"object_": obj.model_copy(deep=True)}
    ctx = _get_id(getattr(obj, "context", None))
    wire_case_status = getattr(obj, "case_status", None)
    if object_id:
        if ctx is None:
            # A participant status always names its case (its ``context`` is
            # required, ARCH-10-001): refused here, under the field's name.
            raise VultronParseValidationError(
                f"ParticipantStatus {object_id!r} names no context case"
                " (ARCH-10-001)"
            )
        # Extract embedded CaseStatus into a CaseStatus core object so
        # that pxa and em are propagated across the wire boundary.
        core_case_status: CaseStatus | None = None
        if wire_case_status is not None:
            cs_id = _get_id(wire_case_status)
            cs_context = (
                _get_id(getattr(wire_case_status, "context", None)) or ctx
            )
            cs_attributed_to = _get_id(
                getattr(wire_case_status, "attributed_to", None)
            )
            if cs_id and cs_context:
                core_case_status = CaseStatus(
                    id_=cs_id,
                    context=cs_context,
                    attributed_to=cs_attributed_to,
                    em=EmDimension(
                        state=_coerce_em(
                            dimension_state(wire_case_status, "em")
                        )
                    ),
                    pxa=PxaDimension(
                        state=_coerce_pxa(
                            dimension_state(wire_case_status, "pxa")
                        )
                    ),
                    published=_required_published(wire_case_status),
                    updated=_get_timestamp(wire_case_status, "updated"),
                )
        return {
            "object_": ParticipantStatus(
                id_=object_id,
                name=getattr(obj, "name", None),
                context=ctx,
                attributed_to=_get_id(getattr(obj, "attributed_to", None)),
                rm=RmDimension(state=_coerce_rm(dimension_state(obj, "rm"))),
                vf=(
                    VfDimension(state=_vf)
                    if (_vf := _coerce_vf(dimension_state(obj, "vf")))
                    is not None
                    else None
                ),
                d=(
                    DDimension(state=_d)
                    if (_d := _coerce_d(dimension_state(obj, "d"))) is not None
                    else None
                ),
                cvd_role=_received_cvd_roles(
                    getattr(obj, "cvd_role", getattr(obj, "cvd_roles", None))
                ),
                tracking_ids=list(getattr(obj, "tracking_ids", None) or []),
                case_status=core_case_status,
                published=_required_published(obj),
                updated=_get_timestamp(obj, "updated"),
            )
        }
    return {}
