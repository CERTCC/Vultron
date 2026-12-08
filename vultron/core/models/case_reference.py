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

"""Domain representation of a typed external reference on a VulnerabilityCase.

A ``CaseReference`` is an ``as:Object`` with its own id, so it can be offered,
admitted and ledgered (CM-34).  Its ``url`` holds an ``as:Link``
(:class:`CaseReferenceLink`): the Link's ``href`` is the referenced resource,
and its ``rel`` values say what kind of resource it is.  Those values are the
CVE JSON schema reference tags written as RFC 8288 link relation types
(``notes/as2-vocabulary-alignment.md`` § "CaseReference Holds a Link").

The reference also states whether its resource is public (``public``) and
whether it discloses the vul (``discloses_vul``), as the participant that
offers it judges them (ADR-0228, CM-05-022, CM-05-024).  A Link may name a
case Note by its id, so a mitigation or detection written as a Note becomes a
tagged, not-public reference (CM-05-027).
"""

from datetime import datetime
from types import MappingProxyType
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)
from pydantic.alias_generators import to_camel

from vultron.core.models.base import (
    CoreObject,
    NonEmptyString,
    PropertyValueKind,
    ValidatedAssignmentMixin,
    vultron_property,
)

#: Where Vultron's extension link relation types live.  RFC 8288 § 2.1.2
#: writes a relation type that IANA has not registered as a URI.
CASE_REFERENCE_REL_NAMESPACE = "https://certcc.github.io/Vultron/ns/rel/"

#: The CVE JSON schema reference tags that IANA registers as link relation
#: types; RFC 8288 § 2.1.1 writes those as their bare name.
_IANA_REGISTERED_CVE_TAGS = frozenset({"related"})

#: The CVE JSON schema reference tag vocabulary.
CVE_REFERENCE_TAGS = frozenset(
    {
        "broken-link",
        "customer-entitlement",
        "exploit",
        "government-resource",
        "issue-tracking",
        "mailing-list",
        "mitigation",
        "not-applicable",
        "patch",
        "permissions-required",
        "media-coverage",
        "product",
        "related",
        "release-notes",
        "signature",
        "technical-description",
        "third-party-advisory",
        "vendor-advisory",
        "vdb-entry",
    }
)

#: Each CVE reference tag and the link relation type it is written as: the
#: bare name when IANA registers it, a URI under
#: :data:`CASE_REFERENCE_REL_NAMESPACE` otherwise (RFC 8288 § 2.1).
CVE_REFERENCE_TAG_RELS: MappingProxyType[str, str] = MappingProxyType(
    {
        tag: (
            tag
            if tag in _IANA_REGISTERED_CVE_TAGS
            else f"{CASE_REFERENCE_REL_NAMESPACE}{tag}"
        )
        for tag in sorted(CVE_REFERENCE_TAGS)
    }
)

#: The ``rel`` values a case reference's Link may carry.
CASE_REFERENCE_REL_VOCABULARY = frozenset(CVE_REFERENCE_TAG_RELS.values())

#: Fields a parsed Link model may have set that say nothing about the
#: reference: the JSON-LD context it arrived with.
_IGNORED_PARSED_LINK_FIELDS = frozenset({"context_"})


def _wire_name(model: type[BaseModel], name: str) -> str:
    """The wire spelling of *model*'s field *name*, or *name* itself when
    *model* declares no such field (an ``extra`` key)."""
    field = model.model_fields.get(name)
    if field is None:
        return name
    return field.serialization_alias or field.alias or name


def _wire_names(model: type[BaseModel], names: set[str]) -> list[str]:
    """The wire spellings of *model*'s fields *names*, sorted."""
    return sorted(_wire_name(model, name) for name in names)


