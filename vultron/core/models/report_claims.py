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

"""What a document attached to a report claims, read into a format-neutral form.

A sender may attach a structured document to a ``VulnerabilityReport``, such as
a CSAF 2.1 document (CSAF-01-001).  The wire edge reads it (for CSAF,
:mod:`vultron.wire.csaf.reader`) and hands core a :class:`ClaimsReading`:
the schema verdict, the values the document states, and the fields it could
not read.  Core stores no copy of a reading: the report stays exactly as
received (VM-08-002), so a reader that needs the claims reads its attachment
again (CSAF-04-014, CSAF-04-015).  Receipt logs what was read
(CSAF-04-011); the side that turns the document into case inputs, the
receiver's conversion or else case creation, logs what became of each value
(CSAF-04-012).

The models name what a value *means* to a case, not where a format keeps it,
so a reader for another format (CVE JSON, OSV) fills the same types.  Every
value here is one the document states: a field the document omits is absent,
never a default its schema declares (CSAF-02-005).  An absent scalar is
``None`` because "not stated" is a different fact from any value; an absent
list is empty.
"""

import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    field_serializer,
    model_validator,
)
from pydantic_core import to_json

from vultron.core.models._helpers import (
    format_timestamp,
    timestamp_serializer,
)
from vultron.core.models.attached_document import AttachedDocument
from vultron.core.models.base import (
    NonEmptyString,
    ValidatedAssignmentMixin,
)
from vultron.core.models.csaf import (
    Flag,
    ProductIdentificationHelper,
    Remediation,
)
from vultron.core.models.product import ProductBranch, require_branch_path
from vultron.core.models.product_status import (
    ProductStatusList,
    require_one_statement,
)
from vultron.core.models.vulnerability_item import (
    CveId,
    NoteCategory,
    require_cve_entry_format,
)
from vultron.errors import VultronValidationError


class SchemaVerdict(StrEnum):
    """The result of checking an attached document against its schema.

    A closed set of two (CSAF-04-001).  Neither value says the document is
    valid in its format: a schema leaves most of a format's rules unchecked,
    so a document can pass it and still break them (CSAF-04-002).
    """

    SCHEMA_VALID = "schema-valid"
    SCHEMA_INVALID = "schema-invalid"


class ClaimOutcome(StrEnum):
    """What became of one value a document claimed (CSAF-04-012).

    A value is ``DISPLAY_ONLY`` until a case input uses it: reading a document
    changes no case data.  Case creation makes a value ``APPLIED`` when it
    fills a case input, or ``OVERRIDDEN`` when a Vultron field states the same
    thing and wins (CSAF-02-003).
    """

    APPLIED = "applied"
    OVERRIDDEN = "overridden"
    DISPLAY_ONLY = "display-only"


