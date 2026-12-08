#  Copyright (c) 2023 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  (“Third Party Software”). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University

# !/usr/bin/env python
"""
The `vultron.errors` module provides exceptions for Vultron
"""

from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from typing import NamedTuple

from vultron.primitives import NonEmptyString


class Violation(NamedTuple):
    """One violated rule in a rejection that reports every violation.

    A validation boundary that refuses its input as a unit still owes its
    caller every violation it can recognise (EH-07-001).  This is the unit of
    that report: the rule's human-readable ``message``, the ``dimensions`` the
    rule reads, and whether it is a root cause or a consequence of another
    reported violation (EH-07-002).

    ``derived`` is a property of the *set*, not of the rule on its own, so it
    is assigned by whichever evaluator produced the complete list — see
    :func:`~vultron.core.states.participant_transitions\
    .participant_transition_violations`.
    """

    message: str
    dimensions: tuple[str, ...] = ()
    derived: bool = False

    @property
    def classification(self) -> str:
        """``"derived"`` or ``"root"`` — the EH-07-002 label for this rule."""
        return "derived" if self.derived else "root"


def _render_violations(header: str, violations: Sequence[Violation]) -> str:
    """Return *header* followed by one indented line per violation.

    One rendering serves both contracts: the whole set in ``str()`` (EH-07-004)
    and the whole set in an HTTP ``message`` field (EH-05-005), which is
    ``str()`` of the same exception.
    """
    lines = [f"{header} ({len(violations)} violation(s)):"]
    lines.extend(f"  [{v.classification}] {v.message}" for v in violations)
    return "\n".join(lines)


class VultronError(Exception):
    """Base class for all Vultron exceptions.

    A ``VultronError`` that leaves a behavior tree is our own fault unless it
    is a :class:`VultronRefusalError`: ``BTBridge`` reports any other one as
    an internal error, as it does an exception of any other type (BTND-09-004,
    ADR-0223).  Every subclass declares which side it is on, by inheriting
    :class:`VultronRefusalError` or not, and
    ``test/architecture/test_error_sides.py`` records the choice.
    """


class VultronRefusalError(VultronError):
    """Raised when an inbound message, or the assertion it makes, is refused.

    The sender's fault: what it sent is malformed, names something this
    receiver does not hold, asks for a move the case's state does not allow,
    or comes from a sender without the standing to make it.  It is the only
    error ``BTBridge`` reports as a refusal when it leaves a tree, which a
    received handler answers as ``HandlerDisposition.REFUSED`` and a trigger
    as the client's error (HP-01-003, BTND-09-004, ADR-0223).  Every other
    exception is internal, so a class whose cause can be ours does not
    inherit this one.
    """


class CarriesViolations:
    """Mixin: structured multi-violation carriage for a ``VultronError``.

    EH-07-003 and EH-07-004 require an exception raised for more than one
    violation to keep them as structured data and to render the whole set in
    ``str()``, so no caller parses a joined message.  Subclasses set
    ``self.violations`` in ``__init__``; this mixin owns the rendering.  It
    must precede :class:`VultronError` in the bases so its ``__str__`` wraps
    ``Exception.__str__``.
    """

    violations: tuple[Violation, ...] = ()

    def __str__(self) -> str:
        summary = super().__str__()
        if not self.violations:
            return summary
        return _render_violations(summary, self.violations)


class VultronNotFoundError(VultronRefusalError):
    """Raised when a requested resource cannot be found.

    A refusal: the request named the resource, and this receiver does not
    hold it.  Raise it when the id came from the sender's message or body,
    or from a client's request.  A read of a record this receiver's own
    state says must exist raises :class:`VultronOwnRecordMissingError`
    instead (#6922).
    """

    def __init__(self, resource_type: str, resource_id: str) -> None:
        self.resource_type = resource_type
        self.resource_id = resource_id
        super().__init__(f"{resource_type} '{resource_id}' not found.")


class VultronOwnStateError(VultronError):
    """Raised when this actor's own state is not what its code relies on.

    Internal, not a refusal: the fault is ours, so ``BTBridge`` reports it as
    an internal error and no refusal notice goes to the sender (BTND-09-004,
    ADR-0223).  Raise it when a precondition fails on state this actor wrote
    itself: its stored records, its case, its ledger, a blackboard key an
    earlier node of the same run set, or an entry this act committed.  When
    the precondition is on what the sender sent or named, raise
    :class:`BtNodePreconditionError` (or another refusal) instead (#6922).
    """


class VultronOwnRecordMissingError(VultronOwnStateError):
    """Raised when a record this actor's own state says must exist is missing.

    The internal twin of :class:`VultronNotFoundError`, with the same
    arguments.  Raise it when the id came from this actor's own records or
    run state (an id its case holds, such as an ``actor_participant_index``
    entry or ``active_embargo``; an id its ledger or a stored record names;
    a record this act created) and the read finds nothing, or a record of
    another type.  When the id came from the sender's message or a client's
    request, raise :class:`VultronNotFoundError` instead (#6922).
    """

    def __init__(self, resource_type: str, resource_id: str) -> None:
        self.resource_type = resource_type
        self.resource_id = resource_id
        super().__init__(
            f"{resource_type} '{resource_id}' not found, though this actor's"
            " own state names it."
        )


