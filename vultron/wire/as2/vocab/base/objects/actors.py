#!/usr/bin/env python
"""This module provides actor classes"""

#  Copyright (c) 2023-2025 Carnegie Mellon University and Contributors.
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

from typing import Annotated, ClassVar, TypeAlias

from pydantic import Field, ValidationInfo, field_validator

from vultron.core.models.actor import ActorEndpoints, CoreActor
from vultron.primitives import NonEmptyString
from vultron.wire.as2.enums import as_ActorType as A_type
from vultron.wire.as2.vocab.base.links import ActivityStreamRef
from vultron.wire.as2.vocab.base.objects.base import as_Object
from vultron.wire.as2.vocab.base.objects.collections import (
    as_OrderedCollection,
)
from vultron.wire.as2.vocab.base.registry import WIRE_TYPE_MAP
from vultron.wire.as2.vocab.base.utils import print_object_examples

#: The ``as_Object`` fields an endpoint collection leaves unset unless the value
#: arrived with them.  Spelled as a mapping so it can seed a dict the arrived
#: value then overrides.
_NO_CLOCK_STAMP: dict[str, None] = {"published": None, "updated": None}


class as_Actor(as_Object):
    """Base class for all ActivityPub actors.
    Describes one or more entities that performed or are expected to perform an activity.
    Any single activity can have multiple actors.
    The actor may be specified using an indirect Link or as an embedded Object.
    See definition in ActivityStreams Vocabulary <https://www.w3.org/TR/activitystreams-vocabulary/#dfn-actor>
    """

    #: A profile describes an actor, not an act made at a moment, and many
    #: servers serve one without ``published`` (CLP-15-011).
    _received_without_published: ClassVar[bool] = True

    # todo: collections should be internally represented as lists but dumped as collections
    # Absent unless the profile states it: an endpoint derived from ``id_``
    # would be a value nobody asserted (AKM-02-006, ADR-0159).  A hosted actor
    # states its own endpoints when it is created (``hosted_endpoints``).
    inbox: as_OrderedCollection | None = None
    outbox: as_OrderedCollection | None = None
    preferred_username: NonEmptyString | None = None
    endpoints: ActorEndpoints | None = None
    # todo endpoints should be its own object
    # see https://www.w3.org/TR/activitypub/#actors

    @field_validator("inbox", "outbox", mode="before")
    @classmethod
    def _coerce_uri_to_collection(
        cls, v: object, info: ValidationInfo
    ) -> object:
        """Coerce a plain URI string to an as_OrderedCollection.

        When reading back an actor that was stored via a CoreActor-derived
        class (inbox/outbox as a URL string), the value is normalised:

        - ``None``, a blank string, or a collection with no ``id`` → ``None``:
          none of them names an address, and deriving one from the actor's
          ``id_`` would invent it (AKM-02-006)
        - ``str`` → ``as_OrderedCollection(id_=v)``
        - ``dict`` → validated as an ``as_OrderedCollection`` with an absent
          ``published``/``updated`` read as ``None``
        - anything else → returned as-is for Pydantic to validate

        A collection model whose ``id_`` was never set counts as having no
        id: the parser expands an inline id-less collection before this
        runs, and its ``default_factory`` id is a ``urn:uuid:`` nobody
        routes to.

        An endpoint is an *address*, so no branch here mints a clock stamp
        (see :func:`_address_collection`): a collection dict reads an absent
        ``published``/``updated`` as ``None`` whichever validation context it
        is in, and keeps the stamps it arrived with.  The dict is validated
        under the caller's ``info.context`` so the inbound rule (ADR-0103)
        still reaches any item nested inside it.
        """
        if v is None:
            return None
        if isinstance(v, str):
            return _address_collection(v.strip()) if v.strip() else None
        if isinstance(v, dict):
            if not (v.get("id") or v.get("id_")):
                return None
            return as_OrderedCollection.model_validate(
                {**_NO_CLOCK_STAMP, **v}, context=info.context
            )
        if isinstance(v, as_OrderedCollection) and (
            "id_" not in v.model_fields_set
        ):
            return None
        return v