class _ClaimsModel(ValidatedAssignmentMixin):
    """Immutable, closed base for the claims value objects."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class SchemaError(_ClaimsModel):
    """One schema error: where in the document, and what the schema refused."""

    path: NonEmptyString
    message: NonEmptyString


class SkippedClaim(_ClaimsModel):
    """A field the reader found in the document but could not read.

    A schema-invalid document is read one field at a time, and each field that
    cannot be read is skipped and named here (CSAF-04-003).
    """

    path: NonEmptyString
    reason: NonEmptyString


class ClaimedReference(_ClaimsModel):
    """A reference the document states: a URL and what it points to.

    ``category`` is ``None`` when the document leaves it out, even where the
    schema declares a default for it (CSAF-02-005).
    """

    url: NonEmptyString
    summary: NonEmptyString | None = None
    category: NonEmptyString | None = None


class ClaimedAcknowledgment(_ClaimsModel):
    """A party the document thanks: its people, organization and why."""

    names: list[NonEmptyString] = Field(default_factory=list)
    organization: NonEmptyString | None = None
    summary: NonEmptyString | None = None

    @model_validator(mode="after")
    def _states_something(self) -> ClaimedAcknowledgment:
        if not (self.names or self.organization or self.summary):
            raise ValueError("an acknowledgment names no one and says nothing")
        return self


class ClaimedVulnerabilityId(_ClaimsModel):
    """One tracking ID the document states: a named system and its label.

    ``text`` is copied as written and never parsed (CM-05-008), except that a
    ``CVE`` entry's must be a CVE ID, as the item it becomes requires
    (CM-05-019).
    """

    system_name: NonEmptyString
    text: NonEmptyString

    @model_validator(mode="after")
    def _cve_entry_has_the_cve_id_format(self) -> ClaimedVulnerabilityId:
        require_cve_entry_format(self.system_name, self.text)
        return self


class ClaimedNote(_ClaimsModel):
    """A note the document states about one vulnerability.

    ``category`` is one of the note categories CSAF 2.1 allows; the reader
    skips a note of any other (CSAF-04-003).
    """

    category: NoteCategory
    text: NonEmptyString
    title: NonEmptyString | None = None
    audience: NonEmptyString | None = None


def same_party_name(left: str, right: str) -> bool:
    """Whether two party names are the same, ignoring case and outer space.

    How a vendor name a document states is compared with an actor's
    ``name`` (CSAF-04-007): the name is the link, and no other spelling of
    it is guessed at.
    """
    return left.strip().casefold() == right.strip().casefold()


class ClaimedProduct(_ClaimsModel):
    """A product the document's product tree names below a vendor branch.

    ``product_id`` is the CSAF token that names the product inside this one
    document, by which its product statuses name it; it is not part of a
    product (CM-36-003).  ``vendor`` is the name of the nearest ``vendor``
    branch above it, and ``branches`` its path below that vendor, each step
    one CSAF branch with its ``category`` and ``name``.  ``name`` and
    ``product_identification_helper`` are the full product name's.  A
    product with no vendor branch above it is not read as one: no vendor's
    record could hold it (CM-36-001).
    """

    product_id: NonEmptyString
    vendor: NonEmptyString
    name: NonEmptyString
    branches: list[ProductBranch] = Field(default_factory=list)
    product_identification_helper: ProductIdentificationHelper | None = None

    @model_validator(mode="after")
    def _a_branch_path(self) -> ClaimedProduct:
        require_branch_path(self.branches)
        return self


class ClaimedProductStatus(_ClaimsModel):
    """What one vulnerability's entry states of one product.

    ``product_status`` names the CSAF product status lists the entry puts
    the product in, by their field names; ``remediations`` and ``flags`` are
    those of the entry that name the product among their ``product_ids``,
    with no ``product_ids`` or ``group_ids`` of their own, since a status is
    about its one product (CM-37-004).  A product the entry puts in lists
    that contradict each other (CSAF test 6.1.6) states nothing the case can
    hold, and the reader skips it (CM-37-005, CSAF-04-003).
    """

    product_id: NonEmptyString
    product_status: list[ProductStatusList] = Field(default_factory=list)
    remediations: list[Remediation] = Field(default_factory=list)
    flags: list[Flag] = Field(default_factory=list)

    @model_validator(mode="after")
    def _one_statement(self) -> ClaimedProductStatus:
        require_one_statement(
            self.product_status, self.remediations, self.flags
        )
        return self


class VulnerabilityClaims(_ClaimsModel):
    """What the document states about one vulnerability.

    ``cve``, ``ids``, ``title``, ``notes`` and ``references`` are the
    vulnerability's identity fields, the ones a vulnerability item takes
    (CM-05-018, CSAF-03-008), as the document states them: ``cve`` is its
    CVE ID, in the format CSAF gives it (CM-05-019), and ``ids`` its other
    tracking IDs, each with the system that names it.  The item keeps the
    CVE ID among its ``ids`` (:func:`ids_from_csaf`).  ``exploitation`` is
    the SSVC Exploitation value key as written (``N``, ``P`` or ``A`` in
    SSVC v2): the wire edge copies
    it as a string, and core maps it onto its own SSVC type, because wire
    code may not import the scoring package (ARCH-22-001).
    ``first_known_exploitation_dates`` lists the exploitation dates of the
    document's entries, in order.  ``product_statuses`` holds what the entry
    states of each product of the document's product tree, one per product,
    in the order the product is first named (ADR-0220).
    """

    cve: CveId | None = None
    ids: list[ClaimedVulnerabilityId] = Field(default_factory=list)
    title: NonEmptyString | None = None
    notes: list[ClaimedNote] = Field(default_factory=list)
    disclosure_date: AwareDatetime | None = None
    exploitation: NonEmptyString | None = None
    first_known_exploitation_dates: list[AwareDatetime] = Field(
        default_factory=list
    )
    references: list[ClaimedReference] = Field(default_factory=list)
    product_statuses: list[ClaimedProductStatus] = Field(default_factory=list)

    _serialize_disclosure_date = timestamp_serializer("disclosure_date")

    @field_serializer(
        "first_known_exploitation_dates", mode="wrap", when_used="json"
    )
    def _serialize_exploitation_dates(
        self, value: Any, handler: SerializerFunctionWrapHandler
    ) -> Any:
        """Write each date in the one fixed form (CS-13-007)."""
        # A lone datetime reaches here only through ``model_construct``, as
        # the CS-13-007 ratchet builds one; validated data is always a list.
        if isinstance(value, datetime):
            return format_timestamp(value)
        if isinstance(value, list):
            return [format_timestamp(item) for item in value]
        return handler(value)


class ReportClaims(_ClaimsModel):
    """What a document attached to a report states, in format-neutral terms.

    ``name`` and ``summary`` are the document's title and its document-level
    summary (or, lacking one, description) text (CSAF-03-007).
    ``document_category`` is the kind of document the format says it is (for
    CSAF, ``document.category``).  ``known_affected_vendors`` names the vendors
    of the products the document lists as known affected, each once, in the
    order first found (CSAF-04-007).  ``products`` are the products its
    product tree names below a vendor branch, in tree order (ADR-0220).

    ``distribution_label`` (the TLP label), ``acknowledgments`` and
    ``involved_parties`` (the parties the document says are involved) set no
    case input; they are read so a human who validates the report sees them
    in the receipt's log (CSAF-04-011).
    """

    document_category: NonEmptyString | None = None
    name: NonEmptyString | None = None
    summary: NonEmptyString | None = None
    distribution_label: NonEmptyString | None = None
    acknowledgments: list[ClaimedAcknowledgment] = Field(default_factory=list)
    involved_parties: list[NonEmptyString] = Field(default_factory=list)
    references: list[ClaimedReference] = Field(default_factory=list)
    vulnerabilities: list[VulnerabilityClaims] = Field(default_factory=list)
    known_affected_vendors: list[NonEmptyString] = Field(default_factory=list)
    products: list[ClaimedProduct] = Field(default_factory=list)

    def products_of(self, vendor_names: Sequence[str]) -> list[ClaimedProduct]:
        """The products whose vendor is one of *vendor_names*, in tree order.

        A vendor name matches by :func:`same_party_name`; no other spelling
        is guessed at, so an actor's link to a vendor branch is a name it
        states (ADR-0220).
        """
        return [
            product
            for product in self.products
            if any(same_party_name(product.vendor, n) for n in vendor_names)
        ]

    def value_paths(self) -> list[str]:
        """Return the path of every value these claims hold, in field order.

        A path names one claimed value, such as ``name``,
        ``references[0]`` or ``vulnerabilities[1].disclosure_date``; an
        outcome names its value by path (CSAF-04-012).  A list contributes
        one path per item.
        """
        return list(self.stated_values())

    def stated_values(self) -> dict[str, object]:
        """Return every value these claims hold, keyed on its path.

        In the order of :meth:`value_paths`; each value is the claim as read,
        a scalar or one list item.  Receipt logs each one (CSAF-04-011).
        """
        values = _model_values(self, "")
        for index, vul in enumerate(self.vulnerabilities):
            values.update(_model_values(vul, f"vulnerabilities[{index}]."))
        return values


def claim_text(value: object) -> str:
    """*value*, one of :meth:`ReportClaims.stated_values`, as JSON text.

    The form a log line shows a claimed value in (CSAF-04-011, CSAF-04-012):
    a string quoted, a date in its JSON form, a claimed object with only the
    fields the document states, since an unstated one is no claim
    (CSAF-02-005).
    """
    if isinstance(value, datetime):
        # The one fixed form of a timestamp (CS-13-007), as a model dumps it.
        return json.dumps(format_timestamp(value))
    return to_json(value, exclude_none=True).decode()


def _model_values(model: BaseModel, prefix: str) -> dict[str, object]:
    """*model*'s own stated values by path, nested claims excluded."""
    values: dict[str, object] = {}
    for name in type(model).model_fields:
        value = getattr(model, name)
        if name == "vulnerabilities" or value is None:
            continue
        if isinstance(value, list):
            values.update(
                (f"{prefix}{name}[{i}]", item) for i, item in enumerate(value)
            )
        else:
            values[f"{prefix}{name}"] = value
    return values


