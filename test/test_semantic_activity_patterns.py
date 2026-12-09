import importlib
import itertools
from collections.abc import Callable
from typing import Any, cast

import pytest

from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import authored_at, make, with_times
from vultron.core.models.case_proposal import CaseProposal
from vultron.core.models.enums import VultronObjectType as VOtype
from vultron.core.models.events import MessageSemantics
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.semantic_registry import (
    SEMANTIC_REGISTRY,
    find_matching_semantics,
)
from vultron.wire.as2.extractor import (
    AcceptInviteToEmbargoOnCasePattern,
    ActivateEmbargoOnCasePattern,
    ActivityPattern,
    OfferCaseOwnershipTransferActivityPattern,
    RejectEmbargoProposalOnCasePattern,
    UndoCaseOwnershipTransferActivityPattern,
)
from vultron.wire.as2.extractor._instances import (
    ReadLedgerPattern,
    RefusalNoticePattern,
    RemoveNoteFromCasePattern,
)
from vultron.wire.as2.extractor._pattern import (
    InlineActivityObjectPattern,
    bare_object_id,
)
from vultron.wire.as2.factories import (
    accept_case_ownership_transfer_activity,
    accept_case_participant_role_activity,
    announce_vulnerability_case_activity,
    offer_case_ownership_transfer_activity,
    offer_case_participant_role_activity,
    reject_case_ownership_transfer_activity,
    reject_case_participant_role_activity,
    rm_accept_invite_to_case_activity,
    rm_invite_to_case_activity,
    undo_case_ownership_transfer_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.typed_reference import as_TypedReference, case_reference
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Add,
    as_Invite,
    as_Offer,
    as_Reject,
)
from vultron.wire.as2.vocab.base.objects.actors import (
    as_Actor,
    as_Organization,
    as_Person,
    as_Service,
)
from vultron.wire.as2.vocab.examples.vocab_examples import refusal_notice
from vultron.wire.as2.vocab.objects.case_preview import as_CasePreview
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)


def _example_semantics(module: str, example: str) -> MessageSemantics:
    """The semantic type extracted from a vocabulary example activity."""
    examples = importlib.import_module(
        f"vultron.wire.as2.vocab.examples.{module}"
    )
    return find_matching_semantics(getattr(examples, example)())


@pytest.mark.spec("SE-03-001")
@pytest.mark.spec("VAM-01-001")
def test_all_message_semantics_have_activity_patterns() -> None:
    """Ensure every non-UNKNOWN* MessageSemantics member has a pattern in SEMANTIC_REGISTRY."""
    no_pattern_sentinels = {
        MessageSemantics.UNKNOWN,
        MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT,
    }
    missing = [
        e.semantics
        for e in SEMANTIC_REGISTRY
        if e.semantics not in no_pattern_sentinels and e.pattern is None
    ]
    assert not missing, f"Missing activity patterns for semantics: {missing}"


@pytest.mark.spec("SE-03-003")
def test_all_patterns_discriminate_on_activity_and_object() -> None:
    """Every registered pattern must constrain both activity type and object type.

    SE-03-003. A pattern with no `object_` constraint matches every activity of
    that verb type regardless of payload, so it shadows every sibling in its
    `activity_` group — the misrouting failure mode SE-03-002's ordering rule
    cannot save it from.
    """
    underspecified = [
        (entry.semantics.name, entry.pattern.activity_, entry.pattern.object_)
        for entry in SEMANTIC_REGISTRY
        if entry.pattern is not None
        and (entry.pattern.activity_ is None or entry.pattern.object_ is None)
    ]
    assert not underspecified, (
        "Patterns must discriminate on both Activity type and Object type; "
        f"under-specified entries: {underspecified}"
    )


def _pattern_dump(pattern: object) -> dict[str, Any]:
    """
    Return a top-level dict representation of the given pattern.

    Accepts either a class (callable) or an instance and prefers model_dump()/dict().
    """
    try:
        obj = (
            pattern()
            if callable(pattern) and not hasattr(pattern, "model_dump")
            else pattern
        )
    except Exception:  # noqa: BLE001  # ruff-baseline #3989
        obj = pattern

    if hasattr(obj, "model_dump"):
        dumped = cast(Any, obj).model_dump(exclude_none=True)
    elif hasattr(obj, "dict"):
        dumped = cast(Any, obj).dict(exclude_none=True)
    else:
        raise TypeError(
            f"Pattern {pattern!r} does not expose model_dump() or dict()"
        )

    if not isinstance(dumped, dict):
        raise TypeError(
            f"Dump of pattern {pattern!r} is not a dict (got {type(dumped)})"
        )

    return dumped


def _elem_matches(a: object, b: object) -> bool:
    """Return True if element 'a' can be considered matched by element 'b' (b is at
    least as specific)."""
    # dicts: all keys in a must be present in b and values must match recursively
    if isinstance(a, dict) and isinstance(b, dict):
        return _is_subset(a, b)
    # lists: every element in a must have a matching element in b
    if isinstance(a, list) and isinstance(b, list):
        for item_a in a:
            if not any(_elem_matches(item_a, item_b) for item_b in b):
                return False
        return True
    # scalars: require equality (conservative)
    return bool(a == b)


def _is_subset(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """
    Return True if dict 'a' is a top-level subset of dict 'b', comparing nested
    dicts/lists recursively.
    Only checks keys present in 'a' (assumes exclude_none was used).
    """
    keys_a = set(a.keys())
    keys_b = set(b.keys())
    if not keys_a.issubset(keys_b):
        return False

    for k in keys_a:
        val_a = a[k]
        val_b = b[k]
        if not _elem_matches(val_a, val_b):
            return False
    return True


def _registry_order_map() -> dict[int, int]:
    """Map each pattern object id to its index in SEMANTIC_REGISTRY."""
    return {
        id(entry.pattern): idx
        for idx, entry in enumerate(SEMANTIC_REGISTRY)
        if entry.pattern is not None
    }


def _subset_safe(
    dump_a: dict,
    dump_b: dict,
    idx_a: int,
    idx_b: int,
) -> bool:
    """Return True if any subset relationship between dump_a / dump_b is safe.

    Safe means the more-specific pattern (superset of constraints) appears
    first in the registry, so the first-match-wins algorithm dispatches
    correctly.  Ambiguous (equal) patterns are never safe.
    """
    a_in_b = _is_subset(dump_a, dump_b)  # a less specific than b
    b_in_a = _is_subset(dump_b, dump_a)  # b less specific than a
    if not (a_in_b or b_in_a):
        return True  # no overlap
    if b_in_a and not a_in_b:
        return idx_a < idx_b  # a more specific; safe if a is first
    if a_in_b and not b_in_a:
        return idx_b < idx_a  # b more specific; safe if b is first
    return False  # equal dumps — always ambiguous


@pytest.mark.spec("SE-03-002")
@pytest.mark.spec("VAM-01-003")
def test_non_overlapping_activity_patterns() -> None:
    """Verify that no two patterns in the same activity_ group are ambiguous.

    A pair is ambiguous when one dump is a subset of the other AND the
    less-specific pattern appears first in the registry (wrong dispatch order).

    Ordering-based disambiguation is allowed: the more-specific pattern must
    come first.  This mirrors AGENTS.md: "order matters — specific before
    general".
    """
    registry_order = _registry_order_map()

    groups: dict[str, list[ActivityPattern]] = {}
    for entry in SEMANTIC_REGISTRY:
        if entry.pattern is None:
            continue
        pat = entry.pattern
        groups.setdefault(getattr(pat, "activity_", ""), []).append(pat)

    problems: list = []

    for group_name, group_patterns in groups.items():
        if len(group_patterns) < 2:
            continue
        enriched = []
        for pat in group_patterns:
            try:
                dumped = _pattern_dump(pat)
            except Exception as e:  # noqa: BLE001  # ruff-baseline #3989
                problems.append(
                    {
                        "group": group_name,
                        "pattern": repr(pat),
                        "reason": f"dump error: {e}",
                    }
                )
                continue
            dumped = {k: v for k, v in dumped.items() if k != "description"}
            enriched.append((pat, dumped))

        for (pat_a, dump_a), (pat_b, dump_b) in itertools.combinations(
            enriched, 2
        ):
            assert getattr(pat_a, "activity_", None) == getattr(
                pat_b, "activity_", None
            ), (
                f"Patterns {pat_a!r} and {pat_b!r} should share activity_ to be grouped"
            )
            idx_a = registry_order.get(id(pat_a), -1)
            idx_b = registry_order.get(id(pat_b), -1)
            if not _subset_safe(dump_a, dump_b, idx_a, idx_b):
                problems.append(
                    {
                        "group": group_name,
                        "pat_a": repr(pat_a),
                        "pat_b": repr(pat_b),
                        "registry_idx": (idx_a, idx_b),
                        "reason": "ambiguous subset: less-specific precedes more-specific",
                    }
                )

    assert not problems, f"Ambiguous activity pattern groups: {problems}"


@pytest.mark.spec("AF-01-003")
def test_offer_case_ownership_transfer_never_carries_a_bare_string_object() -> (
    None
):
    """OfferCaseOwnershipTransferActivity's object is a typed case reference.

    A bare string URI would cause pattern-matching ambiguity: both
    OFFER_CASE_OWNERSHIP_TRANSFER and SUBMIT_REPORT are Offer activities, and
    an opaque object tells them apart by nothing.  Given the case id, the
    factory still carries the case's ``id`` and ``type`` (ADR-0165), so the
    Offer is classified by its object's type.
    """
    offer = offer_case_ownership_transfer_activity(
        "urn:uuid:some-case-id",
        actor="https://example.org/vendor",
        at=authored_at(),
    )
    assert not isinstance(offer.object_, str)
    assert getattr(offer.object_, "type_", None) == "VulnerabilityCase"
    assert (
        find_matching_semantics(offer)
        == MessageSemantics.OFFER_CASE_OWNERSHIP_TRANSFER
    )


@pytest.mark.spec("VAM-04-007")
@pytest.mark.spec("SE-02-001")
def test_offer_case_ownership_transfer_with_inline_case_dispatches_correctly() -> (
    None
):
    """An OfferCaseOwnershipTransferActivity with a full inline as_VulnerabilityCase
    must be classified as OFFER_CASE_OWNERSHIP_TRANSFER, not SUBMIT_REPORT."""
    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_="https://example.org/cases/urn:uuid:test-case",
        name="TEST-001",
    )
    offer = offer_case_ownership_transfer_activity(
        case,
        actor="https://example.org/vendor",
        at=authored_at(),
    )
    result = find_matching_semantics(offer)
    assert result == MessageSemantics.OFFER_CASE_OWNERSHIP_TRANSFER