def _address_collection(uri: str) -> as_OrderedCollection:
    """Return the endpoint collection that is only the address *uri*.

    ActivityPub publishes ``inbox``/``outbox`` as URIs and ``CoreActor`` keeps
    only that URI (ARCH-12-006), so a collection built around one is an
    address, not an object this process authored: it carries no ``published``
    or ``updated``.  ``as_Object`` would otherwise mint both from the local
    clock on every construction, and a value minted on read can never equal
    the one minted on write once a second boundary separates them — which is
    how an actor stored and read back through the datalayer compared unequal
    to itself (#3732, #3726).
    """
    return as_OrderedCollection(id_=uri, published=None, updated=None)


def actor_reference(actor_id: str) -> as_Actor:
    """Return the actor reference for an actor known only by *actor_id*.

    An inline object with exactly the actor's ``id`` and a ``type``
    (AKM-05-017, ADR-0159): enough for a receiver to route the activity by
    its object's ``type``, and nothing the sender does not know.  ``as_Object``
    would stamp ``published``/``updated`` from this process's clock, so both
    are cleared; the actor did not publish them (AKM-02-006).
    """
    return as_Actor(id_=actor_id, published=None, updated=None)


as_ActorRef: TypeAlias = ActivityStreamRef[as_Actor]

#: An actor as an activity carries it inline: a wire actor (an actor
#: reference among them, :func:`actor_reference`) or the core record of the
#: actor the sender holds, carried as held (AKM-05-005, ADR-0159).  Tried
#: left to right so a dict still validates as the wire actor it always did.
as_CarriedActor: TypeAlias = Annotated[
    as_Actor | CoreActor, Field(union_mode="left_to_right")
]


class as_Group(as_Actor):
    """A special kind of actor representing a logical group of persons or other actors.
    See definition in ActivityStreams Vocabulary <https://www.w3.org/TR/activitystreams-vocabulary/#dfn-group>
    """

    type_: A_type = Field(
        default=A_type.GROUP,
        validation_alias="type",
        serialization_alias="type",
    )


as_GroupRef: TypeAlias = ActivityStreamRef[as_Group]


class as_Organization(as_Actor):
    """A special kind of actor representing a logical group of persons or other actors.
    See definition in ActivityStreams Vocabulary <https://www.w3.org/TR/activitystreams-vocabulary/#dfn-organization>
    """

    type_: A_type = Field(
        default=A_type.ORGANIZATION,
        validation_alias="type",
        serialization_alias="type",
    )


as_OrganizationRef: TypeAlias = ActivityStreamRef[as_Organization]


class as_Application(as_Actor):
    """A special kind of actor representing a software application.
    See definition in ActivityStreams Vocabulary <https://www.w3.org/TR/activitystreams-vocabulary/#dfn-application>
    """

    type_: A_type = Field(
        default=A_type.APPLICATION,
        validation_alias="type",
        serialization_alias="type",
    )


as_ApplicationRef: TypeAlias = ActivityStreamRef[as_Application]


class as_Service(as_Actor):
    """A special kind of actor representing a service.
    See definition in ActivityStreams Vocabulary <https://www.w3.org/TR/activitystreams-vocabulary/#dfn-service>
    A service is a kind of actor that represents a non-human actor.
    """

    type_: A_type = Field(
        default=A_type.SERVICE,
        validation_alias="type",
        serialization_alias="type",
    )


as_ServiceRef: TypeAlias = ActivityStreamRef[as_Service]


class as_Person(as_Actor):
    """A special kind of actor representing an individual person.
    See definition in ActivityStreams Vocabulary <https://www.w3.org/TR/activitystreams-vocabulary/#dfn-person>
    """

    type_: A_type = Field(
        default=A_type.PERSON,
        validation_alias="type",
        serialization_alias="type",
    )


as_PersonRef: TypeAlias = ActivityStreamRef[as_Person]

# as_Actor has no concrete type_ annotation of its own but is used as a
# concrete stored type with type_='Actor' via set_type_from_class_name().
WIRE_TYPE_MAP["Actor"] = as_Actor


def main() -> None:
    print_object_examples()


if __name__ == "__main__":
    main()