class CaseSplitDifference(StrEnum):
    """One way in which a document's vulnerabilities disagree (CSAF-04-006)."""

    PUBLIC_STATUS = "public-status"
    EXPLOIT_PUBLIC = "exploit-public"
    ATTACKS_OBSERVED = "attacks-observed"
    FUTURE_DISCLOSURE_DATE = "future-disclosure-date"


class CaseSplitSignal(_ClaimsModel):
    """The document's vulnerabilities may need cases of their own.

    One case takes the most cautious value of its vulnerabilities
    (CSAF-03-002 to CSAF-03-005), which can hold back one whose state
    differs.  The signal names each way they differ, in a fixed order
    (CSAF-04-006).  It only shows that a split may be needed: nothing splits
    a case because of it (CSAF-04-008).
    """

    differs_in: list[CaseSplitDifference] = Field(min_length=1)


class CandidatePartiesSignal(_ClaimsModel):
    """The document names vendors the case may need as parties.

    ``vendors`` are the vendors of the products the document lists as known
    affected, other than the receiving actor itself, each once, in the order
    first found (CSAF-04-007).  It only shows that a party may be needed:
    nothing suggests or invites an actor because of it (CSAF-04-008).
    """

    vendors: list[NonEmptyString] = Field(min_length=1)


class ClaimsReading(_ClaimsModel):
    """The wire edge's reading of one document attached to a report.

    ``document_id`` is the attached document's id and ``document_format``
    names the format it was recognized as (``"CSAF 2.1"``).
    ``document_digest`` is the SHA-256 of the document's content as received:
    a ``Document`` its sender gave no id gets a fresh one at every parse, so
    the content, not the id, is what names the document across a resend.  The verdict and
    its errors agree: ``SCHEMA_VALID`` carries no error and
    ``SCHEMA_INVALID`` at least one (CSAF-04-001).  ``skipped`` names each
    field that was present but could not be read (CSAF-04-003).
    """

    document_id: NonEmptyString
    document_digest: NonEmptyString
    document_format: NonEmptyString
    schema_verdict: SchemaVerdict
    schema_errors: list[SchemaError] = Field(default_factory=list)
    claims: ReportClaims = Field(default_factory=ReportClaims)
    skipped: list[SkippedClaim] = Field(default_factory=list)

    @model_validator(mode="after")
    def _verdict_matches_errors(self) -> ClaimsReading:
        if (self.schema_verdict is SchemaVerdict.SCHEMA_VALID) == bool(
            self.schema_errors
        ):
            raise ValueError(
                f"a {self.schema_verdict.value} verdict cannot carry"
                f" {len(self.schema_errors)} schema error(s): schema-valid"
                " carries none and schema-invalid at least one (CSAF-04-001)"
            )
        return self