class CaseReferenceLink(ValidatedAssignmentMixin, BaseModel):
    """The ``as:Link`` a :class:`CaseReference` holds in its ``url``.

    Link properties describe the reference, not the resource (AS2 Core
    § 4.2), so this is a value with no id of its own.

    Fields:
        href: The referenced resource's URL.
        name: Optional human-readable title for the resource.
        media_type: Optional MIME type of the resource (wire ``mediaType``).
        rel: The link relation types, drawn from
            :data:`CASE_REFERENCE_REL_VOCABULARY`.  AS2 ``rel`` is not
            functional, so it is a list; empty when the kind is unknown.
    """

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )

    type_: Literal["Link"] = Field(
        default="Link",
        validation_alias="type",
        serialization_alias="type",
    )
    href: NonEmptyString = Field(
        ...,
        description="URL of the referenced resource",
    )
    name: NonEmptyString | None = Field(
        default=None,
        description="Human-readable title for the referenced resource",
    )
    media_type: NonEmptyString | None = Field(
        default=None,
        description="MIME type of the referenced resource",
    )
    rel: list[NonEmptyString] = Field(
        default_factory=list,
        description="Link relation types: CVE reference tags as RFC 8288 rels",
    )

    @model_validator(mode="before")
    @classmethod
    def _read_parsed_link(cls, data: object) -> object:
        """Read a Link the parse edge already validated into another model.

        The parser turns every inline ``{"type": "Link"}`` into the wire Link
        class before the parent object validates (ISSUE-3217), so a received
        reference's ``url`` arrives here as that model, not as a dict.  Only
        the fields the sender gave are read, under their wire names.  The
        parse edge's unknown-key walk has already set aside, and reported,
        every key this class does not hold (MV-11-003), so a model that still
        carries one was built in-process: that is a bug, refused as
        ``extra="forbid"`` refuses the same key in a dict.

        A field set to ``None`` gives nothing: a received Link that omits its
        ``id`` is built with the ``id`` explicitly ``None`` so that none is
        minted for it (OID-01-013, OID-01-014), and that absence is not a key
        this class must refuse.
        """
        if not isinstance(data, BaseModel) or isinstance(data, cls):
            return data
        given = {
            name
            for name in data.model_fields_set
            if getattr(data, name) is not None
        } - _IGNORED_PARSED_LINK_FIELDS
        unheld = given - set(cls.model_fields)
        if unheld:
            raise ValueError(
                "A case reference's Link holds only "
                f"{_wire_names(cls, set(cls.model_fields))}; it was given "
                f"{_wire_names(type(data), unheld)}"
            )
        return {
            _wire_name(type(data), name): getattr(data, name) for name in given
        }

    @field_validator("rel", mode="before")
    @classmethod
    def _rel_as_list(cls, v: object) -> object:
        # AS2 ``rel`` is not functional: a sender may give one value as a
        # bare string or several as an array.  Both read as a list.
        return [v] if isinstance(v, str) else v

    @field_validator("rel")
    @classmethod
    def _validate_rel(cls, v: list[str]) -> list[str]:
        # Each value is already a ``NonEmptyString`` (CS-08-002); only the
        # vocabulary check remains, and every bad value is named (EH-07-001).
        unknown = [
            rel for rel in v if rel not in CASE_REFERENCE_REL_VOCABULARY
        ]
        if unknown:
            raise ValueError(
                f"Invalid rel value(s) {unknown}. Each must be one of: "
                f"{sorted(CASE_REFERENCE_REL_VOCABULARY)}"
            )
        return v


class CaseReference(CoreObject):
    """Domain representation of a typed external reference for a case.

    Links to a resource, outside the case (e.g., an advisory, a patch, a
    vendor bulletin) or a Note of the case (CM-05-027), rather than
    embedding its content.  The reference is an
    object with its own id; what it points at, and what kind of resource
    that is, live on the :class:`CaseReferenceLink` in ``url``.

    ``type_`` is ``"CaseReference"`` so this class auto-registers in
    :data:`CORE_VOCABULARY` and round-trips through the DataLayer.

    Fields:
        url: Required ``as:Link`` to the referenced resource (CM-05-005).
            Its ``href`` may be the id of a Note of the same case
            (CM-05-027).
        name: Optional human-readable title for the reference.
        public: Required: whether the referenced resource is public
            (CM-05-022, CM-05-023).
        discloses_vul: Whether the resource discloses the vul, that is,
            would let an adversary reproduce it in short order; knowing only
            that a product has a problem does not.  Only a public resource
            discloses, and an omitted one reads as not disclosing (CM-05-024
            to CM-05-026).
    """

    # Every author states it (ADR-0176), and a receiver refuses a received
    # one without it (CLP-15-011).
    published: datetime

    type_: Literal["CaseReference"] = Field(
        default="CaseReference",
        validation_alias="type",
        serialization_alias="type",
    )
    # AS2 ranges ``url`` over a URI or a Link; ``CoreObject`` declares only
    # the URI branch, and a reference narrows it to the Link branch.
    url: CaseReferenceLink = Field(
        ...,
        description="Link to the resource, external or a Note of the case",
    )
    name: NonEmptyString | None = Field(
        default=None,
        description="Human-readable title for the reference",
    )
    # The offerer states it, and nothing reads a default into an unstated
    # one (CM-05-023).
    public: bool = Field(
        json_schema_extra=vultron_property(
            "Whether the resource a case reference points at is public",
            PropertyValueKind.PLAIN,
        ),
    )
    discloses_vul: bool = Field(
        default=False,
        json_schema_extra=vultron_property(
            (
                "Whether the public resource a case reference points at "
                "would let an adversary reproduce the vulnerability in short "
                "order"
            ),
            PropertyValueKind.PLAIN,
        ),
    )

    @model_validator(mode="after")
    def _discloses_only_when_public(self) -> CaseReference:
        """Refuse a reference that claims a resource it calls not public
        discloses the vul: only a published resource discloses (CM-05-026).
        """
        require_disclosure_only_when_public(self.public, self.discloses_vul)
        return self


def require_disclosure_only_when_public(
    public: bool, discloses_vul: bool
) -> None:
    """Refuse a disclosure claim on a resource said not to be public.

    Only a published resource can let an adversary reproduce the vul, so a
    reference, or a request that builds one, stating both is refused
    (CM-05-026).

    Raises:
        ValueError: *discloses_vul* is true and *public* is false.
    """
    if discloses_vul and not public:
        raise ValueError(
            "a case reference whose resource is not public cannot"
            " disclose the vulnerability (CM-05-026)"
        )


__all__ = [
    "CASE_REFERENCE_REL_NAMESPACE",
    "CASE_REFERENCE_REL_VOCABULARY",
    "CVE_REFERENCE_TAGS",
    "CVE_REFERENCE_TAG_RELS",
    "CaseReference",
    "CaseReferenceLink",
    "require_disclosure_only_when_public",
]