@contextmanager
def own_record_expected() -> Iterator[None]:
    """Re-raise a :class:`VultronNotFoundError` in the block as our own fault.

    For a caller of a shared lookup that other callers use for a sender's
    reference: here the id comes from this actor's own state, so the miss is
    a :class:`VultronOwnRecordMissingError`, not a refusal (#6922).
    """
    try:
        yield
    except VultronNotFoundError as exc:
        raise VultronOwnRecordMissingError(
            exc.resource_type, exc.resource_id
        ) from exc


class VultronNotACaseParticipantError(VultronRefusalError):
    """Raised when an actor asks to read a case it is no active participant of.

    The case host serves a case's objects only to the case's active
    participants (AKM-05-006, CM-10-004).  The requester is the actor the
    request claims to be: a fetch request carries no proof, so the prototype
    does not authenticate it (HTTP-level request authentication is #509).
    """

    def __init__(self, case_id: str, actor_id: str) -> None:
        self.case_id = case_id
        self.actor_id = actor_id
        super().__init__(
            f"Actor '{actor_id}' is not an active participant of case"
            f" '{case_id}'."
        )


class VultronAlreadyExistsError(VultronError, ValueError):
    """Raised when creating a record whose ``id_`` is already present.

    The counterpart of :exc:`VultronNotFoundError`, and the *only* cause a
    caller of ``DataLayer.create()`` may legitimately swallow: the record it
    wanted stored is already stored.

    Internal, not a refusal (#6922): the store raises it, and the store
    cannot tell whose id collided.  Every caller that expects a duplicate
    catches it by name; one that escapes means this actor's own code meant
    to create a record it already holds.  A caller whose duplicate is the
    sender's fault catches it and raises a refusal that says so.

    This type exists so that "already there" stays separable from "could not be
    projected".  ``crud.create`` previously raised a bare ``ValueError`` for the
    duplicate, and every caller that swallows a duplicate catches it — so any
    *other* ``ValueError`` escaping the same call was silently logged as a
    benign duplicate and never stored.  That is not hypothetical: it is why
    :exc:`VultronValidationError` was kept out of the ``ValueError`` hierarchy,
    and it also swallowed ``Record.from_obj``'s two genuine faults (an object
    with no ``type_``, and a ``type_`` still carrying the ``as_`` prefix).

    ``ValueError`` remains in the base classes so that callers written against
    the older contract keep working; callers that mean *only* "already exists"
    MUST catch this class rather than ``ValueError``.  ARCH-23-006's note
    records why :exc:`VultronValidationError` must be absorbable by Pydantic,
    which is what made the shared base untenable.
    """


class VultronInvalidStateTransitionError(VultronRefusalError):
    """Raised when an operation requests an invalid state machine transition."""

    def __init__(self, message: str, activity_id: str | None = None) -> None:
        self.activity_id = activity_id
        super().__init__(message)


class VultronEntryRefusedError(VultronInvalidStateTransitionError):
    """Raised when a ledger entry does not apply to the case it is applied to.

    The one apply function checks the starting state an entry implies before
    it writes what the entry carries (ADR-0124, CM-23-016).  On a replica a
    refusal means an earlier entry is missing or the replica's case has
    diverged, so the Add that carried the entry is held for gap handling
    (SYNC-14-001) and the entry is never patched over.  On the CASE_MANAGER a
    refused trial apply stops the act before anything is committed.
    """


# Deprecated alias — use VultronInvalidStateTransitionError instead.
VultronConflictError = VultronInvalidStateTransitionError


class VultronValidationError(
    CarriesViolations, VultronRefusalError, ValueError
):
    """Raised when domain validation of a resource or request fails.

    When the boundary recognised more than one violation, pass them as
    ``violations``: they are kept as structured data on the exception and
    ``str()`` renders the whole set (via :class:`CarriesViolations`), so no
    caller has to parse the joined message to recover the individual rules
    (EH-07-003, EH-07-004).  This follows :exc:`DemoFailureError`'s shape, the house
    pattern for accumulate-all-then-fail (DEMOCI-01-003).

    ``ValueError`` is in the base classes for the same reason as
    :exc:`VultronProtocolViolationError` and
    :exc:`VultronReferenceResolutionError`: Pydantic absorbs a ``ValueError``
    raised inside a validator and reports it as a failed branch, where any other
    exception escapes the whole ``model_validate()`` call.  ARCH-23-006 requires
    this: under ADR-0099 core classes sit *inside* wire unions, so a core-side
    guard firing while Pydantic resolves a union must fail that branch rather
    than abort the operation.  The rule's note names this as the defect to fix
    before the rule is inverted, and inverting it is what ADR-0099 does.

    This class deliberately did *not* inherit ``ValueError`` until
    :exc:`VultronAlreadyExistsError` existed, because ``crud.create`` signalled
    a duplicate row with a bare ``ValueError`` that callers swallow — so sharing
    the base made a projection failure indistinguishable from "already stored".
    Separability now comes from the two distinct types, not from this class
    avoiding ``ValueError``; see
    ``test_normalization_failure_is_distinguishable_from_duplicate_row``.
    """

    def __init__(
        self,
        message: str,
        activity_id: str | None = None,
        violations: Iterable[Violation] | None = None,
    ) -> None:
        self.activity_id = activity_id
        self.violations = tuple(violations or ())
        super().__init__(message)