@pytest.mark.spec("SE-04-002")
@pytest.mark.spec("VAM-01-009")
def test_accept_with_bare_string_object_returns_unresolvable() -> None:
    """Accept with a bare string object_ (unrehydrated ref) must return
    UNKNOWN_UNRESOLVABLE_OBJECT, not UNKNOWN, because Accept is a registered
    activity type and the failure is due to an unresolvable URI.

    DR-14: find_matching_semantics() distinguishes "no pattern match for a
    known type with bare-string object_" from "genuinely unknown activity type".
    """
    accept = make(
        as_Accept,
        actor="https://example.org/coordinator",
        object_="urn:uuid:some-offer-id",  # bare string — not rehydrated
    )
    result = find_matching_semantics(accept)
    assert result == MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT


@pytest.mark.spec("SE-01-003")
@pytest.mark.spec("VAM-01-009")
def test_matcher_only_classifies_an_unresolved_object(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The matcher classifies an unresolved object and does nothing else.

    Logging the WARNING and storing the dead-letter record belong to
    ``UnresolvableObjectUseCase`` (SE-04-007); the matcher raising or logging
    as well would double the WARNING and need a DataLayer it does not have.
    """
    import logging

    accept = make(
        as_Accept,
        actor="https://example.org/coordinator",
        object_="urn:uuid:some-offer-id",  # bare string — not rehydrated
    )
    with caplog.at_level(logging.DEBUG):
        result = find_matching_semantics(accept)

    assert result == MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


@pytest.mark.spec("SE-04-002")
@pytest.mark.spec("VAM-01-007")
def test_unknown_activity_type_with_bare_string_object_returns_unknown() -> (
    None
):
    """An activity type with no registered patterns returns UNKNOWN (not
    UNKNOWN_UNRESOLVABLE_OBJECT) even when object_ is a bare string.

    DR-14: The unresolvable-object heuristic only fires for *known* activity
    types (those with at least one registered pattern).
    """
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Flag,
    )

    # as_Flag has no registered Vultron patterns; a bare-string object_ should
    # return UNKNOWN, not UNKNOWN_UNRESOLVABLE_OBJECT.  (as_Undo was the
    # example until the ownership-transfer withdrawal got a pattern,
    # CM-21-015.)
    activity = make(
        as_Flag,
        actor="https://example.org/alice",
        object_="urn:uuid:some-object",
    )
    result = find_matching_semantics(activity)
    assert result == MessageSemantics.UNKNOWN


# ---------------------------------------------------------------------------
# DR-07 — Actor subtype-aware pattern matching for InviteActorToCasePattern
# ---------------------------------------------------------------------------


CASE_URI = "https://example.org/cases/case1"
ACTOR_URI = "https://example.org/actors/alice"
OWNER_URI = "https://example.org/actors/owner"


def _make_case() -> as_VulnerabilityCase:
    return make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_URI,
        name="Case",
        stub_summary="A case to join",
    )


def _previewed_case() -> as_TypedReference:
    """The case's typed reference carrying its preview (ADR-0205)."""
    return as_TypedReference(
        type_="VulnerabilityCase",
        id_=CASE_URI,
        preview=as_CasePreview(summary="A case to join"),
    )


@pytest.mark.parametrize(
    ("case_object", "invitee"),
    [
        (CASE_URI, make(as_Actor, id_=ACTOR_URI)),
        (case_reference(CASE_URI), make(as_Actor, id_=ACTOR_URI)),
        (
            make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_URI,
                name="Full case",
            ),
            make(as_Actor, id_=ACTOR_URI),
        ),
    ],
    ids=["uri-object", "case-reference-object", "full-case-object"],
)
@pytest.mark.spec("VAM-04-004")
@pytest.mark.spec("SE-01-009")
def test_only_a_stub_invite_matches_the_stub_invite_pattern(
    case_object: as_TypedReference | as_VulnerabilityCase | str,
    invitee: as_Actor,
) -> None:
    """The stub Invite pattern requires a previewed case reference (ADR-0205).

    Neither a case named by URI, nor a case reference with no preview, nor
    an inline full case matches it, and neither does a reply to such an
    Invite.
    """
    invite = make(
        as_Invite,
        id_="https://example.org/invitations/not-a-stub",
        actor=OWNER_URI,
        object_=case_object,
        target=invitee,
    )
    assert find_matching_semantics(invite) != (
        MessageSemantics.INVITE_ACTOR_TO_CASE
    )
    reply = make(as_Accept, actor=ACTOR_URI, object_=invite)
    assert find_matching_semantics(reply) != (
        MessageSemantics.ACCEPT_INVITE_ACTOR_TO_CASE
    )


@pytest.mark.parametrize(
    "actor_obj",
    [
        make(as_Actor, id_=ACTOR_URI),
        make(as_Person, id_=ACTOR_URI),
        make(as_Organization, id_=ACTOR_URI),
        make(as_Service, id_=ACTOR_URI),
    ],
    ids=["base-Actor", "Person", "Organization", "Service"],
)
@pytest.mark.spec("SE-01-004")
@pytest.mark.spec("VAM-04-004")
def test_invite_actor_to_case_matches_all_actor_subtypes(
    actor_obj: as_Actor,
) -> None:
    """InviteActorToCasePattern matches Invite(VulnerabilityCase preview)[target=Actor].

    It matches for every actor subtype.

    DR-07: _match_field() must be subtype-aware for AOtype.ACTOR so that
    Person, Organization, and Service (the real actor subtypes used in
    production) are correctly identified as INVITE_ACTOR_TO_CASE.
    """
    invite = rm_invite_to_case_activity(
        actor_obj,
        case=_make_case(),
        actor=OWNER_URI,
        id_="https://example.org/invitations/1",
        at=authored_at(),
    )
    result = find_matching_semantics(invite)
    assert result == MessageSemantics.INVITE_ACTOR_TO_CASE, (
        f"Expected INVITE_ACTOR_TO_CASE for Invite({type(actor_obj).__name__}), "
        f"got {result}"
    )


@pytest.mark.parametrize(
    "actor_obj",
    [
        make(as_Actor, id_=ACTOR_URI),
        make(as_Person, id_=ACTOR_URI),
        make(as_Organization, id_=ACTOR_URI),
        make(as_Service, id_=ACTOR_URI),
    ],
    ids=["base-Actor", "Person", "Organization", "Service"],
)
@pytest.mark.spec("SE-01-004")
@pytest.mark.spec("VAM-04-005")
def test_accept_invite_actor_to_case_matches_all_actor_subtypes(
    actor_obj: as_Actor,
) -> None:
    """AcceptInviteActorToCasePattern matches the Accept of a stub Invite, any subtype.

    The Accept is ``Accept(Invite(VulnerabilityCase preview)[target=Actor])``.

    The nested-pattern check propagates actor subtype-awareness through the
    AcceptInviteActorToCasePattern → InviteActorToCasePattern chain.
    """
    invite = rm_invite_to_case_activity(
        actor_obj,
        case=_make_case(),
        actor=OWNER_URI,
        id_="https://example.org/invitations/1",
        at=authored_at(),
    )
    accept = rm_accept_invite_to_case_activity(
        invite,
        actor=ACTOR_URI,
        at=authored_at(),
    )
    result = find_matching_semantics(accept)
    assert result == MessageSemantics.ACCEPT_INVITE_ACTOR_TO_CASE, (
        f"Expected ACCEPT_INVITE_ACTOR_TO_CASE for Accept(Invite({type(actor_obj).__name__})), "
        f"got {result}"
    )


@pytest.mark.spec("SE-01-004")
def test_invite_actor_to_case_without_actor_target_does_not_match() -> None:
    """Invite(VulnerabilityCase preview)[target=Object] must NOT match
    INVITE_ACTOR_TO_CASE.

    The invitee is the ``target``: a non-Actor target is no invitee.
    """
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Invite,
    )
    from vultron.wire.as2.vocab.base.objects.base import as_Object

    invite_with_non_actor = make(
        as_Invite,
        actor=OWNER_URI,
        object_=_previewed_case(),
        target=make(as_Object, id_="https://example.org/notes/1"),
    )
    result = find_matching_semantics(invite_with_non_actor)
    assert result != MessageSemantics.INVITE_ACTOR_TO_CASE


