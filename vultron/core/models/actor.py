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

"""Core domain representations for Vultron actors."""

from __future__ import annotations

from typing import ClassVar, Literal, Self, TypeAlias, TypedDict

from pydantic import ConfigDict, Field, field_validator, model_validator

from vultron.core.models._helpers import is_empty
from vultron.core.models.base import (
    CoreObject,
    NonEmptyString,
    PropertyValueKind,
    vultron_property,
)
from vultron.core.models.embargo_policy import EmbargoPolicy
from vultron.core.models.enums import VultronActorType
from vultron.core.models.multikey import Multikey


def endpoint_uri(endpoint: object) -> str | None:
    """The address an actor's ``inbox``/``outbox`` value names, or ``None``.

    Accepts every shape an endpoint arrives in: a URI string, a collection
    dict, or a collection model.  ``None``, a blank string and a collection
    without an id name no address.  A collection model whose ``id_`` was never
    set (the parser expands an inline id-less collection before an actor
    validates it) counts as having no id: its ``id_`` is a freshly minted
    ``urn:uuid:`` nobody routes to.  No address is ever derived from the
    actor's id (AKM-02-006).
    """
    if endpoint is None:
        return None
    if isinstance(endpoint, str):
        return endpoint.strip() or None
    if isinstance(endpoint, dict):
        raw = endpoint.get("id_") or endpoint.get("id")
    else:
        fields_set = getattr(endpoint, "model_fields_set", None)
        if fields_set is not None and "id_" not in fields_set:
            return None
        raw = getattr(endpoint, "id_", None) or getattr(endpoint, "id", None)
    return None if raw is None else (str(raw).strip() or None)


#: An ActivityPub actor's ``endpoints``: the IRI of an endpoints object, or the
#: object inline, whose every property (``sharedInbox``, ``proxyUrl``, ...) is
#: an IRI.  Blank in either place names nothing (CS-08-001, #3894).
ActorEndpoints: TypeAlias = (
    NonEmptyString | dict[NonEmptyString, NonEmptyString]
)


class CoreActor(CoreObject):
    """Base domain model for Vultron actors.

    The core actor hierarchy carries the shared Vultron-specific extension
    fields that were previously defined only in the wire layer. Concrete
    actor types inherit from this base and add a concrete ``type_``
    discriminator.

    Note: inbox and outbox are simple string URIs representing the
    actor's ActivityStreams collection endpoints. Queue persistence is
    delegated to the DataLayer, accessed via DataLayer.  An endpoint is
    absent unless the profile states it: a record of a peer holds only what
    the peer's profile supplied, and an address derived from the id would be
    a value nobody asserted (AKM-02-006, ADR-0159).  A hosted actor states its
    own endpoints when it is created (:func:`hosted_endpoints`), so the
    profile it publishes carries both, as ActivityPub requires (ISSUE-3616).
    """

    model_config = ConfigDict(
        populate_by_name=True,
        validate_by_name=True,
    )

    #: A profile describes an actor, not an act made at a moment, and many
    #: servers serve one without ``published`` (CLP-15-011).
    _received_without_published: ClassVar[bool] = True

    inbox: NonEmptyString | None = None
    outbox: NonEmptyString | None = None

    @field_validator("inbox", "outbox", mode="before")
    @classmethod
    def _coerce_collection_to_uri(cls, v: object) -> str | None:
        """Hold an endpoint as the address it names (:func:`endpoint_uri`).

        When reading back from storage, inbox/outbox may be stored as a full
        collection dict (from wire-layer as_Service/as_Actor) rather than a
        plain string URI.  An arrival naming no address reads as ``None``, so
        the field is never an empty string (CS-08-001): a blank is absence on
        arrival, as a blank timestamp is on the wire, not a fault that would
        refuse the whole message carrying the actor.
        """
        return endpoint_uri(v)

    preferred_username: NonEmptyString | None = None
    endpoints: ActorEndpoints | None = None
    embargo_policy: EmbargoPolicy | None = Field(
        default=None,
        description=(
            "The actor's published embargo policy, carried inline as part of"
            " the profile (EP-01-001)."
        ),
        json_schema_extra=vultron_property(
            (
                "The embargo policy an actor publishes in its profile: an "
                "EmbargoPolicy object"
            ),
            PropertyValueKind.PLAIN,
        ),
    )

    assertion_method: list[Multikey] = Field(
        default_factory=list,
        exclude_if=is_empty,
        description=(
            "The public keys that verify this actor's proofs, each a"
            " Multikey whose controller is this actor (ENC-01-002). The"
            " actor this node hosts publishes its own when its profile is"
            " served, and a profile fetched from a peer keeps the peer's."
            " A profile embedded in a received activity loses its keys at"
            " parse (SIG-02-004)."
        ),
    )

    @field_validator("assertion_method", mode="before")
    @classmethod
    def _one_key_as_a_list(cls, v: object) -> object:
        """Read a single key object as a one-key list.

        JSON-LD lets a profile state one ``assertionMethod`` entry without a
        list around it, and FEP-8b32 examples do; both forms name the same
        keys.
        """
        if isinstance(v, (dict, Multikey)):
            return [v]
        return v

    @model_validator(mode="after")
    def _keys_belong_to_this_actor(self) -> Self:
        """Refuse a profile that lists another actor's key, or one key twice.

        A verifier takes an author's key only from the author's profile
        (SIG-02-001), so every key listed there must be controlled by the
        profile's own actor; a key controlled by someone else would let that
        actor sign as this one.  A key id listed twice could resolve to two
        different public keys.
        """
        problems = [
            f"assertionMethod key {key.id_!r} is controlled by"
            f" {key.controller!r}, not by the profile's actor {self.id_!r}"
            for key in self.assertion_method
            if key.controller != self.id_
        ]
        key_ids = [key.id_ for key in self.assertion_method]
        problems.extend(
            f"assertionMethod lists key {key_id!r} more than once"
            for key_id in sorted({k for k in key_ids if key_ids.count(k) > 1})
        )
        if problems:
            raise ValueError("; ".join(problems) + " (ENC-01-002, SIG-02-001)")
        return self

    @field_validator("embargo_policy", mode="before")
    @classmethod
    def _refuse_policy_reference(cls, v: object) -> object:
        """Refuse a policy named by URL, the pre-#4027 stored shape (EP-01-001).

        The old embargo-policy PUT stored the policy as a free-standing
        record and put its URL on the actor.  The policy is now a field of
        the profile, so a URL is refused with a message saying so, rather
        than a bare type error; a store written before the change must be
        reset, because no silent conversion is made.
        """
        if isinstance(v, str):
            raise ValueError(  # noqa: TRY004 — Pydantic needs ValueError
                f"embargoPolicy is a reference ({v!r}), but the policy must be"
                " carried inline in the actor profile (EP-01-001); an actor"
                " record stored by the pre-#4027 embargo-policy PUT holds this"
                " shape, and its store must be reset"
            )
        return v

    @model_validator(mode="after")
    def _embargo_policy_names_this_actor(self) -> Self:
        """Refuse a profile carrying another actor's policy (EP-01-001).

        The policy is a field of the profile, so the actor it applies to is
        the profile's own.  A profile whose ``embargoPolicy.attributedTo`` names
        someone else would hand that actor's terms to whoever reads this
        profile as its owner's actor default (CP-01-010).
        """
        policy = self.embargo_policy
        if policy is not None and policy.attributed_to != self.id_:
            raise ValueError(
                f"embargoPolicy.attributedTo {policy.attributed_to!r} differs"
                f" from the profile id {self.id_!r}: an actor profile carries"
                " only its own embargo policy (EP-01-001, CP-01-010)"
            )
        return self


