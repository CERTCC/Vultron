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
"""Architecture test: every ``VultronError`` subclass declares its side.

``BTBridge`` reports an escaping ``VultronRefusalError`` as a refusal of the
sender's message and every other exception as our own fault (BTND-09-004,
ADR-0223).  So each subclass of ``VultronError`` under ``vultron/`` is a
deliberate choice: it inherits ``VultronRefusalError`` when its cause is the
sender's, and does not when its cause can be ours.

:data:`_SIDES` records every subclass, its side and why.  The test fails on a
subclass the record does not name, on a recorded class that no longer exists,
and on a class whose inheritance disagrees with its record, so a new error
class cannot be added without saying which side it is on.

Classes are found by reading the source (``_corpus``), not by importing it,
so a module nothing imports is still checked.
"""

from collections.abc import Iterable
from pathlib import Path
from typing import Literal

from test.architecture import _corpus, _fact_record
from test.architecture._fact_record import FileFacts

_VULTRON_ROOT = _corpus.REPO_ROOT / "vultron"

Side = Literal["refusal", "internal", "base"]

#: Every ``VultronError`` subclass: its side, and why.  ``base`` marks a
#: grouping class that is never raised itself and whose subclasses take
#: either side; it is not a refusal.
_SIDES: dict[str, tuple[Side, str]] = {
    # --- vultron/errors.py: refusals -----------------------------------
    "VultronRefusalError": ("refusal", "the refusal side itself"),
    "VultronNotFoundError": (
        "refusal",
        "the request named a resource this receiver does not hold; a record"
        " our own state names is VultronOwnRecordMissingError (#6922)",
    ),
    "VultronNotACaseParticipantError": (
        "refusal",
        "the requester is no active participant of the case it asks for",
    ),
    "VultronInvalidStateTransitionError": (
        "refusal",
        "the act asks for a move the case's state does not allow",
    ),
    "VultronEntryRefusedError": (
        "refusal",
        "a received ledger entry does not apply to the case",
    ),
    "VultronValidationError": (
        "refusal",
        "the resource or request fails domain validation",
    ),
    "VultronNotAnEmbargoError": (
        "refusal",
        "the embargo id the message names resolves to another type",
    ),
    "VultronProofVerificationError": (
        "refusal",
        "the sender's proof is missing or does not verify (SIG-03-002)",
    ),
    "VultronVerificationKeyError": (
        "refusal",
        "the key the sender's proof names cannot be read from its author",
    ),
    "VultronCanonicalEntryError": (
        "refusal",
        "a received ledger entry breaks the canonical entry criteria",
    ),
    "VultronApiHandlerNotFoundError": (
        "refusal",
        "the request names a verb no handler or trigger serves",
    ),
    "VultronProtocolViolationError": (
        "refusal",
        "an inbound message breaks a mandatory protocol requirement",
    ),
    "VultronReusedActivityIdError": (
        "refusal",
        "the delivery reuses a held activity id with another body",
    ),
    "VultronEmbeddedActMisattributedError": (
        "refusal",
        "the delivery embeds an act under another actor's act id",
    ),
    "VultronReferenceResolutionError": (
        "refusal",
        "an inbound reference cannot be materialised (VM-06-007)",
    ),
    "BtNodePreconditionError": (
        "refusal",
        "a node's precondition on the received act is unmet; one on our own"
        " state is VultronOwnStateError (#6922)",
    ),
    "VultronUnembeddableActivityError": (
        "refusal",
        "the sender's activity body will not rebuild inline in ours (#6922)",
    ),
    # --- vultron/errors.py: internal ------------------------------------
    "VultronOwnStateError": (
        "internal",
        "this actor's own records or run state break a precondition (#6922)",
    ),
    "VultronOwnRecordMissingError": (
        "internal",
        "a record this actor's own state names is missing (#6922)",
    ),
    "VultronAlreadyExistsError": (
        "internal",
        "the store holds the id already; callers expecting it catch it by"
        " name, and the store cannot tell whose id it is (#6922)",
    ),
    "VultronActorProfileFetchError": (
        "internal",
        "a fetch failed; the verification path names the sender's part as"
        " VultronVerificationKeyError",
    ),
    "VultronUnverifiedLedgerEntryError": (
        "internal",
        "the CASE_MANAGER cannot verify an entry it is about to send",
    ),
    "VultronOutboxToFieldMissingError": (
        "internal",
        "an outbound activity this actor built has no recipient",
    ),
    "VultronOutboxObjectIntegrityError": (
        "internal",
        "an outbound activity this actor built carries a bare reference",
    ),
    "VultronOutboundAddressingError": (
        "internal",
        "an outbound activity this actor built is not addressed to one actor",
    ),
    "CvdStateModelError": ("internal", "the CVD state model simulator's own"),
    "CVDmodelError": ("internal", "the CVD state model simulator's own"),
    "ScoringError": ("internal", "the CVD state model simulator's own"),
    "ValidationError": ("internal", "the CVD state model simulator's own"),
    "PatternValidationError": (
        "internal",
        "the CVD state model simulator's own",
    ),
    "StateValidationError": (
        "internal",
        "the CVD state model simulator's own",
    ),
    "HistoryValidationError": (
        "internal",
        "the CVD state model simulator's own",
    ),
    "TransitionValidationError": (
        "internal",
        "the CVD state model simulator's own",
    ),
    "VultronActivityConstructionError": (
        "internal",
        "a factory was called with arguments it cannot build from: a misuse;"
        " a sender's body is VultronUnembeddableActivityError (#6922)",
    ),
    "RegistryOrderError": ("internal", "an import-time registry fault"),
    "TriggerRegistryError": ("internal", "an import-time registry fault"),
    "VultronProjectionError": (
        "internal",
        "this actor's replica lacks what a projection needs",
    ),
    "VultronWiringError": ("internal", "a composition fault (#2255)"),
    "VultronConfigScopeLostError": ("internal", "a composition fault"),
    "VultronIdSourceInstalledError": ("internal", "a composition fault"),
    "VultronActClockInstalledError": ("internal", "a composition fault"),
    "VultronUnhostedActorError": ("internal", "a composition fault"),
    "VultronMissingActInstantError": ("internal", "a composition fault"),
    "VultronConflictingActInstantError": ("internal", "a composition fault"),
    "VultronConfigError": ("internal", "the operator's configuration fault"),
    "VultronSecretInConfigFileError": (
        "internal",
        "the operator's configuration fault",
    ),
    "ShadowConnectorError": ("internal", "the operator's configuration fault"),
    "VultronMissingCredentialError": (
        "internal",
        "the operator's configuration fault",
    ),
    "ConnectorRefusedError": (
        "internal",
        "the operator's configuration fault",
    ),
    "VultronReadOnlyViewError": (
        "internal",
        "code tried to change a read-only view: a programming error",
    ),
    "VultronStaleStoreError": ("internal", "this node's store needs a reset"),
    "VultronBTInternalError": (
        "internal",
        "carries a nested run's internal error across a hop (#4113)",
    ),
    "VultronLedgerCommitRefusedError": (
        "internal",
        "the committing actor's own ledger refused; a refusal would be final"
        " (ADR-0214)",
    ),
    "DemoScenarioRegistryError": ("internal", "demo tooling"),
    "DemoActorRoleError": ("internal", "demo tooling"),
    "DemoCaseActorUnconfiguredError": ("internal", "demo tooling"),
    "DemoRecordingError": ("internal", "demo tooling"),
    "DemoScenarioStepError": ("internal", "demo tooling"),
    "DemoStoryError": ("internal", "demo tooling"),
    "DemoFailureError": ("internal", "demo tooling"),
    "LedgerReadError": ("internal", "measurement tooling's file read"),
    "CaseLedgerFileError": ("internal", "shadow tool's file read"),
    "VultronNodeCaseReadError": ("internal", "shadow tool's node read"),
    "VinceCaseRecordsError": ("internal", "VINCE connector read"),
    "VinceReadError": ("internal", "VINCE connector read"),
    "VinceCaseNotFoundError": ("internal", "VINCE connector read"),
    "VinceAuthError": ("internal", "VINCE connector read"),
    "VinceRateLimitedError": ("internal", "VINCE connector read"),
    "VinceUnavailableError": ("internal", "VINCE connector read"),
    "CaseHistoryInputError": ("internal", "a CLI's input, not a message"),
    # --- wire layer -------------------------------------------------------
    "VultronWireError": ("base", "groups the wire layer's errors"),
    "VultronParseError": ("refusal", "the inbound body does not parse"),
    "VultronParseMissingTypeError": (
        "refusal",
        "the inbound body has no type",
    ),
    "VultronParseUnknownTypeError": (
        "refusal",
        "the inbound type is not in the vocabulary",
    ),
    "VultronParseValidationError": (
        "refusal",
        "the inbound body fails schema validation",
    ),
    "VultronParseNonUriError": (
        "refusal",
        "an inbound id or reference is not a URI (MV-05-001)",
    ),
    "VultronParseMissingPublishedError": (
        "refusal",
        "the inbound activity carries no published",
    ),
    "VultronProofError": ("base", "groups proof errors of both sides"),
    "VultronProofInvalidError": (
        "refusal",
        "the document's proof does not verify (SIG-03-002)",
    ),
    "VultronUnsignableJsonError": (
        "refusal",
        "the JSON is refused rather than signed or verified",
    ),
    "VultronJsonSyntaxError": ("refusal", "the text is not JSON"),
    "VultronRefusedJsonError": ("refusal", "the JSON is refused as given"),
    "VultronForeignAuthorError": (
        "internal",
        "this actor's outbox was asked to sign another's activity",
    ),
    "VultronMultikeyError": (
        "refusal",
        "a Multikey read from a peer's profile is not a base58btc Ed25519 key",
    ),
    "VultronSecretKeyError": (
        "internal",
        "this actor's own secret key does not decode (#6922)",
    ),
    "ActivityVocabularyError": ("base", "groups the AS2 vocabulary errors"),
    "SerializationError": (
        "internal",
        "this actor's own object will not serialize",
    ),
    "IsoEncodingError": (
        "internal",
        "this actor's own object will not serialize",
    ),
    "DeserializationError": (
        "refusal",
        "an inbound object will not deserialize",
    ),
    "MissingTypeError": ("refusal", "an inbound object has no type"),
    "UnrecognizedTypeError": (
        "refusal",
        "an inbound object's type is unknown",
    ),
    "IsoDecodingError": ("refusal", "an inbound value will not decode"),
    "ActivityVocabularyObjectError": ("base", "groups AS2 object errors"),
    "ActivityVocabularyActivityError": ("base", "groups AS2 activity errors"),
    "VultronASObjectError": ("base", "groups Vultron AS2 object errors"),
    "VultronASActivityError": ("base", "groups Vultron AS2 activity errors"),
    "VultronASActorError": ("base", "groups Vultron AS2 actor errors"),
    # --- adapters ---------------------------------------------------------
    "VultronApiError": ("base", "groups the API adapter's errors"),
    "VultronApiValidationError": ("refusal", "the API request is invalid"),
    "VultronApiDispatchError": (
        "internal",
        "the activity could not be dispatched to its handler",
    ),
    "VultronApiHandlerSemanticMismatchError": (
        "internal",
        "a handler was routed an activity of other semantics",
    ),
    "ProfileChangedError": (
        "internal",
        "the actor's profile changed under a publish: a race on our side",
    ),
    # --- legacy BT simulator ----------------------------------------------
    "BehaviorTreeError": ("internal", "the legacy BT simulator's own"),
    "BehaviorTreeFuzzerError": ("internal", "the legacy BT simulator's own"),
    "LeafNodeError": ("internal", "the legacy BT simulator's own"),
    "ActionNodeError": ("internal", "the legacy BT simulator's own"),
    "ConditionCheckError": ("internal", "the legacy BT simulator's own"),
    # --- core behaviors and services ----------------------------------------
    "_EntryNotCommitted": (
        "internal",
        "this actor's own creation entry cannot be built from its records",
    ),
    "UnrecordedOfferAnswerError": (
        "refusal",
        "the answer names an Offer this store never recorded",
    ),
    "ActorNotInCaseError": ("refusal", "the actor has no place in the case"),
    "ParticipantRecordUnreadableError": (
        "internal",
        "our own case indexes a participant record we cannot read (#6922)",
    ),
    "NoStandingError": (
        "refusal",
        "the sender's standing to make the assertion cannot be established",
    ),
    "StagedPersistenceError": (
        "internal",
        "the staging store cannot carry out an operation faithfully",
    ),
}