@pytest.mark.spec("SE-02-001")
def test_announce_vulnerability_case_pattern_matches() -> None:
    """AnnounceVulnerabilityCasePattern must match Announce(VulnerabilityCase).

    DR-10: the pattern must be registered so incoming AnnounceVulnerabilityCase
    activities are routed to AnnounceVulnerabilityCaseReceivedUseCase.
    """
    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_="https://example.org/cases/case-pattern-001",
        name="Pattern Test",
    )
    announce = announce_vulnerability_case_activity(
        case,
        actor="https://example.org/actors/owner",
        at=authored_at(),
    )
    result = find_matching_semantics(announce)
    assert result == MessageSemantics.ANNOUNCE_VULNERABILITY_CASE, (
        f"Expected ANNOUNCE_VULNERABILITY_CASE, got {result}"
    )


@pytest.mark.spec("VM-07-001")
@pytest.mark.spec("VM-07-002")
@pytest.mark.spec("CM-17-010")
def test_vulnerability_case_stub_serialises_minimally() -> None:
    """A bare stub serialises as only {id, type, summary} (CM-17-010).

    The stub is the case's preview: it names no case of its own, so it
    carries no ``caseId`` and no ID derived from the case's (ADR-0205).
    """
    stub = as_CasePreview(summary="Heap overflow in libfoo")
    dumped = stub.model_dump(by_alias=True, exclude_none=True)
    assert set(dumped.keys()) <= {"id", "type", "summary", "@context"}
    assert dumped.get("type") == "CasePreview"
    assert dumped.get("summary") == "Heap overflow in libfoo"
    assert not str(dumped.get("id")).endswith("/stub")


@pytest.mark.spec("CM-11-038")
def test_a_stub_that_claims_another_type_is_refused() -> None:
    """The type alone identifies a stub, so the stub class pins it."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        as_CasePreview.model_validate(
            with_times(
                as_CasePreview,
                {"type": "VulnerabilityCase", "summary": "A case"},
            )
        )


@pytest.mark.spec("CM-17-002")
def test_rm_invite_projects_full_vulnerability_case_to_stub() -> None:
    """rm_invite_to_case_activity projects a full case to its preview.

    The wire activity's ``object`` is the case's typed reference carrying
    the stub as its preview: full case details never reach an invitee on
    the wire (MV-10-001, ADR-0205).
    """
    actor = make(as_Actor, id_="https://example.org/actors/alice")
    full_case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_="https://example.org/cases/c1",
        name="Full",
        stub_summary="Security issue — details shared after acceptance",
    )
    activity = rm_invite_to_case_activity(
        actor,
        case=cast(Any, full_case),
        actor=actor.id_,
        at=authored_at(),
    )
    reference = activity.object_
    assert isinstance(reference, as_TypedReference)
    assert reference.id_ == full_case.id_
    assert isinstance(reference.preview, as_CasePreview)
    assert reference.preview.summary == full_case.stub_summary


# ---------------------------------------------------------------------------
# CASE_MANAGER role delegation pattern tests (DEMOMA-08-003)
# ---------------------------------------------------------------------------

_VENDOR_URI = "https://example.org/actors/vendor"
_CASE_ACTOR_URI = "https://example.org/actors/case-actor"
_CASE_URI = "https://example.org/cases/urn:uuid:test-case-mgr"


def _make_case_manager_case() -> as_VulnerabilityCase:
    return make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=_CASE_URI,
        name="CASE-001",
    )


@pytest.mark.spec("SE-08-003")
@pytest.mark.spec("VAM-04-007")
def test_offer_case_manager_role_not_confused_with_ownership_transfer() -> (
    None
):
    """Offer(VulnerabilityCase) without a as_CaseParticipant target must be
    classified as OFFER_CASE_OWNERSHIP_TRANSFER, not OFFER_CASE_MANAGER_ROLE.

    The presence of a typed as_CaseParticipant target is the sole discriminator.
    """
    case = _make_case_manager_case()
    offer = offer_case_ownership_transfer_activity(
        case,
        actor=_VENDOR_URI,
        at=authored_at(),
    )
    result = find_matching_semantics(offer)
    assert result == MessageSemantics.OFFER_CASE_OWNERSHIP_TRANSFER, (
        f"Expected OFFER_CASE_OWNERSHIP_TRANSFER, got {result}"
    )


# ---------------------------------------------------------------------------
# CaseParticipantRole pattern tests (ADR-0039, SE-08-003)
# ---------------------------------------------------------------------------


def _make_target_actor() -> as_Actor:
    return make(as_Actor, id_=_CASE_ACTOR_URI)


@pytest.mark.spec("SE-08-003")
def test_offer_case_participant_role_dispatches_correctly() -> None:
    """Offer(CaseParticipantRole)[context=VulnerabilityCase] must
    be classified as OFFER_CASE_PARTICIPANT_ROLE (ADR-0039, SE-08-003).

    The self-describing object type eliminates the target-field ambiguity of
    the deprecated Offer(VulnerabilityCase)[target=CaseParticipant] format.
    """
    from vultron.enums.roles import CVDRole

    case = _make_case_manager_case()
    actor = _make_target_actor()
    offer = offer_case_participant_role_activity(
        role=CVDRole.CASE_MANAGER,
        target_actor=actor,
        case=case,
        actor=_VENDOR_URI,
        at=authored_at(),
    )
    result = find_matching_semantics(offer)
    assert result == MessageSemantics.OFFER_CASE_PARTICIPANT_ROLE, (
        f"Expected OFFER_CASE_PARTICIPANT_ROLE, got {result}"
    )


@pytest.mark.spec("SE-08-003")
def test_offer_case_participant_role_not_confused_with_ownership_transfer() -> (
    None
):
    """Offer(CaseParticipantRole) must NOT be classified as
    OFFER_CASE_OWNERSHIP_TRANSFER or OFFER_CASE_MANAGER_ROLE.

    The distinct object type (CASE_PARTICIPANT_ROLE) makes the shape
    unambiguously self-describing. See SE-08-003.
    """
    from vultron.enums.roles import CVDRole

    case = _make_case_manager_case()
    actor = _make_target_actor()
    offer = offer_case_participant_role_activity(
        role=CVDRole.CASE_MANAGER,
        target_actor=actor,
        case=case,
        actor=_VENDOR_URI,
        at=authored_at(),
    )
    result = find_matching_semantics(offer)
    assert result != MessageSemantics.OFFER_CASE_OWNERSHIP_TRANSFER, (
        "OFFER_CASE_PARTICIPANT_ROLE misclassified as OFFER_CASE_OWNERSHIP_TRANSFER"
    )


@pytest.mark.spec("SE-08-003")
def test_offer_case_participant_role_for_coordinator() -> None:
    """offer_case_participant_role_activity accepts any CVDRole, not just CASE_MANAGER."""
    from vultron.enums.roles import CVDRole

    case = _make_case_manager_case()
    actor = _make_target_actor()
    offer = offer_case_participant_role_activity(
        role=CVDRole.COORDINATOR,
        target_actor=actor,
        case=case,
        actor=_VENDOR_URI,
        at=authored_at(),
    )
    result = find_matching_semantics(offer)
    assert result == MessageSemantics.OFFER_CASE_PARTICIPANT_ROLE


# ---------------------------------------------------------------------------
# CaseProposal pattern tests (CP-03-001 through CP-03-004, CP-07-001)
# ---------------------------------------------------------------------------

_CASE_ACTOR_URI = "https://example.org/case-actors/alpha"


def _make_case_proposal() -> CaseProposal:
    """Return a minimal as_CaseProposal for pattern-matching tests."""
    from vultron.wire.as2.vocab.examples._base import gen_report
    from vultron.wire.as2.vocab.objects.case_proposal import as_CaseProposal

    return make(
        as_CaseProposal,
        attributed_to=_VENDOR_URI,
        object_=gen_report(),
        target=_CASE_ACTOR_URI,
    )


@pytest.mark.spec("SE-02-001")
@pytest.mark.spec("CP-03-001")
def test_create_case_proposal_dispatches_correctly() -> None:
    """Create(CaseProposal) must be classified as CREATE_CASE_PROPOSAL.

    CP-03-001, CP-07-001.
    """
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )

    proposal = _make_case_proposal()
    activity = make(
        as_Create,
        actor=_VENDOR_URI,
        object_=proposal,
        to=[_CASE_ACTOR_URI],
    )
    result = find_matching_semantics(activity)
    assert result == MessageSemantics.CREATE_CASE_PROPOSAL, (
        f"Expected CREATE_CASE_PROPOSAL, got {result}"
    )


@pytest.mark.spec("SE-02-001")
@pytest.mark.spec("CP-03-002")
def test_accept_case_proposal_dispatches_correctly() -> None:
    """Accept(CaseProposal) must be classified as ACCEPT_CASE_PROPOSAL.

    CP-03-002, CP-07-001.
    """
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Accept,
    )

    proposal = _make_case_proposal()
    activity = make(
        as_Accept,
        actor=_CASE_ACTOR_URI,
        object_=proposal,
        to=[_VENDOR_URI],
    )
    result = find_matching_semantics(activity)
    assert result == MessageSemantics.ACCEPT_CASE_PROPOSAL, (
        f"Expected ACCEPT_CASE_PROPOSAL, got {result}"
    )


@pytest.mark.spec("SE-02-001")
@pytest.mark.spec("CP-03-003")
def test_reject_case_proposal_dispatches_correctly() -> None:
    """Reject(CaseProposal) must be classified as REJECT_CASE_PROPOSAL.

    CP-03-003, CP-07-001.
    """
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Reject,
    )

    proposal = _make_case_proposal()
    activity = make(
        as_Reject,
        actor=_CASE_ACTOR_URI,
        object_=proposal,
        to=[_VENDOR_URI],
    )
    result = find_matching_semantics(activity)
    assert result == MessageSemantics.REJECT_CASE_PROPOSAL, (
        f"Expected REJECT_CASE_PROPOSAL, got {result}"
    )


@pytest.mark.spec("SE-03-002")
@pytest.mark.spec("VAM-01-003")
def test_create_case_proposal_not_confused_with_create_case() -> None:
    """Create(CaseProposal) must NOT match CREATE_CASE.

    Ordering guard: CP-03-004 — CaseProposal patterns must not be shadowed
    by more general Create/Accept/Reject patterns.
    """
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )

    proposal = _make_case_proposal()
    activity = make(
        as_Create,
        actor=_VENDOR_URI,
        object_=proposal,
        to=[_CASE_ACTOR_URI],
    )
    result = find_matching_semantics(activity)
    assert result != MessageSemantics.CREATE_CASE, (
        "CREATE_CASE_PROPOSAL must not be misrouted as CREATE_CASE"
    )


@pytest.mark.spec("SE-03-002")
@pytest.mark.spec("VAM-01-003")
def test_accept_case_proposal_not_confused_with_other_accept_semantics() -> (
    None
):
    """Accept(CaseProposal) must NOT match any non-CaseProposal semantic.

    CP-03-004 ordering invariant.
    """
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Accept,
    )

    proposal = _make_case_proposal()
    activity = make(
        as_Accept,
        actor=_CASE_ACTOR_URI,
        object_=proposal,
        to=[_VENDOR_URI],
    )
    result = find_matching_semantics(activity)
    assert result not in {
        MessageSemantics.ACCEPT_CASE_OWNERSHIP_TRANSFER,
        MessageSemantics.ACCEPT_INVITE_ACTOR_TO_CASE,
        MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE,
        MessageSemantics.UNKNOWN,
    }, f"Accept(CaseProposal) misrouted as {result}"


@pytest.mark.spec("VAM-01-009")
@pytest.mark.spec("SE-04-002")
def test_case_proposal_with_string_object_returns_unresolvable() -> None:
    """Accept with a bare CaseProposal URI returns UNKNOWN_UNRESOLVABLE_OBJECT.

    After rehydration, if the object_ is still a string the extractor cannot
    match a specific pattern; it should return UNKNOWN_UNRESOLVABLE_OBJECT.
    """
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Accept,
    )

    activity = make(
        as_Accept,
        actor=_CASE_ACTOR_URI,
        object_="https://example.org/proposals/xyz",
        to=[_VENDOR_URI],
    )
    result = find_matching_semantics(activity)
    assert result == MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT, (
        f"Expected UNKNOWN_UNRESOLVABLE_OBJECT for bare URI, got {result}"
    )


def _offer_case_pattern(**fields: Any) -> ActivityPattern:
    """An ``Offer(VulnerabilityCase)`` pattern carrying *fields*."""
    from vultron.core.models.enums import VultronObjectType as VOtype
    from vultron.wire.as2.enums import as_TransitiveActivityType as TAtype

    return ActivityPattern(
        activity_=TAtype.OFFER, object_=VOtype.VULNERABILITY_CASE, **fields
    )


def _offer_of_bare_case(**fields: Any) -> as_Activity:
    """An ``Offer`` whose ``object_`` is left an unresolved string.

    That is the shape rehydration leaves when it finds no record for the URI.
    """
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Offer,
    )

    return make(
        as_Offer,
        actor=_VENDOR_URI,
        object_="https://example.org/cases/unresolved",
        **fields,
    )


@pytest.mark.spec("VAM-01-012")
@pytest.mark.spec("SE-01-006")
def test_a_scalar_object_constraint_refuses_a_bare_uri_by_default() -> None:
    """A default pattern's scalar ``object_`` does not accept an unresolved URI."""
    assert not _offer_case_pattern().match(_offer_of_bare_case())