class VultronPerson(CoreActor):
    """Core domain model for a Person actor."""

    model_config = ConfigDict(
        populate_by_name=True,
        validate_by_name=True,
        validate_by_alias=True,
    )
    type_: Literal[VultronActorType.PERSON] = Field(
        default=VultronActorType.PERSON,
        validation_alias="type",
        serialization_alias="type",
    )


class VultronOrganization(CoreActor):
    """Core domain model for an Organization actor."""

    model_config = ConfigDict(
        populate_by_name=True,
        validate_by_name=True,
        validate_by_alias=True,
    )
    type_: Literal[VultronActorType.ORGANIZATION] = Field(
        default=VultronActorType.ORGANIZATION,
        validation_alias="type",
        serialization_alias="type",
    )


class VultronService(CoreActor):
    """Core domain model for a Service actor."""

    model_config = ConfigDict(
        populate_by_name=True,
        validate_by_name=True,
        validate_by_alias=True,
    )
    type_: Literal[VultronActorType.SERVICE] = Field(
        default=VultronActorType.SERVICE,
        validation_alias="type",
        serialization_alias="type",
    )


class VultronApplication(CoreActor):
    """Core domain model for an Application actor."""

    model_config = ConfigDict(
        populate_by_name=True,
        validate_by_name=True,
        validate_by_alias=True,
    )
    type_: Literal[VultronActorType.APPLICATION] = Field(
        default=VultronActorType.APPLICATION,
        validation_alias="type",
        serialization_alias="type",
    )


class VultronGroup(CoreActor):
    """Core domain model for a Group actor."""

    model_config = ConfigDict(
        populate_by_name=True,
        validate_by_name=True,
        validate_by_alias=True,
    )
    type_: Literal[VultronActorType.GROUP] = Field(
        default=VultronActorType.GROUP,
        validation_alias="type",
        serialization_alias="type",
    )


class HostedEndpoints(TypedDict):
    """The ``inbox`` and ``outbox`` keyword arguments of a hosted actor."""

    inbox: str
    outbox: str


def hosted_endpoints(actor_id: str) -> HostedEndpoints:
    """The ``inbox`` and ``outbox`` a hosted actor states in its own profile.

    For the actor this node hosts, and only for it: the node routes
    ``{actor_id}/inbox`` and ``{actor_id}/outbox``, so they are values the
    actor knows.  For a peer the same addresses would be guesses
    (AKM-02-006); delivery falls back to the derived inbox address itself
    when it holds none (OX-12-010).
    """
    return HostedEndpoints(
        inbox=f"{actor_id}/inbox", outbox=f"{actor_id}/outbox"
    )


__all__ = [
    "CoreActor",
    "HostedEndpoints",
    "VultronApplication",
    "VultronGroup",
    "VultronOrganization",
    "VultronPerson",
    "VultronService",
    "endpoint_uri",
    "hosted_endpoints",
]
