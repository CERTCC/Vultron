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

"""Read a CSAF 2.1 document attached to a report into core claims.

The two-stage parse of ``notes/csaf-report-content.md``:

1. **Recognize, then check.** An attached document is CSAF 2.1 when its own
   ``$schema`` and ``document.csaf_version`` say so (CSAF-01-003).  The
   generated models check it, and the verdict is schema-valid or
   schema-invalid with every error (CSAF-04-001, CSAF-04-002).
2. **Read the claims.** When the models accept the document, the claims come
   from what the parsed object holds as *set*, its ``exclude_unset`` dump, so a
   default the schema declares is never read as the sender's (CSAF-02-005).
   When they refuse it, the claims come from the raw JSON one field at a time,
   and each field that cannot be read is skipped and named (CSAF-04-003).  The
   same field reader serves both, so a schema-valid document reads exactly as
   it would field by field.

Nothing here refuses a report: a document that cannot be read is not CSAF to
this reader, and a schema-invalid one still yields what it can (CSAF-02-006).
A product keeps its place when one of its identifiers is invalid, and each
invalid one is named as skipped (CSAF-04-003, CLP-15-007): a PURL that is
not valid (CSAF 2.1 test 6.1.13) is left out, and a VERS range branch that
is not in canonical form (6.1.50) is held rewritten into canonical form, or
as written and marked unparsed when it cannot be read (CSAF-02-015,
CSAF-02-016).
The result is a format-neutral core
:class:`~vultron.core.models.report_claims.ClaimsReading`; this module imports
only core models (ARCH-22-001).
"""

import hashlib
import json
import logging
from collections.abc import Iterator, Sequence
from datetime import datetime
from typing import TypeGuard

from pydantic import AwareDatetime, JsonValue, TypeAdapter, ValidationError

from vultron.core.models.attached_document import AttachedDocument
from vultron.core.models.csaf import (
    CommonSecurityAdvisoryFramework,
    Flag,
    ProductIdentificationHelper,
    ProductStatus,
    Remediation,
)
from vultron.core.models.package_identifiers import (
    is_vers_range,
    require_purl,
    require_vers_range,
)
from vultron.core.models.product import ProductPathStep
from vultron.core.models.report import ReportAttachment
from vultron.core.models.report_claims import (
    MAX_CSAF_CONTENT_CHARS,
    ClaimedAcknowledgment,
    ClaimedNote,
    ClaimedProduct,
    ClaimedProductStatus,
    ClaimedReference,
    ClaimedVulnerabilityId,
    ClaimsReading,
    ReportClaims,
    SchemaError,
    SchemaVerdict,
    SkippedClaim,
    SubmittedCsafDocument,
    VulnerabilityClaims,
    csaf_document_text,
)
from vultron.core.models.reported_version_range import (
    RewrittenVersionRange,
    reported_version_range,
)
from vultron.core.models.vulnerability_item import (
    NoteCategory,
    is_cve_id,
    is_malformed_cve_entry,
)

logger = logging.getLogger(__name__)

#: The ``$schema`` value every CSAF 2.1 document carries (CSAF-01-003).
CSAF_21_SCHEMA = "https://docs.oasis-open.org/csaf/csaf/v2.1/schema/csaf.json"
#: The ``document.csaf_version`` value of a CSAF 2.1 document.
CSAF_21_VERSION = "2.1"
#: The ``document_format`` a reading of a CSAF 2.1 document names.
CSAF_21_FORMAT = "CSAF 2.1"

#: The SSVC namespace and decision-point key of Exploitation.
_SSVC_NAMESPACE = "ssvc"
_SSVC_EXPLOITATION_KEY = "E"
#: The document-level note categories a summary is read from, in preference.
_SUMMARY_NOTE_CATEGORIES = ("summary", "description")