@pytest.mark.spec("VAM-01-012")
@pytest.mark.spec("SE-01-006")
def test_no_pattern_may_opt_in_to_a_bare_object() -> None:
    """No pattern opts out of the bare-URI rule: the opt-in is refused."""
    with pytest.raises(ValueError, match="accepts_bare_object"):
        _offer_case_pattern(accepts_bare_object=True)


def _offer_pattern(**fields: Any) -> ActivityPattern:
    """An ``Offer`` pattern with no ``object_`` constraint, carrying *fields*."""
    from vultron.wire.as2.enums import as_TransitiveActivityType as TAtype

    return ActivityPattern(activity_=TAtype.OFFER, **fields)


@pytest.mark.spec("VAM-01-013")
@pytest.mark.spec("SE-01-007")
def test_strict_governs_target_and_origin_alone() -> None:
    """``strict`` tightens ``target_`` and leaves ``object_`` as it was."""
    from vultron.wire.as2.enums import as_ObjectType as AOtype

    bare_target = "https://example.org/actors/alice"
    lenient = _offer_pattern(target_=AOtype.ACTOR)
    strict = _offer_pattern(target_=AOtype.ACTOR, strict=True)

    assert lenient.match(_offer_of_bare_case(target=bare_target))
    assert not strict.match(_offer_of_bare_case(target=bare_target))
    lenient_origin = _offer_pattern(origin_=AOtype.ACTOR)
    strict_origin = _offer_pattern(origin_=AOtype.ACTOR, strict=True)
    assert lenient_origin.match(_offer_of_bare_case(origin=bare_target))
    assert not strict_origin.match(_offer_of_bare_case(origin=bare_target))
    # A strict pattern's object_ is no stricter than a lenient one's.
    unresolved = "https://example.org/cases/unresolved"
    strict_case = _offer_case_pattern(target_=AOtype.ACTOR, strict=True)
    lenient_case = _offer_case_pattern(target_=AOtype.ACTOR)
    assert strict_case.matches_object(unresolved) is (
        lenient_case.matches_object(unresolved)
    )
    case = make(as_VulnerabilityCase, attributed_to=_VENDOR_URI)
    assert strict_case.matches_object(case)
    assert lenient_case.matches_object(case)


@pytest.mark.spec("VAM-01-013")
@pytest.mark.spec("SE-08-004")
def test_strict_without_a_target_or_origin_constraint_is_refused() -> None:
    """``strict`` on a pattern with no ``target_`` or ``origin_`` would
    tighten nothing."""
    with pytest.raises(
        ValueError, match="strict governs target_ and origin_ alone"
    ):
        _offer_case_pattern(strict=True)


@pytest.mark.spec("VAM-01-013")
@pytest.mark.spec("SE-08-004")
def test_strict_with_only_an_origin_constraint_is_allowed() -> None:
    """An ``origin_`` constraint is one ``strict`` can tighten."""
    from vultron.wire.as2.enums import as_ObjectType as AOtype

    pattern = _offer_case_pattern(origin_=AOtype.ACTOR, strict=True)
    assert pattern.strict


# ---------------------------------------------------------------------------
# origin_: where the object comes from, matched as target_ is
# ---------------------------------------------------------------------------


def _remove_note_pattern(**fields: Any) -> ActivityPattern:
    """A ``Remove(Note)`` pattern that asks for a case in ``origin``."""
    from vultron.wire.as2.enums import (
        as_ObjectType as AOtype,
        as_TransitiveActivityType as TAtype,
    )

    return ActivityPattern(
        activity_=TAtype.REMOVE,
        object_=AOtype.NOTE,
        origin_=VOtype.VULNERABILITY_CASE,
        **fields,
    )


def _remove_note(**fields: Any) -> as_Activity:
    """A ``Remove`` of an inline note, its case placed as *fields* say."""
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Remove,
    )
    from vultron.wire.as2.vocab.base.objects.object_types import as_Note

    note = make(as_Note, id_="https://example.org/notes/n1", content="x")
    return make(as_Remove, actor=_VENDOR_URI, object_=note, **fields)


def _held_case() -> as_VulnerabilityCase:
    return make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_="https://example.org/cases/origin-test",
        name="O-001",
    )


@pytest.mark.spec("SE-01-007")
def test_origin_constraint_matches_a_case_in_origin() -> None:
    """A case in ``origin``, inline or as its bare URI, satisfies ``origin_``."""
    case = _held_case()
    pattern = _remove_note_pattern()

    assert pattern.match(_remove_note(origin=case))
    assert pattern.match(_remove_note(origin=case.id_))


@pytest.mark.spec("SE-01-001")
@pytest.mark.spec("SE-01-007")
@pytest.mark.spec("VAM-07-003")
def test_origin_constraint_refuses_a_case_only_in_target() -> None:
    """A pattern that requires ``origin_`` does not read the case from
    ``target``: an activity whose case is only there does not match."""
    case = _held_case()
    pattern = _remove_note_pattern()

    assert not pattern.match(_remove_note(target=case))
    assert not pattern.match(_remove_note(target=case.id_))
    # The registered Remove(Note) pattern asks for its case in origin.
    assert RemoveNoteFromCasePattern.match(_remove_note(origin=case.id_))
    assert not RemoveNoteFromCasePattern.match(_remove_note(target=case.id_))


@pytest.mark.spec("SE-01-001")
def test_origin_constraint_refuses_an_origin_of_another_type() -> None:
    """An ``origin`` whose type is not the constraint's does not match."""
    actor = make(as_Actor, id_="https://example.org/actors/alice")
    assert not _remove_note_pattern().match(_remove_note(origin=actor))