def _classes(
    files: Iterable[tuple[Path, FileFacts]] | None = None,
) -> dict[str, tuple[str, list[str]]]:
    """``{name: (path, base names)}`` for every class under ``vultron/``.

    Read from the fact record, which parses nothing here.  A base is each
    name its expression mentions (``_corpus.trailing_names``), so
    ``errors.VultronError`` gives ``VultronError``; a subscripted base gives
    its arguments' names too, which can only add an ancestor a class does
    not have.  *files* replaces the record, for the control below.
    """
    scanned = _fact_record.files_or_record(_VULTRON_ROOT, files)
    found: dict[str, tuple[str, list[str]]] = {}
    for path, facts in scanned:
        rel = path.relative_to(_corpus.REPO_ROOT).as_posix()
        for cls in facts.classes:
            found[cls.name] = (rel, list(cls.bases))
    return found


def test_the_class_scan_follows_a_base_through_a_module() -> None:
    """Control: a subclass named through its module still descends, and a
    class on another base does not."""
    facts = _fact_record.facts_of_source(
        "class A(errors.VultronRefusalError):\n    pass\n"
        "class B(A):\n    pass\n"
        "class C(Exception):\n    pass\n",
        "vultron.sample",
    )
    classes = _classes([(_VULTRON_ROOT / "sample.py", facts)])
    assert _descends("B", "VultronRefusalError", classes)
    assert not _descends("C", "VultronRefusalError", classes)