class VultronNotAnEmbargoError(VultronValidationError):
    """Raised when an embargo id resolves to a record that is not an ``EmbargoEvent``.

    The type-mismatch half of the fail-closed embargo read (EMB-18-003); the
    missing half is :exc:`VultronNotFoundError`.  It carries ``embargo_id`` so
    a caller can tell *which* embargo was unreadable — for example the one a
    revision replaces, as opposed to the one it activates — without parsing
    the message.
    """

    def __init__(self, embargo_id: str, record_type: str) -> None:
        self.embargo_id = embargo_id
        self.record_type = record_type
        super().__init__(
            f"Embargo '{embargo_id}' is not an EmbargoEvent (got {record_type})."
        )


class VultronProofVerificationError(VultronRefusalError):
    """Raised when a document's ``proof`` is missing or does not verify.

    The error category for a sender-authentication failure (EH-03-005).  The
    receiver cannot tell who wrote the document, so it refuses it
    (SIG-03-002).  ``translate_domain_errors`` maps it to 422 with
    ``ProofVerificationError`` as the error name, the answer the inbox gives
    to a delivery whose proof fails (SIG-03-002).  The proof is part of the
    content, not an HTTP credential, so 401 (which asks for a
    ``WWW-Authenticate`` challenge) does not fit.  403 does not arise at the
    inbox either: a verified sender's entitlement is decided in core and
    answered with a ``Reject`` (HP-01-006, HP-01-007).  The distinct name
    keeps a failed proof apart from a field error
    (:exc:`VultronValidationError`) for senders and in logs.  The
    authorization half of EH-03-005 is :exc:`VultronNotACaseParticipantError`.

    This class deliberately does not inherit ``ValueError``.  A forged body is
    not malformed input that a validator may absorb as one failed union branch.
    It also carries no ``activity_id``: an unverified document's id is the
    forger's claim.

    The signing module raises the wire subclass
    :exc:`~vultron.wire.as2.errors.VultronProofInvalidError`.  Its other two
    errors are outside this category, and ``translate_domain_errors`` maps
    neither.  The inbox's verification stage answers a malformed published
    key (``VultronMultikeyError``) as a key that cannot be read, raising
    :exc:`VultronVerificationKeyError`, and a body it cannot read as one
    JSON object (``VultronUnsignableJsonError``) 400 for a syntax fault and
    422 for refused but well-formed JSON.
    """


class VultronVerificationKeyError(VultronProofVerificationError):
    """Raised when the key a proof names cannot be read from its author.

    A receiver takes the key that verifies a proof only from the author's
    actor profile, as fetched from the author (SIG-02-001, SIG-02-003).
    When the fetch fails or the fetched profile does not list the key the
    proof's ``verificationMethod`` names, the
    receiver cannot tell who wrote the document and refuses it
    (SIG-03-002), so this is a proof-verification failure, answered as one.
    """


class VultronActorProfileFetchError(VultronError):
    """Raised when an actor's profile cannot be fetched or read.

    The fetch failed, or the answer is not that actor's profile: a body
    that does not parse as one of the concrete actor types, or one for
    another actor.  The message says which.
    """


class VultronCanonicalEntryError(VultronRefusalError):
    """Raised when a case-ledger entry violates canonical entry criteria."""


class VultronUnverifiedLedgerEntryError(VultronError):
    """Raised when the CASE_MANAGER is about to send an entry it cannot verify.

    The entry states no ``entry_hash``, or its content does not reproduce the
    one it states.  It is held back, and no later entry of the same send goes
    out (SYNC-03-009).  The message names the case, the entry, its
    ``log_index`` and the recipients, so the one ERROR line that reports it
    carries everything SYNC-03-009 asks for.
    """

    def __init__(
        self,
        *,
        case_id: str,
        entry_id: str,
        log_index: int,
        recipients: list[str],
    ) -> None:
        self.case_id = case_id
        self.entry_id = entry_id
        self.log_index = log_index
        self.recipients = list(recipients)
        super().__init__(
            f"held back ledger entry '{entry_id}' (case '{case_id}',"
            f" log_index={log_index}) from {self.recipients}: it states no"
            " entry_hash or its content does not reproduce it, so no later"
            " entry of this send goes out (SYNC-03-009)"
        )


class VultronApiHandlerNotFoundError(VultronRefusalError, KeyError):
    """Raised when no handler is found for a given activity type."""


class VultronOutboxToFieldMissingError(VultronError):
    """Raised when an outbound activity lacks a non-empty ``to:`` field.

    All Vultron protocol exchanges are direct messages.  Every outbound
    activity MUST address at least one recipient via ``to:``.
    See specs/outbox.yaml OX-08-001, OX-08-002, OX-08-003.
    """

    def __init__(
        self,
        message: str,
        activity_id: str | None = None,
        activity_type: str | None = None,
    ) -> None:
        self.activity_id = activity_id
        self.activity_type = activity_type
        super().__init__(message)


class VultronOutboundAddressingError(VultronError):
    """Raised when an outbound activity is not addressed to one actor alone.

    Every message is point to point, with the CASE_MANAGER as the hub: an
    outbound activity names one actor in ``to`` and nothing in ``cc``,
    ``bto``, ``bcc`` or ``audience`` (ADR-0232, OX-08-005, OX-08-006).  A
    message to several actors is several activities.  Raised where the
    outbound body is sealed, before it can be queued; it is a defect of the
    sender, never repaired.
    """

    def __init__(self, message: str, activity_id: str | None = None) -> None:
        self.activity_id = activity_id
        super().__init__(message)


