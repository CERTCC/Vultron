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

"""The profiles a case is cut by for a projection (ADR-0219).

A **projection** is a document a participant makes from its replica of a
case, for a reader outside the protocol.  It is made in two steps: the call
site's profile cuts the case and its ledger into a
:class:`~vultron.core.models.case_preview.CasePreview`, and a renderer
translates only that preview into one format.  The profile decides what may
leave the case, for every format; a renderer decides only what its format can
express.  So nothing here names a format.

A :class:`ProjectionProfile` is the field profile of ADR-0217
(:data:`~vultron.core.models.case_preview_profile.CasePreviewProfile`), one
operation for every case field, plus what it does with the case ledger, which
is not a case field.  Each call site uses one fixed profile:

- :data:`PUBLIC_PROFILE`, at the draft step of the publication pipeline:
  the facts of a public advisory, with no ledger and no embargo register;
  it names no participant but the vendors whose records hold products, its
  current case status shows only its PXA state, and it shows only the
  references whose resource is public (CM-05-022).
- :data:`JOINED_PROFILE`, at the operator's request for a document to give a
  party outside Vultron: what a joined participant sees, without the case
  bookkeeping.

Each profile also names the distribution label of the documents it cuts for
and its own versioned name, which a document's identity derives from.  The
version is bumped whenever a change to the profile, or to a renderer, changes
what a projection holds.

A vendor's products and the authored product statuses about them sit on its
participant record (ADR-0220), and each profile shows them apart from that
record: the public profile substitutes each vendor record that holds products
with the record cut to its products and statuses (:func:`product_records`),
and both profiles name whose statuses they show (:class:`StatementAuthors`),
the vendor's and the projecting actor's own or every author's.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from vultron.core.models.base import CoreObject
from vultron.core.models.case.vulnerability_case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_preview_profile import (
    CasePreviewProfile,
    PreviewFieldRule,
    PreviewOperation,
    Substitution,
    current_status,
    held_current_status,
    preview_type,
)
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.preview_object import PreviewObject, to_loose
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.models.wire_keys import wire_key
from vultron.enums.roles import CVDRole
from vultron.primitives import same_actor_id

_OP = PreviewOperation
_ANY = frozenset(PreviewOperation)


class DistributionLabel(StrEnum):
    """The Traffic Light Protocol label a projection is shared under.

    The FIRST TLP 2.0 labels.  The label belongs to the document only; how a
    label appears inside Vultron is a separate question (#5133).
    """

    CLEAR = "CLEAR"
    GREEN = "GREEN"
    AMBER = "AMBER"
    AMBER_STRICT = "AMBER+STRICT"
    RED = "RED"


#: The acts whose ledger entries the joined profile keeps: the coordination
#: events a reader outside the protocol can read as events, by the crosswalk
#: concept mapping (``docs/reference/csaf_crosswalk/concept_mapping.md``).
#: Every other entry records case bookkeeping and is left out.
JOINED_LEDGER_ACTS: frozenset[str] = frozenset(
    semantics.value
    for semantics in (
        MessageSemantics.SUBMIT_REPORT,
        MessageSemantics.VALIDATE_REPORT,
        MessageSemantics.INVALIDATE_REPORT,
        MessageSemantics.ENGAGE_CASE,
        MessageSemantics.ACTIVATE_EMBARGO_ON_CASE,
        MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE,
        MessageSemantics.REJECT_INVITE_TO_EMBARGO_ON_CASE,
    )
)

#: What a kept ledger entry shows of itself.  Its ``payloadSnapshot`` is cut
#: separately (:data:`SHOWN_PAYLOAD_KEYS`); its chain links and receipt time
#: are bookkeeping.
SHOWN_ENTRY_FIELDS = (
    "context",
    "log_index",
    "log_object_id",
    "semantic_type",
    "entry_hash",
    "published",
    "payload_snapshot",
)

#: What a kept entry shows of the activity it records: who acted, toward
#: whom, when, and which act it answers.  The activity's ``object``,
#: ``target`` and any other member are left out, because the snapshot holds
#: the activity verbatim, and a value the profile withholds elsewhere, such
#: as the case bookkeeping or another participant's report, could otherwise
#: leave the case inside it (ADR-0219).
SHOWN_PAYLOAD_KEYS = (
    "id",
    "type",
    "actor",
    "to",
    "published",
    wire_key("in_reply_to"),
)

#: The kept payload members that name other objects.  Each is cut to the ids
#: it names, so an object the activity embeds there is not carried whole.
_REFERENCE_KEYS = frozenset({"actor", "to", wire_key("in_reply_to")})


class StatementAuthors(StrEnum):
    """Whose authored product statuses a profile shows (ADR-0220).

    A vendor's record holds every author's statuses of its products side by
    side; a profile names which of them a projection shows, as it names its
    distribution label.
    """

    #: The vendor's own statuses and the projecting actor's, so the
    #: projection names no other participant (ADR-0218).
    VENDOR_AND_PROJECTOR = "vendor-and-projector"
    #: Every author's statuses.
    EVERY_AUTHOR = "every-author"


def _shows_statement(
    record: CaseParticipant, author: str, projector: str
) -> bool:
    """Whether *author*'s status on *record* is the vendor's own or the
    projecting actor's."""
    vendor = record.attributed_to
    return (vendor is not None and same_actor_id(author, vendor)) or (
        same_actor_id(author, projector)
    )


def _vendor_and_projector_statements(
    record: CaseParticipant, projector: str
) -> CaseParticipant:
    """A copy of *record* holding only the product statuses its vendor or
    *projector* authored."""
    return record.model_copy(
        update={
            "product_statuses": [
                status
                for status in record.product_statuses
                if _shows_statement(record, status.attributed_to, projector)
            ]
        }
    )


@dataclass(frozen=True)
class ProjectionProfile:
    """The profile one call site cuts a case by for a projection (ADR-0219).

    Attributes:
        name: The versioned name, such as ``public-v3``.  A projection's
            identity derives from it, so it changes whenever the profile or a
            renderer changes what a projection holds.
        distribution: The label every document cut by this profile is shared
            under.
        fields: One operation for every case field (ADR-0217).
        ledger_acts: The semantic types whose ledger entries the preview
            keeps, each cut to :data:`SHOWN_ENTRY_FIELDS` and
            :data:`SHOWN_PAYLOAD_KEYS`; ``None`` to omit the ledger.
        statement_authors: Whose authored product statuses a vendor record
            shows (:meth:`shown_statements`); the vendor's and the projecting
            actor's own unless the profile says every author's.

    Raises:
        ValueError: When *fields* does not name every case field, so a cut
            would have to guess (ADR-0219).
    """

    name: str
    distribution: DistributionLabel
    fields: CasePreviewProfile
    ledger_acts: frozenset[str] | None = None
    statement_authors: StatementAuthors = StatementAuthors.VENDOR_AND_PROJECTOR

    def __post_init__(self) -> None:
        unclassified = sorted(
            set(VulnerabilityCase.model_fields) - set(self.fields)
        )
        if unclassified:
            raise ValueError(
                f"projection profile {self.name!r} has no row for"
                f" {unclassified} (ADR-0219)"
            )

    @property
    def ledger_operation(self) -> PreviewOperation:
        """What the profile does with the ledger list: omit it, or
        substitute the entries it keeps."""
        return _OP.OMIT if self.ledger_acts is None else _OP.SUBSTITUTE

    def shown_statements(
        self, case: VulnerabilityCase, projector: str
    ) -> VulnerabilityCase:
        """A copy of *case* whose vendor records hold only the authored
        product statuses this profile shows (:attr:`statement_authors`).

        *projector* is the projecting actor's id.  A record the case holds
        only by id is left as it is: it shows nothing.  *case* is not
        changed.
        """
        if self.statement_authors is StatementAuthors.EVERY_AUTHOR:
            return case
        participants = [
            (
                _vendor_and_projector_statements(record, projector)
                if isinstance(record, CaseParticipant)
                else record
            )
            for record in case.case_participants
        ]
        return case.model_copy(update={"case_participants": participants})

    def cut_ledger(
        self, ledger: Sequence[CaseLedgerEntry]
    ) -> list[PreviewObject] | None:
        """The entries of *ledger* this profile keeps, each cut, in order.

        ``None`` when the profile omits the ledger or keeps none of its
        entries: a list that cannot be empty is left out, never marked.
        """
        if self.ledger_acts is None:
            return None
        kept = [
            _cut_entry(entry)
            for entry in ledger
            if entry.semantic_type in self.ledger_acts
        ]
        return kept or None


def named_id(value: object) -> str | None:
    """The id *value* names: itself when a non-empty string, else an
    object's ``id``; ``None`` when it names none."""
    if isinstance(value, Mapping):
        value = value.get("id")
    return value if isinstance(value, str) and value else None


def _ids_only(value: object) -> str | list[str] | None:
    """*value*, one reference or a list of them, cut to the ids it names."""
    if isinstance(value, list):
        named = [named_id(item) for item in value]
        return [item for item in named if item is not None] or None
    return named_id(value)


def _cut_entry(entry: CaseLedgerEntry) -> PreviewObject:
    """*entry* as a projection shows it: its coordinates, its act's label
    and the envelope of the activity it records, its references cut to
    ids."""
    payload: dict[str, object] = {}
    for key in SHOWN_PAYLOAD_KEYS:
        value = entry.payload_snapshot.get(key)
        if key in _REFERENCE_KEYS:
            value = _ids_only(value)
        if value is not None:
            payload[key] = value
    return to_loose(
        entry.model_copy(update={"payload_snapshot": payload}),
        SHOWN_ENTRY_FIELDS,
    )


#: The fields of the current case status a public projection shows: the
#: status itself and its public, exploit and attack (PXA) state.  Its EM
#: state and its author are left out, as the public profile leaves out the
#: embargo register and the Case Owner.
PUBLIC_STATUS_FIELDS = ("type_", "id_", "context", "published", "pxa")


def public_status(case: VulnerabilityCase) -> object:
    """The case's statuses reduced to the current one, cut to
    :data:`PUBLIC_STATUS_FIELDS`.

    Raises:
        VultronActivityConstructionError: When the case holds no status
            object to show, only ids.
    """
    return [to_loose(held_current_status(case), PUBLIC_STATUS_FIELDS)]


#: The fields of a vendor record the public profile shows: the vendor, by
#: its actor and name, and its products and the statuses the profile shows
#: (ADR-0220).  Its roles, statuses, consent rows and removal fact are left
#: out, as the public profile leaves out the participants.
PRODUCT_RECORD_FIELDS = (
    "type_",
    "id_",
    "attributed_to",
    "name",
    "products",
    "product_statuses",
)


def product_records(case: VulnerabilityCase) -> object:
    """Each held VENDOR record of *case* that holds products, cut to
    :data:`PRODUCT_RECORD_FIELDS`; ``None`` when no record holds any, so the
    field is left out.  A record held only by id names no products."""
    records = [
        to_loose(record, PRODUCT_RECORD_FIELDS)
        for record in case.case_participants
        if isinstance(record, CaseParticipant)
        and CVDRole.VENDOR in record.case_roles
        and record.products
    ]
    return records or None


def _public_only(
    references: Sequence[str | CaseReference],
) -> list[CaseReference]:
    """The held references in *references* whose resource is public.

    A reference held by id alone states no marker the profile can read, so
    it is left out with the not-public ones (CM-05-022).
    """
    return [
        reference
        for reference in references
        if isinstance(reference, CaseReference) and reference.public
    ]


def public_references(case: VulnerabilityCase) -> object:
    """The case's references whose resource is public (CM-05-022).

    A public advisory shows what is published, not a workaround the
    participants hold, a participant-only page or a case Note.
    """
    return [to_loose(ref) for ref in _public_only(case.case_references)]


def public_items(case: VulnerabilityCase) -> object:
    """The case's items, each with only its public references (CM-05-022).

    An item held by id alone holds no references to cut, so it shows as
    held.
    """
    return [
        to_loose(
            item.model_copy(
                update={"references": _public_only(item.references)}
            )
        )
        if isinstance(item, VulnerabilityItem)
        else item
        for item in case.vulnerability_items
    ]


def _substitute(substitution: Substitution) -> PreviewFieldRule:
    """A row a projection may cut any way; it applies *substitution*."""
    return PreviewFieldRule(
        permitted=_ANY, chosen=_OP.SUBSTITUTE, substitution=substitution
    )


#: A row a projection may cut any way; it shows the value as held.
_INCLUDE = PreviewFieldRule(permitted=_ANY, chosen=_OP.INCLUDE)
#: A row a projection may cut any way; it leaves the field out.
_OMIT = PreviewFieldRule(permitted=_ANY, chosen=_OP.OMIT)

#: The rows the two profiles share, as the field-group table of
#: ``notes/csaf-projection.md`` lists them.  A projection is not carried in
#: a case reference, so its preview names the case by its own ``id``.
_SHARED_ROWS: dict[str, PreviewFieldRule] = {
    "id_": _INCLUDE,
    "type_": _substitute(preview_type),
    "context_": _OMIT,
    "name": _INCLUDE,
    "summary": _INCLUDE,
    "published": _INCLUDE,
    "updated": _INCLUDE,
    "vulnerability_items": _INCLUDE,
    "case_references": _INCLUDE,
    "case_statuses": _substitute(current_status),
    "ledger_position": _INCLUDE,
    "stub_summary": _OMIT,
    "actor_participant_index": _OMIT,
    "pending_embargo_proposal_index": _OMIT,
    "genesis_hash": _OMIT,
    "parent_cases": _OMIT,
    "child_cases": _OMIT,
    "sibling_cases": _OMIT,
}

#: The rows in which the two profiles differ: the public one omits each,
#: and the joined one includes each.
_JOINED_ONLY = (
    "content",
    "notes",
    "vulnerability_reports",
    "attributed_to",
    "embargo_register",
    "case_participants",
)


def _profile_rows(
    overrides: Mapping[str, PreviewFieldRule],
) -> CasePreviewProfile:
    """The shared rows with *overrides*, then every other AS2 property an
    object carries, omitted."""
    rows = {**_SHARED_ROWS, **overrides}
    return MappingProxyType(
        {
            **rows,
            **{
                name: _OMIT
                for name in CoreObject.model_fields
                if name not in rows
            },
        }
    )


#: The profile of the publication pipeline's draft step (ADR-0219).  Its
#: participants are only the vendor records that hold products, each cut to
#: its products and the vendor's and the projecting actor's own statuses
#: (ADR-0220).  ``v2``: products and product statuses render.  ``v3``:
#: only public references show, on the case and on its items (CM-05-022).
PUBLIC_PROFILE = ProjectionProfile(
    name="public-v3",
    distribution=DistributionLabel.CLEAR,
    fields=_profile_rows(
        {
            **{name: _OMIT for name in _JOINED_ONLY},
            "case_participants": _substitute(product_records),
            "case_statuses": _substitute(public_status),
            "case_references": _substitute(public_references),
            "vulnerability_items": _substitute(public_items),
        }
    ),
    statement_authors=StatementAuthors.VENDOR_AND_PROJECTOR,
)

#: The profile of the operator's request for a document to give a party
#: outside Vultron (ADR-0219).  It shows every author's product statuses
#: (ADR-0220).  ``v3``: products and product statuses render.
JOINED_PROFILE = ProjectionProfile(
    name="joined-v3",
    distribution=DistributionLabel.AMBER_STRICT,
    fields=_profile_rows({name: _INCLUDE for name in _JOINED_ONLY}),
    ledger_acts=JOINED_LEDGER_ACTS,
    statement_authors=StatementAuthors.EVERY_AUTHOR,
)


__all__ = [
    "JOINED_LEDGER_ACTS",
    "JOINED_PROFILE",
    "PRODUCT_RECORD_FIELDS",
    "PUBLIC_PROFILE",
    "PUBLIC_STATUS_FIELDS",
    "SHOWN_ENTRY_FIELDS",
    "SHOWN_PAYLOAD_KEYS",
    "DistributionLabel",
    "ProjectionProfile",
    "StatementAuthors",
    "named_id",
    "product_records",
    "public_items",
    "public_references",
    "public_status",
]
