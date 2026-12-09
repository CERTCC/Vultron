"""Base domain event types for the Vultron Protocol.

Defines the core vocabulary of semantic intents (MessageSemantics) and the
VultronEvent base class that all per-semantic inbound domain event types
inherit from.
"""

import json
from enum import StrEnum, auto
from typing import Any, ClassVar, Self

from pydantic import BaseModel, Field, field_validator, model_validator

from vultron.core.models.activity import VultronActivity
from vultron.core.models.base import (
    CoreObject,
    NonEmptyString,
    ValidatedAssignmentMixin,
)
from vultron.core.models.ledger_position import (
    LedgerPosition,
    accepted_entry_hash,
)
from vultron.core.models.received_body import require_json_object_text
from vultron.core.models.verified_proof import VerifiedProof
from vultron.errors import VultronWiringError
from vultron.primitives import NormalisedActorId


class MessageSemantics(StrEnum):
    """Defines high-level semantics for certain activity patterns that may be relevant
    for behavior dispatching."""

    CREATE_REPORT = auto()
    SUBMIT_REPORT = auto()
    VALIDATE_REPORT = auto()
    INVALIDATE_REPORT = auto()
    ACK_REPORT = auto()
    CLOSE_REPORT = auto()

    CREATE_CASE = auto()
    ENGAGE_CASE = auto()
    DEFER_CASE = auto()
    ADD_REPORT_TO_CASE = auto()
    UPDATE_CASE_OWNER = auto()

    OFFER_ACTOR_TO_CASE = auto()
    OFFER_CASE_PARTICIPANT = auto()
    ACCEPT_OFFER_CASE_PARTICIPANT = auto()
    REJECT_OFFER_CASE_PARTICIPANT = auto()
    ACCEPT_ACTOR_RECOMMENDATION = auto()
    REJECT_ACTOR_RECOMMENDATION = auto()
    OFFER_CASE_PARTICIPANT_ROLE = auto()
    ACCEPT_CASE_PARTICIPANT_ROLE = auto()
    REJECT_CASE_PARTICIPANT_ROLE = auto()

    OFFER_CASE_OWNERSHIP_TRANSFER = auto()
    ACCEPT_CASE_OWNERSHIP_TRANSFER = auto()
    REJECT_CASE_OWNERSHIP_TRANSFER = auto()
    UNDO_CASE_OWNERSHIP_TRANSFER = auto()

    INVITE_ACTOR_TO_CASE = auto()
    ACCEPT_INVITE_ACTOR_TO_CASE = auto()
    REJECT_INVITE_ACTOR_TO_CASE = auto()
    INVITE_ACTOR_TO_FULL_CASE = auto()
    ACCEPT_INVITE_ACTOR_TO_FULL_CASE = auto()
    TENTATIVE_REJECT_INVITE_ACTOR_TO_FULL_CASE = auto()
    REJECT_INVITE_ACTOR_TO_FULL_CASE = auto()
    ANNOUNCE_VULNERABILITY_CASE = auto()

    TERMINATE_EMBARGO_ON_CASE = auto()
    ANNOUNCE_EMBARGO_TERMINATION = auto()
    ANNOUNCE_EMBARGO_ACTIVATION = auto()
    INVITE_TO_EMBARGO_ON_CASE = auto()
    ACCEPT_INVITE_TO_EMBARGO_ON_CASE = auto()
    REJECT_INVITE_TO_EMBARGO_ON_CASE = auto()
    UNDO_INVITE_TO_EMBARGO_ON_CASE = auto()
    ACTIVATE_EMBARGO_ON_CASE = auto()
    REJECT_EMBARGO_PROPOSAL_ON_CASE = auto()
    WITHDRAW_FROM_EMBARGO_ON_CASE = auto()
    CREATE_EMBARGO_EVENT = auto()
    CREATE_EMBARGO_CONSENT = auto()
    UPDATE_EMBARGO_CONSENT = auto()

    CLOSE_CASE = auto()

    ADD_CASE_LEDGER_ENTRY_TO_LEDGER = auto()
    REJECT_CASE_LEDGER_ENTRY = auto()
    READ_CASE_LEDGER = auto()

    REMOVE_PARTICIPANT_FROM_CASE = auto()
    REINSTATE_PARTICIPANT_IN_CASE = auto()
    ANNOUNCE_ADMITTED_ACT = auto()
    ADD_CASE_PARTICIPANT_TO_CASE = auto()
    UPDATE_CASE_PARTICIPANT = auto()

    ADD_NOTE_TO_CASE = auto()
    REMOVE_NOTE_FROM_CASE = auto()

    ADD_CASE_STATUS_TO_CASE = auto()

    ADD_VULNERABILITY_ITEM_TO_CASE = auto()
    ADD_CASE_REFERENCE_TO_CASE = auto()
    UPDATE_VULNERABILITY_ITEM = auto()

    OFFER_VULNERABILITY_ITEM_TO_CASE = auto()
    ACCEPT_VULNERABILITY_ITEM_OFFER = auto()
    REJECT_VULNERABILITY_ITEM_OFFER = auto()
    OFFER_CASE_REFERENCE_TO_CASE = auto()
    ACCEPT_CASE_REFERENCE_OFFER = auto()
    REJECT_CASE_REFERENCE_OFFER = auto()
    OFFER_VULNERABILITY_ITEM_UPDATE = auto()
    ACCEPT_VULNERABILITY_ITEM_UPDATE_OFFER = auto()
    REJECT_VULNERABILITY_ITEM_UPDATE_OFFER = auto()

    ADD_PRODUCT_TO_PARTICIPANT = auto()
    ADD_PRODUCT_STATUS_TO_PARTICIPANT = auto()
    UPDATE_PRODUCT = auto()
    OFFER_PRODUCT_TO_PARTICIPANT = auto()
    ACCEPT_PRODUCT_OFFER = auto()
    REJECT_PRODUCT_OFFER = auto()
    OFFER_PRODUCT_UPDATE = auto()
    ACCEPT_PRODUCT_UPDATE_OFFER = auto()
    REJECT_PRODUCT_UPDATE_OFFER = auto()

    ADD_PARTICIPANT_STATUS_TO_PARTICIPANT = auto()

    # reserved for activities that don't fit any of the above semantics, but we want to
    # be able to dispatch on them anyway
    UNKNOWN = auto()
    # object_ URI could not be resolved after rehydration; activity is dead-lettered
    UNKNOWN_UNRESOLVABLE_OBJECT = auto()

    CREATE_CASE_PROPOSAL = auto()
    ACCEPT_CASE_PROPOSAL = auto()
    REJECT_CASE_PROPOSAL = auto()

    CREATE_PROCESSING_FAULT = auto()
    REFUSAL_NOTICE = auto()