class VultronOutboxObjectIntegrityError(VultronError):
    """Raised when an outbound activity's object_ is a bare string URI or
    Link reference instead of the required inline domain object.

    This codebase carries the ``object`` of every outbound activity as a fully
    inline typed object so that recipients can determine the semantic type
    without dereferencing it, which this codebase does only in a few cases
    (AKM-05-007).  The
    protocol allows the object inline or by reference (AKM-03-001, MV-09-001);
    inlining is this codebase's rule (AKM-03-003), enforced at delivery
    (AKM-03-002, MV-09-002).
    """

    def __init__(
        self,
        message: str,
        activity_id: str | None = None,
        activity_type: str | None = None,
    ) -> None:
        self.activity_id = activity_id
        self.activity_type = activity_type
        super().__init__(message)


class VultronProtocolViolationError(
    CarriesViolations, VultronRefusalError, ValueError
):
    """Raised when an inbound protocol message violates a mandatory requirement.

    The inbound mirror of :exc:`VultronOutboxObjectIntegrityError`.  While
    that class catches outbound integrity failures (sending a bare URI when an
    inline object is required), this class catches inbound structural
    violations — messages received that break a MUST-level spec requirement.

    First use: CBT-05-008 — bootstrap ``Create(VulnerabilityCase)`` carrying a
    participant as a bare URI string rather than a fully inline typed object.
    Receivers MUST raise this error and reject the bootstrap rather than
    silently synthesising participant state from domain knowledge.

    ``ValueError`` is included in the base classes so that Pydantic absorbs
    this error when it is raised from a ``model_validator`` or
    ``field_validator`` and wraps it in a ``ValidationError`` rather than
    letting it escape the ``model_validate()`` call.  Callers that need to
    distinguish a protocol violation from an ordinary validation failure can
    inspect ``ValidationError.errors()[0]['ctx']['error']``.

    A boundary that recognised more than one violation passes them as
    ``violations`` (EH-07-003) — first use: ``CoreObject``'s computed-field
    contradiction check (ARCH-23-005), which names every contradicted field.
    """

    def __init__(
        self,
        message: str,
        violations: Iterable[Violation] | None = None,
    ) -> None:
        self.violations = tuple(violations or ())
        super().__init__(message)


class VultronReusedActivityIdError(VultronProtocolViolationError):
    """Raised when a delivery reuses a held activity id with a different body.

    An activity id names one activity (ID-01-001), so a second body under an
    id the receiver already holds is not a redelivery: it is refused at
    ingress and neither body is routed (IE-10-002, IE-10-003).  The
    comparison is an exact match of the sealed received texts (VM-08-002).

    The message names the reused id, which becomes the inbox outcome's
    ``failure_reason``; the sending actor is kept on :attr:`actor_id` for the
    WARNING the ingress adapter logs.

    Args:
        activity_id: The id the delivery reuses.
        actor_id: The sending actor the delivery names, if any.
    """

    def __init__(self, activity_id: str, actor_id: str | None) -> None:
        self.activity_id = activity_id
        self.actor_id = actor_id
        super().__init__(
            f"activity id '{activity_id}' is reused with a different body"
            " than the one held for it, so the delivery is refused"
            " (IE-10-002)"
        )


class VultronEmbeddedActMisattributedError(VultronProtocolViolationError):
    """Raised when a delivery embeds an act under an id held as another's act.

    An activity id names one act (ID-01-001), so an embedded act whose id the
    receiver holds as an act of a different actor is not that act: it is
    refused at ingress, before routing, as a reused id is (IE-10-006, the
    sibling of IE-10-002).  Only the two actors are compared, never content.

    Args:
        activity_id: The delivery's own id.
        act_id: The embedded act's id.
        carried_actor: The actor the embedded act names.
        held_actor: The actor of the act the receiver holds under *act_id*.
    """

    def __init__(
        self,
        activity_id: str,
        act_id: str,
        carried_actor: str,
        held_actor: str,
    ) -> None:
        self.activity_id = activity_id
        self.act_id = act_id
        self.carried_actor = carried_actor
        self.held_actor = held_actor
        super().__init__(
            f"activity '{activity_id}' embeds act '{act_id}' as an act of"
            f" '{carried_actor}', but the act held under that id is"
            f" '{held_actor}'s, so the delivery is refused (IE-10-006)"
        )


class VultronReferenceResolutionError(VultronRefusalError, ValueError):
    """Raised when an IRI reference in an object-only slot cannot be materialised.

    VM-06-007 makes ``rehydrate()`` the sole owner of ID-to-object
    materialisation and requires it to *refuse* rather than fabricate a
    placeholder.  This is that refusal.  It fires for two distinct causes, both
    of which mean the slot cannot legally be filled:

    * the reference resolved to nothing in the data layer, or
    * it resolved to something that is not an AS2 object, so it cannot go into a
      wire slot.

    ``ValueError`` is included in the base classes for the same reason as
    :exc:`VultronProtocolViolationError`: so Pydantic absorbs the error and
    wraps it in a ``ValidationError`` if it is ever raised inside a validator,
    rather than escaping the whole ``model_validate()`` call.  ARCH-23-006's
    note records what goes wrong when a core-side guard is *not* absorbable that
    way.
    """


