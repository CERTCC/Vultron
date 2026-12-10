---
stakeholder_type: [platform-developer]
level: 300
page_type: reference
subject: protocol
---

# Vultron Vocabulary Namespace

**Namespace URI**: `https://certcc.github.io/Vultron/ns`

**JSON-LD context document**: [`context.jsonld`](context.jsonld)

---

This namespace defines the Vultron-specific vocabulary types and properties used in [Vultron protocol](https://certcc.github.io/Vultron/) wire messages.
Vultron messages are ActivityStreams 2.0 (AS2) Activities; the Vultron vocabulary extends the AS2 core vocabulary with Coordinated Vulnerability Disclosure (CVD) object types.
The shape of an activity is described in [Vultron and ActivityPub](../howto/activitypub/index.md).

## Declared types

| Type name | Subtype of | Description |
|-----------|------------|-------------|
| `CaseLedgerEntry` | — | Entry in the canonical append-only case ledger |
| `CaseParticipant` | — | Actor-in-role binding within a specific case |
| `CaseParticipantRole` | — | A CVD role being offered to an actor in a case context |
| `CasePreview` | — | The case's preview, sent as the `preview` of the case reference a stub Invite carries as its `object`, so the invitee can give informed consent before it holds the case: the case's own fields, cut down, showing its summary and Case Owner and, while an embargo is in force, `embargoRegister` reduced to the embargo in force and `caseStatuses` reduced to the current status, with other values withheld as `Redacted` markers |
| `CaseProposal` | — | Request to a Case Actor Service to initialize a new case |
| `CaseReference` | — | Typed external URL reference attached to a case |
| `CaseStatus` | — | Case-level status snapshot: the Embargo Management (EM) state and the public (pxa) dimensions of the Case State (CS) |
| `EmbargoConsent` | — | One participant's consent to one embargo, a row of the consent table |
| `EmbargoEvent` | `as:Event` | Embargo proposal, acceptance, revision, or termination record, sent as `"type": ["EmbargoEvent", "Event"]` |
| `EmbargoPolicy` | — | Actor-level declaration of embargo preferences |
| `ParticipantStatus` | — | Per-participant snapshot: Report Management (RM) state, the vendor fix (vf) and deployment (d) dimensions of the CS, and roles |
| `ProcessingFault` | — | Negative acknowledgment returned when a received activity could not be processed |
| `Product` | — | A vendor's product, a CSAF 2.1 full product name, held on the vendor's participant record |
| `ProductStatus` | — | One author's status of a vendor's product for one vulnerability item, in CSAF's product status lists, remediations and flags, held on the vendor's participant record |
| `Redacted` | — | Marker anywhere inside a preview, such as a case preview: a value the sender has but does not show the recipient, with an optional `summary` giving the reason |
| `Refuse` | `as:Reject` | The CASE_MANAGER's refusal of an activity a precondition did not admit, sent as `"type": ["Refuse", "Reject"]`; a participant's decline of a request stays a `Reject` |
| `VulnerabilityCase` | — | Coordination container for a vulnerability disclosure case |
| `VulnerabilityItem` | — | The case's entry for one vulnerability, in the identity fields of a CSAF 2.1 vulnerability entry |
| `VulnerabilityReport` | — | Initial report artifact submitted to a case |

This table must list exactly the terms `context.jsonld` declares.
Those terms come from the wire `type` value each class emits, never from its class name, so a class that emits another class's `type` value gets no term of its own.
The case's preview is its own type: it is transmitted as `"type": "CasePreview"` and gets its own term.
A type with a "Subtype of" entry refines that ActivityStreams type: it is transmitted as a list of its own type and that type, so a receiver that knows only ActivityStreams still reads the message.
`context.jsonld` states each such pair in its `@graph`, as `rdfs:subClassOf`.

## Declared properties

<!-- BEGIN GENERATED PROPERTY TABLE — do not edit; change the field's vultron_property() declaration, then run `uv run wire-context --write` -->

| Property name | Value kind | Description |
|---------------|------------|-------------|
| `activeParticipants` | set of iri | The ids of the participants a case finds active |
| `actorParticipantIndex` | index of iri | A map from the id of each actor in a case to the id of its CaseParticipant |
| `attacksObserved` | plain | Whether a case proposer states that attacks are observed |
| `beginningProductReference` | iri | The id of the product a combined product's CSAF product path begins with |
| `branches` | json | A product's path in its vendor's product hierarchy, the CSAF branches below the vendor |
| `caseInputs` | plain | The starting content a case proposer states for the case it proposes; present, it speaks for every input |
| `caseParticipants` | set of iri | The participants of a case, each a CaseParticipant or its id |
| `caseReferences` | set of iri | The external references of a case, each a CaseReference or its id |
| `caseRoles` | set | The CVD roles a participant holds in a case |
| `caseStatus` | iri | The case status a participant status reports, as a CaseStatus object |
| `caseStatuses` | list of iri | The statuses of a case, oldest first, each a CaseStatus or its id; the last is its current status |
| `category` | plain | The CSAF category of a vulnerability note, such as description or summary |
| `cause` | plain | Why an embargo ended: an object whose kind names the cause, END_TIME_REACHED included |
| `childCases` | set of iri | The ids of a case's child cases |
| `cvdRole` | set | The CVD roles a participant status reports its participant holding in the case |
| `dState` | plain | A deployer participant's fix-deployed (D) dimension of the Case State (CS) |
| `disclosureDate` | plain | The earliest disclosure date a case proposer's CSAF document states, as the document states it |
| `emState` | plain | The Embargo Management (EM) state of a case: NONE, PROPOSED, ACTIVE, REVISE or EXITED |
| `embargoConsents` | set | A participant's consent rows, one for each embargo in its case's embargo register |
| `embargoId` | iri | The id of the embargo a consent row records an answer to |
| `embargoPolicy` | plain | The embargo policy an actor publishes in its profile: an EmbargoPolicy object |
| `embargoRegister` | list | Every embargo ever proposed on a case, in the order proposed, each an EmbargoEvent that gives its own status |
| `entryHash` | plain | The SHA-256 hash, in hex, of a case ledger entry's canonical content; the case's genesis hash in a ledger position that names no entry |
| `evidence` | set of iri | The evidence for a public-state basis, as case references in the CVE reference format |
| `expectedSenderSequence` | plain | On a refusal notice for an activity's senderSequence: the positive integer the CASE_MANAGER expects next from that sender, so the sender numbers its next activity for the case no lower |
| `exploitPublic` | plain | Whether a case proposer states that an exploit is public |
| `failureClass` | iri | The URI of the class of failure that stopped a received activity from being processed |
| `flags` | json | The CSAF flags a product status states for its product, with no product or group ids of their own |
| `genesisHash` | plain | The hash that starts a case's ledger chain, computed from its owner; the first ledger entry's prevLogHash |
| `identifier` | plain | The identifier a system gives a vulnerability, as opaque text in the namespace of that system |
| `ids` | set | The identifiers other systems give a vulnerability, each an object with a systemName and an identifier |
| `intendedAudience` | plain | Free text that says who a vulnerability note is intended for, such as executives or system administrators |
| `inviteeProducts` | list | The products a case's original report names for the actor an Invite invites, for its participant record |
| `joined` | plain | Whether a participant has joined its case: it was seated when the case was created, or it accepted its case invitation |
| `kind` | plain | The kind of an embargo's termination cause: END_TIME_REACHED, THREAT_SIGNAL, FIX_READY, FIX_DEPLOYED or OTHER |
| `ledgerEntries` | list | The case ledger entries a case preview cut for a projection keeps, in log order, each cut by the same profile; a preview may hold an incomplete ledger |
| `ledgerPosition` | plain | The last entry of a case's ledger that a case file, or the sender of an activity about the case, holds: an object whose logIndex and entryHash name that entry, or logIndex -1 with the case's genesis hash when it holds none |
| `logIndex` | plain | The position of an entry in its case's ledger, counting from 0; -1 in a ledger position that names no entry |
| `logObjectId` | iri | The id of the activity or object a case ledger entry records |
| `madePublicBy` | plain | Who made a vulnerability or its exploit public: SENDER, PARTICIPANT, OUTSIDE or UNKNOWN |
| `madePublicHow` | plain | How a vulnerability or its exploit was made public: DELIBERATE, UNINTENTIONAL or UNKNOWN |
| `maximumDuration` | plain | The longest embargo duration an actor accepts, as an ISO 8601 duration |
| `minimumDuration` | plain | The shortest embargo duration an actor accepts, as an ISO 8601 duration |
| `notes` | list of iri | The ids of the Notes attached to a case, in the order added |
| `ownerProducts` | list | The products a case proposer states for the Case Owner's participant record, each with no id of its own |
| `parentCases` | set of iri | The ids of a case's parent cases |
| `participant` | iri | The actor id of the case participant a public-state basis names as having made the information public |
| `participantStatuses` | list | A participant's statuses in a case, oldest first; the last is its current status |
| `payloadSnapshot` | json | The activity a case ledger entry records, kept verbatim as its sender sent it |
| `pendingEmbargoProposalIndex` | index of iri | A map from the id of each open embargo proposal on a case to the id of the Invite that relayed it |
| `preferredDuration` | plain | The embargo duration an actor prefers, as an ISO 8601 duration |
| `prevLogHash` | plain | The SHA-256 hash, in hex, of the case ledger entry before this one, or the case's genesis hash for the first entry |
| `product` | iri | The id of the product a product status is about |
| `productIdentificationHelper` | json | The CSAF product identification helpers of a product, such as a CPE or package URLs |
| `productKey` | plain | The name a case proposer gives a product it proposes, which its proposed product statuses name it by |
| `productStatus` | set | The CSAF product status lists a product status puts its product in, each by its CSAF field name |
| `productStatuses` | list | Every author's statuses of a vendor participant's products, oldest first; an author's last for a product and vulnerability item is its current one |
| `products` | list | The products of a vendor participant, in the order they were admitted |
| `proposedEmbargo` | iri | The embargo a reporter proposes for a report, on its Offer of the report: an EmbargoEvent or its id |
| `proposedItems` | list | The vulnerability items a case proposer states for a new case, each with no id of its own |
| `proposerCaseRoles` | set | The CVD roles a case proposer holds in a case it owns |
| `publicStateBasis` | set | Why a case status raises public awareness (P), a public exploit (X) or observed attacks (A): the public-state bases its sender observed |
| `pxaState` | plain | The public-awareness, exploit and attack (P, X, A) dimensions of a case's Case State (CS), as one state name |
| `receivedAt` | plain | When the CASE_MANAGER received the activity a case ledger entry records, as a UTC date-time |
| `referenceLinks` | set of iri | The external references a case proposer states, each a Link to the referenced resource |
| `references` | set of iri | The external references about a vulnerability, each a CaseReference or its id |
| `remediations` | json | The CSAF remediations a product status states for its product, with no product or group ids of their own |
| `removalActivity` | iri | The id of the Remove activity that took a participant out of active participation in its case; absent while it is not removed |
| `replaces` | iri | The id of the embargo that an activated revision replaced |
| `reportStatements` | plain | What a case's original report states about the actor an Invite invites: its products and the reporter's statuses of them |
| `reporterStatuses` | list | The statuses a case's original report states of a vendor's products, each authored by that report's sender |
| `rmState` | plain | A participant's Report Management (RM) state in a case |
| `role` | plain | The CVD role offered to an actor in a case |
| `roles` | set | The CVD roles an Offer or Invite proposes for the actor it names, to hold in the case |
| `rsvpDeadline` | plain | The time by which an invited participant is to answer an embargo invitation, as a UTC date-time |
| `semanticType` | plain | The Vultron message-semantics label of the act a case ledger entry records |
| `senderSequence` | plain | A participant's number for a case activity it sends the CASE_MANAGER: a positive integer, 1 for its first on the case and one more for each next one, kept by a resend |
| `siblingCases` | set of iri | The ids of a case's sibling cases |
| `signal` | plain | The public-state flag (P, X or A) a case status raises that a public-state basis explains |
| `signals` | set | The threat signals (P, X, A) set on a case when its embargo ended |
| `state` | plain | A participant's consent to one embargo: UNINVITED, INVITED, AGREED, DECLINED or TIMED_OUT |
| `status` | plain | The status of an embargo in its case's embargo register, such as PROPOSED, ACTIVE or TERMINATED |
| `stubSummary` | plain | The summary a case owner chose for the case stub it sends to invitees, which may say less than the case's name |
| `subpaths` | json | The CSAF relationship category and next product of each step of a combined product's path |
| `systemName` | plain | The name of the system that issued a vulnerability identifier |
| `term` | plain | The cluster term in which the CASE_MANAGER committed a case ledger entry; absent on a single-node deployment |
| `termination` | plain | How a terminated embargo ended: its cause, END_TIME_REACHED included, the act that caused it when known, and a reason |
| `tracker` | plain | The name of the participant's own system that a tracking ID comes from, as free text |
| `trackingIds` | set | A participant's own tracking IDs for a case, such as its internal ticket numbers, each an object with a value and an optional tracker |
| `value` | plain | The ID a participant's own system gives a case, such as a ticket number, as opaque text |
| `vendors` | set of iri | The ids of the vendors whose readiness to fix made the quorum that ended an embargo |
| `vfState` | plain | A vendor participant's vendor-awareness and fix-readiness (V, F) dimensions of the Case State (CS), as one state name |
| `visibility` | plain | Whether the resource a case reference points at is private, public without disclosing the vulnerability, or public and disclosing it |
| `vulNotes` | list | The text notes about a vulnerability, each an object in the note shape of CSAF 2.1, in the order the author gave them |
| `vulnerabilityItem` | iri | The id of the vulnerability item a product status is about |
| `vulnerabilityItems` | set of iri | The vulnerabilities a case covers, each a VulnerabilityItem or its id |
| `vulnerabilityReports` | set of iri | The vulnerability reports of a case, each a VulnerabilityReport or its id |

<!-- END GENERATED PROPERTY TABLE -->

This table lists exactly the properties `context.jsonld` declares, and it is generated from the declarations that define them.
A property's term is its name in the wire message.
Its value kind is how the context document types the term, as the AS2 context types its own: a `plain` value is a literal or an embedded object and needs no type, an `iri` value is read as a link (`"@type": "@id"`), a `json` value is kept verbatim (`"@type": "@json"`), a `list` keeps its order (`"@container": "@list"`), a `set` does not (`"@container": "@set"`), and an `index` is a map keyed by IRIs (`"@container": "@index"`).
A container kind names the kind of each value in it, as in `set of iri`.

## Link relation types

A `CaseReference` holds an AS2 `Link` in its `url`, and the Link's `rel` values say what kind of resource it points at.
Each value is a [CVE JSON schema](https://github.com/CVEProject/cve-schema) reference tag, written as an [RFC 8288](https://www.rfc-editor.org/rfc/rfc8288) link relation type.
A tag that IANA registers as a relation type keeps its bare name: `related` is the only one.
Every other tag is a URI under `https://certcc.github.io/Vultron/ns/rel/`, for example `https://certcc.github.io/Vultron/ns/rel/patch`.

| `rel` value | CVE reference tag |
|-------------|-------------------|
| `https://certcc.github.io/Vultron/ns/rel/broken-link` | `broken-link` |
| `https://certcc.github.io/Vultron/ns/rel/customer-entitlement` | `customer-entitlement` |
| `https://certcc.github.io/Vultron/ns/rel/exploit` | `exploit` |
| `https://certcc.github.io/Vultron/ns/rel/government-resource` | `government-resource` |
| `https://certcc.github.io/Vultron/ns/rel/issue-tracking` | `issue-tracking` |
| `https://certcc.github.io/Vultron/ns/rel/mailing-list` | `mailing-list` |
| `https://certcc.github.io/Vultron/ns/rel/media-coverage` | `media-coverage` |
| `https://certcc.github.io/Vultron/ns/rel/mitigation` | `mitigation` |
| `https://certcc.github.io/Vultron/ns/rel/not-applicable` | `not-applicable` |
| `https://certcc.github.io/Vultron/ns/rel/patch` | `patch` |
| `https://certcc.github.io/Vultron/ns/rel/permissions-required` | `permissions-required` |
| `https://certcc.github.io/Vultron/ns/rel/product` | `product` |
| `related` | `related` |
| `https://certcc.github.io/Vultron/ns/rel/release-notes` | `release-notes` |
| `https://certcc.github.io/Vultron/ns/rel/signature` | `signature` |
| `https://certcc.github.io/Vultron/ns/rel/technical-description` | `technical-description` |
| `https://certcc.github.io/Vultron/ns/rel/third-party-advisory` | `third-party-advisory` |
| `https://certcc.github.io/Vultron/ns/rel/vdb-entry` | `vdb-entry` |
| `https://certcc.github.io/Vultron/ns/rel/vendor-advisory` | `vendor-advisory` |

This table must list exactly the `rel` values a case reference accepts.

## Visibility

A `CaseReference` states who can see the resource it points at, and whether it discloses the vul, in the required field `visibility`.
Its value is one of three:

- `private`: the resource is not public, such as a workaround the participants hold during an embargo or a Note of the case.
- `public_not_disclosing`: the resource is public, but no adversary could reproduce the vul from it in short order.
- `public_disclosing`: the resource is public, and an adversary could reproduce the vul from it in short order.

Knowing only that a product has a problem does not, by itself, disclose it.
A receiver refuses a case reference without `visibility`, or with any other value.
The visibility is the offering participant's claim.
The CASE_MANAGER verifies it through the `AdmitCaseContentOffer` Evaluator call-out ([CM-34-010](../reference/vultron-spec/requirements/case-management.md#cm-34-010)), which judges the whole offered reference, its visibility included, and an admitted reference keeps the visibility as offered.
The prototype stubs that call-out: by default it holds the offer for the CASE_MANAGER to decide, and a deployment may set it to admit every admissible offer, but it remains a decision point.

```json
{
  "type": "CaseReference",
  "id": "https://example.org/references/1",
  "name": "Vendor advisory",
  "url": {
    "type": "Link",
    "href": "https://vendor.example/advisories/2026-001",
    "mediaType": "text/html",
    "rel": ["https://certcc.github.io/Vultron/ns/rel/vendor-advisory"]
  },
  "visibility": "public_disclosing"
}
```

A Link's `href` may be the id of a Note of the same case.
A mitigation or detection written as Note text is a reference tagged `mitigation` or `signature`, with `visibility` `private`, whose Link names the Note.

## Usage in wire messages

A Vultron wire message lists two contexts in its top-level `@context`: the ActivityStreams 2.0 namespace first, then the Vultron JSON-LD context (VM-10-001).
The AS2 entry lets any AS2 receiver recognize the message, and the Vultron entry lets a receiver resolve Vultron type names to their full URIs.
The context document at this URI also imports AS2, but a receiver processes a message without fetching it (VM-10-003), so a message does not rely on that import:

```json
{
  "@context": [
    "https://www.w3.org/ns/activitystreams",
    "https://certcc.github.io/Vultron/ns/context.jsonld"
  ],
  "type": "VulnerabilityCase",
  ...
}
```

## Stability note

This namespace is currently hosted on GitHub Pages
(`certcc.github.io/Vultron`). A permanent namespace URI (e.g., a `w3id.org`
redirect or a CERT/CC-controlled domain) may be registered in a future
version of this specification. Implementations should anticipate that the URI
may migrate; the context document will carry a `owl:sameAs` declaration when
a permanent URI is established.