#: The largest attachment content, in characters, that a reader parses as a
#: document's claims.  Every received report's attachments are parsed and
#: schema-checked, so an unbounded one would let one Offer occupy the
#: receiver; a larger one is kept with the report and not read.  A sender
#: that attaches a larger one sends a document no receiver reads.  The
#: inbox-wide body limit is #4596 (IE-03-002).
MAX_CSAF_CONTENT_CHARS = 8 * 1024 * 1024


def csaf_document_text(document: Mapping[str, object]) -> str:
    """The JSON text a submitted CSAF document is attached as (CSAF-01-001).

    The one place that text is made, so what the trigger checks is what it
    sends.  It is checked before the document is parsed as CSAF, so an
    oversized one is never parsed.

    Raises:
        VultronValidationError: the text is not valid Unicode (a lone
            surrogate, which no UTF-8 body can carry), or it is longer than
            the :data:`MAX_CSAF_CONTENT_CHARS` a receiver reads, so no
            receiver would read the document (CSAF-04-009).  The message
            never repeats the text, so the 422 that reports it can always
            be written.
    """
    text = json.dumps(document, ensure_ascii=False)
    try:
        text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise VultronValidationError(
            "csaf_document holds text that is not valid Unicode"
            f" ({exc.reason}), so it cannot be sent as UTF-8 JSON"
            " (CSAF-04-009)"
        ) from exc
    if len(text) > MAX_CSAF_CONTENT_CHARS:
        raise VultronValidationError(
            f"csaf_document is {len(text)} characters as JSON text, more than"
            f" the {MAX_CSAF_CONTENT_CHARS} a receiver reads as CSAF"
            " (CSAF-04-009)"
        )
    return text