class CvdStateModelError(VultronError):
    """Base class for errors in the CVD state model."""


class CVDmodelError(CvdStateModelError):
    pass


class ScoringError(CvdStateModelError):
    pass


class ValidationError(CvdStateModelError):
    pass


class PatternValidationError(ValidationError):
    pass


class StateValidationError(ValidationError):
    pass


class HistoryValidationError(ValidationError):
    pass


class TransitionValidationError(ValidationError):
    pass


class VultronActivityConstructionError(VultronError):
    """Raised when a factory function cannot construct the requested activity.

    Wraps a Pydantic ``ValidationError`` as ``__cause__`` so that callers
    can inspect the original validation details if needed.  Factory
    functions MUST catch ``pydantic.ValidationError`` and re-raise as this
    exception to keep internal activity class names out of public error
    messages.  See ``specs/activity-factories.yaml`` AF-04-001, AF-04-002.

    Internal: the arguments are this actor's, so a failure is its misuse.
    When the value that will not build is a received activity's body that
    the new activity embeds, raise :class:`VultronUnembeddableActivityError`
    instead (#6922).
    """


class VultronUnembeddableActivityError(VultronRefusalError):
    """Raised when a received activity's body cannot be embedded as sent.

    A refusal: the body is the sender's, and it does not rebuild as the
    inline activity an outbound one carries (the refusal notice embeds the
    refused activity, CLP-05-001).  Raise it only for that body; a failure
    of this actor's own arguments to the same factory is a
    :class:`VultronActivityConstructionError` (#6922).
    """


class RegistryOrderError(VultronError):
    """Raised when ``SEMANTIC_REGISTRY`` contains a less-specific pattern
    that precedes a more-specific one in the same ``activity_`` group.

    Raised at import time by ``_validate_registry_order()`` in
    ``vultron.semantic_registry`` so that ordering violations fail fast and
    are impossible to miss.  See ``specs/semantic-extraction.yaml`` SE-03-002
    and ``vultron/wire/as2/AGENTS.md``.
    """


class TriggerRegistryError(VultronError):
    """Raised when the trigger registry cannot be assembled consistently.

    Raised at import time by ``vultron.trigger_registry`` when two rows share
    a verb, when a row's ``request_model`` binds a result type other than the
    row's ``result_type``, or when a request model is shared by rows that
    disagree on the use case or result type — a table that cannot resolve a
    request to one use case (ADR-0110, TRIG-12-004).  Fails fast so a bad row
    is impossible to miss, as ``RegistryOrderError`` does for the received side.
    """


class BtNodePreconditionError(VultronRefusalError):
    """Raised by a BT node helper when a required precondition is unmet.

    BT node helper methods (private methods called from ``update()``) MUST
    raise this exception instead of returning ``None`` when a precondition
    fails.  ``update()`` is the single ``try/except`` handler that converts
    the exception to ``Status.FAILURE`` and sets ``self.feedback_message``.
    See ADR-0032 and ``notes/bt-integration.md`` BT-HELPER-01.

    A refusal: raise it when the unmet precondition is on what the sender
    sent or named.  When it is on this actor's own state, raise
    :class:`VultronOwnStateError` instead, which leaves the tree as an
    internal error (#6922).
    """


class VultronProjectionError(VultronError):
    """Raised when an actor's replica of a case cannot be projected.

    The replica holds the case but not all a projection needs: an object
    the case names by id, or the ledger entry at the case's position, whose
    commit time dates the document (ADR-0219, CSAF-06-007).  A later sync
    may supply it, so it is not the case's absence.
    """


class VultronWiringError(VultronError):
    """Raised when a node is missing a DataLayer or port it requires.

    That is a deployment or composition fault, never the sender's doing, so
    it is not a :class:`VultronRefusalError`: ``BTBridge`` flags it as
    ``internal_error``, and a received handler raises rather than reporting
    the message as ``REFUSED`` (#2255, ADR-0095).
    """


class VultronConfigScopeLostError(VultronWiringError):
    """Raised when ``get_config()`` runs outside the app scope it needs.

    An app holding its own config runs in the process, and the caller is in
    no app's scope, so the process-wide config is not its node's (ADR-0206).
    A background boundary that logs one actor's failure and goes on re-raises
    this one: a lost scope is every actor's failure.  Any other
    ``VultronWiringError`` stays one actor's failure there, as before.
    """


class VultronConfigError(VultronError):
    """Raised when the node's configuration cannot be used as given.

    A configuration fault is the operator's to fix before the node starts or
    before the feature that needs the setting runs; it is never a protocol
    outcome.  A subclass's message names the setting and its source, never a
    secret setting's value (VSD-01-005).
    """


class VultronSecretInConfigFileError(VultronConfigError, ValueError):
    """Raised when a configuration file names a secret setting.

    A secret, such as the VINCE API credential, is read only from the
    environment the node runs in, because configuration files live in the
    repository and a secret written there has a path into a commit
    (VSD-01-004, SHD-02-003).  The file is refused at load whatever value the
    key holds, and the message names the file and the key, never the value.
    """