class VultronEvent(ValidatedAssignmentMixin, BaseModel):
    """Base domain event produced from an inbound wire-format activity.

    ``VultronEvent`` is the semantic event type used for dispatching within
    core. It is distinct from ``VultronActivity``, which is the domain model
    for the AS2 activity object itself (used for DataLayer storage).

    A ``VultronEvent`` carries full domain objects extracted from the wire-format
    activity, mirroring the richness of an AS2 Activity without importing any
    wire-layer types.  ``object_`` uses a trailing underscore because ``object``
    is a Python built-in; all other field names are natural English identifiers.

    Produced by ``extract_intent()`` in the wire layer before dispatch.
    All fields are plain domain types (strings or ``CoreObject`` subclasses);
    no AS2 wire types are present.

    Concrete per-semantic subclasses set ``semantic_type`` as a ``Literal``
    to enable type-safe handler dispatch and Pydantic discriminated-union
    reconstruction. Subclasses that always carry an activity MUST narrow the
    optional ``activity`` field to required by redeclaring it without a default.

    ID/type string properties are derived from the rich object fields to maintain
    backward compatibility with code that accesses ``event.object_id``, etc.
    """

    semantic_type: MessageSemantics
    activity_id: NonEmptyString
    activity_type: NonEmptyString | None = None
    # The sender id in its canonical spelling, no trailing slash: the wire
    # extractor normalises it, and an unnormalised one is refused here, so
    # core compares it with stored ids exactly (OID-01-006, OID-01-007,
    # OID-01-009). The activity snapshot keeps the sender's own spelling
    # (OID-01-008).
    actor_id: NormalisedActorId

    # Rich domain objects — parallel to AS2 Activity fields.
    # ``object_`` uses a trailing underscore because ``object`` is a Python built-in.
    object_: CoreObject | None = None
    target: CoreObject | None = None
    context: CoreObject | None = None
    origin: CoreObject | None = None

    # Nested fields: activity.object.object, .target, .context
    inner_object: CoreObject | None = None
    inner_target: CoreObject | None = None
    inner_context: CoreObject | None = None

    in_reply_to: NonEmptyString | None = None

    # Optional at the base level; subclasses that always carry an activity
    # MUST narrow this to required by redeclaring without a default.
    activity: VultronActivity | None = None

    # Dispatch-context annotation: the canonical ID of the actor whose inbox
    # is being processed.  Set by the inbox adapter (not extracted from wire
    # format) so that use cases can compare it against activity.to without
    # inspecting AS2 types.  None when dispatched outside the inbox path (CLI,
    # triggers, tests that don't set it).  Canonical like ``actor_id``: the
    # inbox routes take it from the stored actor record, and an unnormalised
    # one is refused here (OID-01-006, #5919).
    receiving_actor_id: NormalisedActorId | None = None

    # The received JSON exactly as the parser sealed it (VM-08-002), carried
    # from the parsed wire activity at the parse edge so core records it in
    # the ledger without reaching for a wire object (CLP-07-011, ADR-0107).
    # A ``str``, so nothing can change it in place; read it through
    # :meth:`received_body`.  ``None`` on an event whose activity carries no
    # evidence of its own delivery: a resend under an id already held, an
    # activity the receiver built itself, or one dispatched outside the inbox
    # path.
    received_evidence: NonEmptyString | None = None

    # The proofs the inbox verified on that body, each with the key it
    # verified against as fetched (SIG-03-004).  Carried from the parsed
    # wire activity like the evidence, so intake records them with it.
    # Empty on an event no inbox verified.
    verified_proofs: list[VerifiedProof] = Field(default_factory=list)

    # The slots this message's meaning requires, each named by the property
    # that reads it.  Each such property reads its value through
    # :meth:`_required`, so an event missing one fails construction with an
    # error naming the slot, and the extractor's refusal takes the message
    # down the unparseable path before dispatch (ARCH-10-001, ADR-0032).
    required_slots: ClassVar[tuple[str, ...]] = ()

    @model_validator(mode="after")
    def _require_slots(self) -> Self:
        """Refuse an event missing a slot its message requires (ARCH-10-001)."""
        for slot in self.required_slots:
            getattr(self, slot)
        return self

    def _required[T](self, slot: str, value: T | None) -> T:
        """*value*, the required *slot*; raise when it is absent or empty.

        Raises:
            ValueError: *value* is ``None`` or ``""``.  Raised inside the
                ``_require_slots`` validator, it fails the event's
                construction with a reason naming the slot.
        """
        if value is None or value == "":
            raise ValueError(
                f"{type(self).__name__} {self.activity_id!r} is missing its"
                f" required {slot} (ARCH-10-001)"
            )
        return value

    @field_validator("received_evidence")
    @classmethod
    def _evidence_is_a_json_object(cls, value: str | None) -> str | None:
        """Refuse evidence that is not the text of a JSON object (ARCH-10-001).

        The parser seals the decoded body of an activity, which is always an
        object, so anything else is not a received body.
        """
        if value is None:
            return value
        return require_json_object_text(value, "received_evidence")

    def received_body(self) -> dict[str, Any]:
        """A fresh copy of the received JSON this event was extracted from.

        Each call decodes a new ``dict``, so what a caller does to it reaches
        neither the evidence nor another caller's copy.

        Raises:
            VultronWiringError: When the event carries no received evidence,
                so there is no received body to record (VM-08-002).
        """
        if self.received_evidence is None:
            raise VultronWiringError(
                f"{type(self).__name__} {self.activity_id!r} carries no"
                " received evidence, so there is no received body to record"
                " (VM-08-002, ADR-0107)"
            )
        body: dict[str, Any] = json.loads(self.received_evidence)
        return body

    @property
    def id_(self) -> str:
        return self.activity_id

    # Derived ID/type properties — backward compatibility for use-case code.

    @property
    def object_id(self) -> str | None:
        return self.object_.id_ if self.object_ is not None else None

    @property
    def object_type(self) -> str | None:
        return self.object_.type_ if self.object_ is not None else None

    @property
    def target_id(self) -> str | None:
        return self.target.id_ if self.target is not None else None

    @property
    def target_type(self) -> str | None:
        return self.target.type_ if self.target is not None else None

    @property
    def context_id(self) -> str | None:
        return self.context.id_ if self.context is not None else None

    @property
    def context_type(self) -> str | None:
        return self.context.type_ if self.context is not None else None

    @property
    def origin_id(self) -> str | None:
        return self.origin.id_ if self.origin is not None else None

    @property
    def origin_type(self) -> str | None:
        return self.origin.type_ if self.origin is not None else None

    @property
    def inner_object_id(self) -> str | None:
        return self.inner_object.id_ if self.inner_object is not None else None

    @property
    def inner_object_type(self) -> str | None:
        return (
            self.inner_object.type_ if self.inner_object is not None else None
        )

    @property
    def inner_target_id(self) -> str | None:
        return self.inner_target.id_ if self.inner_target is not None else None

    @property
    def inner_target_type(self) -> str | None:
        return (
            self.inner_target.type_ if self.inner_target is not None else None
        )

    @property
    def inner_context_id(self) -> str | None:
        return (
            self.inner_context.id_ if self.inner_context is not None else None
        )

    @property
    def inner_context_type(self) -> str | None:
        return (
            self.inner_context.type_
            if self.inner_context is not None
            else None
        )