class SubmittedCsafDocument(_ClaimsModel):
    """A CSAF document a Reporter asks the submit-report trigger to attach.

    The trigger's edge reads the JSON object the request carries:
    ``attachment`` is the ``Document`` that would carry it, its JSON text as
    ``content`` and ``application/json`` as ``media_type`` (CSAF-01-001,
    CSAF-01-002), and ``reading`` is the schema check and the claims of that
    same text, naming that same attachment.  Nothing here judges the
    document: the trigger refuses one that a receiver would not take as the
    sender's statement (CSAF-04-009), so this model carries an invalid one
    as faithfully as a valid one.  Only content no receiver would read at
    all, longer than :data:`MAX_CSAF_CONTENT_CHARS`, is refused here.
    """

    attachment: AttachedDocument
    reading: ClaimsReading

    @model_validator(mode="after")
    def _reading_is_of_the_attachment(self) -> SubmittedCsafDocument:
        if self.reading.document_id != self.attachment.id_:
            raise ValueError(
                f"the reading names document {self.reading.document_id!r},"
                f" not the attachment {self.attachment.id_!r} it was read from"
            )
        if self.attachment.content is None:
            raise ValueError(
                "a submitted CSAF document's attachment needs its JSON text"
                " as content (CSAF-01-001)"
            )
        if len(self.attachment.content) > MAX_CSAF_CONTENT_CHARS:
            raise ValueError(
                f"a submitted CSAF document of {len(self.attachment.content)}"
                f" characters is more than the {MAX_CSAF_CONTENT_CHARS} a"
                " receiver reads (CSAF-04-009)"
            )
        if self.attachment.media_type != "application/json":
            raise ValueError(
                "a submitted CSAF document's attachment needs the media type"
                f" application/json, not {self.attachment.media_type!r}"
                " (CSAF-01-002)"
            )
        return self


__all__ = [
    "CandidatePartiesSignal",
    "CaseSplitDifference",
    "CaseSplitSignal",
    "ClaimOutcome",
    "ClaimedAcknowledgment",
    "ClaimedNote",
    "ClaimedProduct",
    "ClaimedProductStatus",
    "ClaimedReference",
    "ClaimedVulnerabilityId",
    "ClaimsReading",
    "MAX_CSAF_CONTENT_CHARS",
    "ReportClaims",
    "SchemaError",
    "SchemaVerdict",
    "SkippedClaim",
    "SubmittedCsafDocument",
    "VulnerabilityClaims",
    "claim_text",
    "csaf_document_text",
    "same_party_name",
]