class ShadowConnectorError(VultronConfigError):
    """Raised when the case shadow tool's outside-system connector cannot serve it.

    The connector the outside-system source reads through, the one the
    ``shadow.connector`` setting names or ``vince`` when it is unset, is not
    installed, or its plugin implements no
    :class:`~vultron.core.ports.case_reader.CaseReader`.  The page shows the
    reason when the analyst chooses that source, rather than read cases
    through some other reader than the one chosen.

    Attributes:
        connector: The connector's entry-point name.
    """

    def __init__(self, connector: str, reason: str) -> None:
        self.connector = connector
        super().__init__(
            f"The case shadow tool cannot read cases through connector"
            f" {connector!r}: {reason}"
        )


class VultronMissingCredentialError(VultronConfigError):
    """Raised when a feature needs a credential the environment does not hold.

    The VINCE connector raises it before it reads a case, so a node with no
    credential refuses the read rather than sending an unauthenticated
    request (VSD-01-004, SHD-02-003).  The message names the environment
    variable to set.
    """


class VultronIdSourceInstalledError(VultronWiringError):
    """Raised when an id source is installed while another install is active.

    The scoped install (``install_id_source``) does not nest: two reproducible
    runs in one block would draw from one stream of ids and take each other's
    ids without anyone seeing it (ADR-0185).  A composition fault, never a
    protocol outcome.
    """


class VultronActClockInstalledError(VultronWiringError):
    """Raised when an act clock is installed while another install is active.

    The scoped install of the act clock does not nest: two recorded runs in
    one block would read one clock and move each other's times (ADR-0176).
    A composition fault, never a protocol outcome.
    """


class VultronReadOnlyViewError(VultronError, AttributeError):
    """Raised on an attempt to change a read-only view of a received activity.

    A received activity's view is parsed fresh from the archived body on
    every load (ADR-0149), so a change to it could only ever reach that one
    copy, and would read as a change to what arrived.  Core changes its own
    records instead.  An ``AttributeError``, as assignment to any frozen
    object raises.
    """


class VultronUnhostedActorError(VultronWiringError):
    """Raised when execution is scoped to an actor this container does not host.

    A store can be opened only for an actor under the authority of the store
    in hand: ``clone_for_actor`` on another authority's actor would mint an
    empty local store in its name.  No sanctioned path executes a tree, or
    enqueues an activity, as an actor the running container does not host
    (BT-05-005, CM-24-011, CLP-10-014, ADR-0109), so reaching one is a
    composition fault, not a protocol outcome.
    """


class VultronMissingActInstantError(VultronWiringError):
    """Raised when time is wanted below an act's edge and no act supplied it.

    An act reads the clock once, at its entry point, and its tree runs carry
    that instant as ``/at``; a node that needs the time reads it there, never
    the clock (ADR-0176).  A run with no instant was started outside an act,
    so it is a composition fault, not a protocol outcome, and it is never
    answered by reading the clock instead (ARCH-10-001).
    """


class VultronConflictingActInstantError(VultronWiringError):
    """Raised when a nested tree run is handed an instant of its own.

    Only an act's outermost run takes the act's instant; a nested run
    inherits it, so one act decides and records against one instant
    (ADR-0176).  A second instant inside a run means something below the
    act's edge read a clock.
    """


class VultronStaleStoreError(VultronError):
    """Raised when a persisted store predates a change to its stored shape.

    Stored data carries no backwards compatibility and no migration: a store
    written before a shape change is refused when it is opened, with a message
    saying it must be reset, rather than run without the guarantee the new
    shape provides (``notes/datalayer-design.md`` § "Changing a Table's Shape").
    """


class VultronBTInternalError(VultronError):
    """Raised when a received-side or trigger-side BT failed on an internal error.

    ``BTBridge`` catches any exception but a :class:`VultronRefusalError`
    escaping a node and reports it as ``FAILURE`` with
    ``internal_error=True``.  That is a
    programming error, not a protocol outcome, so a handler MUST NOT report it
    as ``HandlerDisposition.REFUSED`` (ADR-0095): it re-raises it as this
    exception so the inbox pipeline records it as a raised dispatch, traceback
    and all, and it stays distinguishable from a refusal.  A trigger raises it
    for the same reason, so a server-side fault is never translated into the
    client's 422.
    """


class VultronLedgerCommitRefusedError(VultronError):
    """Raised when the case ledger refuses an entry this actor commits.

    A node that composes the commit subtree (``ComposesLedgerCommit``), and
    ``commit_emitted_activity`` for its nested commit, raise it when the
    commit ends in a plain ``FAILURE``: a guard in it refused the entry, for
    example a gapped local prefix (SYNC-10-001), and nothing was committed.

    Not a :class:`VultronRefusalError`: the ledger is the committing actor's
    own, so a refusal no node expects is that actor's fault.  It leaves a
    tree as internal, and the act runs again on a redelivery, where a
    refusal would be final (ADR-0214).  A node that expects the ledger's
    refusal catches this class by name (BTND-09-004).
    """