@pytest.mark.spec("VAM-01-013")
@pytest.mark.spec("SE-08-004")
def test_strict_refuses_a_bare_origin_and_admits_a_typed_one() -> None:
    """``strict`` tightens ``origin_`` as it tightens ``target_``."""
    case = _held_case()
    strict = _remove_note_pattern(strict=True)

    assert not strict.match(_remove_note(origin=case.id_))
    assert strict.match(_remove_note(origin=case))


def test_a_nested_origin_pattern_matches_an_inline_activity_only() -> None:
    """An ``origin_`` that is itself a pattern needs an inline activity."""
    from vultron.wire.as2.enums import (
        as_ObjectType as AOtype,
        as_TransitiveActivityType as TAtype,
    )

    inner = ActivityPattern(activity_=TAtype.OFFER, object_=AOtype.ACTOR)
    pattern = ActivityPattern(
        activity_=TAtype.REMOVE, object_=AOtype.NOTE, origin_=inner
    )
    offer = make(
        as_Offer,
        actor=_VENDOR_URI,
        object_=make(as_Actor, id_="https://example.org/actors/alice"),
    )

    assert pattern.match(_remove_note(origin=offer))
    assert not pattern.match(_remove_note(origin="https://example.org/o/1"))


# ---------------------------------------------------------------------------
# AC-1: strict target_ field — bare string URIs must be rejected (ADR-0039)
# ---------------------------------------------------------------------------


@pytest.mark.spec("VAM-01-006")
@pytest.mark.spec("SE-08-004")
def test_strict_target_rejects_bare_string_uri() -> None:
    """ActivityPattern with strict=True must not match when target is a bare string URI.

    AC-1: The target_ field pair must use self.strict (not hardcoded False) so
    that bare URI strings do not satisfy a typed target_ constraint when the
    pattern is in strict mode.
    """
    from vultron.core.models.enums import VultronObjectType as VOtype
    from vultron.wire.as2.enums import (
        as_ObjectType as AOtype,
        as_TransitiveActivityType as TAtype,
    )
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Offer,
    )

    strict_pattern = ActivityPattern(
        activity_=TAtype.OFFER,
        object_=VOtype.VULNERABILITY_CASE,
        target_=AOtype.ACTOR,
        strict=True,
    )

    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_="https://example.org/cases/strict-target-test",
        name="T-001",
    )

    # Bare string target must NOT match when strict=True (AC-1 fix)
    activity_string_target = make(
        as_Offer,
        actor=_VENDOR_URI,
        object_=case,
        target="https://example.org/actors/alice",
    )
    assert not strict_pattern.match(activity_string_target), (
        "strict=True pattern must not match when target is a bare string URI"
    )


@pytest.mark.spec("VAM-01-006")
@pytest.mark.spec("SE-08-004")
def test_strict_target_matches_typed_actor() -> None:
    """ActivityPattern with strict=True must match when target is a typed Actor.

    Complement of test_strict_target_rejects_bare_string_uri — confirms that
    the fix only blocks bare strings, not properly typed target values.
    """
    from vultron.core.models.enums import VultronObjectType as VOtype
    from vultron.wire.as2.enums import (
        as_ObjectType as AOtype,
        as_TransitiveActivityType as TAtype,
    )
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Offer,
    )

    strict_pattern = ActivityPattern(
        activity_=TAtype.OFFER,
        object_=VOtype.VULNERABILITY_CASE,
        target_=AOtype.ACTOR,
        strict=True,
    )

    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_="https://example.org/cases/strict-target-test",
        name="T-001",
    )
    actor = make(as_Actor, id_="https://example.org/actors/alice")

    activity_typed_target = make(
        as_Offer,
        actor=_VENDOR_URI,
        object_=case,
        target=actor,
    )
    assert strict_pattern.match(activity_typed_target), (
        "strict=True pattern must match when target is a typed Actor object"
    )


# ---------------------------------------------------------------------------
# AC-2/AC-3/AC-4: Accept/Reject CaseParticipantRole dispatch (ADR-0039)
# ---------------------------------------------------------------------------


def _make_role_offer() -> as_Offer:
    """Build a valid Offer(CaseParticipantRole)[context=VulnerabilityCase] activity."""
    from vultron.enums.roles import CVDRole

    case = _make_case_manager_case()
    actor = _make_target_actor()
    return offer_case_participant_role_activity(
        role=CVDRole.CASE_MANAGER,
        target_actor=actor,
        case=case,
        actor=_VENDOR_URI,
        at=authored_at(),
    )


@pytest.mark.spec("SE-08-003")
def test_accept_case_participant_role_dispatches_correctly() -> None:
    """Accept(Offer(CaseParticipantRole)[context=VulnerabilityCase]) must be classified as
    ACCEPT_CASE_PARTICIPANT_ROLE (ADR-0039, SE-08-003).

    AC-2/AC-3/AC-4: the Accept pattern, registry entry, and MessageSemantics
    enum value must all be wired up so the semantic extractor routes correctly.
    """
    offer = _make_role_offer()
    accept = accept_case_participant_role_activity(
        offer, actor=_CASE_ACTOR_URI, at=authored_at()
    )
    result = find_matching_semantics(accept)
    assert result == MessageSemantics.ACCEPT_CASE_PARTICIPANT_ROLE, (
        f"Expected ACCEPT_CASE_PARTICIPANT_ROLE, got {result}"
    )


@pytest.mark.spec("SE-08-003")
def test_reject_case_participant_role_dispatches_correctly() -> None:
    """Reject(Offer(CaseParticipantRole)[context=VulnerabilityCase]) must be classified as
    REJECT_CASE_PARTICIPANT_ROLE (ADR-0039, SE-08-003).

    AC-2/AC-3/AC-4: the Reject pattern, registry entry, and MessageSemantics
    enum value must all be wired up so the semantic extractor routes correctly.
    """
    offer = _make_role_offer()
    reject = reject_case_participant_role_activity(
        offer, actor=_CASE_ACTOR_URI, at=authored_at()
    )
    result = find_matching_semantics(reject)
    assert result == MessageSemantics.REJECT_CASE_PARTICIPANT_ROLE, (
        f"Expected REJECT_CASE_PARTICIPANT_ROLE, got {result}"
    )


@pytest.mark.spec("SE-08-003")
@pytest.mark.spec("SE-03-002")
def test_accept_case_participant_role_not_confused_with_other_accepts() -> (
    None
):
    """Accept(Offer(CaseParticipantRole)) must NOT match any other Accept semantics.

    Ordering guard: the new ACCEPT_CASE_PARTICIPANT_ROLE entry must not be
    shadowed by existing Accept patterns.
    """
    offer = _make_role_offer()
    accept = accept_case_participant_role_activity(
        offer, actor=_CASE_ACTOR_URI, at=authored_at()
    )
    result = find_matching_semantics(accept)
    assert result not in {
        MessageSemantics.ACCEPT_CASE_OWNERSHIP_TRANSFER,
        MessageSemantics.ACCEPT_INVITE_ACTOR_TO_CASE,
        MessageSemantics.ACCEPT_OFFER_CASE_PARTICIPANT,
        MessageSemantics.UNKNOWN,
        MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT,
    }, f"Accept(Offer(CaseParticipantRole)) misrouted as {result}"


# ---------------------------------------------------------------------------
# The case owner's decision on an embargo proposal (ADR-0122, #4292): Accept
# or Reject of the EmbargoEvent itself is told apart from the same verb on
# the Invite that proposed it, which is each sender's own consent.
# ---------------------------------------------------------------------------


@pytest.mark.spec("VAM-05-006")
@pytest.mark.spec("VAM-05-007")
@pytest.mark.spec("VAM-05-008")
@pytest.mark.spec("VAM-05-009")
@pytest.mark.spec("VAM-05-010")
@pytest.mark.spec("MSM-02-002")
@pytest.mark.spec("MSM-02-004")
@pytest.mark.spec("MSM-02-005")
@pytest.mark.spec("MSM-02-006")
@pytest.mark.parametrize(
    ("example", "expected"),
    [
        ("activate_embargo", MessageSemantics.ACTIVATE_EMBARGO_ON_CASE),
        (
            "reject_embargo_proposal",
            MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE,
        ),
        (
            "activate_embargo_revision",
            MessageSemantics.ACTIVATE_EMBARGO_ON_CASE,
        ),
        (
            "reject_embargo_revision_proposal",
            MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE,
        ),
        ("accept_embargo", MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE),
        ("reject_embargo", MessageSemantics.REJECT_INVITE_TO_EMBARGO_ON_CASE),
        (
            "abandon_embargo_proposal",
            MessageSemantics.REJECT_INVITE_TO_EMBARGO_ON_CASE,
        ),
    ],
)
def test_owner_embargo_decisions_are_distinct_from_invite_answers(
    example: str, expected: MessageSemantics
) -> None:
    assert _example_semantics("embargo", example) == expected


