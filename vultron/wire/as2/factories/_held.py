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

"""Embed an answered activity as the class a reply embeds (DL-06-004).

The one way a factory embeds another act (ADR-0222): exactly as its author
sent it, the author's proof included, never a dump of a parsed copy
(SIG-01-004).  ``test/architecture/test_embedded_acts_as_sent.py`` holds every
embedding factory to it.

A reply factory embeds the activity it answers as that activity's pattern
class (an ``Accept`` of an embargo ``Invite`` embeds the embargo-proposal
class).  The answered activity is read back from the actor's own store.  An
activity the actor received is held as the body that arrived (ADR-0149); the
adapter's reply seam parses that body, so the activity reaches here as the
parsed wire activity, sealed with the body as its received evidence.  An
activity the actor sent is parsed the same way from the body its outbox
sealed.  :func:`as_answered` validates it into the class the reply embeds and
makes the copy's AS2 form that body, verbatim, so the reply carries every
field the sender sent, its proof included (``as_Activity.inlined_as_received``).
An activity with no such body, a record no outbox sealed, is passed to the
reply as it is; it can only be the replier's own, since a receiver refuses
another actor's embedded act that carries no proof (SIG-03-006).
"""

import hashlib
import json
import logging
from collections.abc import Callable, Mapping
from typing import Any, TypeVar, cast

from pydantic import BaseModel

from vultron.core.models.base.core_object import CoreObject
from vultron.errors import VultronValidationError
from vultron.wire.as2.embedded_acts import (
    Slot,
    carried_at,
    embedded_acts,
    signed_by_its_author,
)
from vultron.wire.as2.errors import VultronParseError, VultronProofInvalidError
from vultron.wire.as2.parser import parse_inline_object
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.registry import find_in_vocabulary

logger = logging.getLogger(__name__)

_Answered = TypeVar("_Answered", bound=BaseModel)
_Object = TypeVar("_Object", bound=CoreObject)


def as_answered(cls: type[_Answered], activity: object) -> _Answered:
    """Return *activity* validated as *cls*, embedded as it was received.

    A received activity (one carrying received evidence) is validated as
    *cls* from its parsed fields, and the copy embeds the received body
    verbatim (:meth:`as_Activity.inlined_as_received`).  Anything else (an
    activity this actor sent) is returned unchanged, typed as *cls* for the
    reply constructor, whose own validation then accepts it or refuses it (a
    plain vocabulary activity, for instance).  So is core's read-only view of
    a received activity: a reply embeds what arrived, never a re-dump of the
    view (ADR-0149).

    Raises:
        pydantic.ValidationError: When *activity* does not validate as *cls*.
    """
    if (
        isinstance(activity, as_Activity)
        and activity.received_evidence_json is not None
    ):
        answered = (
            activity
            if isinstance(activity, cls)
            else validated_as(cls, activity)
        )
        return embedded_as_received(answered, activity)
    return cast(_Answered, activity)


def embedded_as_received(answered: _Answered, received: object) -> _Answered:
    """*answered*, embedded in a reply as the body *received* arrived as.

    *answered* is the reply's own validated copy of the activity it answers;
    *received* is that activity as the reply seam parsed it.  When *received*
    carries received evidence, the copy returned carries it too, and its AS2
    form is that body verbatim (:meth:`as_Activity.inlined_as_received`).
    Otherwise *answered* is returned as it is: an activity this actor sent
    has no received body.
    """
    evidence = (
        received.received_evidence_json
        if isinstance(received, as_Activity)
        else None
    )
    if evidence is None or not isinstance(answered, as_Activity):
        return answered
    answered.seal_received_evidence(evidence)
    return cast(_Answered, answered.inlined_as_received())


def object_as_carried(held: _Object, carried: Mapping[str, Any]) -> _Object:
    """*held*, embedded as *carried*: the JSON it had in the act carrying it.

    An object another actor wrote travels exactly as it sat in the signed
    act that carried it, never a dump of the parsed or stored copy
    (SIG-01-004, ADR-0222).  The copy returned is still the validated
    object; its AS2 form is *carried*, verbatim
    (``CoreObject.inlined_as_carried``).  This module is the one place that
    makes a copy's AS2 form JSON it was given.
    """
    return held.inlined_as_carried(json.dumps(carried))


def object_as_received(
    held: _Object,
    carrier: Mapping[str, Any] | None,
    slot: Slot,
) -> _Object:
    """*held*, embedded as the JSON it had in the signed act *carrier*.

    *carrier* is that act's body as held, and *slot* the field path the
    object sits at in it, such as ``("object",)`` for an ``Offer``'s object:
    the value the parser validated there (:func:`carried_at`), never a value
    found elsewhere in the body by its id.  The copy returned dumps that
    JSON verbatim (:func:`object_as_carried`).  When there is no carrier, or
    the slot names the object by id only, *held* is returned as it is.

    Raises:
        VultronValidationError: The slot holds another object than *held*,
            or one that differs from *held* in any field the parser reads:
            embedding it would ship what this actor does not hold.
    """
    if carrier is None:
        return held
    carried = carried_at(carrier, slot)
    if carried is None:
        return held
    if carried.get("id") != held.id_ or not _names_type(
        carried, str(held.type_)
    ):
        raise VultronValidationError(
            f"the {_path(slot)} the carrying act holds is not"
            f" {held.type_} {held.id_!r}, so it cannot be embedded as"
            " received (SIG-01-004)"
        )
    try:
        validated = parse_inline_object(carried, type(held))
    except VultronParseError as exc:
        raise VultronValidationError(
            f"{held.type_} {held.id_!r} as carried does not parse: {exc}"
        ) from exc
    if validated.model_dump(mode="json") != held.model_dump(mode="json"):
        raise VultronValidationError(
            f"{held.type_} {held.id_!r} as carried differs from the copy held,"
            " so embedding it would ship what this actor does not hold"
            " (SIG-01-004)"
        )
    return object_as_carried(held, carried)


