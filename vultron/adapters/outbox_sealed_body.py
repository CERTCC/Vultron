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

"""The sealed body of an outbound activity: what is delivered, byte for byte.

VM-08-003 requires that the exact blob a factory produced be used both as the
``CaseLedgerEntry.payloadSnapshot`` core records and as the payload the outbox
delivers, with no port or adapter enriching, mutating, or re-deriving it in
between.  The activity *record* the DataLayer holds cannot serve as that blob:
persistence dehydrates reference fields to ids and read-back rehydrates them
from whatever the store holds now, so a re-read is a reconstruction, not the
artifact (ADR-0074 § Outbound, ADR-0107 § Context).

So every adapter that persists an outbound activity also seals its body here —
the ``model_dump_json`` the factory's object produces under
:data:`OUTBOUND_DUMP_KWARGS`, signed with its author's key and stored verbatim
as a string — and the outbox handler delivers that string without reading the
activity record at all.

Signing happens here, immediately before the body is sealed, because the
sealed text is final (OX-07-001): a proof added later would change it.  So
the delivered body, the ledger's ``payloadSnapshot`` and the relayed
``Announce`` all carry the author's proof (SIG-01-001, VM-08-003).  The
author is always the store's own actor: an activity another actor wrote is
refused, never signed with that actor's key (SIG-05-004).  Each object the
author wrote at the activity's own level is signed first, by the same key,
so it carries its author's proof wherever it is embedded later (SIG-01-005).
A relay needs nothing of its own: an ``Add(CaseLedgerEntry)`` is signed by
the CASE_MANAGER that sends it, and the snapshot nested in it keeps its
original author's proof untouched, since signing never rewrites a nested act
or object that already carries a proof, or another author's object.

Like :class:`~vultron.adapters.outbox_dead_letter.OutboxDeadLetterEntry`, the
record lives in the adapter layer but extends ``CoreRecord`` so that
``dl.read`` reconstructs it typed (ARCH-12-010).  Core never touches it: core
holds the same text as the ``activity_blob`` the trigger port returned.
"""

import json
import logging
from collections.abc import Mapping
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

from vultron.adapters.carried_object_index import (
    CarriedObjectLocation,
    location_id,
)
from vultron.core.models.base import CoreRecord, NonEmptyString
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.received_activity_record import ReceivedActivityRecord
from vultron.core.predicates.addressing import participants_collection_case_id
from vultron.errors import (
    VultronOutboundAddressingError,
    VultronValidationError,
)
from vultron.wire.as2 import signing
from vultron.wire.as2.embedded_acts import Slot, own_objects
from vultron.wire.as2.factories import (
    CarriedObjectFinder,
    embed_carried_objects,
)

logger = logging.getLogger(__name__)


class SealStore(Protocol):
    """The two store operations sealing needs.

    Both the broad ``DataLayer`` port and the narrow ``CasePersistence`` port
    satisfy this structurally, so a caller holding either can seal.
    """

    def read(
        self, object_id: str, raise_on_missing: bool = False
    ) -> PersistableModel | None: ...

    def save(self, obj: PersistableModel) -> None: ...


#: Serialisation options for every outbound activity body.
#:
#: ``serialize_as_any=True`` is load bearing, not cosmetic. Without it Pydantic
#: serialises each field by its *declared* type, so an inline nested object held
#: in a field typed as a reference union is flattened — for
#: ``CaseProposal.object_`` (a reference union of ``VulnerabilityReport`` and
#: an IRI) the report came out as ``null``, putting a proposal
#: on the wire with no report at all in breach of CP-01-004. The receiver then had
#: nothing to store, and everything derived from the report — the reporter
#: participant, its ledger entry, the signatory seed — skipped "best-effort", so
#: the reporter silently never received a case replica.
OUTBOUND_DUMP_KWARGS: dict[str, Any] = {
    "by_alias": True,
    "exclude_none": True,
    "serialize_as_any": True,
}

_SEALED_BODY_SUFFIX = "#sealed-body"


