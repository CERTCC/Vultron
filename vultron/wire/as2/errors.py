"""AS2 wire layer errors for the Vultron Protocol."""

from dataclasses import dataclass

from vultron.errors import VultronProofVerificationError, VultronRefusalError
from vultron.wire.errors import VultronWireError


class VultronParseError(VultronRefusalError, VultronWireError):
    """Raised when AS2 activity parsing fails."""


class VultronParseMissingTypeError(VultronParseError):
    """Raised when the 'type' field is missing from an AS2 activity body."""


class VultronParseUnknownTypeError(VultronParseError):
    """Raised when the activity type is not found in the AS2 vocabulary."""


class VultronParseValidationError(VultronParseError):
    """Raised when an AS2 activity fails Pydantic schema validation."""


@dataclass(frozen=True)
class NonUriReference:
    """One id or reference field that holds a string with no URI scheme."""

    #: Dotted position in the body, such as ``object.attributedTo[0]``.
    path: str
    value: str

    def __str__(self) -> str:
        return f"{self.path!r} holds {self.value!r}"


class VultronParseNonUriError(VultronParseValidationError):
    """Raised when an id or reference field holds a string that is not a URI.

    Carries every such field it found, so no caller parses the message to
    recover them (EH-07-003).
    """

    def __init__(
        self, references: tuple[NonUriReference, ...], prefix: str = ""
    ) -> None:
        self.references = references
        named = "; ".join(str(reference) for reference in references)
        super().__init__(
            f"{prefix}an id or reference is not a URI (MV-05-001): {named}."
            " Name an object by its full URI, such as https://... or"
            " urn:uuid:... (OID-01-001)."
        )


class VultronParseMissingPublishedError(VultronParseError):
    """Raised when an inbound AS2 activity carries no ``published`` timestamp.

    The same classes author outbound activities, which state the act's
    instant (ADR-0176), and validate inbound ones, where an absent ``published``
    reads as ``None``.  A top-level activity's ``published`` is the sender's
    claim every downstream check reads (CLP-14-007, CLP-14-008, CLP-15-003),
    so its absence is refused here rather than carried as ``None``.

    Absence is therefore a message-validity failure, caught at the parse
    threshold rather than corrected downstream (ADR-0032: validate at the edge).
    """


class VultronProofError(VultronWireError):
    """Raised when an object integrity proof cannot be made or checked."""


class VultronProofInvalidError(
    VultronProofError, VultronProofVerificationError
):
    """Raised when a document's proof is missing, malformed or does not verify.

    A receiver refuses the document (SIG-03-002).  It is the wire form of the
    core category :exc:`~vultron.errors.VultronProofVerificationError`
    (EH-03-005), so ``translate_domain_errors`` maps it to 422.
    """


class VultronUnsignableJsonError(
    VultronRefusalError, VultronProofError, ValueError
):
    """Raised when JSON is refused rather than signed or verified.

    Duplicate object keys, non-finite numbers and integers outside
    ±(2^53 - 1) are read differently by different parsers, so a signer and a
    verifier could canonicalize different values from one body.
    """


class VultronJsonSyntaxError(VultronUnsignableJsonError):
    """Raised when text is not JSON at all, by RFC 8259's grammar.

    Text that does not decode, bytes that are not UTF-8, and the ``NaN`` and
    ``Infinity`` literals Python's parser accepts but RFC 8259 does not.  A
    receiver answers it as a malformed request, 400 (IE-07-001, HTTP-03-004).
    """


class VultronRefusedJsonError(VultronUnsignableJsonError):
    """Raised when well-formed JSON is refused rather than signed or verified.

    A duplicate object key, an integer outside ±(2^53 - 1), a number too
    large for a double, nesting too deep to read, or a value that is not an
    object where an activity must be one.  Parsers read these differently,
    or the receiver cannot read them at all (I-JSON, RFC 7493), so the
    syntax is fine and the content is refused: a receiver answers it 422.
    """


class VultronForeignAuthorError(VultronProofError):
    """Raised when an outbox is asked to sign an activity another actor wrote.

    An actor holds only its own private key, so it signs only its own
    messages (SIG-05-004).  The activity's ``actor`` must be the actor whose
    store and outbox are sealing it; any other author is refused before
    anything is signed or stored.  Not a ``ValueError``: it is a wiring
    defect, not a malformed body, so no validation handler absorbs it.
    """


class VultronMultikeyError(VultronRefusalError, VultronProofError, ValueError):
    """Raised when a ``Multikey`` value is not a base58btc Ed25519 key.

    A refusal: the value is a public key read from another actor's profile,
    so the fault is the sender's.  A secret key this actor loads for itself
    raises :class:`VultronSecretKeyError` instead (#6922).
    """


class VultronSecretKeyError(VultronProofError, ValueError):
    """Raised when a ``secretKeyMultibase`` value is not an Ed25519 key.

    Internal, not a refusal: the secret key is this actor's own, so a value
    that does not decode is its own configuration or code fault, never a
    sender's.  A peer's public key that does not decode raises
    :class:`VultronMultikeyError` instead (#6922).
    """