def _descends(
    name: str, ancestor: str, classes: dict[str, tuple[str, list[str]]]
) -> bool:
    if name == ancestor:
        return True
    if name not in classes:
        return False
    return any(_descends(b, ancestor, classes) for b in classes[name][1])


def _vultron_errors() -> dict[str, bool]:
    """``{name: is_refusal}`` for every ``VultronError`` subclass."""
    classes = _classes()
    return {
        name: _descends(name, "VultronRefusalError", classes)
        for name in classes
        if name != "VultronError" and _descends(name, "VultronError", classes)
    }


def test_every_vultron_error_declares_its_side() -> None:
    """BTND-09-004: each subclass is recorded, and inherits as recorded."""
    actual = _vultron_errors()
    unrecorded = sorted(set(actual) - set(_SIDES))
    gone = sorted(set(_SIDES) - set(actual))
    wrong = sorted(
        f"{name}: recorded {_SIDES[name][0]}, but"
        f" {'inherits' if refusal else 'does not inherit'} VultronRefusalError"
        for name, refusal in actual.items()
        if name in _SIDES and refusal != (_SIDES[name][0] == "refusal")
    )
    message = (
        "Every VultronError subclass declares whether it is the sender's"
        " fault (BTND-09-004): inherit VultronRefusalError for a refusal, and"
        " record the class in _SIDES with its side and why.\n"
        f"  unrecorded: {unrecorded}\n  no longer defined: {gone}\n"
        f"  side disagrees: {wrong}"
    )
    assert not unrecorded, message
    assert not gone, message
    assert not wrong, message


def test_every_side_has_a_reason() -> None:
    for name, (side, reason) in _SIDES.items():
        assert side in ("refusal", "internal", "base"), name
        assert reason.strip(), f"{name}: a recorded side needs a reason"


def test_a_base_class_is_not_a_refusal() -> None:
    """A grouping base would make its internal subclasses refusals."""
    actual = _vultron_errors()
    assert not [
        name
        for name, (side, _) in _SIDES.items()
        if side == "base" and actual.get(name)
    ]