_AWARE_DATETIME: TypeAdapter[datetime] = TypeAdapter(AwareDatetime)
#: A product's path, each step a CSAF branch or a reported version range.
_PATH: TypeAdapter[list[ProductPathStep]] = TypeAdapter(list[ProductPathStep])
#: The CSAF product status lists, in the order the schema declares them.
_STATUS_LIST_ORDER = tuple(ProductStatus.model_fields)
#: A branch below a node: its path, the branch, its vendor and its steps.
type _Branch = tuple[
    str, dict[str, JsonValue], str | None, list[dict[str, JsonValue]]
]
_NOTE_CATEGORIES = frozenset(category.value for category in NoteCategory)


def is_csaf_21(data: object) -> TypeGuard[dict[str, JsonValue]]:
    """Whether *data*, a parsed JSON value, says it is a CSAF 2.1 document.

    Read from the document itself, by its ``$schema`` and its
    ``document.csaf_version`` (CSAF-01-003), never from the attachment's
    media type, which CSAF shares with every other JSON document.
    """
    if not isinstance(data, dict) or data.get("$schema") != CSAF_21_SCHEMA:
        return False
    document = data.get("document")
    return (
        isinstance(document, dict)
        and document.get("csaf_version") == CSAF_21_VERSION
    )


def content_digest(content: str) -> str:
    """The SHA-256 of an attachment's content, as hex: the document's name."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def read_csaf_document(
    document_id: str, data: dict[str, JsonValue], *, digest: str | None = None
) -> ClaimsReading:
    """Check the CSAF 2.1 document *data* and read what it claims.

    *document_id* is the id of the attachment that carried it, and *digest*
    the digest of its content (:func:`content_digest`); without one, the
    digest is taken of *data* written as canonical JSON.  The caller has
    already recognized *data* as CSAF 2.1 (:func:`is_csaf_21`).
    """
    if digest is None:
        digest = content_digest(json.dumps(data, sort_keys=True))
    try:
        # Strict JSON mode, so the check is the schema's: a number is no
        # date-time string and a string no number (CSAF-04-001).
        parsed = CommonSecurityAdvisoryFramework.model_validate_json(
            json.dumps(data), strict=True
        )
    except ValidationError as exc:
        reader = _FieldReader()
        return ClaimsReading(
            document_id=document_id,
            document_digest=digest,
            document_format=CSAF_21_FORMAT,
            schema_verdict=SchemaVerdict.SCHEMA_INVALID,
            schema_errors=_schema_errors(exc),
            claims=reader.read(data),
            skipped=reader.skipped,
        )
    stated = parsed.model_dump(mode="json", by_alias=True, exclude_unset=True)
    reader = _FieldReader()
    return ClaimsReading(
        document_id=document_id,
        document_digest=digest,
        document_format=CSAF_21_FORMAT,
        schema_verdict=SchemaVerdict.SCHEMA_VALID,
        claims=reader.read(stated),
        skipped=reader.skipped,
    )


def read_submitted_csaf_document(
    data: dict[str, JsonValue],
) -> SubmittedCsafDocument:
    """Attach the JSON object *data* as a ``Document`` and check it as CSAF 2.1.

    The submit-report trigger's edge: the ``Document`` carries *data* as JSON
    text with the media type ``application/json`` (CSAF-01-001,
    CSAF-01-002), and the reading is of that same text, so what the trigger
    checks is what a receiver will read.  Unlike a receiver, which first asks
    whether an attachment is CSAF 2.1 at all (:func:`is_csaf_21`), the sender
    has said it is, so *data* is checked against the CSAF 2.1 schema as it
    stands: a wrong ``$schema`` or ``csaf_version`` is a schema error like any
    other.  Judging the reading is the trigger's (CSAF-04-009).

    Raises:
        VultronValidationError: *data* is not sendable JSON text
            (:func:`~vultron.core.models.report_claims.csaf_document_text`);
            it is raised before *data* is parsed as CSAF.
    """
    content = csaf_document_text(data)
    # No time yet: the request is read before the trigger's act opens, and
    # the trigger authors the attachment at the act's instant (ADR-0176).
    attachment = AttachedDocument(
        media_type="application/json",
        content=content,
        published=None,
        updated=None,
    )
    return SubmittedCsafDocument(
        attachment=attachment,
        reading=read_csaf_document(
            attachment.id_, data, digest=content_digest(content)
        ),
    )


def read_report_attachments(
    attachments: Sequence[ReportAttachment] | None,
    *,
    activity_id: str,
    actor_id: str,
) -> list[ClaimsReading]:
    """Read every CSAF 2.1 document among a received report's attachments.

    An attachment whose content is not JSON, or JSON that is not CSAF 2.1, is
    no CSAF document and yields no reading; the report is kept whatever its
    attachments hold (CSAF-02-006).  *activity_id* and *actor_id*, the
    carrying activity and its sender, are logged with each attachment passed
    over.
    """
    readings: list[ClaimsReading] = []
    for attachment in attachments or []:
        # CSAF travels as a ``Document`` (CSAF-01-001); an image, audio or
        # video file, or an attachment that is no file (a ``Note``, a
        # ``Link``, a bare URI), is kept with the report and not read.
        if not isinstance(attachment, AttachedDocument):
            continue
        data = _json_content(attachment, activity_id, actor_id)
        if data is None:
            continue
        if not is_csaf_21(data):
            logger.debug(
                "Attachment '%s' of activity '%s' from actor '%s' is not a"
                " CSAF 2.1 document (CSAF-01-003)",
                attachment.id_,
                activity_id,
                actor_id,
            )
            continue
        assert attachment.content is not None  # _json_content parsed it
        readings.append(
            read_csaf_document(
                attachment.id_, data, digest=content_digest(attachment.content)
            )
        )
    return readings


def _json_content(
    attachment: AttachedDocument, activity_id: str, actor_id: str
) -> object | None:
    """The attachment's content parsed as JSON, or ``None`` when it is not."""
    if attachment.content is None:
        return None
    if len(attachment.content) > MAX_CSAF_CONTENT_CHARS:
        logger.info(
            "Attachment '%s' of activity '%s' from actor '%s' holds %d"
            " characters, more than the %d this reader parses, so it is not"
            " read as CSAF (CSAF-02-006)",
            attachment.id_,
            activity_id,
            actor_id,
            len(attachment.content),
            MAX_CSAF_CONTENT_CHARS,
        )
        return None
    try:
        data: object = json.loads(attachment.content)
    except (ValueError, RecursionError) as exc:
        logger.info(
            "Attachment '%s' of activity '%s' from actor '%s' is not"
            " readable JSON, so it is not read as CSAF (CSAF-02-006): %s",
            attachment.id_,
            activity_id,
            actor_id,
            exc,
        )
        return None
    return data