class LedgerPositionedEvent(VultronEvent):
    """A received case activity that states its sender's ledger position.

    Every activity about a case whose ledger its sender holds carries the
    sender's ledger tail for that case as ``ledgerPosition`` (SYNC-18-001,
    ADR-0156).  The extractor parses it at the parse edge and refuses an
    activity of such a class that carries none or a malformed one, naming the
    activity (SYNC-18-015), so core always receives the position (ADR-0032).

    The event classes that subclass this one are the received semantics in
    SYNC-18-001's scope; a class outside it (SYNC-18-017) is a semantic
    whose sender holds no ledger when it sends (a report, a case proposal, a
    stub-Invite reply), whose object states its own position
    (``Add(CaseLedgerEntry)``, a case copy), or that any receiver may
    send about any activity (``Create(ProcessingFault)``).
    """

    ledger_position: LedgerPosition

    @property
    def last_accepted_hash(self) -> str:
        """The ``entry_hash`` of the last entry the sender states it applied.

        The name the replay nodes read for the position a replay starts
        after, as they read it on a ``Reject(CaseLedgerEntry)``: ``""`` for
        a position at index -1, an empty ledger, so a replay starts from the
        beginning (CLP-08-008, SYNC-18-007).
        """
        return accepted_entry_hash(self.ledger_position)
