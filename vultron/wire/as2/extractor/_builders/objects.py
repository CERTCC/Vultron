"""Per-type builders for the objects a received activity carries.

Reports, cases, embargoes, participants, notes and ledger entries; each
returns the domain-field kwargs ``extract_intent`` passes to the event.
"""

import logging
from typing import Any

from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.models.note import VultronNote
from vultron.core.models.product_status import ProductStatus
from vultron.core.models.report import VulnerabilityReport
from vultron.primitives import normalise_actor_id
from vultron.wire.as2.errors import (
    VultronParseValidationError,
)
from vultron.wire.as2.extractor._builders.fields import (
    _get_id,
    _get_timestamp,
    _required_published,
)
from vultron.wire.as2.typed_reference import as_TypedReference
from vultron.wire.as2.vocab.base.links import as_Link
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

logger = logging.getLogger(__name__)


def _build_report_object(obj: object) -> dict[str, Any]:
    """The received report *obj*, kept whole (ARCH-25-009, #6565).

    The parsed report already *is* the core class (ARCH-25-003, ADR-0099),
    so every field its sender put on it reaches core: its documents (a CSAF
    one among them, CSAF-01-001), its ``context`` and ``inReplyTo`` as
    received, and the AS2 fields core does not read.  A report with no id or
    no content yields no object, and one with no ``published`` is refused
    (CLP-15-011), as before.
    """
    content = getattr(obj, "content", None)
    if not (isinstance(content, str) and content and _get_id(obj)):
        return {}
    _required_published(obj)
    if not isinstance(obj, VulnerabilityReport):
        return {}
    return {"object_": obj.model_copy(deep=True)}


def _actor_id(value: object) -> str | None:
    """The id of an actor reference, in its canonical spelling (OID-01-006).

    The extractor is where a peer's actor id becomes one core acts on, so it
    is normalised here: the record built from it, and the roster key built
    from the record, then share one spelling (#5919).
    """
    actor_id = _get_id(value)
    return normalise_actor_id(actor_id) if actor_id else None


def _build_case_object(obj: object) -> dict[str, Any]:
    """The received case *obj*, kept whole (ARCH-25-009, #6565).

    The parsed case already *is* the core class (ARCH-25-003, ADR-0099), so
    it reaches core with every field its sender put on it.  Its participants
    and statuses are core objects or ids already, and its reports stay
    inline as sent rather than reduced to ids: core reads either form.
    Nothing is recomputed: the genesis hash and ledger position are the
    sender's (CLP-08-002, SYNC-16-005).

    A case that bypassed the parser may lack its owner or ledger position,
    which the parse edge refuses (ADR-0032, SYNC-16-019); reaching here
    without either is a fault, named here.
    """
    object_id = _get_id(obj)
    if not object_id:
        return {}
    # Every case has an owner (ARCH-10-001).
    if _actor_id(getattr(obj, "attributed_to", None)) is None:
        raise VultronParseValidationError(
            f"VulnerabilityCase {object_id!r} names no owner: its"
            " `attributedTo` is missing (CLP-08-002)"
        )
    if not isinstance(getattr(obj, "ledger_position", None), LedgerPosition):
        raise VultronParseValidationError(
            f"VulnerabilityCase {object_id!r} names no ledger position:"
            " its `ledgerPosition` is missing (SYNC-16-005)"
        )
    if not isinstance(obj, VulnerabilityCase):
        return {}
    return {"object_": obj.model_copy(deep=True)}


def _build_embargo_event_object(obj: EmbargoEvent) -> dict[str, Any]:
    """The received embargo *obj*, kept whole.

    Only an ``EmbargoEvent`` is an embargo; a plain AS2 ``Event`` is not
    read as one (ADR-0201).  The parsed object is already the core type
    (ADR-0099), whose ``id`` and ``context`` validated at construction, so
    every field it carries is kept: the CASE_MANAGER stores the embargo its
    committed entry carries, and replicas that copy the entry match it
    (CM-23-016).
    """
    return {"object_": obj.model_copy(deep=True)}


def proposed_embargo_from(
    carrier: object, *, activity_id: str
) -> EmbargoEvent | None:
    """Return the proposed ``EmbargoEvent`` *carrier* holds, or ``None``.

    *carrier* is an ``Offer(VulnerabilityReport)`` (its ``proposed_embargo``,
    EP-04-004) or a ``CaseProposal`` (the same field on the Offer it carries in
    ``in_reply_to``, CP-01-008).  The parser has already expanded an inline
    ``EmbargoEvent`` dict to the core class, so an ``EmbargoEvent`` is passed
    through.  Anything else is not one: a plain AS2 ``Event`` is no embargo
    (ADR-0201), so it is logged and read as no proposal.  A bare reference
    is *not* a
    proposal: the sender inlines what it introduces (ADR-0107), and a
    receiver that fetched terms nobody sent would be inventing them — so a
    string, or a typed reference, is logged and read as absent (receive
    side, Postel's maxim).
    """
    raw = getattr(carrier, "proposed_embargo", None)
    if raw is None:
        offer = getattr(carrier, "in_reply_to", None)
        raw = getattr(offer, "proposed_embargo", None)
    if raw is None:
        return None
    if isinstance(raw, EmbargoEvent):
        return raw
    if isinstance(raw, as_TypedReference):
        # A typed reference claims no terms (MV-10-011): read as its id.
        raw = raw.id_
    if isinstance(raw, str):
        logger.warning(
            "extract_intent: activity '%s' names its proposed embargo by"
            " reference (%r) instead of inlining it; read as no proposal"
            " (EP-04-004, ADR-0107)",
            activity_id,
            raw,
        )
        return None
    logger.warning(
        "extract_intent: activity '%s' carries a proposed embargo of type"
        " %r, not an EmbargoEvent; read as no proposal (EP-04-004, ADR-0201)",
        activity_id,
        getattr(raw, "type_", type(raw).__name__),
    )
    return None