class SealedOutboundBody(CoreRecord):
    """The exact JSON text of an outbound activity, sealed at emission.

    Attributes:
        type_: Fixed literal ``"SealedOutboundBody"`` for DataLayer type lookup.
        activity_id: The id of the activity whose body this is.
        body: The JSON text the factory's object dumped under
            :data:`OUTBOUND_DUMP_KWARGS`.  This is what the outbox delivers and
            what core records as ``payloadSnapshot``.
    """

    type_: Literal["SealedOutboundBody"] = Field(
        default="SealedOutboundBody",
        validation_alias="type",
        serialization_alias="type",
    )
    activity_id: NonEmptyString
    body: NonEmptyString


def sealed_body_id(activity_id: str) -> str:
    """Return the record id under which *activity_id*'s sealed body is stored."""
    return f"{activity_id}{_SEALED_BODY_SUFFIX}"


def is_sealed(dl: SealStore, activity_id: str) -> bool:
    """Whether *activity_id* was already emitted by an earlier call.

    The sealed body outlives the outbox entry, so unlike the queue it still
    answers "was this sent?" after delivery has popped it.
    """
    return read_sealed_body(dl, activity_id) is not None


class OwnedSealStore(SealStore, Protocol):
    """A seal store that knows whose it is: one actor's own store.

    An actor id names its store (DL-07-004), and only that actor's own
    activities are signed and sealed in it (SIG-05-004).
    """

    @property
    def actor_id(self) -> str: ...


class SealedQueue(SealStore, Protocol):
    """A store that seals bodies and holds the outbox they are queued in."""

    def outbox_append(self, activity_id: str) -> bool: ...


def requeue_if_sealed(dl: SealedQueue, activity_id: str) -> bool:
    """Queue *activity_id* again when its body is sealed; ``True`` if sealed.

    The body is sealed before the activity is queued, so a sealed activity
    that is no longer pending may have been delivered or may never have been
    queued; the queue cannot say which.  It is queued again under the same id
    and body, which the receiver deduplicates, so a failure between the two
    writes never loses it (ID-04-005).  One still pending is left alone by
    the outbox itself (OX-06-002).  ``False`` means nothing was built under
    this id, so the caller builds it.
    """
    if not is_sealed(dl, activity_id):
        return False
    dl.outbox_append(activity_id)
    return True


def dump_outbound_body(activity: BaseModel) -> str:
    """Return *activity*'s outbound JSON text, before it is signed.

    :func:`signed_outbound_body` signs this text; that is what is sealed.
    """
    return activity.model_dump_json(**OUTBOUND_DUMP_KWARGS)


def signed_outbound_body(
    activity: BaseModel,
    owner_id: str,
    find: CarriedObjectFinder | None = None,
) -> str:
    """Return the text sealed for *activity*: its body with its author's proof.

    The body is :func:`dump_outbound_body`'s, signed with the key of
    *owner_id*, the actor whose outbox is sealing it, which must be the
    activity's ``actor`` (SIG-01-001, SIG-01-002, SIG-05-004).  Each object
    the actor wrote at the activity's own level is signed first by the same
    key (``embedded_acts.own_objects``, SIG-01-005).  Before that, with
    *find*, each object another actor wrote that the body embeds without
    its author's proof is made the JSON a held body carries it as, signed
    (``factories.embed_carried_objects``, SIG-01-004).  The proof
    covers the whole body, nested objects included (SIG-01-003), and the
    ``@context`` gains the data-integrity context, so a single context
    becomes a list.  The proof's ``created`` is the activity's
    ``published``, the instant of the act that wrote it, never a clock read
    (ADR-0176).

    Raises:
        VultronUnsignableJsonError: the activity names no ``actor``, so it
            has no author to sign it, has no ``published`` RFC 3339 date-time
            to create its proof at, or holds a value that cannot be
            canonicalized.
        VultronForeignAuthorError: the activity's ``actor`` is not
            *owner_id*.
    """
    document = signing.load_json(dump_outbound_body(activity))
    # A model dump is always a JSON object.
    assert isinstance(document, dict)
    # The author is checked first, so nothing of another actor's activity
    # is read from the store (SIG-05-004).
    signing.require_own_document(document, owner_id)
    if find is not None:
        embed_carried_objects(document, find)
    signed = signing.sign_as_author(
        document,
        owner_id=owner_id,
        own_objects=own_objects(document, owner_id),
    )
    return json.dumps(signed, ensure_ascii=False, separators=(",", ":"))


