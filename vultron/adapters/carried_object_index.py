"""Where each signed version of another author's object sits in a held body.

An object another actor wrote travels with that author's own proof, exactly as
signed, or by id (SIG-01-004, ADR-0222).  Its signed bytes are never copied:
they stay in the body of the message that carried or sealed them, the
received record's body (ADR-0149) or the outbox's sealed body.  This index
says where: one :class:`CarriedObjectLocation` per object version, naming the
message and the slot the version sits at in its body (SIG-01-006).

A row is written once, by the store that holds the body, in the same write as
the body's own first save, so no body is held without its rows
(:func:`index_message_body`, ADR-0146).  It is read only through the shared
embed helper ``factories.embed_carried_objects``, which then reads the
object from the body at that slot; the outbox calls it on every body it
seals (``outbox_sealed_body.held_body_finder``).

Only an object of a type whose ``attributedTo`` names its author
(``embedded_acts.AUTHORED_TYPES``) that carries its own proof is indexed: an
object of any other type that a CASE_MANAGER sends is its own (ADR-0222), so
it signs it itself.  A store saved before this index has no rows, and its
other authors' objects are embedded unsigned and refused; such a store is
recreated, not migrated (ADR-0175).
"""

import logging
from collections.abc import Mapping
from typing import Any, Literal, Protocol

from pydantic import Field

from vultron.core.models.base import CoreRecord, NonEmptyString
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.received_activity_record import ReceivedActivityRecord
from vultron.wire.as2 import signing
from vultron.wire.as2.embedded_acts import signed_authored_objects
from vultron.wire.as2.factories import carried_version

logger = logging.getLogger(__name__)

_LOCATION_SUFFIX = "#carried-version/"
#: The ``type_`` of an outbox's sealed body.  Read by name: the sealed-body
#: module reads this index, so this module cannot import it.
_SEALED_BODY_TYPE = "SealedOutboundBody"


class CarriedObjectLocation(CoreRecord):
    """Where one version of an object sits, signed, in a held message body.

    Attributes:
        type_: Fixed literal ``"CarriedObjectLocation"``.
        object_id: The object's id.
        version: The version's digest (``factories.object_version``).
        message_id: The id of the message whose body holds the version: a
            received activity, or one this actor's outbox sealed.
        slot: The field path of the version in that body: field names as
            written, and list positions.
    """

    type_: Literal["CarriedObjectLocation"] = Field(  # type: ignore[assignment]
        default="CarriedObjectLocation",
        validation_alias="type",
        serialization_alias="type",
    )
    object_id: NonEmptyString
    version: NonEmptyString
    message_id: NonEmptyString
    slot: list[str | int]


def location_id(object_id: str, version: str) -> str:
    """The record id of *object_id*'s location row for *version*."""
    return f"{object_id}{_LOCATION_SUFFIX}{version}"


def message_body(record: object) -> tuple[str, str] | None:
    """The message id and body *record* holds, if it holds one.

    A received record with its body (ADR-0149), or an outbox's sealed body;
    ``None`` for every other record, so a save of any other record indexes
    nothing.
    """
    if isinstance(record, ReceivedActivityRecord) and record.received_body:
        return record.activity_id, record.received_body
    if isinstance(record, CoreRecord) and record.type_ == _SEALED_BODY_TYPE:
        message_id = getattr(record, "activity_id", None)
        body = getattr(record, "body", None)
        if isinstance(message_id, str) and isinstance(body, str):
            return message_id, body
    return None


def locations_in(message_id: str, body: str) -> list[CarriedObjectLocation]:
    """A location row for each signed authored object *body* carries.

    Each object is validated as its type's class, as the parse edge reads
    it (``parse_inline_object``), and recorded under the digest of that
    copy (``object_version``), so the version a later embed holds finds
    it.  An object that does not validate is not indexed: nothing could
    embed it as held.
    """
    try:
        document = signing.load_json(body)
    except ValueError:
        return []
    if not isinstance(document, Mapping):
        return []
    rows: list[CarriedObjectLocation] = []
    for slot, obj in signed_authored_objects(document):
        version = carried_version(obj)
        if version is None:
            continue
        object_id = str(obj["id"])
        rows.append(
            CarriedObjectLocation(
                id_=location_id(object_id, version),
                object_id=object_id,
                version=version,
                message_id=message_id,
                slot=list(slot),
            )
        )
    return rows


class _LocationStore(Protocol):
    def read(
        self, object_id: str, raise_on_missing: bool = False
    ) -> PersistableModel | None: ...

    def create(self, record: Any) -> None: ...


def index_message_body(dl: _LocationStore, record: object) -> None:
    """Write the location rows of the body *record* holds, once each.

    Called by the store itself, inside the transaction that saves *record*
    (ADR-0146).  A row already written is kept: the first message that
    carried a version names it.
    """
    held = message_body(record)
    if held is None:
        return
    message_id, body = held
    for row in locations_in(message_id, body):
        if dl.read(row.id_) is None:
            dl.create(row)
            logger.debug(
                "Indexed version %s of '%s' at %s in message '%s'",
                row.version[:12],
                row.object_id,
                row.slot,
                message_id,
            )


__all__ = [
    "CarriedObjectLocation",
    "index_message_body",
    "location_id",
    "locations_in",
    "message_body",
]