@pytest.mark.spec("MSM-07-003")
@pytest.mark.spec("MSM-07-008")
@pytest.mark.spec("SE-01-006")
@pytest.mark.spec("VAM-05-008")
@pytest.mark.parametrize(
    "activation", ["activate_embargo", "activate_embargo_revision"]
)
def test_an_activation_and_an_invite_accept_differ_by_type_alone(
    activation: str,
) -> None:
    """``Update(EmbargoEvent)`` and ``Accept(Invite(EmbargoEvent))`` (ADR-0199).

    The owner's activation sets the embargo's status; a participant's
    consent answers the Invite.  Each pattern is refused at the verb by the
    other's example, so neither depends on the shape of the object.
    """
    import vultron.wire.as2.vocab.examples.embargo as examples

    update = getattr(examples, activation)()
    accept = examples.accept_embargo()

    assert update.type_ == "Update"
    assert accept.type_ == "Accept"
    assert ActivateEmbargoOnCasePattern.activity_ != (
        AcceptInviteToEmbargoOnCasePattern.activity_
    )
    assert ActivateEmbargoOnCasePattern.match(update)
    assert not ActivateEmbargoOnCasePattern.match(accept)
    assert AcceptInviteToEmbargoOnCasePattern.match(accept)
    assert not AcceptInviteToEmbargoOnCasePattern.match(update)


@pytest.mark.spec("VAM-05-008")
@pytest.mark.spec("VAM-05-009")
@pytest.mark.parametrize("verb", [as_Accept, as_Add, as_Reject])
def test_the_retired_owner_decision_forms_match_nothing(
    verb: type[as_Activity],
) -> None:
    """``Accept``, ``Add`` and ``Reject(EmbargoEvent)[target=case]`` are gone.

    Pre-1.0 the replaced decision shapes are removed, not kept beside the
    ``Update`` (ADR-0180, ADR-0199): each old body matches no pattern.
    """
    import vultron.wire.as2.vocab.examples.embargo as examples

    update = examples.activate_embargo()
    retired = make(
        verb,
        actor=update.actor,
        object_=examples.embargo_event(),
        target=update.context,
        in_reply_to=update.in_reply_to,
    )

    assert not ActivateEmbargoOnCasePattern.match(retired)
    assert not RejectEmbargoProposalOnCasePattern.match(retired)
    assert find_matching_semantics(retired) == MessageSemantics.UNKNOWN


def _embargo_update_body(status: str | None) -> dict[str, Any]:
    """The activation example as received, its embargo's ``status`` *status*.

    ``None`` drops the key, so the embargo states no status of its own.
    """
    import vultron.wire.as2.vocab.examples.embargo as examples

    body = examples.activate_embargo().model_dump(
        by_alias=True, mode="json", exclude_none=True
    )
    if status is None:
        del body["object"]["status"]
    else:
        body["object"]["status"] = status
    return body


#: The semantic type each embargo status an ``Update`` sets is read as
#: (ADR-0199).  A status no pattern names reads as no message at all.
_UPDATE_STATUS_SEMANTICS: dict[EmbargoRegisterStatus, MessageSemantics] = {
    EmbargoRegisterStatus.ACTIVE: MessageSemantics.ACTIVATE_EMBARGO_ON_CASE,
    EmbargoRegisterStatus.REJECTED: (
        MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE
    ),
}


@pytest.mark.spec("VAM-05-008")
@pytest.mark.spec("VAM-05-009")
@pytest.mark.spec("MSM-02-002")
@pytest.mark.parametrize(
    "status",
    # TERMINATED needs a termination to parse; #6482 names its pattern.
    [
        s
        for s in EmbargoRegisterStatus
        if s is not EmbargoRegisterStatus.TERMINATED
    ],
)
def test_an_embargo_update_is_read_by_the_status_it_sets(
    status: EmbargoRegisterStatus,
) -> None:
    """Each status an ``Update(EmbargoEvent)`` sets picks its own type (AC-1).

    ``ACTIVE`` is the owner's activation and ``REJECTED`` its rejection; any
    other status is no decision a pattern names, so it matches nothing.
    """
    activity = parse_activity(_embargo_update_body(status.value))

    assert find_matching_semantics(activity) == _UPDATE_STATUS_SEMANTICS.get(
        status, MessageSemantics.UNKNOWN
    )


@pytest.mark.spec("VAM-05-008")
@pytest.mark.spec("VAM-05-009")
def test_an_embargo_update_stating_no_status_matches_nothing() -> None:
    """An ``Update(EmbargoEvent)`` whose embargo states no status (AC-1).

    The model's default status is not one the sender set, so neither
    decision pattern reads it.
    """
    activity = parse_activity(_embargo_update_body(None))

    assert not ActivateEmbargoOnCasePattern.match(activity)
    assert not RejectEmbargoProposalOnCasePattern.match(activity)
    assert find_matching_semantics(activity) == MessageSemantics.UNKNOWN


@pytest.mark.spec("VAM-05-008")
@pytest.mark.spec("MV-10-011")
def test_a_status_pattern_reads_no_status_off_a_typed_reference() -> None:
    """A typed reference names an embargo by type but states no status.

    It satisfies the pattern's type, as a reference does (MV-10-011), so
    only ``object_status`` refuses it: the decision must carry the embargo
    with its status set (VAM-05-010).
    """
    body = _embargo_update_body("ACTIVE")
    body["object"] = {"id": body["object"]["id"], "type": "EmbargoEvent"}
    activity = parse_activity(body)
    assert isinstance(getattr(activity, "object_", None), as_TypedReference)
    type_only = ActivityPattern(
        activity_=ActivateEmbargoOnCasePattern.activity_,
        object_=ActivateEmbargoOnCasePattern.object_,
        context_=ActivateEmbargoOnCasePattern.context_,
    )

    assert type_only.match(activity)
    assert not ActivateEmbargoOnCasePattern.match(activity)
    assert not RejectEmbargoProposalOnCasePattern.match(activity)


def test_object_status_needs_a_non_activity_object_type() -> None:
    """``object_status`` with no object type, or on a nested activity, is refused."""
    from vultron.wire.as2.enums import as_TransitiveActivityType as TAtype

    with pytest.raises(ValueError, match="object_status"):
        ActivityPattern(
            activity_=TAtype.UPDATE,
            object_status=EmbargoRegisterStatus.ACTIVE,
        )
    with pytest.raises(ValueError, match="object_status"):
        ActivityPattern(
            activity_=TAtype.UPDATE,
            object_=ActivateEmbargoOnCasePattern,
            object_status=EmbargoRegisterStatus.ACTIVE,
        )


# ---------------------------------------------------------------------------
# MSM-07-010 — a signatory's withdrawal from the embargo in force is
# Leave(EmbargoEvent)[context=VulnerabilityCase], distinct from leaving the
# case, Leave(VulnerabilityCase).
# ---------------------------------------------------------------------------


@pytest.mark.spec("MSM-07-010")
@pytest.mark.spec("VAM-05-011")
@pytest.mark.spec("VAM-05-012")
def test_leave_of_the_embargo_is_a_withdrawal() -> None:
    import vultron.wire.as2.vocab.examples.embargo as examples

    assert (
        find_matching_semantics(examples.withdraw_from_embargo())
        == MessageSemantics.WITHDRAW_FROM_EMBARGO_ON_CASE
    )


@pytest.mark.spec("MSM-07-010")
@pytest.mark.spec("VAM-05-011")
def test_leave_of_the_case_is_not_a_withdrawal_from_the_embargo() -> None:
    from vultron.wire.as2.factories import rm_close_case_activity
    from vultron.wire.as2.vocab.examples._base import case, finder

    leave_case = rm_close_case_activity(
        case(), actor=finder().id_, at=authored_at()
    )

    assert find_matching_semantics(leave_case) == MessageSemantics.CLOSE_CASE


# ---------------------------------------------------------------------------
# VAM-05-013 — the CASE_MANAGER's withdrawal of an embargo Invite it sent,
# Undo(Invite(EmbargoEvent)), when it abandons a proposal (ADR-0152).
# ---------------------------------------------------------------------------


@pytest.mark.spec("VAM-05-013")
@pytest.mark.spec("EMB-16-001")
def test_undo_of_an_embargo_invite_maps_to_its_semantic() -> None:
    import vultron.wire.as2.vocab.examples.embargo as examples
    from vultron.wire.as2.extractor import (
        InviteToEmbargoOnCasePattern,
        UndoInviteToEmbargoOnCasePattern,
    )

    undo = examples.undo_embargo_invite()

    assert (
        UndoInviteToEmbargoOnCasePattern.object_
        is InviteToEmbargoOnCasePattern
    )
    assert (
        find_matching_semantics(undo)
        == MessageSemantics.UNDO_INVITE_TO_EMBARGO_ON_CASE
    )


@pytest.mark.spec("VAM-05-013")
def test_undo_of_an_embargo_invite_is_not_the_ownership_withdrawal() -> None:
    import vultron.wire.as2.vocab.examples.embargo as examples

    assert not UndoCaseOwnershipTransferActivityPattern.match(
        examples.undo_embargo_invite()
    )


# ---------------------------------------------------------------------------
# VAM-04-015 — the ownership-transfer withdrawal, an Undo of the Owner's Offer
# ---------------------------------------------------------------------------


def _owner_offer() -> as_Offer:
    return offer_case_ownership_transfer_activity(
        make(
            as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, name="Proposed"
        ),
        target="https://example.org/coordinator",
        actor="https://example.org/vendor",
        to=["https://example.org/case-actor"],
        at=authored_at(),
    )


@pytest.mark.spec("VAM-04-015")
@pytest.mark.spec("CM-21-015")
def test_undo_of_the_owners_offer_matches_the_withdrawal_pattern() -> None:
    undo = undo_case_ownership_transfer_activity(
        _owner_offer(), actor="https://example.org/vendor", at=authored_at()
    )

    assert (
        UndoCaseOwnershipTransferActivityPattern.object_
        is OfferCaseOwnershipTransferActivityPattern
    )
    assert UndoCaseOwnershipTransferActivityPattern.match(undo)
    assert (
        find_matching_semantics(undo)
        == MessageSemantics.UNDO_CASE_OWNERSHIP_TRANSFER
    )