#: The AS2 addressing fields a Vultron activity leaves empty: only ``to``
#: addresses a Vultron recipient (ADR-0109, ADR-0232).
SECONDARY_ADDRESSING_FIELDS: tuple[str, ...] = ("cc", "bto", "bcc", "audience")


def _entries(value: object) -> list[object]:
    """The entries of an addressing field: none, one, or each of a list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


#: The AS2 public collection, in each spelling AS2 allows: an audience, not
#: an actor.
AS2_PUBLIC_ADDRESSES: frozenset[str] = frozenset(
    {"https://www.w3.org/ns/activitystreams#Public", "as:Public", "Public"}
)


def _address(entry: object) -> str | None:
    """The id an addressing entry names: the string, or an object's id.

    A ``Link`` names no actor: delivery reads an entry's id, never its
    ``href``, so a Link would be delivered to the link's own id.
    """
    if isinstance(entry, str):
        return entry
    if getattr(entry, "href", None) is not None:
        return None
    entry_id = getattr(entry, "id_", None)
    return entry_id if isinstance(entry_id, str) else None


def require_point_to_point(activity: BaseModel, activity_id: str) -> None:
    """Refuse an outbound *activity* not addressed to one actor alone.

    Every message is point to point, with the CASE_MANAGER as the hub
    (ADR-0232): ``to`` names one actor, never several and never a case's
    participants collection (OX-08-005), and ``cc``, ``bto``, ``bcc`` and
    ``audience`` name nothing (OX-08-006).  A message that reaches several
    actors is several activities, one to each.  A body whose ``to`` names
    no one is left to the outbox, which refuses it at delivery (OX-08-001).
    The fields are read from the model, so the check needs no dump.

    Raises:
        VultronOutboundAddressingError: *activity* names more than one entry in
            ``to``, an entry that names no actor or names a collection, or any
            entry in a secondary addressing field.
    """
    to = _entries(getattr(activity, "to", None))
    if len(to) > 1:
        raise VultronOutboundAddressingError(
            f"Outbound activity '{activity_id}' names {len(to)} entries in"
            " `to`. Every message is point to point: send one activity to"
            " each recipient (OX-08-005, ADR-0232).",
            activity_id=activity_id,
        )
    for entry in to:
        address = _address(entry)
        if address is None:
            raise VultronOutboundAddressingError(
                f"Outbound activity '{activity_id}' has a `to` entry that"
                f" names no actor ({entry!r}) (OX-08-005, ADR-0232).",
                activity_id=activity_id,
            )
        if address in AS2_PUBLIC_ADDRESSES or participants_collection_case_id(
            address
        ):
            raise VultronOutboundAddressingError(
                f"Outbound activity '{activity_id}' is addressed to the"
                f" collection '{address}', not to an actor. Send one"
                " activity to each participant (OX-08-005, ADR-0232).",
                activity_id=activity_id,
            )
    for field in SECONDARY_ADDRESSING_FIELDS:
        if _entries(getattr(activity, field, None)):
            raise VultronOutboundAddressingError(
                f"Outbound activity '{activity_id}' names an addressee in"
                f" `{field}`. Only `to` addresses a Vultron recipient"
                " (OX-08-006, ADR-0232).",
                activity_id=activity_id,
            )


def outbound_activity_id(activity: BaseModel) -> str:
    """Return the id an outbound *activity* is sealed under.

    Raises:
        VultronValidationError: when the activity carries no non-empty
            ``id_`` — there is nothing to seal it under, and nothing the
            outbox could queue.
    """
    activity_id = getattr(activity, "id_", None)
    if not isinstance(activity_id, str) or not activity_id:
        raise VultronValidationError(
            "seal_outbound_body: activity has no id_ and cannot be sealed"
        )
    return activity_id


def seal_outbound_body(dl: OwnedSealStore, activity: BaseModel) -> str:
    """Seal *activity*'s body in *dl* and return the text that is sealed.

    *dl* is one actor's own store (DL-07-004), and only that actor's own
    activity is sealed in it: an activity whose ``actor`` names anyone else
    is refused before anything is signed, read or saved (SIG-05-004).  The
    seed keys are guessable by design (ADR-0164), so this is the guarantee
    that one actor's outbox never signs for another.

    The sealed text carries the author's proof (:func:`signed_outbound_body`).
    Sealing is write-once per activity id: a body already sealed for this id is
    returned unchanged, so a re-emission under an id the store already holds
    (which ``dl.create`` also refuses) hands core the text that was, or will
    be, delivered — not a second rendering of it, nor a second proof.

    Raises:
        VultronValidationError: the activity has no id to seal it under.
        VultronOutboundAddressingError: the activity is not addressed to one
            actor alone (:func:`require_point_to_point`).
        VultronUnsignableJsonError: the activity cannot be signed.
        VultronForeignAuthorError: the activity's ``actor`` is not the actor
            whose store *dl* is.
    """
    activity_id = outbound_activity_id(activity)
    # Refused before it is signed or stored, so no badly addressed body is
    # ever sealed for the outbox to queue (ADR-0232).
    require_point_to_point(activity, activity_id)
    # Signed first, so a foreign author is refused before the store is read.
    body = signed_outbound_body(activity, dl.actor_id, held_body_finder(dl))
    existing = read_sealed_body(dl, activity_id)
    if existing is not None:
        return existing.body
    dl.save(
        SealedOutboundBody(
            id_=sealed_body_id(activity_id),
            activity_id=activity_id,
            body=body,
        )
    )
    logger.debug(
        "Sealed the signed outbound body for activity '%s'", activity_id
    )
    return body


def held_body_finder(dl: SealStore) -> CarriedObjectFinder:
    """The finder ``embed_carried_objects`` reads *dl*'s held bodies by.

    It reads the version's location row (``carried_object_index``), then the
    body of the message it names as this actor holds it: the received
    record's body (ADR-0149), or the body this outbox sealed.  ``None`` when
    no row is recorded, or the message's body is no longer held: a refused
    delivery keeps only a bodiless receipt stub (CLP-10-018).
    """

    def find(
        object_id: str, version: str
    ) -> tuple[Mapping[str, Any], Slot] | None:
        row = dl.read(location_id(object_id, version))
        if not isinstance(row, CarriedObjectLocation):
            return None
        body = _held_body_text(dl, row)
        if body is None:
            return None
        document = json.loads(body)
        return (
            (document, tuple(row.slot)) if isinstance(document, dict) else None
        )

    return find


def _held_body_text(dl: SealStore, row: CarriedObjectLocation) -> str | None:
    """The body *row*'s message has as this actor holds it.

    Read only from the kind of record *row* names, so a received message
    that shares a sealed message's id cannot stand in for it.
    """
    if row.source == "received":
        record = dl.read(ReceivedActivityRecord.build_id(row.message_id))
        if isinstance(record, ReceivedActivityRecord) and record.received_body:
            return record.received_body
        return None
    sealed = read_sealed_body(dl, row.message_id)
    return sealed.body if sealed is not None else None


def read_sealed_body(
    dl: SealStore, activity_id: str
) -> SealedOutboundBody | None:
    """Return the sealed body of *activity_id*, or ``None`` when none is held."""
    stored = dl.read(sealed_body_id(activity_id))
    if isinstance(stored, SealedOutboundBody):
        return stored
    return None


def parse_sealed_body(sealed: SealedOutboundBody) -> dict[str, Any]:
    """Decode a sealed body into the AS2 document it holds.

    Raises:
        VultronValidationError: when the sealed text is not JSON, or not a
            JSON object — a seal that cannot happen through
            :func:`seal_outbound_body`, so it is reported as the defect it is
            rather than delivered.
    """
    try:
        parsed = json.loads(sealed.body)
    except ValueError as exc:
        raise VultronValidationError(
            f"sealed body of activity '{sealed.activity_id}' is not JSON:"
            f" {exc}"
        ) from exc
    if not isinstance(parsed, dict):
        raise VultronValidationError(
            f"sealed body of activity '{sealed.activity_id}' is not a JSON"
            " object"
        )
    return parsed


def read_sealed_body_dict(
    dl: SealStore, activity_id: str
) -> dict[str, Any] | None:
    """The decoded sealed body of *activity_id*, or ``None`` when none is held."""
    sealed = read_sealed_body(dl, activity_id)
    return parse_sealed_body(sealed) if sealed is not None else None