def _location(loc: Sequence[int | str]) -> str:
    """Write a field location as a path from the document root, ``$``."""
    path = "$"
    for part in loc:
        path += f"[{part}]" if isinstance(part, int) else f".{part}"
    return path


def _schema_errors(exc: ValidationError) -> list[SchemaError]:
    """Every error the models raised, each at its location in the document."""
    return [
        SchemaError(
            path=_location(error["loc"]), message=error["msg"] or error["type"]
        )
        for error in exc.errors(include_url=False, include_input=False)
    ]


class _FieldReader:
    """Read the claim fields of a CSAF document one field at a time.

    Each helper reads one field: an absent field yields nothing, and a field
    that is present but unreadable yields nothing and is recorded in
    :attr:`skipped` (CSAF-04-003).
    """

    def __init__(self) -> None:
        self.skipped: list[SkippedClaim] = []

    def _skip(self, path: str, reason: str) -> None:
        self.skipped.append(SkippedClaim(path=path, reason=reason))

    def _skip_missing(
        self,
        path: str,
        item: dict[str, JsonValue],
        required: tuple[str, ...],
        what: str,
    ) -> None:
        """Skip *what* at *path* when it lacks a *required* key.

        *what* names the entry with its article, such as ``"an id"``.  A
        key that is present but unreadable was already skipped by
        :meth:`_text`, so it is not named twice.
        """
        missing = [key for key in required if key not in item]
        if missing:
            self._skip(path, f"{what} without {' or '.join(missing)}")

    def _object(
        self, container: dict[str, JsonValue], key: str, path: str
    ) -> dict[str, JsonValue] | None:
        if key not in container:
            return None
        value = container[key]
        if not isinstance(value, dict):
            self._skip(f"{path}.{key}", "not an object")
            return None
        return value

    def _items(
        self, container: dict[str, JsonValue], key: str, path: str
    ) -> Iterator[tuple[str, dict[str, JsonValue]]]:
        """Yield each object in the list at *key*, with its path."""
        if key not in container:
            return
        value = container[key]
        here = f"{path}.{key}"
        if not isinstance(value, list):
            self._skip(here, "not a list")
            return
        for index, item in enumerate(value):
            if isinstance(item, dict):
                yield f"{here}[{index}]", item
            else:
                self._skip(f"{here}[{index}]", "not an object")

    def _text(
        self, container: dict[str, JsonValue], key: str, path: str
    ) -> str | None:
        if key not in container:
            return None
        value = container[key]
        if isinstance(value, str) and value.strip():
            return value
        self._skip(f"{path}.{key}", "not a non-empty string")
        return None

    def _date(
        self, container: dict[str, JsonValue], key: str, path: str
    ) -> datetime | None:
        if key not in container:
            return None
        value = container[key]
        # A JSON date-time is a string; a number is never read as one.
        if isinstance(value, str):
            try:
                return _AWARE_DATETIME.validate_python(value)
            except ValidationError:
                pass
        self._skip(f"{path}.{key}", "not a date-time with a time zone offset")
        return None

    def read(self, data: dict[str, JsonValue]) -> ReportClaims:
        """Read the claims of the whole document *data*."""
        document = self._object(data, "document", "$") or {}
        vendors_by_product, products = self._product_tree(data)
        vulnerabilities: list[VulnerabilityClaims] = []
        affected: list[str] = []
        for path, vul in self._items(data, "vulnerabilities", "$"):
            lists = self._status_lists(vul, path)
            vulnerabilities.append(self._vulnerability(vul, path, lists))
            affected.extend(lists.get("known_affected", []))
        vendors = [
            vendors_by_product[product]
            for product in affected
            if product in vendors_by_product
        ]
        return ReportClaims(
            document_category=self._text(document, "category", "$.document"),
            name=self._text(document, "title", "$.document"),
            summary=self._summary(document),
            distribution_label=self._distribution_label(document),
            acknowledgments=self._acknowledgments(document),
            involved_parties=self._involved_parties(document),
            references=self._references(document, "$.document"),
            vulnerabilities=vulnerabilities,
            known_affected_vendors=list(dict.fromkeys(vendors)),
            products=products,
        )

    def _summary(self, document: dict[str, JsonValue]) -> str | None:
        """The document-level ``summary`` note, else its ``description`` note."""
        notes: dict[str, str] = {}
        for path, note in self._items(document, "notes", "$.document"):
            category = note.get("category")
            if category not in _SUMMARY_NOTE_CATEGORIES or category in notes:
                continue
            text = self._text(note, "text", path)
            if text is not None:
                notes[category] = text
        return next(
            (notes[c] for c in _SUMMARY_NOTE_CATEGORIES if c in notes), None
        )

    def _distribution_label(
        self, document: dict[str, JsonValue]
    ) -> str | None:
        """The TLP label the document is shared under."""
        distribution = (
            self._object(document, "distribution", "$.document") or {}
        )
        tlp = self._object(distribution, "tlp", "$.document.distribution")
        if tlp is None:
            return None
        return self._text(tlp, "label", "$.document.distribution.tlp")

    def _acknowledgments(
        self, document: dict[str, JsonValue]
    ) -> list[ClaimedAcknowledgment]:
        found: list[ClaimedAcknowledgment] = []
        for here, item in self._items(
            document, "acknowledgments", "$.document"
        ):
            names = self._text_list(item, "names", here)
            organization = self._text(item, "organization", here)
            summary = self._text(item, "summary", here)
            if not (names or organization or summary):
                self._skip(here, "an acknowledgment that names no one")
                continue
            found.append(
                ClaimedAcknowledgment(
                    names=names, organization=organization, summary=summary
                )
            )
        return found

    def _involved_parties(self, document: dict[str, JsonValue]) -> list[str]:
        """The names of the entities the document's involvement lists."""
        involvement = self._object(document, "involvement", "$.document")
        if involvement is None:
            return []
        names = [
            name
            for here, entity in self._items(
                involvement, "entities", "$.document.involvement"
            )
            if (name := self._text(entity, "name", here)) is not None
        ]
        return list(dict.fromkeys(names))

    def _text_list(
        self, container: dict[str, JsonValue], key: str, path: str
    ) -> list[str]:
        """The readable strings of the list at *key*; skip it if any is not."""
        if key not in container:
            return []
        value = container[key]
        here = f"{path}.{key}"
        if not isinstance(value, list):
            self._skip(here, "not a list")
            return []
        readable = [v for v in value if isinstance(v, str) and v.strip()]
        if len(readable) != len(value):
            self._skip(here, "holds an entry that is not a non-empty string")
        return readable

    def _references(
        self, container: dict[str, JsonValue], path: str
    ) -> list[ClaimedReference]:
        references: list[ClaimedReference] = []
        for here, item in self._items(container, "references", path):
            url = self._text(item, "url", here)
            if url is None:
                if "url" not in item:
                    self._skip(here, "a reference without a url")
                continue
            references.append(
                ClaimedReference(
                    url=url,
                    summary=self._text(item, "summary", here),
                    category=self._text(item, "category", here),
                )
            )
        return references

    def _vulnerability(
        self,
        vul: dict[str, JsonValue],
        path: str,
        lists: dict[str, list[str]],
    ) -> VulnerabilityClaims:
        dates = [
            date
            for here, item in self._items(
                vul, "first_known_exploitation_dates", path
            )
            if (date := self._date(item, "exploitation_date", here))
            is not None
        ]
        return VulnerabilityClaims(
            cve=self._cve(vul, path),
            ids=self._ids(vul, path),
            title=self._text(vul, "title", path),
            notes=self._notes(vul, path),
            disclosure_date=self._date(vul, "disclosure_date", path),
            exploitation=self._exploitation(vul, path),
            first_known_exploitation_dates=dates,
            references=self._references(vul, path),
            product_statuses=self._product_statuses(vul, path, lists),
        )

    def _cve(self, vul: dict[str, JsonValue], path: str) -> str | None:
        """The vulnerability's CVE ID, when it has CSAF's CVE ID format."""
        cve = self._text(vul, "cve", path)
        if cve is None:
            return None
        if not is_cve_id(cve):
            self._skip(f"{path}.cve", "not a CVE ID (CM-05-019)")
            return None
        return cve

    def _ids(
        self, vul: dict[str, JsonValue], path: str
    ) -> list[ClaimedVulnerabilityId]:
        """The vulnerability's tracking IDs, each once, in document order.

        An entry needs both its ``system_name`` and its ``text``; one that
        lacks either is skipped.  Neither value is parsed (CM-05-008), but a
        ``CVE`` entry whose text is not a CVE ID is skipped (CM-05-019).
        """
        ids: list[ClaimedVulnerabilityId] = []
        for here, item in self._items(vul, "ids", path):
            system_name = self._text(item, "system_name", here)
            text = self._text(item, "text", here)
            if system_name is None or text is None:
                self._skip_missing(
                    here, item, ("system_name", "text"), "an id"
                )
                continue
            if is_malformed_cve_entry(system_name, text):
                self._skip(f"{here}.text", "not a CVE ID (CM-05-019)")
                continue
            ids.append(
                ClaimedVulnerabilityId(system_name=system_name, text=text)
            )
        return list(dict.fromkeys(ids))

    def _notes(
        self, vul: dict[str, JsonValue], path: str
    ) -> list[ClaimedNote]:
        """The vulnerability's notes, each of a category CSAF 2.1 allows."""
        notes: list[ClaimedNote] = []
        for here, item in self._items(vul, "notes", path):
            category = self._text(item, "category", here)
            text = self._text(item, "text", here)
            if category is None or text is None:
                self._skip_missing(here, item, ("category", "text"), "a note")
                continue
            if category not in _NOTE_CATEGORIES:
                self._skip(
                    f"{here}.category",
                    f"not a CSAF note category: {category!r}",
                )
                continue
            notes.append(
                ClaimedNote(
                    category=NoteCategory(category),
                    text=text,
                    title=self._text(item, "title", here),
                    audience=self._text(item, "audience", here),
                )
            )
        return notes

    def _exploitation(
        self, vul: dict[str, JsonValue], path: str
    ) -> str | None:
        """The one SSVC Exploitation value the vulnerability's metrics state.

        Read from each metric's ``content.ssvc_v2`` selection list, the
        selection whose namespace is ``ssvc`` and whose key is ``E``.  The
        value key is copied as written.  Metrics that state more than one
        value say no single thing, so the field is skipped.
        """
        keys: list[str] = []
        for here, metric in self._items(vul, "metrics", path):
            content = self._object(metric, "content", here) or {}
            ssvc = self._object(content, "ssvc_v2", f"{here}.content") or {}
            ssvc_path = f"{here}.content.ssvc_v2"
            for sel_path, selection in self._items(
                ssvc, "selections", ssvc_path
            ):
                if (
                    selection.get("namespace") != _SSVC_NAMESPACE
                    or selection.get("key") != _SSVC_EXPLOITATION_KEY
                ):
                    continue
                for val_path, value in self._items(
                    selection, "values", sel_path
                ):
                    if (key := self._text(value, "key", val_path)) is not None:
                        keys.append(key)
        distinct = list(dict.fromkeys(keys))
        if len(distinct) > 1:
            self._skip(
                f"{path}.metrics",
                f"states several SSVC Exploitation values {distinct}",
            )
            return None
        return distinct[0] if distinct else None

    def _status_lists(
        self, vul: dict[str, JsonValue], path: str
    ) -> dict[str, list[str]]:
        """The product ids of each CSAF product status list the entry states.

        Read once, by list name in the schema's order, so a list that cannot
        be read is skipped once (CSAF-04-003).
        """
        status = self._object(vul, "product_status", path) or {}
        here = f"{path}.product_status"
        return {
            name: ids
            for name in _STATUS_LIST_ORDER
            if (ids := self._text_list(status, name, here))
        }

    def _product_statuses(
        self,
        vul: dict[str, JsonValue],
        path: str,
        status_lists: dict[str, list[str]],
    ) -> list[ClaimedProductStatus]:
        """What the entry states of each product it names, one per product.

        Each product's CSAF product status lists, and the remediations and
        flags whose ``product_ids`` name it, without those ids (CM-37-004).
        A remediation or flag that names products only through
        ``group_ids`` is about no product this reader names, so it is not
        read for one.  A product whose statement cannot be held, such as
        one in contradicting lists (CSAF test 6.1.6), is skipped
        (CSAF-04-003).
        """
        here = f"{path}.product_status"
        lists: dict[str, list[str]] = {}
        order: list[str] = []
        for name, product_ids in status_lists.items():
            for product_id in product_ids:
                lists.setdefault(product_id, []).append(name)
                order.append(product_id)
        remediations = self._per_product(
            vul, "remediations", path, Remediation, order
        )
        flags = self._per_product(vul, "flags", path, Flag, order)
        statuses: list[ClaimedProductStatus] = []
        for product_id in dict.fromkeys(order):
            try:
                statuses.append(
                    ClaimedProductStatus(
                        product_id=product_id,
                        product_status=list(
                            dict.fromkeys(lists.get(product_id, []))
                        ),
                        remediations=remediations.get(product_id, []),
                        flags=flags.get(product_id, []),
                    )
                )
            except ValueError as exc:
                self._skip(
                    here,
                    f"product '{product_id}' states nothing a product status"
                    f" can hold: {_first_error(exc)}",
                )
        return statuses

    def _per_product[T: (Remediation, Flag)](
        self,
        vul: dict[str, JsonValue],
        key: str,
        path: str,
        model: type[T],
        order: list[str],
    ) -> dict[str, list[T]]:
        """Each entry of the list at *key*, by each product it names.

        The entry is read without its ``product_ids`` and ``group_ids``, as
        *model*; one that *model* refuses is skipped.  Each product it names
        is added to *order* after those already named.
        """
        found: dict[str, list[T]] = {}
        for here, item in self._items(vul, key, path):
            product_ids = self._text_list(item, "product_ids", here)
            if not product_ids:
                continue
            content = {
                k: v
                for k, v in item.items()
                if k not in ("product_ids", "group_ids")
            }
            try:
                entry = model.model_validate(content)
            except ValidationError as exc:
                self._skip(here, _first_error(exc))
                continue
            for product_id in dict.fromkeys(product_ids):
                found.setdefault(product_id, []).append(entry)
                order.append(product_id)
        return found

    def _product_tree(
        self, data: dict[str, JsonValue]
    ) -> tuple[dict[str, str], list[ClaimedProduct]]:
        """Map each product id to its nearest vendor branch, and read products.

        The map names every product a vendor branch is above, by its
        ``product_id``, and serves CSAF-04-007.  The products are those of
        them whose full product name can be read (ADR-0220), each once, in
        tree order; one that cannot is skipped (CSAF-04-003).
        """
        tree = self._object(data, "product_tree", "$") or {}
        found: dict[str, str] = {}
        products: list[ClaimedProduct] = []
        for here, product, vendor, steps in self._walk_branches(
            tree, "$.product_tree"
        ):
            product_id = self._text(product, "product_id", f"{here}.product")
            if product_id is None or product_id in found:
                continue
            found[product_id] = vendor
            claimed = self._product(
                product, f"{here}.product", product_id, vendor, steps
            )
            if claimed is not None:
                products.append(claimed)
        return found, products

    def _product(
        self,
        product: dict[str, JsonValue],
        path: str,
        product_id: str,
        vendor: str,
        steps: list[dict[str, JsonValue]],
    ) -> ClaimedProduct | None:
        """The full product name at *path*, below *vendor* by *steps*."""
        name = self._text(product, "name", path)
        if name is None:
            if "name" not in product:
                self._skip(path, "a full product name without a name")
            return None
        helper = None
        raw = self._object(product, "product_identification_helper", path)
        if raw is not None:
            try:
                helper = self._valid_purls(
                    ProductIdentificationHelper.model_validate(raw),
                    f"{path}.product_identification_helper",
                )
            except ValidationError as exc:
                self._skip(
                    f"{path}.product_identification_helper", _first_error(exc)
                )
        try:
            return ClaimedProduct(
                product_id=product_id,
                vendor=vendor,
                name=name,
                branches=_PATH.validate_python(steps),
                product_identification_helper=helper,
            )
        except ValueError as exc:
            self._skip(path, _first_error(exc))
            return None

    def _valid_purls(
        self, helper: ProductIdentificationHelper, path: str
    ) -> ProductIdentificationHelper | None:
        """*helper* without the PURLs that are not valid (6.1.13), each
        named as skipped; ``None`` when no helper is left."""
        held = helper.purls or []
        kept = []
        for index, purl in enumerate(held):
            try:
                require_purl(str(purl.root))
            except ValueError as exc:
                self._skip(f"{path}.purls[{index}]", str(exc))
                continue
            kept.append(purl)
        if len(kept) == len(held):
            return helper
        data = helper.model_dump(mode="json", exclude_unset=True)
        data.pop("purls")
        if kept:
            data["purls"] = [str(purl.root) for purl in kept]
        return (
            ProductIdentificationHelper.model_validate(data) if data else None
        )

    def _walk_branches(
        self, tree: dict[str, JsonValue], path: str
    ) -> Iterator[
        tuple[str, dict[str, JsonValue], str, list[dict[str, JsonValue]]]
    ]:
        """Yield each product below a vendor branch, depth first.

        Each with its path, the name of the nearest vendor branch above it,
        and the branch steps from below that vendor down to the branch that
        holds it.  Walked with a stack, not recursion: a sender controls the
        depth, and nesting ``json.loads`` accepts can exceed the
        interpreter's recursion limit, so recursion here would raise on
        document content and refuse the report (CSAF-02-006).
        """
        stack: list[Iterator[_Branch]]
        stack = [self._children(tree, path, None, [])]
        while stack:
            child = next(stack[-1], None)
            if child is None:
                stack.pop()
                continue
            here, branch, vendor, steps = child
            product = self._object(branch, "product", here)
            if product is not None and vendor is not None:
                yield here, product, vendor, steps
            stack.append(self._children(branch, here, vendor, steps))

    def _children(
        self,
        node: dict[str, JsonValue],
        path: str,
        vendor: str | None,
        steps: list[dict[str, JsonValue]],
    ) -> Iterator[_Branch]:
        """Yield each branch below *node*, with its path, vendor and steps.

        A ``vendor`` branch starts a new path below it; any other branch is
        one more step, its ``category`` and ``name``.
        """
        for here, branch in self._items(node, "branches", path):
            if branch.get("category") == "vendor":
                name = self._text(branch, "name", here)
                yield here, branch, name or vendor, [] if name else steps
                continue
            step = {
                key: branch[key]
                for key in ("category", "name")
                if key in branch
            }
            yield here, branch, vendor, [*steps, self._range_step(step, here)]

    def _range_step(
        self, step: dict[str, JsonValue], path: str
    ) -> dict[str, JsonValue]:
        """*step*, the branch at *path*, as the product's path holds it.

        A VERS range that is not in canonical form (6.1.50) is named as
        skipped and held as a reported range: rewritten into canonical form
        when it can be read, the reporter's text kept beside it, else kept
        as written and marked unparsed (CSAF-02-015, CSAF-02-016).  The
        products below it keep their range either way.
        """
        category, name = step.get("category"), step.get("name")
        if not (
            isinstance(category, str)
            and isinstance(name, str)
            and is_vers_range(category, name)
        ):
            return step
        try:
            require_vers_range(name)
        except ValueError as exc:
            reported = reported_version_range(name)
            held = (
                f"held in canonical form {reported.name!r}"
                if isinstance(reported, RewrittenVersionRange)
                else "held as written, marked unparsed"
            )
            self._skip(f"{path}.name", f"{exc}; {held}")
            return reported.model_dump(mode="json")
        return step


def _first_error(exc: ValueError) -> str:
    """The first reason a model gave for refusing a field, for a skip."""
    if isinstance(exc, ValidationError):
        errors = exc.errors(include_url=False, include_input=False)
        if errors:
            return str(errors[0]["msg"])
    return str(exc)


__all__ = [
    "CSAF_21_FORMAT",
    "CSAF_21_SCHEMA",
    "CSAF_21_VERSION",
    "MAX_CSAF_CONTENT_CHARS",
    "content_digest",
    "is_csaf_21",
    "read_csaf_document",
    "read_report_attachments",
    "read_submitted_csaf_document",
]