#: Finds where a version of an object was carried: given the object's id
#: and :func:`object_version`, the body of the message that carried or
#: sealed it and the slot it sits at there, or ``None`` when none is
#: recorded.  The adapter's carried-object index answers it.
CarriedObjectFinder = Callable[
    [str, str], tuple[Mapping[str, Any], Slot] | None
]


def object_version(obj: BaseModel) -> str:
    """The version of *obj* the carried-object index records it under.

    A SHA-256 digest of *obj*'s own fields as its storage dump states them,
    keys sorted: the same basis :func:`object_as_received` compares a
    carried copy with the copy held by, so a version found under this
    digest is the version held.  A new version of an object, such as one an
    ``Update`` carried, has other fields and so its own digest and its own
    index row (ADR-0222).
    """
    text = json.dumps(obj.model_dump(mode="json"), sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def carried_version(obj: Mapping[str, Any]) -> str | None:
    """The :func:`object_version` of the JSON object *obj*, as parsed.

    *obj* is validated as its type's class, as the parse edge reads it
    (``parse_inline_object``), so a held copy of the same version has the
    same digest.  ``None`` when its type names no class, or it does not
    validate: no held copy could be that version.
    """
    type_value = obj.get("type")
    names = type_value if isinstance(type_value, list) else [type_value]
    for name in names:
        if not isinstance(name, str):
            continue
        try:
            cls = find_in_vocabulary(name)
        except KeyError:
            continue
        try:
            return object_version(parse_inline_object(obj, cls))
        except VultronParseError:
            return None
    return None


def embed_carried_objects(
    document: dict[str, Any], find: CarriedObjectFinder
) -> None:
    """Make each other author's object in *document* the JSON it was signed as.

    The one way an outbound body embeds a stored copy of an object another
    actor wrote, such as a reporter's report in a case snapshot: for each
    such object that carries no proof (``embedded_acts``), *find* names the
    message whose held body carries that version, signed by its author, and
    the slot it sits at (:data:`CarriedObjectFinder`), and the object is
    replaced, in place, by the JSON at that slot, verbatim (SIG-01-004,
    ADR-0222).  An object no held body carries is left as it is: a receiver
    refuses it (SIG-03-006).  So is every object of a body some level of
    which names no signer, such as a ledger snapshot with no ``actor``: no
    receiver can tell whose object it embeds, and each refuses the body for
    that level before it reads the object (SIG-05-005).

    Raises:
        VultronValidationError: The recorded slot holds another object than
            the one embedded, or another version of it, or a copy its
            author did not sign.
    """
    try:
        levels = embedded_acts(document)
    except VultronProofInvalidError as exc:
        # The body is still sealed, and every receiver refuses it for the
        # same reason; the sender's log says why (SIG-03-006).
        logger.warning(
            "embed_carried_objects: the walk of %s fails (%s); nothing is"
            " embedded as carried, and a receiver refuses the body",
            document.get("id"),
            exc,
        )
        return
    for embedded in levels:
        if not (
            embedded.is_object
            and embedded.proof_required
            and not embedded.carries_proof
        ):
            continue
        obj = cast(dict[str, Any], embedded.act)
        version = carried_version(obj)
        if version is None:
            continue
        found = find(str(obj["id"]), version)
        if found is None:
            continue
        carrier, slot = found
        carried = carried_at(carrier, slot)
        if carried is None or carried_version(carried) != version:
            raise VultronValidationError(
                f"the {_path(slot)} its index names does not hold version"
                f" {version[:12]} of {obj['id']!r}, so it cannot be embedded"
                " as its author signed it (SIG-01-004)"
            )
        # The version digest covers ``attributedTo``, so the copy names the
        # same author; it must also carry that author's proof.
        if not signed_by_its_author(carried):
            raise VultronValidationError(
                f"the {_path(slot)} its index names holds {obj['id']!r} not"
                f" signed by its author {embedded.author!r}, so it cannot be"
                " embedded as its author signed it (SIG-01-004)"
            )
        obj.clear()
        obj.update(json.loads(json.dumps(carried)))


def _path(slot: Slot) -> str:
    return ".".join(str(step) for step in slot)


def _names_type(document: Mapping[str, Any], type_name: str) -> bool:
    value = document.get("type")
    return type_name in (value if isinstance(value, list) else [value])


def validated_as(cls: type[_Answered], activity: BaseModel) -> _Answered:
    """*activity*'s declared fields, in their AS2 form, validated as *cls*.

    The one way a reply factory coerces the activity it answers into the
    class it embeds: the dump is of the parsed activity, whose keys the parse
    edge already decided, so the validation never meets a key no vocabulary
    names (MV-11-003).

    Raises:
        pydantic.ValidationError: When *activity* does not validate as *cls*.
    """
    return cls.model_validate(answered_fields(activity))


def answered_fields(activity: BaseModel) -> dict[str, Any]:
    """*activity*'s declared fields in their AS2 form, ready to validate.

    The dump :func:`validated_as` validates; a factory that must adjust a
    field before validating starts from it too.
    """
    return cast(
        dict[str, Any],
        json.loads(
            activity.model_dump_json(by_alias=True, serialize_as_any=True)
        ),
    )