class DemoScenarioRegistryError(VultronError):
    """Raised when a demo scenario's self-registration is invalid.

    Raised at import time by the ``@scenario`` decorator in
    ``vultron.demo.scenario.registry`` — a malformed spec, a story that names
    no path (DEMOCI-11-019), a name already registered with a different spec,
    or a declared name that contradicts the module it was declared in — and by
    ``discover_scenarios()`` when a discovered ``*_demo`` module registered
    nothing at all, or when the declared paths do not merge into one tree in
    which every registered scenario is exactly one ending (DEMOCI-11-023).

    Fails fast for the same reason :class:`RegistryOrderError` does: every
    committed scenario artifact is generated from this registry, so a registry
    that is quietly wrong yields tables and a CI matrix that look complete and
    are not.  See ``specs/demo-ci.yaml`` DEMOCI-11 and ADR-0098.
    """


class DemoActorRoleError(VultronError):
    """Raised when a scenario's ``ActorRole`` declaration is invalid.

    Raised at import time by :class:`~vultron.demo.helpers.actor_roles.ActorRole`
    and :func:`~vultron.demo.helpers.actor_roles.role_map` — a malformed role
    name, a missing help string, id metadata on a role that declares no ``--*-id``
    option, or two roles in one scenario sharing a name or a container env var.

    Fails fast for the same reason :class:`DemoScenarioRegistryError` does: the
    role list is what generates a scenario's CLI options *and* what its
    ``main()`` signature is ratcheted against (DEMOCI-11-011), so a role list
    that is quietly wrong yields a sub-command whose options look complete and
    point at the wrong container.
    """


class DemoCaseActorUnconfiguredError(VultronError):
    """Raised when a demo helper needs the CaseActor identity and none is set.

    Raised by :func:`~vultron.demo.utils.configured_case_actor_id` when
    ``ActorConfig.case_actor_service_url`` is unset.  The CaseActor identity
    comes from configuration only (CP-08-001, CP-08-009): a demo that guessed
    it from its own ``server.base_url`` would name a CaseActor that no
    container hosts in a multi-container topology, and the CaseProposal
    round-trip would never start.  The message names
    ``VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL``, the variable that fixes it.
    """


class DemoRecordingError(VultronError):
    """Raised when a demo scenario cannot be recorded for the demo UI.

    Raised by :mod:`vultron.demo.recordings` when:

    - the Docker compose file lacks the container layout a scenario's roles
      name, or sets a malformed case-roles value;
    - a scenario addresses a host that no role's container slot serves;
    - a run ends without capturing every ledger its dump names, or the dump
      holds no CaseActor (canonical) ledger;
    - a dumped ledger line is not an entry with a ``logIndex``;
    - a replica holds an entry that differs from, or is absent from, the
      canonical ledger at the same ``logIndex``;
    - a run ends without reporting every step of its declared path, or its
      step marks are missing or malformed.

    A scenario that itself fails raises :class:`DemoFailureError` instead.
    """


class DemoScenarioStepError(VultronError):
    """Raised when a scenario reports a step its declared path does not hold.

    Raised by :meth:`~vultron.demo.helpers.harness.ScenarioHarness.reach_step`
    when the reported ``(branch point, choice)`` is not the next step of the
    scenario's declared path — the choices of its assembled story
    (DEMOCI-11-019) — or when a step after the first is reached before the
    harness follows a case ledger.  Either way the code and the declaration
    disagree about where the scenario is on the tree, so the step mark the
    shared-prefix check reads would be wrong (DEMOCI-11-014, DEMOCI-11-019,
    DEMOCI-11-017).
    """


class DemoStoryError(VultronError):
    """Raised when a demo scenario's assembled story is malformed.

    Raised by :mod:`vultron.demo.helpers.story` when a story is empty or holds
    an item that is neither a fragment nor a ``choose(...)``, when a choice
    names an actor the scenario's cast does not seat, or when a fragment reads
    an artifact the story has not produced yet — the case before it is opened,
    say.

    Fails fast for the same reason :class:`DemoScenarioRegistryError` does: the
    story is what the registry reads the scenario's path off (DEMOCI-11-019),
    so a story that is quietly wrong puts the scenario at the wrong place on
    the tree and the generated index follows it there.
    """


class DemoFailureError(VultronError):
    """Raised when a demo scenario completes with one or more step failures.

    Accumulates all failures from ``demo_step`` and ``demo_check`` context
    managers in ``vultron.demo.utils``.  Raised by ``assert_demo_success()``
    at the end of a scenario run, and by
    ``vultron.demo.helpers.runner.run_exchange_demos`` once every selected
    exchange demo has run, so that ``docker compose --exit-code-from`` and the
    ``vultron-demo`` CLI can detect failure.  See ``specs/demo-ci.yaml`` DEMOCI-01-001,
    DEMOCI-01-005.
    """

    def __init__(self, message: str, failures: list[str]) -> None:
        super().__init__(message)
        self.failures = failures

    def __str__(self) -> str:
        lines = [f"{len(self.failures)} demo failure(s):"]
        lines.extend(f"  {f}" for f in self.failures)
        return "\n".join(lines)


class LedgerReadError(VultronError):
    """Raised when a case-ledger file handed to the measure layer cannot be read.

    Raised by :func:`vultron.measure.ledger.read_ledger_file` for a file that is
    missing, unreadable or not UTF-8 text.  A malformed *row* is never this
    error: the reader degrades it to one unusable row and reads the rest
    (CEH-02-008).
    """