@pytest.mark.spec("VAM-04-018")
@pytest.mark.spec("CM-21-005")
def test_the_owners_offer_and_the_case_managers_offer_share_one_pattern() -> (
    None
):
    """The Owner's Offer is ``Offer(VulnerabilityCase)``, the shape of the
    CASE_MANAGER's Offer made from it, so both match the one ownership-transfer
    pattern and the receiver's path tells them apart (ADR-0199)."""
    owner_offer = _owner_offer()

    assert OfferCaseOwnershipTransferActivityPattern.match(owner_offer)
    assert (
        find_matching_semantics(owner_offer)
        == MessageSemantics.OFFER_CASE_OWNERSHIP_TRANSFER
    )


@pytest.mark.spec("VAM-04-007")
@pytest.mark.spec("VAM-04-008")
@pytest.mark.spec("VAM-04-009")
@pytest.mark.parametrize(
    ("factory", "semantics"),
    [
        (None, MessageSemantics.OFFER_CASE_OWNERSHIP_TRANSFER),
        (
            accept_case_ownership_transfer_activity,
            MessageSemantics.ACCEPT_CASE_OWNERSHIP_TRANSFER,
        ),
        (
            reject_case_ownership_transfer_activity,
            MessageSemantics.REJECT_CASE_OWNERSHIP_TRANSFER,
        ),
    ],
)
def test_the_case_managers_offer_and_its_answers_match_their_patterns(
    factory: Callable[..., Any] | None, semantics: MessageSemantics
) -> None:
    offer = _owner_offer()
    activity = (
        offer
        if factory is None
        else factory(
            offer, actor="https://example.org/coordinator", at=authored_at()
        )
    )

    assert find_matching_semantics(activity) == semantics


@pytest.mark.spec("CLP-05-001")
def test_refusal_notice_pattern_matches_the_notice_example() -> None:
    """Pattern unit test for ``RefusalNoticePattern`` (SE-05-003).

    The rest of its coverage — excluded verbs, bare URIs, routing, the
    every-example check — is in ``test/wire/as2/test_refusal_notice_wire.py``.
    """
    notice = refusal_notice()

    assert RefusalNoticePattern.match(notice)
    assert find_matching_semantics(notice) is MessageSemantics.REFUSAL_NOTICE


# ---------------------------------------------------------------------------
# VAM-03-007, VAM-05-014 to VAM-05-016, VAM-06-004, VAM-06-005 — the
# CASE_MANAGER's own acts are registry entries no use case handles (ADR-0140)
# ---------------------------------------------------------------------------


@pytest.mark.spec("VAM-03-007")
@pytest.mark.spec("VAM-05-014")
@pytest.mark.spec("VAM-05-015")
@pytest.mark.spec("VAM-05-016")
@pytest.mark.spec("VAM-06-004")
@pytest.mark.spec("VAM-06-005")
@pytest.mark.parametrize(
    ("module", "example", "semantics"),
    [
        ("case", "update_case", MessageSemantics.UPDATE_CASE_OWNER),
        (
            "case",
            "add_vulnerability_item_to_case",
            MessageSemantics.ADD_VULNERABILITY_ITEM_TO_CASE,
        ),
        (
            "case",
            "add_case_reference_to_case",
            MessageSemantics.ADD_CASE_REFERENCE_TO_CASE,
        ),
        (
            "participant",
            "add_participant_to_case",
            MessageSemantics.ADD_CASE_PARTICIPANT_TO_CASE,
        ),
        (
            "participant",
            "update_participant",
            MessageSemantics.UPDATE_CASE_PARTICIPANT,
        ),
        (
            "embargo",
            "create_embargo_event",
            MessageSemantics.CREATE_EMBARGO_EVENT,
        ),
        (
            "embargo",
            "create_embargo_consent",
            MessageSemantics.CREATE_EMBARGO_CONSENT,
        ),
        (
            "embargo",
            "update_embargo_consent",
            MessageSemantics.UPDATE_EMBARGO_CONSENT,
        ),
    ],
)
def test_case_manager_acts_map_to_their_semantics(
    module: str, example: str, semantics: MessageSemantics
) -> None:
    from vultron.semantic_registry import lookup_entry

    assert _example_semantics(module, example) == semantics
    assert not lookup_entry(semantics).handled


# ---------------------------------------------------------------------------
# VAM-02-002, VAM-05-003, VAM-05-005, VAM-08-002, and per row VAM-03-006,
# VAM-05-004, VAM-06-006 to VAM-06-008 — each wire form maps to its semantics
# ---------------------------------------------------------------------------


@pytest.mark.spec("VAM-02-002")
@pytest.mark.spec("VAM-05-003")
@pytest.mark.spec("VAM-05-005")
@pytest.mark.spec("VAM-08-002")
@pytest.mark.parametrize(
    ("module", "example", "semantics"),
    [
        ("report", "submit_report", MessageSemantics.SUBMIT_REPORT),
        (
            "embargo",
            "terminate_embargo",
            MessageSemantics.TERMINATE_EMBARGO_ON_CASE,
        ),
        (
            "embargo",
            "propose_embargo",
            MessageSemantics.INVITE_TO_EMBARGO_ON_CASE,
        ),
        (
            "status",
            "add_status_to_case",
            MessageSemantics.ADD_CASE_STATUS_TO_CASE,
        ),
        pytest.param(
            "case",
            "close_case",
            MessageSemantics.CLOSE_CASE,
            marks=pytest.mark.spec("VAM-03-006"),
        ),
        pytest.param(
            "embargo",
            "announce_embargo_termination",
            MessageSemantics.ANNOUNCE_EMBARGO_TERMINATION,
            marks=pytest.mark.spec("VAM-05-004"),
        ),
        pytest.param(
            "embargo",
            "announce_embargo_revision",
            MessageSemantics.ANNOUNCE_EMBARGO_ACTIVATION,
            marks=pytest.mark.spec("VAM-05-004"),
        ),
        pytest.param(
            "participant",
            "remove_participant_from_case",
            MessageSemantics.REMOVE_PARTICIPANT_FROM_CASE,
            marks=pytest.mark.spec("VAM-06-006"),
        ),
        pytest.param(
            "participant",
            "reinstate_participant_in_case",
            MessageSemantics.REINSTATE_PARTICIPANT_IN_CASE,
            marks=pytest.mark.spec("VAM-06-007"),
        ),
        pytest.param(
            "participant",
            "announce_participant_removal",
            MessageSemantics.ANNOUNCE_ADMITTED_ACT,
            marks=pytest.mark.spec("VAM-06-008"),
        ),
        pytest.param(
            "participant",
            "announce_participant_reinstatement",
            MessageSemantics.ANNOUNCE_ADMITTED_ACT,
            marks=pytest.mark.spec("VAM-06-008"),
        ),
    ],
)
def test_wire_form_examples_map_to_their_semantics(
    module: str, example: str, semantics: MessageSemantics
) -> None:
    assert _example_semantics(module, example) == semantics


def _object_check_admits_bare_uri(pattern: ActivityPattern) -> bool:
    """True if *pattern*'s ``object_`` type check accepts a bare URI string."""
    if isinstance(pattern, InlineActivityObjectPattern):
        # Overrides match() and requires an inline activity.
        return False
    return pattern.matches_object("https://example.org/objects/unheld")


@pytest.mark.spec("SE-01-006")
def test_bare_object_satisfies_no_object_type_constraint() -> None:
    """No pattern admits a bare ``object``.

    Every pattern whose ``object_`` is a type refuses a bare, unresolved URI
    there (SE-01-006): the set of patterns that admit one is empty.
    """
    admitting = sorted(
        {
            str(entry.semantics)
            for entry in SEMANTIC_REGISTRY
            if entry.pattern is not None
            and entry.pattern.object_ is not None
            and _object_check_admits_bare_uri(entry.pattern)
        }
    )
    assert admitting == []


def _bare_object_body(verb: str, **fields: Any) -> dict[str, Any]:
    """A received *verb* whose ``object`` is an id the receiver lacks."""
    return {
        "type": verb,
        "id": f"https://example.org/activities/bare-{verb.lower()}",
        "actor": _VENDOR_URI,
        "object": "https://example.org/objects/unheld",
        "published": "2026-10-26T12:00:00Z",
        **fields,
    }


@pytest.mark.spec("SE-01-006")
def test_the_position_statement_refuses_a_bare_object() -> None:
    """A ``Read`` carrying a position and a bare object is no position statement.

    The position statement is ``Read(<case>/ledger)`` (ADR-0204), so no
    pattern needs a bare ``object``: one that names an entry by id, as the
    old form did, matches nothing.
    """
    bare = parse_activity(
        _bare_object_body(
            "Read",
            context=_CASE_URI,
            ledgerPosition={"logIndex": 0, "entryHash": "ab" * 32},
        )
    )
    assert not ReadLedgerPattern.match(bare)
    assert (
        find_matching_semantics(bare)
        is MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT
    )


_CASE_URI = "https://example.org/cases/bare-object"


