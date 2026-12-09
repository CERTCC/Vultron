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

"""The fields a demo recording is compared on: the scenario's verdict.

:data:`VERDICT_FIELDS` is the allow-list :mod:`vultron.demo.recordings.traces`
projects every ledger entry onto (DEMOCI-11-058, DEMOCI-11-059).  It lives
apart from the projection so the list, which grows with every new wire field,
does not grow the module that reads it.
"""

#: The fields a ledger entry is compared on, at any depth: the scenario's
#: verdict (DEMOCI-11-058).  A field not named here is left out of the
#: comparison, whatever it holds (DEMOCI-11-059).  Grouped by what each tells
#: a reviewer; a field joins only if a change in it is a change in what the
#: scenario did.
VERDICT_FIELDS: frozenset[str] = frozenset(
    {
        # The entry: which act, at which position in the case's ledger.
        "id",
        "logIndex",
        "logObjectId",
        "payloadSnapshot",
        "semanticType",
        "type",
        # The act: who did it, to whom, about what, with what result.
        "actor",
        "audience",
        "bcc",
        "bto",
        "cc",
        "context",
        "inReplyTo",
        "instrument",
        "items",
        "object",
        "origin",
        "result",
        "target",
        "to",
        # What an object says.
        "accuracy",
        "aliases",
        "altitude",
        "anyOf",
        "attachment",
        "attributedTo",
        "category",
        "closed",
        "content",
        "contentMap",
        "describes",
        "failureClass",
        "formerType",
        "generator",
        "height",
        "href",
        "hreflang",
        "icon",
        "identifier",
        "ids",
        "image",
        "intendedAudience",
        "latitude",
        "location",
        "longitude",
        "mediaType",
        "name",
        "nameMap",
        "oneOf",
        "preview",
        "radius",
        "references",
        "rel",
        "relationship",
        "replies",
        "subject",
        "summary",
        "summaryMap",
        "systemName",
        "tag",
        "units",
        "url",
        "vulNotes",
        "width",
        # Who an actor is, and the embargo terms it states.
        "embargoPolicy",
        "maximumDuration",
        "minimumDuration",
        "preferredDuration",
        "preferredUsername",
        # The case and who takes part in it.
        "activeParticipants",
        "caseParticipants",
        "caseReferences",
        "childCases",
        "notes",
        "parentCases",
        "removalActivity",
        "siblingCases",
        "stubSummary",
        # Why a status raises P, X or A, and its evidence (SDO-03-011).
        "evidence",
        "madePublicBy",
        "madePublicHow",
        "participant",
        "publicStateBasis",
        "signal",
        # Whether a case reference's resource is private, public, or public
        # and disclosing the vul (CM-05-022).
        "visibility",
        # A participant's own tracking IDs for the case (CM-35-001).
        "tracker",
        "trackingIds",
        "value",
        "vulnerabilityItems",
        "vulnerabilityReports",
        # A vendor's products (CM-36-001), and the CSAF full product name
        # fields they hold, in CSAF's own spelling inside the helpers and
        # paths (CM-36-003, CM-36-004).
        "products",
        "branches",
        "productIdentificationHelper",
        "beginningProductReference",
        "subpaths",
        "next_product_reference",
        "cpe",
        "purls",
        "hashes",
        "file_hashes",
        "algorithm",
        "filename",
        "model_numbers",
        "sbom_urls",
        "serial_numbers",
        "skus",
        "x_generic_uris",
        "namespace",
        "uri",
        # The marks on a version range read from a report (CSAF-02-015,
        # CSAF-02-016): snake case inside a path, camel case in a preview.
        "as_written",
        "asWritten",
        "parsed",
        # Every author's product statuses (CM-37-002), and the CSAF lists,
        # remediations and flags each states, in CSAF's own spelling inside
        # the remediations and flags (CM-37-004).
        "productStatuses",
        "product",
        "vulnerabilityItem",
        "productStatus",
        "remediations",
        "flags",
        # The case inputs a proposal states (CP-01-022).  A stated
        # disclosure date is the proposer's, not the clock's, so it is kept
        # and its presence compared; its value reads as a placeholder like
        # any timestamp.
        "attacksObserved",
        "caseInputs",
        "disclosureDate",
        "exploitPublic",
        "proposedItems",
        "referenceLinks",
        # The Case Owner's products and the reporter's statuses a proposal
        # states, keyed by a proposal-local product key, and the report
        # statements a Case Owner's Invite carries for its invitee
        # (CSAF-02-009, CSAF-02-010, ADR-0220).
        "ownerProducts",
        "reporterStatuses",
        "productKey",
        "reportStatements",
        "inviteeProducts",
        # Roles.
        "caseRoles",
        "cvdRole",
        "proposerCaseRoles",
        "role",
        "roles",
        # States.
        "caseStatus",
        "caseStatuses",
        "dState",
        "emState",
        "joined",
        "participantStatuses",
        "pxaState",
        "rmState",
        "state",
        "status",
        "vfState",
        # Embargoes, consent to them, and how they end.
        "cause",
        "duration",
        "embargo",
        "embargoConsents",
        "embargoId",
        "embargoRegister",
        "kind",
        "proposedEmbargo",
        "reason",
        "replaces",
        "signals",
        "termination",
        "vendors",
    }
)


__all__ = ["VERDICT_FIELDS"]