class CaseLedgerFileError(CarriesViolations, VultronError):
    """Raised when a case reader cannot read a case from a case-ledger file.

    Raised by the case shadow tool's Vultron case reader
    (:mod:`vultron.shadow.readers.vultron_ledger`) for a file that is missing,
    unreadable, empty, or holds a row that is not a valid ledger entry.
    Unlike the measure layer, which degrades a malformed row (CEH-02-008),
    the reader refuses the whole file, so it never returns a partial ledger.

    Attributes:
        path: The ledger file the reader was asked for, as it was named.
        violations: Every reason the file was refused, each naming its row
            where it has one (EH-07-001, EH-07-003).
    """

    def __init__(self, path: str, problems: Iterable[str]) -> None:
        self.path = path
        self.violations = tuple(Violation(problem) for problem in problems)
        super().__init__(f"Cannot read a case from {path}")


class VultronNodeCaseReadError(CarriesViolations, VultronError):
    """Raised when the live Vultron case reader cannot read a case.

    Raised by the case shadow tool's live Vultron case reader
    (:mod:`vultron.shadow.readers.vultron_node`) when the node cannot be
    reached, does not serve the demo case-ledger endpoint (it serves it only
    in prototype run mode), holds no such case, or sends a row that is not a
    valid ledger entry.  The reading is refused whole, so the reader never
    returns a partial ledger (SHD-04-002, SHD-04-004).

    Attributes:
        node_url: The node's API root the reader was configured with.
        case_id: The case the reader was asked for, as it was named.
        violations: Every reason the case could not be read, each naming its
            row where it has one (EH-07-001, EH-07-003).
    """

    def __init__(
        self, node_url: str, case_id: str, problems: Iterable[str]
    ) -> None:
        self.node_url = node_url
        self.case_id = case_id
        self.violations = tuple(Violation(problem) for problem in problems)
        super().__init__(
            f"Cannot read case {case_id} from the Vultron node at {node_url}"
        )


class VinceCaseRecordsError(CarriesViolations, VultronError):
    """Raised when the VINCE translation cannot read a case at all.

    Raised by :mod:`vultron.adapters.connectors.vince` when the records of a
    VINCE case hold no case record, or one without the ``vuid``, ``pk`` or
    ``created`` time every crosswalk row needs.  Any other record the
    translation cannot read is returned as an untranslated fact instead
    (CRD-01-005).  No violation quotes a VINCE value, so the error is safe to
    log (VSD-01-003).

    Attributes:
        vuid: The case's VINCE id, when the records name one.
        violations: Every reason the case could not be read (EH-07-001).
    """

    def __init__(
        self, vuid: NonEmptyString | None, problems: Iterable[str]
    ) -> None:
        self.vuid = vuid
        self.violations = tuple(Violation(problem) for problem in problems)
        named = f"VINCE case {vuid}" if vuid else "a VINCE case"
        super().__init__(f"Cannot translate {named}")


class VinceReadError(VultronError):
    """Raised when the VINCE case reader cannot fetch a case from VINCE.

    Raised by :class:`~vultron.adapters.connectors.vince.reader.\
VinceCaseReader` when a read of the VINCE API fails.  The reader makes one
    attempt per read and never retries, so a failure reaches the analyst at
    once rather than after an unbounded wait.  A subclass names the cause an
    operator acts on.  The message names the case, the read and the HTTP
    status, never a response body or the credential (VSD-01-003,
    VSD-01-005).

    Attributes:
        vuid: The VINCE id of the case being read.
        read: The read that failed, as its path below ``case/<vuid>/``
            (``case`` for the case itself).
        status: The HTTP status VINCE answered with, or ``None`` when no
            answer came.
    """

    def __init__(
        self, vuid: str, read: str, reason: str, status: int | None = None
    ) -> None:
        self.vuid = vuid
        self.read = read
        self.status = status
        answered = f" (HTTP {status})" if status is not None else ""
        super().__init__(
            f"Cannot read VINCE case {vuid}: the {read!r} read {reason}"
            f"{answered}"
        )


class VinceCaseNotFoundError(VinceReadError):
    """Raised when VINCE holds no case by the id the reader was given, or
    does not show it to the credential's account (HTTP 404 on the case)."""


class VinceAuthError(VinceReadError):
    """Raised when VINCE refuses the API credential (HTTP 401 or 403).

    The operator replaces ``VULTRON_VINCE__API_TOKEN`` or asks for the
    account's access; repeating the read changes nothing.
    """


class VinceRateLimitedError(VinceReadError):
    """Raised when VINCE answers a read with HTTP 429 (too many requests).

    The reader does not wait and retry: the analyst asks again later.

    Attributes:
        retry_after: The seconds VINCE asked the client to wait, from its
            ``Retry-After`` header, or ``None`` when it named no number of
            seconds (no header, an HTTP-date, or a value that is not a
            whole number in ASCII digits).
    """

    def __init__(
        self,
        vuid: str,
        read: str,
        reason: str,
        status: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        self.retry_after = retry_after
        super().__init__(vuid, read, reason, status)


class VinceUnavailableError(VinceReadError):
    """Raised when VINCE cannot be reached, times out, or answers a read
    with a server error (HTTP 5xx)."""


class CaseHistoryInputError(VultronError):
    """Raised when the case event history command is handed input it cannot dump.

    Raised by :func:`vultron.measure.history.case_history_report` when the
    files hold no case ledger entry, or do not hold the case the caller named
    (CEH-01-008).  The command exits non-zero on it, so a bad input never
    reads as a case with no events.
    """