@pytest.mark.spec("SE-01-006")
@pytest.mark.spec("VAM-01-009")
@pytest.mark.parametrize(
    "verb",
    sorted({str(e.pattern.activity_) for e in SEMANTIC_REGISTRY if e.pattern}),
)
@pytest.mark.parametrize(
    "qualifiers",
    [{}, {"target": _CASE_URI}, {"context": _CASE_URI}],
    ids=["bare", "case-target", "case-context"],
)
def test_a_bare_object_of_every_registered_verb_is_unresolvable(
    verb: str, qualifiers: dict[str, str]
) -> None:
    """No pattern that tests the object only by its type takes a bare one."""
    activity = parse_activity(_bare_object_body(verb, **qualifiers))
    assert (
        find_matching_semantics(activity)
        is MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT
    )


@pytest.mark.spec("SE-01-006")
@pytest.mark.parametrize(
    ("verb", "qualifiers", "formerly"),
    [
        ("Announce", {}, MessageSemantics.ANNOUNCE_VULNERABILITY_CASE),
        (
            "Remove",
            {"target": _CASE_URI},
            MessageSemantics.TERMINATE_EMBARGO_ON_CASE,
        ),
        ("Add", {"target": _CASE_URI}, MessageSemantics.ADD_REPORT_TO_CASE),
        (
            "Accept",
            {"target": _CASE_URI},
            MessageSemantics.ACTIVATE_EMBARGO_ON_CASE,
        ),
        (
            "Leave",
            {"context": _CASE_URI},
            MessageSemantics.WITHDRAW_FROM_EMBARGO_ON_CASE,
        ),
        ("Create", {}, MessageSemantics.CREATE_REPORT),
    ],
)
def test_a_bare_object_is_not_read_as_its_verbs_first_pattern(
    verb: str, qualifiers: dict[str, str], formerly: MessageSemantics
) -> None:
    """Each shape the first pattern of its verb once took is unresolvable.

    An ``Announce`` of an embargo by id was read as an ``Announce`` of a
    case, a ``Remove`` of a participant as the removal of an embargo, and so
    on (#5243); the receiver fetches the object instead (AKM-05-007).
    """
    activity = parse_activity(_bare_object_body(verb, **qualifiers))
    result = find_matching_semantics(activity)
    assert result is not formerly
    assert result is MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT


@pytest.mark.spec("SE-01-006")
@pytest.mark.spec("VAM-01-009")
@pytest.mark.parametrize(
    ("verb", "inner_verb", "inner_qualifiers"),
    [
        ("Accept", "Invite", {"target": _CASE_URI}),
        ("Reject", "Invite", {"context": _CASE_URI}),
        ("Accept", "Offer", {}),
    ],
)
def test_a_bare_object_inside_a_nested_activity_is_unresolvable(
    verb: str, inner_verb: str, inner_qualifiers: dict[str, str]
) -> None:
    """A nested pattern refuses a bare object as the outer one does.

    ``Accept(Invite(<id>))`` matches no pattern, so it is
    ``UNKNOWN_UNRESOLVABLE_OBJECT``, the outcome the inbox fetches for, not
    ``UNKNOWN``.
    """
    inner = _bare_object_body(inner_verb, **inner_qualifiers)
    activity = parse_activity(
        {**_bare_object_body(verb, context=_CASE_URI), "object": inner}
    )
    assert (
        find_matching_semantics(activity)
        is MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT
    )


@pytest.mark.spec("SE-01-006")
@pytest.mark.spec("VAM-01-009")
@pytest.mark.parametrize(
    ("outer", "middle", "inner"),
    [("Undo", "Offer", "Offer"), ("Undo", "Accept", "Invite")],
)
def test_a_bare_object_two_activities_deep_is_unresolvable(
    outer: str, middle: str, inner: str
) -> None:
    """The chain is followed to its end, not one level down.

    ``Undo(Offer(Offer(<id>)))`` and ``Undo(Accept(Invite(<id>)))`` are each
    two activities deep; with a bare innermost object each matches nothing
    and names that innermost id as the one to fetch, whether or not a pattern
    of that depth is registered.
    """
    innermost = _bare_object_body(inner, context=_CASE_URI)
    activity = parse_activity(
        {
            **_bare_object_body(outer, context=_CASE_URI),
            "object": {
                **_bare_object_body(middle, context=_CASE_URI),
                "object": innermost,
            },
        }
    )
    assert (
        find_matching_semantics(activity)
        is MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT
    )
    assert bare_object_id(activity) == innermost["object"]


@pytest.mark.spec("VAM-01-009")
def test_an_object_chain_ending_inline_has_no_bare_id() -> None:
    """An inline innermost object leaves nothing to fetch."""
    activity = parse_activity(
        {
            **_bare_object_body("Accept", context=_CASE_URI),
            "object": {
                **_bare_object_body("Invite", target=_CASE_URI),
                "object": {
                    "type": "Person",
                    "id": "https://example.org/actors/invitee",
                },
            },
        }
    )
    assert bare_object_id(activity) is None


@pytest.mark.spec("SE-01-007")
@pytest.mark.parametrize(
    ("example", "expected"),
    [
        ("activate_embargo", MessageSemantics.ACTIVATE_EMBARGO_ON_CASE),
        (
            "withdraw_from_embargo",
            MessageSemantics.WITHDRAW_FROM_EMBARGO_ON_CASE,
        ),
    ],
)
def test_bare_case_uri_in_target_or_context_satisfies_the_pattern(
    example: str, expected: MessageSemantics
) -> None:
    """A case named by its bare URI in ``target``/``context`` still matches."""
    activity = getattr(
        importlib.import_module("vultron.wire.as2.vocab.examples.embargo"),
        example,
    )()
    qualifiers = [activity.target, activity.context]
    assert any(isinstance(q, str) for q in qualifiers)
    assert find_matching_semantics(activity) == expected


@pytest.mark.spec("VAM-05-005")
@pytest.mark.spec("EP-09-010")
@pytest.mark.parametrize(
    "example", ["propose_embargo", "relay_embargo_proposal"]
)
def test_an_embargo_invite_names_its_invitee_in_target(example: str) -> None:
    """An embargo Invite's ``target`` is the one actor it is sent to (ADR-0205)."""
    import vultron.wire.as2.vocab.examples.embargo as examples

    invite = getattr(examples, example)()

    assert invite.target is not None
    assert invite.to == [invite.target]
    assert (
        find_matching_semantics(invite)
        == MessageSemantics.INVITE_TO_EMBARGO_ON_CASE
    )


@pytest.mark.spec("VAM-05-005")
def test_an_embargo_invite_without_a_target_is_not_an_embargo_invite() -> None:
    """The old form, the invitee only in ``to``, matches no embargo pattern.

    Pre-1.0 the form is replaced outright (ADR-0205): a receiver reads the
    invitee from ``target``, so an Invite without one is not recognized.
    """
    import vultron.wire.as2.vocab.examples.embargo as examples

    invite = examples.propose_embargo().model_copy(update={"target": None})
    accept = examples.accept_embargo()
    accepted = accept.object_
    assert isinstance(accepted, as_Activity)
    old_accept = accept.model_copy(
        update={"object_": accepted.model_copy(update={"target": None})}
    )

    assert (
        find_matching_semantics(invite)
        != MessageSemantics.INVITE_TO_EMBARGO_ON_CASE
    )
    assert (
        find_matching_semantics(old_accept)
        != MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE
    )


@pytest.mark.spec("VAM-05-005")
def test_an_actor_target_held_as_a_generic_object_routes_as_an_actor() -> None:
    """A nested slot of a plain activity holds its object as ``as_Object``.

    An Accept carries the Invite it answers as a plain ``Invite``, whose
    ``target`` is then a generic object of an actor ``type``; it still
    routes as an actor, as a typed reference does (MV-10-011, ADR-0205).
    """
    import vultron.wire.as2.vocab.examples.embargo as examples
    from vultron.wire.as2.extractor._instances import (
        InviteToEmbargoOnCasePattern,
    )
    from vultron.wire.as2.vocab.base.objects.base import as_Object

    invite = examples.relay_embargo_proposal()
    generic = as_Object.model_construct(
        id_=str(invite.target), type_="Organization"
    )
    assert InviteToEmbargoOnCasePattern.match(
        invite.model_copy(update={"target": generic})
    )
    # A core class name is not an AS2 type, so a received one names no
    # actor (VM-06-013); nor does a non-actor type or an unknown one.
    for type_ in ("CoreActor", "VultronPerson", "Note", "NoSuchType"):
        not_an_actor = as_Object.model_construct(
            id_=str(invite.target), type_=type_
        )
        assert not InviteToEmbargoOnCasePattern.match(
            invite.model_copy(update={"target": not_an_actor})
        ), type_


@pytest.mark.spec("VM-06-013")
@pytest.mark.parametrize("type_", ["CoreActor", "VultronPerson"])
def test_a_received_core_class_name_in_target_routes_as_no_actor(
    type_: str,
) -> None:
    """A received ``target`` typed with a core class name is not an actor.

    ``CoreActor`` and ``VultronPerson`` name core classes, not AS2 types, so
    the parse keeps the target a generic object and the wire-only matcher
    finds no actor in it: the embargo Invite does not route (VM-06-013).
    The same body with an AS2 actor type routes.
    """
    import vultron.wire.as2.vocab.examples.embargo as examples

    invite = examples.relay_embargo_proposal()
    body = invite.model_dump(by_alias=True, mode="json", exclude_none=True)
    invitee = body["target"]

    def routed(target_type: str) -> MessageSemantics:
        received = {**body, "target": {"id": invitee, "type": target_type}}
        return find_matching_semantics(parse_activity(received))

    assert routed("Organization") == MessageSemantics.INVITE_TO_EMBARGO_ON_CASE
    assert routed(type_) == MessageSemantics.UNKNOWN