def _build_participant_object(obj: object) -> dict[str, Any]:
    """The received participant *obj*, as received (AKM-02-006, #5265).

    Under ARCH-25-003 (ADR-0099) the parsed or held participant already *is*
    the core class, so it is kept whole: its statuses, membership, consent
    rows and removal fact.  It is never rebuilt from a few fields: a rebuild
    dropped them, and the core model then minted a fresh ``START`` status
    and a ``joined`` flag no sender asserted.  Anything else yields no
    object.
    """
    if not isinstance(obj, CaseParticipant):
        return {}
    if not (
        _get_id(obj) and _actor_id(obj.attributed_to) and _get_id(obj.context)
    ):
        return {}
    return {"object_": obj.model_copy(deep=True)}


def _one_iri(value: object) -> str | None:
    """The one IRI a core ``url`` holds: a string, a ``Link``'s ``href``,
    or the first of a list."""
    if isinstance(value, (list, tuple)):
        return next((iri for v in value if (iri := _one_iri(v))), None)
    if isinstance(value, as_Link):
        return value.href or _get_id(value)
    return _get_id(value)


def _note_as_core(note: as_Note) -> VultronNote:
    """The received wire *note* as a core note, with every field it carried.

    ``Note`` is unpaired AS2 vocabulary, so the parser builds the wire
    ``as_Note``; its fields are the core note's, so each is carried as
    received.  Two are reduced because the core field holds one IRI:
    ``attributedTo`` to the actor's id, and ``url`` to one IRI.
    """
    carried = note.model_copy(deep=True)
    # The fields the sender set; the JSON-LD ``@context`` is the document's,
    # not the note's.
    fields: dict[str, Any] = {
        name: getattr(carried, name)
        for name in carried.model_fields_set
        if name != "context_"
    }
    fields.update(
        # Always carried: an id its own default supplied is still the note's.
        id_=note.id_,
        type_=str(note.type_),
        attributed_to=_get_id(note.attributed_to),
        url=_one_iri(note.url),
        published=_required_published(note),
        updated=_get_timestamp(note, "updated"),
    )
    return VultronNote.model_validate(fields)


def _build_note_object(obj: object) -> dict[str, Any]:
    """The received note *obj*, with every field it carried (#6565).

    A held core note (a typed reference resolved from the store) is kept
    whole; a parsed wire note is carried field by field
    (:func:`_note_as_core`).  A note with no id or no content yields no
    object, and one with no ``published`` is refused (CLP-15-011).
    """
    content = getattr(obj, "content", None)
    if not (isinstance(content, str) and content and _get_id(obj)):
        return {}
    _required_published(obj)
    if isinstance(obj, VultronNote):
        return {"object_": obj.model_copy(deep=True)}
    if isinstance(obj, as_Note):
        return {"object_": _note_as_core(obj)}
    return {}


def _build_product_status_object(obj: object) -> dict[str, Any]:
    """The received product status, whole (CM-37-003).

    The wire class *is* the core class (ARCH-25-003), and the parse edge has
    validated it whole, so core receives the status as it arrived.  A bare
    reference carries no status, so it contributes nothing.
    """
    if isinstance(obj, ProductStatus):
        return {"object_": obj}
    return {}


def _build_case_ledger_entry_object(obj: object) -> dict[str, Any]:
    """The replicated ledger entry *obj*, kept whole (CLP-07-013, #6565).

    The parsed entry already *is* the core class (ARCH-25-003), so a replica
    keeps every field the CASE_MANAGER put on it, its commit and receipt
    stamps among them: ``received_at`` is hashed, so a replica never stamps
    its own (CLP-14-002, CLP-02-008).  An entry missing its case, the act it
    records, its semantic type or either stamp yields no object.
    """
    if not isinstance(obj, CaseLedgerEntry):
        return {}
    if not (
        _get_id(obj)
        and _get_id(obj.context)
        and obj.log_object_id
        and obj.semantic_type
        and _get_timestamp(obj, "received_at") is not None
        and _get_timestamp(obj, "published") is not None
    ):
        return {}
    return {"object_": obj.model_copy(deep=True)}
