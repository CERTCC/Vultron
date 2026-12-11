---
description: >
  The fields of the case, participant, and status objects, as the reference implementation defines them.
stakeholder_type: [platform-developer, project-contributor]
level: 400
page_type: reference
subject: implementation
---

# Case Model Fields

This page lists the fields of the core domain objects that make up a Vultron case, as the reference implementation defines them in `vultron/core/models/`.
For what these objects are for and how a case uses them, read [The Case Model](../topics/case_lifecycle/case_model.md) first.
For how the same objects appear on the wire, see [Vultron AS Objects](activitypub/objects.md).

!!! note "Implementation fields, not wire properties"
    The names below are the Python field names.
    On the wire they are rendered in camelCase, and fields the implementation keeps only for its own bookkeeping are not sent.

## `VulnerabilityCase`

Defined in `vultron/core/models/case/vulnerability_case.py`.

| Field | Description |
|---|---|
| `attributed_to` | The Case Owner: set when the case is created, where it is an input to `genesis_hash`, and changed to the new owner when an ownership transfer is accepted ([CM-21-024](vultron-spec/requirements/case-management.md#cm-21-002)). Required: a case without an owner is refused when it is built, loaded or received ([ARCH-10-001](specs/architecture.md#arch-10-001)) |
| `case_participants` | `CaseParticipant` records (or their URIs) |
| `actor_participant_index` | Fast-lookup map: actor URI → participant URI |
| `vulnerability_reports` | Reports associated with this case (objects or URIs) |
| `vulnerability_items` | The case's `VulnerabilityItem` entries, one for each vulnerability, in the shape of a CSAF 2.1 vulnerability entry's identity fields (objects or URIs). Empty by default ([CM-05-021](vultron-spec/requirements/case-management.md#cm-05-021)) |
| `case_references` | The case's `CaseReference` entries (objects or URIs). Empty by default ([CM-05-021](vultron-spec/requirements/case-management.md#cm-05-021)) |
| `case_statuses` | Append-only history of `CaseStatus` snapshots |
| `notes` | URIs of notes attached to the case |
| `embargo_register` | The ordered list of every embargo ever proposed on the case, appended and never removed, each an `EmbargoEvent` held whole. Each embargo stores its own `status` (`PROPOSED`, `ACTIVE`, `REJECTED`, `SUPERSEDED`, `CANCELLED` or `TERMINATED`), the embargo an activated revision `replaces`, and, once terminated, its `termination`. The case's Embargo Management (EM) state, its active embargo and its open proposals are all read from it (ADR-0212) |
| `pending_embargo_proposal_index` | Map: embargo URI → the proposal activity that offered it, for open proposals only |
| `genesis_hash` | SHA-256 hash binding the ledger to this case's origin identity: the case id, creation time and owner (`attributed_to`), computed when the case is created; a replica keeps the hash it receives, or derives the same value from the carried case when none arrives ([CLP-08-002](vultron-spec/requirements/ledger-replication.md#clp-08-002)) |
| `ledger_position` | The ledger position the case file is a projection of: the `log_index` and `entry_hash` of the last ledger entry applied to it, or `log_index` -1 with `genesis_hash` before any. Every case has one, since every case has an owner and so a genesis hash. Committing an entry, or a replica storing one, moves it to that entry, and it travels with the case on the wire as `ledgerPosition` ([SYNC-16-005](vultron-spec/requirements/ledger-replication.md#sync-16-005)) |
| `stub_summary` | Owner-chosen, human-readable description of the case used as the `summary` of the `CasePreview` carried in a stub Invite. Must be set before emitting an `Invite(VulnerabilityCase preview)[target=Actor]` — the factory raises if absent ([CM-17-010](vultron-spec/requirements/case-management.md#cm-17-010), [MV-10-001](vultron-spec/requirements/messages.md#mv-10-001)). The preview never carries the field itself ([CM-17-025](vultron-spec/requirements/case-management.md#cm-17-025)). The CASE_MANAGER builds the stub Invite from its own copy, so the field is set there. A Case Owner that is not the CASE_MANAGER does not write its own copy, so it names its own Invite's summary in the `invite-actor-to-case` request ([PCR-03-002](vultron-spec/requirements/ledger-replication.md#pcr-03-002), [CM-17-020](vultron-spec/requirements/case-management.md#cm-17-020)) |
| `parent_cases`, `child_cases`, `sibling_cases` | URIs of related cases, held as IDs only (ADR-0017); no protocol flow sets them yet. A case split will set `parent_cases` on the child and `child_cases` on the parent, and leaves `sibling_cases` unwritten (ADR-0125) |
| `active_participants` | Computed, not stored: the ids of the inline participant records that `is_active_participant` finds active, in roster order. Sent on the wire as `activeParticipants` only; the AS2 form leaves it out while any `case_participants` entry is a bare URI, so it is never a partial list. A received value that contradicts the recomputed one is refused (CM-31-003, ARCH-23-005) |

## `CaseReference`

Defined in `vultron/core/models/case_reference.py`.
A case reference is an object with its own id, which a participant offers and the CASE_MANAGER admits or declines ([CM-34-003](vultron-spec/requirements/case-management.md#cm-34-003)).

| Field | Description |
|---|---|
| `url` | Required. An AS2 `Link` whose `href` names the referenced resource, with an optional `name` and `mediaType`, and whose `rel` values are CVE reference tags written as RFC 8288 link relation types ([CM-05-005](vultron-spec/requirements/case-management.md#cm-05-005), [CM-05-012](vultron-spec/requirements/case-management.md#cm-05-012)). The `href` may be the id of a Note of the same case: a mitigation or detection written as Note text is a reference tagged `mitigation` or `signature`, with `visibility` `private`, whose Link names the Note ([CM-05-027](vultron-spec/requirements/case-management.md#cm-05-027)) |
| `name` | Optional human-readable title for the reference |
| `visibility` | Required, wire `visibility`: `private`, `public_not_disclosing` or `public_disclosing`. A resource is `public_disclosing` when it is public and would let an adversary reproduce the vul in short order; knowing only that a product has a problem does not, by itself, disclose it. A reference without it, or with any other value, is refused. A `public_not_disclosing` reference tagged `exploit` is invalid and fails to construct ([CM-34-015](vultron-spec/requirements/case-management.md#cm-34-015), [CM-05-022](vultron-spec/requirements/case-management.md#cm-05-022), [CM-05-023](vultron-spec/requirements/case-management.md#cm-05-023)) |
| `attributed_to` | Optional, wire `attributedTo`: the actor that published the referenced resource, as the reference's sender states it, not the participant that offers the reference ([CM-05-030](vultron-spec/requirements/case-management.md#cm-05-030)). Required on a `public_not_disclosing` or `public_disclosing` reference tagged `mitigation` or `signature`; one without it fails to construct ([CM-05-031](vultron-spec/requirements/case-management.md#cm-05-031)) |

The visibility is the offering participant's claim.
The CASE_MANAGER verifies it through the `AdmitCaseContentOffer` Evaluator call-out ([CM-34-010](vultron-spec/requirements/case-management.md#cm-34-010)), which judges the whole offered reference, its visibility included, and an admitted reference keeps the visibility as offered ([CM-05-028](vultron-spec/requirements/case-management.md#cm-05-028)).
The prototype stubs that call-out: by default it holds the offer for the CASE_MANAGER to decide, and a deployment may set it to admit every admissible offer, but it remains a decision point.
Before that, a reference that implies a public state its sender's own status does not report is refused whole ([CM-34-017](vultron-spec/requirements/case-management.md#cm-34-017); see [A case reference agrees with its sender's status](../topics/case_lifecycle/case_authority_and_trust.md#a-case-reference-agrees-with-its-senders-status)).
This implementation marks a reference it builds from a report's or a case proposal's links, or from a VINCE case page, as `private`, because the link states no visibility ([CM-05-029](specs/project.md#cm-05-029)).

## `CasePreview`

Defined in `vultron/core/models/case_preview.py`.
The case's preview is what a stub Invite shows an invitee that is not yet entitled to the case.
Its fields are the case's fields under the same names, each optional, and any of them may hold a `Redacted` marker.
It declares none of the case's bookkeeping `actor_participant_index`, `pending_embargo_proposal_index`, `genesis_hash` and `stub_summary` ([CM-17-025](vultron-spec/requirements/case-management.md#cm-17-025)).
It declares two fields only a projection fills: the case's `ledger_position`, and `ledger_entries`, the one field that is not a case field ([ADR-0219](../adr/0219-a-csaf-projection-is-a-case-preview-cut-by-its-call-sites-profile-then-rendered-to-csaf.md)).
A stub Invite's preview that carries either is refused ([CM-17-025](vultron-spec/requirements/case-management.md#cm-17-025)).

`CasePreview.from_case` cuts a preview from a case by the profile in `vultron/core/models/case_preview_profile.py`.
For each case field the profile names the operations the protocol permits and the one the reference implementation applies ([CM-17-010](vultron-spec/requirements/case-management.md#cm-17-010)):

| Field | What the preview shows |
|---|---|
| `id_`, `type_` | The preview's own: a new identifier and the type `CasePreview`. The case reference that carries the preview names the case |
| `summary` | The case's `stub_summary`; the cut is refused without one |
| `attributed_to` | The Case Owner, always |
| `name`, `published`, `updated` | The case's values |
| `case_statuses` | The current status alone, whole, so its EM and Public aware, eXploit public, Attacks observed (PXA) states are the case's ([CM-17-013](vultron-spec/requirements/case-management.md#cm-17-013)) |
| `embargo_register` | The embargo in force alone, whole and with its status; left out when no embargo is in force ([CM-17-002](vultron-spec/requirements/case-management.md#cm-17-002), [CM-17-011](specs/project.md#cm-17-011)) |
| `vulnerability_items` | Each item cut to its `ids`; an item the case holds only by URI is marked `Redacted` |
| `content`, `case_participants`, `vulnerability_reports`, `notes`, `case_references`, `parent_cases`, `child_cases`, `sibling_cases`, and every other AS2 property | A `Redacted` marker when the case holds a value; left out when it holds none ([MV-12-004](vultron-spec/requirements/messages.md#mv-12-004)) |

`CasePreview.for_projection` cuts a preview for a projection by one of the two profiles in `vultron/core/models/case_projection_profile.py`.
`ProjectionCut.of` in `vultron/core/models/case_projection.py` pairs that preview with the profile, whose name and Traffic Light Protocol (TLP) label the document takes:

| Field | Public profile (`public-v3`, `CLEAR`) | Joined profile (`joined-v3`, `AMBER+STRICT`) |
|---|---|---|
| `id_` | The case's identifier | The case's identifier |
| `name`, `summary`, `published`, `updated`, `ledger_position` | The case's values | The case's values |
| `case_references`, and the `references` of each `vulnerability_items` entry | Only the held references whose `visibility` is `public_not_disclosing` or `public_disclosing`; a reference held by id alone is left out | The case's values |
| `case_statuses` | The current status alone, cut to its PXA state: no EM state and no author | The current status alone, whole |
| `case_participants` | Only each `VENDOR` record that holds products, cut to its actor, name, products and product statuses | The case's values |
| Product statuses on a vendor record | Only the vendor's own and the projecting actor's own | Every author's |
| `content`, `notes`, `vulnerability_reports`, `attributed_to`, `embargo_register` | Left out | The case's values |
| `ledger_entries` | Left out | The entries whose act has a CSAF meaning, each cut to its coordinates and the actor, recipients, time and reply target of its activity, as ids |
| The other bookkeeping, related cases, `stub_summary` and every other AS2 property | Left out | Left out |

## `CaseParticipant`

Defined in `vultron/core/models/case_participant/participant.py`.

| Field | Description |
|---|---|
| `attributed_to` | The actor this record stands for; `actor_participant_index` is keyed on it |
| `case_roles` | `list[CVDRole]` — the roles this actor holds in this case |
| `participant_statuses` | Append-only history of `ParticipantStatus` snapshots |
| `products` | `list[Product]` — a vendor's products, each a CSAF 2.1 full product name (its `name`, the `branches` below the vendor, its `product_identification_helper`, and for a combined product a CSAF product path), plus its own id. Empty by default; only a `VENDOR`'s record holds any (CM-36-001, CM-36-002, ADR-0220) |
| `product_statuses` | `list[ProductStatus]` — every author's statuses of the record's products, oldest first: each names its author, its product and one vulnerability item, and states CSAF product status lists, remediations and flags. An author's last status for a product and item is its current one; another author's statuses sit beside it. Only a status of a product the record holds (CM-37-002, CM-37-006, ADR-0220) |
| `embargo_consents` | `list[EmbargoConsent]` — one Participant Embargo Consent (PEC) row for every embargo in the case's embargo register, each holding the embargo URI, one of `UNINVITED`, `INVITED`, `AGREED`, `DECLINED` or `TIMED_OUT`, and, on an `INVITED` row only, that invitation's `rsvp_deadline` (ADR-0212). A row is written `UNINVITED` when an embargo is proposed and when the participant joins the case; a missing row is a defect. Each row is an AS2 object of type `EmbargoConsent`, attributed to the participant's actor (`attributedTo`) under an id derived from that actor and the embargo, so the `CASE_MANAGER` can commit a changed row as its own ledger entry and every replica copies it. "Signatory" and "lapsed" are read from these rows and the register, never stored |
| `joined` | Whether the participant has joined the case: it was seated by case initialization or accepted its stub Invite. Defaults to `true`. One input to `VulnerabilityCase.is_active_participant`, which decides whether the participant is sent case content (CM-10-004, ADR-0213) |
| `removal_activity` | The removal fact: the id of the Case Owner's `Remove(<Actor>)` activity that took this participant out of active participation, or `None` when it is not removed. The record stays on the roster. One input to `VulnerabilityCase.is_active_participant`: a removed participant is inert whatever its embargo consent (CM-31-001, ADR-0213) |

Role-specific subclasses (`VendorParticipant`, `CoordinatorParticipant`, `ObserverParticipant`, `CaseActorParticipant`, and others) set `case_roles` for convenience.
All of them share the same `type_` value, `"CaseParticipant"`.

## `CaseStatus`

Defined in `vultron/core/models/case_status.py`.
Stored in `VulnerabilityCase.case_statuses`.

| Field | Description |
|---|---|
| `em` | `EmDimension` — the Embargo Management (EM) state (None / Proposed / Active / Revise / eXited). On a case's status this is a read-only copy the case stamps from its `embargo_register`, so it never disagrees with the register (ADR-0212). Assigning it, or its `state`, raises (SDO-03-006) |
| `pxa` | `PxaDimension` — the Publication/eXploit/Active-attacks (PXA) state |
| `public_state_basis` | `PublicStateBasis` list, wire `publicStateBasis` — why the status raises P, X or A, as its sender observed it: any number of bases per flag, each with, for P and X, who made it public (ADR-0226) and how: deliberately, unintentionally or not known (ADR-0236), an optional `summary` and evidence as `CaseReference`s (SDO-03-011). Defined in `vultron/core/models/public_state_basis.py` |
| `context` | The URI of the case this status belongs to |
| `attributed_to` | The actor who reported this status (optional) |

## `ParticipantStatus`

Defined in `vultron/core/models/participant_status.py`.
Stored in `CaseParticipant.participant_statuses`.

| Field | Description |
|---|---|
| `context` | The URI of the case this status belongs to |
| `rm` | `RmDimension` — the participant's Report Management (RM) state (Start → Received → … → Closed) |
| `vf` | `VfDimension` — Vendor-awareness / Fix-readiness state (vf → Vf → VF); present only for VENDOR participants |
| `d` | `DDimension` — Fix-deployment state (d → D); present only for DEPLOYER participants |
| `cvd_role` | The CVD roles this participant held at the time of the snapshot |
| `tracking_ids` | The participant's whole set of its own tracking IDs for the case, such as ticket numbers. Each entry is a `ParticipantTrackingId` with a required `value` and an optional free-text `tracker`, and no two entries share a `value` (CM-35-001, CM-35-003). A status an actor writes itself that names no set keeps the previous one, a list replaces it, and `[]` clears it (CM-35-004, CM-35-005). A received status is recorded exactly as sent, so one that names no set holds none (RSH-09-010). |
| `case_status` | Optional `CaseStatus` the participant believes the case to be in |

## Dimension objects

Defined in `vultron/core/models/dimensions.py` (ADR-0036).

| Dimension | Full name | State machine | Used in |
|---|---|---|---|
| `EmDimension` | Embargo Management (EM) | None/Proposed/Active/Revise/eXited | `CaseStatus` |
| `PxaDimension` | Publication/eXploit/Active-attacks (PXA) | public awareness, exploit, active-attacks | `CaseStatus` |
| `RmDimension` | Report Management (RM) | Start → Received → … → Closed | `ParticipantStatus` |
| `VfDimension` | Vendor-awareness / Fix-readiness (VF) | vf → Vf → VF | `ParticipantStatus` (VENDOR only) |
| `DDimension` | Fix-deployment (D) | d → D | `ParticipantStatus` (DEPLOYER only) |

## `CVDRole`

Defined in `vultron/enums/roles.py` as a `StrEnum`.
Participants hold zero or more roles as `list[CVDRole]`.

| Role | Meaning |
|---|---|
| `REPORTER` | Submitted the vulnerability report to others |
| `VENDOR` | Supplies the affected product; has Vendor Fix Path obligations |
| `DEPLOYER` | Deploys the vendor's fix; has deployment obligations |
| `COORDINATOR` | Neutral third party facilitating coordination |
| `OBSERVER` | Base role — admitted via Invite/Accept; no VFD obligations (ADR-0057) |
| `CASE_OWNER` | Decision-maker who administers the case |
| `CASE_MANAGER` | The case's single-writer authority for the ledger; usually held alongside `COORDINATOR` (CBT-01-015); any actor type may hold it |
| `CVE_NUMBERING_AUTHORITY` | Holds CNA status; may assign CVE IDs directly |

!!! warning "Do not use `CVDRolesFlag`"
    `CVDRolesFlag` is a legacy bitmask enum retained only for the `vultron.bt` simulator layer.
    Always use `list[CVDRole]` in new code.

## How the objects relate

```mermaid
classDiagram
    direction TB

    class VulnerabilityCase {
        id_ URI
        attributed_to URI
        case_participants list~str|CaseParticipant~
        actor_participant_index dict~str,str~
        vulnerability_reports list~str|VulnerabilityReport~
        vulnerability_items list~str|VulnerabilityItem~
        case_references list~str|CaseReference~
        case_statuses list~CaseStatus~
        embargo_register list~EmbargoEvent~
        genesis_hash str
        ledger_position LedgerPosition
    }

    class CaseParticipant {
        id_ URI
        case_roles list~CVDRole~
        participant_statuses list~ParticipantStatus~
        products list~Product~
        product_statuses list~ProductStatus~
        embargo_consents list~EmbargoConsent~
    }

    class CaseStatus {
        em EmDimension
        pxa PxaDimension
        context URI
    }

    class ParticipantStatus {
        rm RmDimension
        vf VfDimension
        d DDimension
    }

    class CVDRole {
        <<enumeration>>
        REPORTER
        VENDOR
        DEPLOYER
        COORDINATOR
        OBSERVER
        CASE_OWNER
        CASE_MANAGER
        CVE_NUMBERING_AUTHORITY
    }

    VulnerabilityCase "1" *--> "0..*" CaseParticipant : case_participants
    VulnerabilityCase "1" *--> "0..*" CaseStatus : case_statuses
    CaseParticipant "1" *--> "0..*" ParticipantStatus : participant_statuses
    CaseParticipant --> CVDRole : case_roles
```

## See also

- [The Case Model](../topics/case_lifecycle/case_model.md) — what each object is for
- [The CASE_MANAGER and the Case Ledger](../topics/case_lifecycle/case_manager_and_ledger.md) — who writes the case history
- ADR-0036: Per-Machine Dimension Objects for `CaseStatus` and `ParticipantStatus`
- ADR-0051: CaseActor Has Its Own RM Lifecycle Tracked via CaseParticipant
- ADR-0212: How embargo status and participant consent are recorded
- ADR-0057: Observer role (`CVDRole.OBSERVER`)
- ADR-0078: Retire `CVDRole.FINDER` — Reporter Is the Protocol-Salient Role
