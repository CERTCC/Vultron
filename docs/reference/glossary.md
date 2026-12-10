---
description: >
  The terms this documentation uses for the Vultron Coordinated Vulnerability
  Disclosure (CVD) protocol and its reference implementation, with the aliases
  to avoid and the ambiguities to watch for.
stakeholder_type: ALL
level: 100
page_type: reference
subject: neutral
---

# Glossary — Vultron

This glossary is the registry of the names this documentation uses: each term, the aliases to avoid for it, and the ambiguities that recur around it.
It is not the authority for what a protocol term means.
[§2 Terminology in the Vultron Protocol Specification](vultron-spec/introduction.md#2-terminology-ni) is the normative definition of every protocol term.
The rows below that carry a link to it do not restate it.
The [Concept Taxonomy](vultron-taxonomy.md) is the authority for the names of the Vultron concepts themselves — `vultron-core`, `vultron-wire`, capability sets, capability shapes.

The glossary has two parts.
The first covers the Coordinated Vulnerability Disclosure (CVD) process and the protocol, and is for every reader.
The second part, [Reference Implementation Vocabulary](#reference-implementation-vocabulary), names the classes, ports, and patterns of the Python reference implementation.
It is for the people who build against that implementation or work on it.

---

## Core CVD Concepts

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Vulnerability** | Defined in [§2.1 Actors, Participants and Cases](vultron-spec/introduction.md#21-actors-participants-and-cases): a set of conditions or behaviors that allows the violation of a security policy. The definition is taken unchanged from the [CERT Guide to CVD](https://certcc.github.io/CERT-Guide-to-CVD/tutorials/terms/vulnerability/). | Bug, issue, flaw, weakness |
| **Coordinated Vulnerability Disclosure (CVD)** | The process by which the parties affected by a vulnerability work together to manage its remediation and public disclosure. | Responsible disclosure, coordinated release |
| **Multi-Party CVD (MPCVD)** | CVD with more than one Vendor or Coordinator in the case. This documentation uses *CVD* and *MPCVD* interchangeably: the protocol is built for the multi-party case, of which single-Vendor CVD is the special case with one Vendor. See [CVD is MPCVD, and MPCVD is CVD](../topics/background/cvd-coordination-problem.md#cvd-is-mpcvd-and-mpcvd-is-cvd). | Multiparty coordination |
| **Report** | Defined in [§2.1 Actors, Participants and Cases](vultron-spec/introduction.md#21-actors-participants-and-cases): a document describing a specific vulnerability, submitted to initiate coordination. The unit of work of a Participant's [Report Management (RM) process](../topics/process_models/rm/index.md). | Submission, notice |
| **Case** | Defined in [§2.1 Actors, Participants and Cases](vultron-spec/introduction.md#21-actors-participants-and-cases): the coordination context around a specific vulnerability, and the unit of Vultron protocol activity. | Issue, coordination event |
| **Placeholder Case** | A **Case** that names no **Report** yet. An actor opens one to have a case id to share, for example while it asks a community for reports. Reports reach it later through `Add(VulnerabilityReport)` ([CM-05-002](vultron-spec/requirements/case-management.md#cm-05-002)). | Empty case, stub case |

---

## CVD Roles and Participants

The role names follow the [*CERT Guide to Coordinated Vulnerability Disclosure*](https://certcc.github.io/CERT-Guide-to-CVD){:target="_blank"}.
They are consistent with the International Organization for Standardization (ISO) and International Electrotechnical Commission (IEC) standards [ISO/IEC 29147:2018](https://www.iso.org/standard/72311.html){:target="_blank"} and [ISO/IEC 30111:2019](https://www.iso.org/standard/69725.html){:target="_blank"} except where a row says otherwise.
Each role corresponds to a `CVDRole` value in the protocol, except where noted.
The normative role definitions are in [§2.2 Roles in the specification](vultron-spec/introduction.md#22-roles).
[Case Model](../topics/case_lifecycle/case_model.md) shows how Cases, Participants, and Reports relate.

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Actor** | Defined in [§2.1 Actors, Participants and Cases](vultron-spec/introduction.md#21-actors-participants-and-cases): an identity in the protocol, named by a Uniform Resource Identifier (URI), that exists independently of any case. | Agent, endpoint. A **Coding Agent** is a contributor persona, not an Actor: write the full compound, never bare "Agent" |
| **Participant** | Defined in [§2.1 Actors, Participants and Cases](vultron-spec/introduction.md#21-actors-participants-and-cases): an Actor that has a participant record (`CaseParticipant`) on a specific Case, holding one or more CVD roles in it. The record makes the Actor a Participant, whether or not it is active. An invitee that has not accepted its **Stub Invite** and a removed participant are both Participants, but neither is an **Active Participant** (HP-01-009). | "Stakeholder" *used as a synonym for Participant*, party. The bare word is permitted in its ecosystem-category sense — see **Stakeholder Type** |
| **Active Participant** | A **Participant** entitled to case content. It meets three conditions (CM-10-004, CM-31-002, ADR-0213). First, case initialization seated it (as the **Case Owner**, the **CASE_MANAGER** or the **Reporter**), or it has accepted its **Stub Invite**. Second, it has not been removed. Third, only while an **Embargo** is active, it is a **Signatory** to that embargo. Only active participants receive ledger entries, case announcements and status broadcasts. A **Closed Participant** stays active, but it stops receiving them once its closure is recorded (CM-23-004). It may not act on the case either, except as **Closed Participant** names (CM-23-018). The case publishes its active participants as its `activeParticipants` collection. | Joined participant (ambiguous: a joined participant whose embargo consent lapsed is inert) |
| **Inert Participant** | A **Participant** record that is not an **Active Participant**. It is an invitee that has not accepted its **Stub Invite**, an invitee that rejected it, or a participant the **Case Owner** removed. It can also be a joined participant that is not a **Signatory** to the active **Embargo**, and a **Lapsed Participant** is one case of this. The roster tracks it, but it receives no case content. Unless it was removed, it still receives the Invites that ask it to join or to consent (CM-10-009, CM-31-013, ADR-0213). | Pending participant; invited participant as a name for the Inert state (describing an invitee as "newly invited" is fine, as VP-08-005, VP-08-016 and EMB-11-001 do) |
| **Closed Participant** | A **Participant** whose RM closure the case ledger records: its status entry has `rmState` `CLOSED`. It may still be an **Active Participant** by CM-10-004, but it is sent no further case content beyond the entries that record its own closure (CM-23-004, CM-23-031). The **CASE_MANAGER** refuses its activities, except as CM-23-048, CM-23-049 and CM-23-050 allow. The first is a `Reject(CaseLedgerEntry)`, which is answered with a replay capped at the participant's own closure entries. The second is a repeat of an act that would close it again (a `Leave` or a `Reject` of its Invite), which is reported `SKIPPED` because it changes nothing. A **Case Owner**'s repeated `Leave` is processed again while the case is not fully closed, because it also closes the case. | — |
| **Lapsed Participant** | An **Inert Participant** that agreed to an earlier **Embargo** in force and has not agreed to or declined the revision now in force (CM-18-001). A lapse is not timer-based. The lapsed participant is re-invited to the embargo in force (CM-18-002). The lapse carries over across further revisions until the participant answers one. It is derived from the consent rows and the embargo register, never stored (CM-18-016, ADR-0212). | — |
| **Reporter** | Defined in [§2.2 Roles](vultron-spec/introduction.md#22-roles): the Participant that submitted the Report. The protocol is concerned with who reported a vulnerability, not with who found it. | Submitter, notifier |
| **Finder** | The person or organization that discovers a vulnerability. It is not a protocol role (ADR-0078). An actor that discovers and reports holds the **Reporter** role. A discoverer who does not report is recorded in the **Report** content or a case **Note**, as metadata rather than as a role. | Researcher, discoverer. **Researcher** is also a story persona family, not a Finder: see [Story Personas](#story-personas) |
| **Vendor** | Defined in [§2.2 Roles](vultron-spec/introduction.md#22-roles): the Participant that produces the vulnerable product and is responsible for developing a fix. [Stakeholder-Specific Vulnerability Categorization (SSVC)](https://github.com/CERTCC/SSVC){:target="_blank"} version 2 and later calls this role *Supplier*; this documentation does not. | Developer, supplier, maintainer. **Maintainer** is also a contributor persona, not a Vendor: see [Story Personas](#story-personas) |
| **Deployer** | Defined in [§2.2 Roles](vultron-spec/introduction.md#22-roles): the Participant that deploys a Vendor's fix to systems it operates. ISO/IEC 29147 and ISO/IEC 30111 call this role *User*; this documentation does not. | Operator, customer. A **Node Operator** is an implementer persona that runs a Vultron deployment, not a Deployer: write the full compound, never bare "Operator" |
| **Coordinator** | Defined in [§2.2 Roles](vultron-spec/introduction.md#22-roles): the Participant that facilitates multi-party coordination without being responsible for developing a fix itself. | Mediator, facilitator |
| **Observer** | Defined in [§2.2 Roles](vultron-spec/introduction.md#22-roles): the Participant with no obligation to drive vendor, fix, or deploy transitions. The base role — the lowest non-null privilege set — admitted through the standard invitation and acceptance flow (ADR-0057, CM-25). Formerly `CVDRole.OTHER`. | Watcher, monitor, OTHER (deprecated) |
| **CVE Numbering Authority (CNA)** | Defined in [§2.2 Roles](vultron-spec/introduction.md#22-roles): the Participant authorized to assign Common Vulnerabilities and Exposures (CVE) IDs directly rather than delegating assignment to an external service; modeled as `CVDRole.CVE_NUMBERING_AUTHORITY`. | CVE authority |
| **Exploit Publisher** | A person or organization that publishes exploits. Not a `CVDRole` value: it names a behavior the protocol constrains rather than a role a Participant holds. An Exploit Publisher that takes part in a pre-public case is expected to withhold exploit code while an embargo is active. It is often also a Reporter, Coordinator, or Vendor. The *CVD Guide* does not define this role, but a future version is expected to. | — |
| **Case Owner** | Defined in [§2.2 Roles](vultron-spec/introduction.md#22-roles): the party whose disclosure decision the case exists to serve. It decides who is admitted, which roles they hold, and whether embargo terms are accepted. Modeled as `CVDRole.CASE_OWNER`. | Case creator |
| **Case Manager** | Defined in [§2.2 Roles](vultron-spec/introduction.md#22-roles): the Participant that writes the canonical case ledger and relays case-scoped messages on the Case Owner's behalf — the case's **single-writer authority**. Modeled as `CVDRole.CASE_MANAGER`. Authority follows the role and nothing else (ADR-0088). Protocol-normative prose names the authority *the CASE_MANAGER* (the role holder), never *the CaseActor* (the prototype identity). | Admin role, management role |
| **Case Actor** | The concrete actor the **prototype/demo implements** to hold `CVDRole.CASE_MANAGER`. It is an automated software actor, spawned to enact the role and automate its duties (emitting activities, maintaining the canonical ledger). It is a specific **identity/label** (`case-actor`, `.../actors/case-actor`) with **no protocol meaning**. It is **not** a synonym for the authority and **not** an identity to match on. Authority, recognition, and routing derive from the **`CASE_MANAGER` role**, never from this actor's name or URL. Code MUST NOT compare `actor_id` against a computed `case_actor_id` to decide authority (ADR-0088, refining ADR-0041). Name the authority **CASE_MANAGER** (the role holder); use **Case Actor** only for the prototype actor that happens to hold it. | Case service actor, case coordinator, "the CaseActor authority" |
| **Case Actor Service** | The provisioning endpoint (configured as `case_actor_service_url`) that receives `CaseProposal`s and spawns the `case-actor` identities that enact `CASE_MANAGER`. A hosting/provisioning concern — distinct from the authority (the **role**) and from any one **Case Actor** identity it spawns. Hosting location and URL shape carry no authority signal (ADR-0088). | Case actor URL, provisioning service |

{% include-markdown "../start/_paths/coordinate-cases/reference__glossary--cvd-roles-and-participants.md" %}

---

## Documentation Audience

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Stakeholder Type** | Why a reader is here reading about Vultron, declared as `stakeholder_type` in a `docs/` page's frontmatter and used to organize reader-facing documentation (ADR-0102). The permitted values are normative in DF-11-001 and are listed below. A stakeholder type is **not** a **CVDRole**, and the two vocabularies deliberately share no value. *A role is assumable, inhabitable, temporal; a type is ontological, identity-formed, and slow to change.* An organization's roles vary from case to case, while what brought its engineer to this documentation does not. No page shows its own type to readers (DF-11-009). | Role, audience track, reader level |
| **Prerequisite Level** | How much a reader must already know before a `docs/` page makes sense, declared as `level` (100–500) in its frontmatter. One ladder that sorts site-wide, though each subject area judges its own 300 by its own criteria. A property of a **page**, never of a reader — there is no "300-level reader". A page's own level is never rendered and never navigated by (DF-11-004). | Difficulty, reader level, track |
| **Page Type** | Which kind of page a reader-facing `docs/` page is, declared as `page_type` in its frontmatter (DF-11-018, ADR-0136). It is one of the four Diátaxis content types (`tutorial`, `how-to`, `explanation`, `reference`), or `routing` for a page that mainly gives directions. Unlike the stakeholder type and level, it is shown: the site renders it as a badge above the page title, and a routing page shows none (DF-11-037). A property of the page's content, not of the directory it sits in. | Content type, quadrant label |
| **Page Subject** | Whether a reader-facing `docs/` page is about the Vultron protocol or about CERT/CC's reference implementation, declared as `subject` in its frontmatter (DF-11-025, ADR-0136). The values are `protocol`, `implementation`, or `neutral` for a page about neither. Like the stakeholder type and level, it is declared but not shown. A check keeps a protocol page and an implementation page out of the same navigation section (DF-11-020). | Page topic |

{% include-markdown "../includes/stakeholder_types.md" %}

---

## Story Personas

A persona is the speaker of a [user story](user_stories/index.md): the "As a …" that opens it.
The personas form four families, and each family maps one to one onto a **Stakeholder Type**.
**Participant** is the family for `cvd-practitioner`, and its members are the CVD roles listed under [CVD Roles and Participants](#cvd-roles-and-participants).
**Implementer** is the family for `platform-developer`, **Researcher** for `process-researcher`, and **Contributor** for `project-contributor`.
A story's speaker is the highest level that includes every party the story concerns and no party it does not.
"As a Participant" therefore means every CVD role, "As a Vendor" means one, and "As an Implementer" means every member of that family.
Name a member only when the story does not hold for the whole family.
A persona is neither a `CVDRole` value nor a `stakeholder_type` value.
A Participant-family story that names a role says whose need it states; it does not assign that role to anyone in a case.

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Persona** | The speaker of a user story, named from the four families below. A story-writing vocabulary only: a persona is not a `CVDRole` and not a `stakeholder_type` value. | Role, stakeholder type, user type |
| **Implementer** | The persona family for the `platform-developer` stakeholder type: people who build or run software that speaks the protocol. Its members are **Peer Implementer**, **Node Operator** and **Tool Author**. | Developer, integrator |
| **Peer Implementer** | An **Implementer** who builds a Vultron-compatible peer: software that exchanges protocol activities with other implementations. | — |
| **Node Operator** | An **Implementer** who runs a Vultron deployment and keeps it healthy. Not the **Deployer** role: the bare word "Operator" stays an alias to avoid for **Deployer**, so write the full compound. | Operator, admin, sysadmin |
| **Tool Author** | An **Implementer** who builds tools that consume the protocol or the API: conformance suites, clients, and automated clients. | Tool vendor, integrator |
| **Researcher** | The persona family for the `process-researcher` stakeholder type: people who study, write or check the protocol model and the record it produces. Its members are **Protocol Author** and **Auditor**. Not the **Finder**: the bare word "Researcher" stays an alias to avoid for **Finder** outside a story's speaker. | Security researcher *(that is a **Finder**)* |
| **Protocol Author** | A **Researcher** who writes or audits the protocol model: its state machines, invariants and message semantics. | Spec writer, designer |
| **Auditor** | A **Researcher** who reviews a case record after the fact to establish what happened and when. | Reviewer, inspector |
| **Contributor** | The persona family for the `project-contributor` stakeholder type: people and agents who work on this repository. Its members are **Maintainer**, **Coding Agent** and **Demo Operator**. | Developer, committer |
| **Maintainer** | A **Contributor** who owns the repository's gates and releases. Not the **Vendor** role: "maintainer" stays an alias to avoid for **Vendor** outside a story's speaker. | Owner, admin |
| **Coding Agent** | A **Contributor** that is an AI or scripted program, working under the repository's rules and gates. Not an **Actor**: the bare word "Agent" stays an alias to avoid for **Actor**, so write the full compound. | Agent, bot |
| **Demo Operator** | A **Contributor** who runs the multi-actor demos to evaluate the protocol. | Demo user, tester |

---

## Case State Model (Six Dimensions)

The **Case State (CS)** tracks awareness and readiness across six binary dimensions:

| Abbreviation | Uppercase | Lowercase | Meaning |
|---|---|---|---|
| **V/v** | **V** | **v** | Vendor is aware / unaware |
| **F/f** | **F** | **f** | Fix is ready / not ready |
| **D/d** | **D** | **d** | Fix is deployed / not deployed |
| **P/p** | **P** | **p** | Public is aware / unaware |
| **X/x** | **X** | **x** | Exploit code is public / not public |
| **A/a** | **A** | **a** | Active attacks have been observed / not observed |

Each transition from lowercase to uppercase represents an event.
After a dimension becomes uppercase, it cannot go back to lowercase.
The first three dimensions form the Participant-specific **Vendor Fix Path** (VFD) and the last three the case-wide **Public State** (PXA).

The 2^6 letter combinations give a 64-state lattice, and only 32 of these are compound states.
`vF*` (fix ready, vendor unaware) and `*fD*` (fix deployed, fix not ready) are structurally impossible.
So VFD has 4 states and PXA has 8, and 4 × 8 = 32 ([§8.3 Case State as a Compound Tuple](vultron-spec/tracking-models.md#83-case-state-as-a-compound-tuple), SM-09-002, CSB-17-001).

---

## State Machines and Status

The specification defines five state machines: Report Management (RM), Embargo Management (EM), Participant Embargo Consent (PEC), VFD, and PXA.
Every Participant tracks all five ([§13.2 Capability Sets](vultron-spec/conformance.md#132-capability-sets)).
The Case State is the compound of VFD and PXA ([§8.3 Case State as a Compound Tuple](vultron-spec/tracking-models.md#83-case-state-as-a-compound-tuple)).
For this reason, the formal protocol pages count three machines (RM, EM, CS), where the specification counts five.

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Report Management (RM)** | Per-participant state machine tracking a Report's lifecycle: Start → Received → {Invalid \| Valid} → {Accepted \| Deferred} → Closed. It runs independently for each participant ([§6 Report Management (RM) State Machine](vultron-spec/tracking-models.md#6-report-management-rm-state-machine-n)) | Report workflow, report state |
| **Embargo Management (EM)** | Global (per-case) state machine tracking embargo coordination: None ⇄ Proposed → Active or Revise; Active ⇄ Revise; Active or Revise → eXited. A case has at most one embargo in force. A case's EM state is computed from its **Embargo Register** and is never set directly. Every register step must move it along an EM transition (ADR-0212, [§7 Embargo Management (EM) State Machine](vultron-spec/tracking-models.md#7-embargo-management-em-state-machine-n)) | Embargo workflow, embargo state |
| **Participant Embargo Consent (PEC)** | Per-participant, per-embargo tracking of one Participant's **Embargo Consent**. It keeps one consent row for every **Embargo Register Entry**, and each row is `UNINVITED`, `INVITED`, `AGREED`, `DECLINED` or `TIMED_OUT`. The triggers `INVITE`, `AGREE`, `DECLINE`, `TIME_OUT` and `CARRY_OVER` move the rows (CM-18-001, CM-18-003, ADR-0212, [§9 Participant Embargo Consent (PEC) State Machine](vultron-spec/tracking-models.md#9-participant-embargo-consent-pec-state-machine-n)). **Signatory** and **Lapsed** are reads of the rows and the register, not states | — |
| **Case State (CS)** | The compound of the participant-specific **Vendor Fix Path** (VFD: vfd → Vfd → VFd → VFD) and the participant-agnostic **Public State** (PXA). It has 32 compound states ([§8.3 Case State as a Compound Tuple](vultron-spec/tracking-models.md#83-case-state-as-a-compound-tuple)) | Vulnerability state, case lattice, 40-state model |
| **Participant-Specific State** | State that each Participant holds for itself (SDO-03-002, CM-18-001). It consists of its **Report Management (RM)** state and its **Embargo Consent** to each embargo. It also includes its **Vendor Fix Path** state as a Vendor or its deployment state as a Deployer. Each Participant's copy is independent of every other's | Per-vendor state (Deployers and other roles hold it too) |
| **Participant-Agnostic State** | State that belongs to the case as a whole and is the same for every Participant. It consists of the case's **Public State** (PXA) and its **Embargo Management (EM)** state, and the **Case Status** carries both | Shared state (say what it is shared by: the case) |
| **Case Status** | Defined in [§2.3 Protocol Objects and Messages](vultron-spec/introduction.md#23-protocol-objects-and-messages): the case's shared state — its embargo state and what is publicly known. Canonical: only the CASE_MANAGER writes it. | State record |
| **Participant Status** | Defined in [§2.3 Protocol Objects and Messages](vultron-spec/introduction.md#23-protocol-objects-and-messages): a Participant's report about its own state, or its observation about the world. A claim, not a state change. | Status record |
| **State Transition** | Defined in [§2.4 State, Embargo and Disclosure](vultron-spec/introduction.md#24-state-embargo-and-disclosure): a change from one state to another in any of the five state machines; always forward, because events cannot be undone | State change, event |
| **Communicating Hierarchical State Machine** | The formal protocol architecture: N independent processes (Participants) coordinating state transitions through message passing | Protocol model, message-driven coordination |
| **Composite State** | A Participant's complete state in the formal protocol, represented as the 3-tuple (q^rm, q^em, q^cs) | Participant state, actor state |

---

## Embargo and Timing

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Embargo** | Defined in [§2.4 State, Embargo and Disclosure](vultron-spec/introduction.md#24-state-embargo-and-disclosure): a time-bounded agreement among the Participants of a Case not to disclose the vulnerability publicly before an agreed point. | NDA, disclosure delay; embargo period for the agreement itself (say *duration* for its length) |
| **EmbargoEvent** | The terms object of an **Embargo**: its end (`end_time`) and the case or report it applies to (`context`) (`vultron/core/models/embargo_event.py`). It is the object that an embargo `Invite` carries, that a Reporter's `Offer(VulnerabilityReport)` carries as its `proposedEmbargo` (EP-04-004), and that the **Case Owner**'s `Update(EmbargoEvent)` of its status and the `Create(EmbargoEvent)` ledger record carry. An invitee's `Accept` carries the `Invite`, not the terms object. It also stores its own state: its status in the **Embargo Register**, the embargo an activated revision replaced, how it ended once terminated (ADR-0212), and its start (`start_time`), which its activation sets to the moment it was accepted (VP-05-003). Its `end_time` is required and has no default, because the **Protocol Default** is the only fallback duration (EP-04-010). | Embargo record |
| **Embargo Consent** | A **Participant**'s individual agreement to or rejection of an **Embargo** (a personal commitment, distinct from the **Embargo** itself). It is recorded as one consent row per (**Participant**, **Embargo Register Entry**), and each row holds `UNINVITED`, `INVITED`, `AGREED`, `DECLINED` or `TIMED_OUT` (CM-18-001, ADR-0212, ADR-0118). Every row is written. A proposal gives every current Participant an `UNINVITED` row, and a new Participant record gets one for every entry already in the register. Reading a missing row raises an error. `UNINVITED` means "not asked about this embargo", not "has not consented yet". So `AGREE` and `DECLINE` are valid directly from it, without an intervening invitation (ADR-0048, CM-18-003). A **Participant** is a **Signatory** when its row for the **Active Embargo** is `AGREED`. Whether it has **Lapsed** is read the same way. Neither is a state, and neither is stored. A revision that is merely proposed changes no one's consent to the embargo in force (EP-05-002). A row for an entry in a final register status accepts no change | Embargo acceptance, embargo stance |
| **Active Embargo** | The currently in-force **Embargo** for a **Case**: the one whose **Embargo Register Entry** has status `ACTIVE`. A case has at most one. Distinct from EM state `ACTIVE`, which is the whole case with an embargo in force and no revision open (ADR-0212) | Current embargo, ongoing embargo |
| **Proposed Embargo** | An **Embargo** that has been proposed and not yet decided by the **Case Owner**: one whose **Embargo Register Entry** has status `PROPOSED`. Several may be open at once. One that is proposed while an **Active Embargo** is in force is a revision of it (EP-08-004, ADR-0212) | Embargo offer, pending embargo |
| **Embargo Register** | The case's ordered list of every **Embargo** ever proposed on it, each an **EmbargoEvent** held whole and counted as one **Embargo Register Entry**, appended and never removed (ADR-0212). Every change is a register step that keeps the register's invariants. At most one entry is `ACTIVE` and at most one is `TERMINATED`, never one of each. A `SUPERSEDED` entry exists only beside exactly one `ACTIVE` or `TERMINATED` entry. No entry is `PROPOSED` while one is `TERMINATED`. Nothing changes once an entry is `TERMINATED`. The case's EM state is computed from it ([§7.1.1 The Embargo Register](vultron-spec/tracking-models.md#711-the-embargo-register)) | Embargo list, embargo history |
| **Embargo Register Entry** | One **Embargo** in an **Embargo Register**: the **EmbargoEvent** itself, which stores its status (`PROPOSED`, `ACTIVE`, `REJECTED`, `SUPERSEDED`, `CANCELLED` or `TERMINATED`) and, for an activated revision, the embargo it replaced (ADR-0212). `REJECTED`, `SUPERSEDED`, `CANCELLED` and `TERMINATED` are final. A `TERMINATED` embargo stores its termination, with its structured cause, `END_TIME_REACHED` included (EMB-13-010) | — |
| **Lapsed** | A read, not a state. A **Participant** has lapsed when three conditions hold (CM-18-001). First, an entry of the **Embargo Register** is `ACTIVE`. Second, the Participant's consent row for that entry is neither `AGREED` nor `DECLINED`. Third, on the chain of replaced embargoes back from that entry, the first one whose row is `AGREED` or `DECLINED` has an `AGREED` row. It agreed to an embargo that a longer revision has since replaced. Nothing is written to lapse anyone (CM-18-016). See **Lapsed Participant** | Expired consent |
| **Pocket Veto** | A timer-based transition in the **Embargo Consent** state machine. If a **Participant** does not respond before an invitation's deadline, the `TIME_OUT` trigger moves its `INVITED` row for that invitation to `TIMED_OUT`. Inaction is recorded as a time-out, never as an explicit `DECLINED` (CM-18-002, CM-18-022, ADR-0118). The **CASE_MANAGER** sweeps overdue invitations lazily, before it commits the **Case Owner**'s decision on a proposal and whenever it processes another embargo activity for the case (CM-28-015, CM-28-028). The window is the *implicit* form of the **RSVP Deadline**. When an invitation carries an explicit `Invite.end_time`, that value supersedes the window (CM-28-002). The policy default (7 days, EP-07-001, EP-07-009) applies only when `Invite.end_time` is absent (CM-28-019). The two are one mechanism, not two (ADR-0065) | Embargo invitation timeout, implicit rejection |
| **RSVP Deadline** | The activity-level `end_time` on an `Invite(EmbargoEvent)`, giving the invitee an explicit respond-by instant after which the invitation is no longer open. Distinct from the nested `Invite.object_.end_time`, which is when the **Embargo** itself ends — the same invitation carries both, one nesting level apart. It is bounded at both ends. It is never earlier than the minimum window. The minimum window is the lesser of a configurable window, 72h by default (EP-07-008, EP-07-010), and the time remaining in the **Embargo** (EP-07-002/EP-07-003). The deadline is never later than the Embargo's own end, whether it came from an explicit `Invite.end_time` or from the policy window (EP-07-006, EP-07-011). Recorded on the invitee's `INVITED` **Embargo Consent** row for that embargo (`EmbargoConsent.rsvp_deadline`), so concurrent invitations keep their own deadlines (CM-28-013). Enforced lazily by the **CASE_MANAGER** (CM-28-003). A late **Accept** is never refused for being late: it is answered by whether the embargo it names is still available, as an on-time one is (EMB-17, MSM-07-012). Introduced by ADR-0065, bounded by ADR-0096 | Invite expiry, respond-by deadline, invite end_time |
| **EmbargoPolicy** | An actor-level declaration of embargo preferences (preferred, minimum, and maximum duration). It allows coordinators to evaluate compatibility before they propose an embargo. | Embargo preferences |
| **Default Embargo** | The **Embargo** a **Case** begins with at creation when it comes from a default rather than from a Reporter's proposal: from the **Case Owner**'s published **EmbargoPolicy** (its **Actor Default**) or, failing that, from the **Protocol Default** (EP-04-001, EP-04-005, EP-04-019, ADR-0096). It is in force from creation (`EM.ACTIVE`), never merely proposed. When a Reporter's shorter proposal wins instead, the **Actor Default** is registered as a pending revision (EP-04-016). A case gets a default embargo at most once (EP-04-012). Name the specific source only when the text is about the split between the two sources. | — |
| **Actor Default** | The embargo duration carried by an Actor's published **EmbargoPolicy**. `em/defaults.md` calls it a *standing proposal*: a Reporter who submits without contrary terms has tacitly accepted it. An actor default **does** compete in the shortest-proposal-wins comparison (EP-04-003). One of the two sources of a **Default Embargo**: say *actor default* only when the text is about the split between the two sources, and *default embargo* otherwise. | — |
| **Protocol Default** | The **Embargo** duration applied when no proposal and no **Actor Default** applies, so that an embargo-eligible **Case** always begins with an **Active Embargo**. Configurable (EP-04-015), but constrained to 72 hours–5 days (EP-04-018) — deliberately short so that publishing an **EmbargoPolicy** is the rewarded behavior. It is the value when the candidate set is empty, and it is **never a candidate itself**. It does not compete under shortest-wins (EP-04-006), because a short default that did compete would cap every embargo in the system at its own length. It is also not a minimum — a Reporter may propose less and get it (EP-04-007). Does not apply once P/X/A is set (EP-04-008). Introduced by ADR-0096. One of the two sources of a **Default Embargo**: say *protocol default* only when the text is about the split between the two sources, and *default embargo* otherwise. | Fallback embargo, minimum embargo |
| **Signatory** | A **Participant** whose **Embargo Consent** row for the **Active Embargo** is `AGREED` (`CaseParticipant.is_signatory`), so it is bound by that embargo. It is a read of the rows and the **Embargo Register**, never a stored state, so the two cannot drift out of sync (CM-18-001, CM-18-016, ADR-0212, [§9.3 Signatory and Lapsed](vultron-spec/tracking-models.md#93-signatory-and-lapsed)). With no embargo in force, no **Participant** is a signatory. | Embargo Adherence, embargo acceptance, embargo compliance |
| **Publication** | Defined in [§2.4 State, Embargo and Disclosure](vultron-spec/introduction.md#24-state-embargo-and-disclosure): a deliberate act by a Participant that makes vulnerability information publicly available. Distinct from **Public Awareness**, which is a fact about the world no Participant controls. | Disclosure (unqualified), release |

---

## Messaging and Protocol

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Semantic Type** (or **MessageSemantics**) | What a **Wire Activity** means, judged from its shape alone (for example, `SUBMIT_REPORT` or `INVITE_TO_EMBARGO_ON_CASE`). The label is the same whether the activity is sent, received, or written to a case ledger. The complete set is Vultron's vocabulary. A receiver uses it to find a handler, and recognizing one does not imply a handler exists. One semantic type has one or more **Occasions**, and is not a **Message Type** ([ADR-0083](../adr/0083-formal-message-set-and-as2-vocabulary-are-different-shapes.md)). The case ledger field `semanticType` holds a semantic type | Activity type, message type, meaning, event type |
| **Wire Activity** | An ActivityStreams 2.0 (AS2) activity of a given shape as sent between Actors, such as `Offer(VulnerabilityReport)`. It is written with the `type` values a sender puts on the wire, whether AS2 or Vultron extension (such as `EmbargoEvent`). Parentheses hold an activity's object; brackets after it name other fields that tell occasions apart — `Accept(Invite(EmbargoEvent)[target=Actor, context=VulnerabilityCase])`. The notation never names recipients or roles; see [Wire Activity Notation](vultron-spec/annex-c-notation.md#wire-activity-notation) | Message type (that is the formal message set), message; AS2 shorthand (a **Protocol Shorthand** is the two-letter code) |
| **Occasion** | A situation in a case that a sender conveys by sending a particular **Wire Activity**. A distinguishing field value, state context or sender standing sometimes narrows it. For example, "a fix is ready" is an occasion of `Add(ParticipantStatus)` with `vfState` `VF`. `Add(CaseStatus)` carries three occasions, told apart by `pxaState`. See [Message Types](messages/index.md) | Meaning, use, event (an occasion is the sender's situation, not a received event) |
| **Addressee** | The actor an activity is sent to. An **Occasion** declares its addressee as one side of a sender rule: the **CASE_MANAGER**, a **Participant**, or an **Actor** that holds no replica of the case (HP-01-024). The occasion table shows it as "Send to" (MSM-08-009, ADR-0129). The addressee of a request, as its receiver recorded it, is the only actor that may answer it. Examples are the Vendor or Coordinator a report `Offer` went to, the **Case Actor Service** a **CaseProposal** went to, and the actor a **Case Ownership Transfer** offer names. The occasion table's "Sent by" names that position by the request it answers ("the addressee of the case proposal"). It is a position held within one exchange, not a CVD role: the same actor is the addressee of one request and the sender of the next (HP-01-009). The addressee of an Invite is its **Invitee**. | Named actor; recipient, for the addressee of a request (an activity's `to` recipients include actors that answer nothing) |
| **Invitee** | The sole `to` recipient of an Invite, whether a **Stub Invite**, a **Full-Case Invite** or an embargo Invite. An embargo Invite also names it in `target` ([ADR-0205](../adr/0205-invites-use-as2s-slots-and-the-stub-is-the-cases-preview.md)). It is the only actor that may answer the Invite, and a receiver checks the answer against the Invite it recorded (EP-09-010, CM-11-017). A position held within one exchange, not a CVD role (HP-01-009, ADR-0129). An invitee to a case holds an **Inert Participant** record until it accepts. | Invited actor |
| **Author** | The actor that wrote an object, such as a **Note** or a case proposal: the object's `attributedTo` as its receiver recorded it. A note's author may withdraw the note while it is an **Active Participant**, and the **Case Owner** may withdraw any note (CM-30-001). Only a case proposal's author may redeliver it: the **CASE_MANAGER** refuses a proposal identifier it recorded for another proposer (CP-05-010). A participant record's author is the participant it names. So only that participant sends a status onto the record, except for the on-behalf v→V and d→D that the **CASE_MANAGER** or **Case Owner** may assert (RSH-08-007). A position held within one exchange, not a CVD role (HP-01-009, ADR-0129). | Creator, owner (ambiguous with **Case Owner**) |
| **Message Type** | Defined in [§2.3 Protocol Objects and Messages](vultron-spec/introduction.md#23-protocol-objects-and-messages): one of the operations the protocol defines, each named by a **Protocol Shorthand**. The [formal message set](formal_protocol/messages.md) has 28: RM messages (RS, RI, RV, RD, RA, RC, RK, RE), EM messages (EP, ER, EA, EV, EJ, EC, ET, EK, EE), CS messages (CV, CF, CD, CP, CX, CA, CK, CE), and General messages (GI, GK, GE) | Protocol message category |
| **Protocol Shorthand** | Defined in [§2.3 Protocol Objects and Messages](vultron-spec/introduction.md#23-protocol-objects-and-messages): the two-letter code naming a **Message Type** by its meaning rather than its wire form — `RS`, `EP`, `CV`, and so on | — |
| **State-Change Notification** | The core protocol principle: every participant state transition SHOULD generate a message to inform other participants; implements "Avoid Surprise" | Status announcement, state broadcast |
| **Inbox** | The protocol endpoint where an Actor receives incoming Activities from other parties | Receiver, endpoint |
| **Outbox** | The protocol channel through which an Actor broadcasts Activities to other known parties | Sender, distribution |
| **Precondition** | The required state(s) that must be true before a message can be sent or a state transition is valid (e.g., Participant must be in RM Accepted to send RS) | State requirement, prerequisite |
| **CaseProposal** | An ActivityStreams 2.0 (AS2) negotiation object sent by any actor (typically a Vendor or Coordinator) to a **case actor service** to request the creation and management of a new Case. The CASE_MANAGER, not the requesting actor, is the authoritative case creator. The CaseProposal is the mechanism by which an actor delegates case initialization to a case actor service (ADR-0023, ADR-0041). | Case request, case creation request |
| **Case Ownership Transfer** | The protocol sequence that transfers the `CASE_OWNER` role from one actor to another. It uses an `Offer(VulnerabilityCase)` → `Accept` handshake routed through the CASE_MANAGER. The **Case Owner** sends its own `Offer(VulnerabilityCase)`, with the transferee as `target`, to the CASE_MANAGER. The CASE_MANAGER records it and makes its own Offer from it, which the transferee answers (ADR-0053, ADR-0148, ADR-0199, [§12.3 Case Ownership Transfer](vultron-spec/interactions.md#123-case-ownership-transfer-n)). | Case transfer, ownership handoff |
| **Suggest-Actor-to-Case** | The CASE_MANAGER-routed protocol flow for inviting a new actor to a case. A **Participant** sends `Offer(Actor)[target=VulnerabilityCase]` to the **CASE_MANAGER**, and the CASE_MANAGER presents the recommendation to the **Case Owner**. If the Case Owner approves, the CASE_MANAGER issues the **Stub Invite**, carrying any active embargo, to the suggested actor (ADR-0026). | Add participant, inject participant |
| **Stub Invite** | `Invite(VulnerabilityCase preview)[target=Actor]`: the **CASE_MANAGER**'s invitation to join a case, naming the invitee in `target` and carrying a reply deadline. Its `object` is a typed reference to the case whose `preview` is the case stub, a **Stub Object** (ADR-0205). Sending it creates the invitee's **Inert Participant** record; `Accept` joins the case and `Reject` closes the record (CM-11-006, CM-11-007, ADR-0213). | Case invitation (ambiguous with **Full-Case Invite**) |
| **Full-Case Invite** | `Invite(whole VulnerabilityCase)[target=Actor]`: the **CASE_MANAGER**'s request, sent after a participant joins and has been replayed the case ledger, for that participant's judgment of the case. Its `object` is the whole case and its `target` the participant (ADR-0205). It carries the CASE_MANAGER's ledger position as a floor, and its replies `Accept`, `TentativeReject` and `Reject` record RM `VALID`, `INVALID` and `CLOSED` (CM-11-010, CM-11-031, CM-11-011, ADR-0121). | Case Invite (ambiguous with **Stub Invite**), validate-report request |
| **Refusal Notice** | The `Refuse`, the Vultron subtype of `Reject` sent as `"type": ["Refuse", "Reject"]`, that the **CASE_MANAGER** sends to an asserting **Participant** when a precondition guard refuses its assertion, or when the sender guard refuses a **Participant** of the case that has not left it (CLP-05-010). It carries the refused activity inline as `object`, `inReplyTo` naming it, and the guard's reason in `summary`. It is addressed to the asserter alone. It is not ledgered, and the participant closes the pending assertion it recorded for the refused activity. No notice answers a refusal at a door guard — the post-close write boundary, the addressee check, the path stage or the closed-sender door — nor one by the sender guard of a sender outside the case, a repeat whose effect is already in place, a redelivery, or the CASE_MANAGER's refusal of its own activity, except the optional reply to a late `Leave(VulnerabilityCase)` at the post-close write boundary (CM-23-057). A `Refuse` of an `Invite` or an `Offer` is a refusal, and a `Reject` of one is a decline (CLP-05-001, CLP-05-006, CLP-05-007, CLP-05-009, ADR-0141, ADR-0196). See [Faults and Acknowledgments](messages/faults_and_acknowledgements.md#refusal-notice) | Rejection notice, refusal message, negative acknowledgment (ambiguous with `Create(ProcessingFault)` and `Reject(CaseLedgerEntry)`) |
| **Liberal Accept** | The protocol robustness principle (Postel's Law applied): be conservative in what you send, liberal in what you accept; refuse the narrowest thing that must be refused. | — |
| **Per-Dimension Adjudication** | *Retired by ADR-0107.* The former pattern of judging each state-machine dimension of a received `ParticipantStatus` separately and recording the accepted ones with the refused ones carried forward (ADR-0061). It recorded a status nobody sent, so a received status is now accepted whole or refused whole, and the refusal names every refused dimension (RSH-09). | Partial accept |
| **Stub Object** | A minimal ActivityStreams 2.0 object carrying at least `id` and `type` and no restricted content. It is used for selective disclosure. The protocol's one stub is the case stub, the case's `preview` on the case reference a **Stub Invite** carries as its `object`. It is defined in [§2.3 Protocol Objects and Messages](vultron-spec/introduction.md#23-protocol-objects-and-messages) and used in [§12.2 Invitation and Acceptance in the protocol specification](vultron-spec/interactions.md#122-invitation-and-acceptance-n) | Lazy-loaded object, header-only object, object reference |

---

## Data and Relationships

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Case Event** | One CVD event derived from a case ledger entry: a report-management, fix-path, deployment or public-state change, a participant joining, an embargo starting or ending, a consent answer, or a defensive fact read from an admitted case reference: a mitigation or detection available or published, or a fix published. It names whom it belongs to (a participant, or the case), the entry that caused it with that entry's commit stamp and claimed time, and the data gaps that limit what its time means. The case ledger is the record; the case event is read from it and never stored | Event, state change record |
| **Note** | Unstructured text attached to a Case by a Participant; used for comments, observations, and negotiation | Comment, annotation, memo |
| **Parent/Child/Sibling Cases** | Hierarchical relationships between Cases: a Case can split (children) or merge (parent); siblings share a common parent | Case relationships, case graph |

---

## Sync, Authority & Replication

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Log-Centric Architecture** | A system design where the **CASE_MANAGER** is the authoritative single writer of an append-only, hash-chained **canonical recorded log**. In this design, all externally visible replicated state is a deterministic projection of that log | Log-based architecture, event sourcing |
| **Single-Writer Regime** | The design principle that the **CASE_MANAGER** (acting as de facto replication leader) is the only node that appends to the authoritative **canonical recorded log**. It simplifies consistency guarantees and avoids concurrent-write conflicts ([§10.1 Single-Writer Authority](vultron-spec/interactions.md#101-single-writer-authority)) | Single leader, master authority |
| **Canonical Recorded Log** | The case ledger as [§2.3 Protocol Objects and Messages](vultron-spec/introduction.md#23-protocol-objects-and-messages) defines it: the case's authoritative, append-only history. Only the **CASE_MANAGER** writes it. It is hash-chained for verification and replicated to **Participants** via `Add(CaseLedgerEntry)` messages | Authoritative log, master log |
| **Case Ledger Entry** | Defined in [§2.3 Protocol Objects and Messages](vultron-spec/introduction.md#23-protocol-objects-and-messages) as `CaseLedgerEntry`: one entry in the case ledger, recording one admitted change. The **CASE_MANAGER** timestamps it (the timestamp is never copied from inbound **Activities**), and it is hash-chained to its predecessor | Log item, journal entry |
| **Ledger Admission** | The **CASE_MANAGER**'s verdict on an inbound assertion: *admitted* or *refused* (CLP-02-012, CLP-04-007, CLP-04-008, CLP-05-001). An admitted assertion is committed as a **Case Ledger Entry**. A refused assertion is logged and never ledgered. When a precondition guard refused it, it is also answered with a refusal notice to the asserter. Distinct from the `Accept` and `Reject` **Activities**: a **Participant**'s `Reject` answering a request is a case event and is admitted and ledgered like its `Accept`. `HandlerDisposition.REFUSED` is the handler-level form of a refusal | Accepted assertion, rejected assertion, rejection outcome |
| **Eventual Consistency** | The replication guarantee that **Participant** replicas converge to the **CASE_MANAGER**'s state as **Case Ledger Entries** are delivered and processed | Convergence property |
| **Participant Case Replica** | A local copy of **VulnerabilityCase** state maintained by a **Participant** node; must satisfy PCR safety rules (proper seeding, no out-of-order mutations) and convergence to the **CASE_MANAGER**'s authoritative state | Case replica, local case copy |
| **Case File** | The state of a case that replicates: report management, participant records and status, the embargo register and participant embargo consent, notes and reports. Every change the **CASE_MANAGER** makes to it is committed as its own **Case Ledger Entry**. A **Participant Case Replica** applies the entries by copying, so two replicas at the same ledger position hold identical case files (CLP-07-013, CM-23-016, ADR-0124) | Case record, case snapshot |
| **Case Bookkeeping** | The records the **CASE_MANAGER** keeps alongside a case while it works it, such as who recommended whom, offer records and pending markers. Not part of the **Case File**: never ledgered, never replicated, and never read to compute a case-file value (CLP-07-014) | Scratchpad, ephemera, case metadata |
| **Trust Bootstrap** | The first-time establishment of which actor a **Participant** trusts as a case's **CASE_MANAGER**. It comes from a relationship the Participant had before the case reached it. For the participants a case starts with, the bootstrap is a one-time `Create(VulnerabilityCase)`. For a later joiner, it is the **Stub Invite**. Its result is a **Trust Anchor** (CBT-01, CBT-04, PCR-03-004) | Trust handoff, initial trust |
| **Trust Anchor** | A **Participant**'s own local record, written from a message it had reason to expect, of which actor is a case's **CASE_MANAGER**. A Participant accepts case updates only from the actor its trust anchor names. The participant list a sender supplies is never a trust anchor (CBT-01-006, PCR-03-004) | Trusted sender list, trust record |
| **Case Replica Seeding** | The process of initializing a **Participant Case Replica** by receiving an `Announce(VulnerabilityCase)` or `Create(VulnerabilityCase)` activity from the **CASE_MANAGER**. It must occur before case-context activities can be processed | Replica initialization, case sync |
| **Append-Only Ledger** | The first ledger synchronization phase: establishes the local append-only case ledger with hash-chain indexing, providing the cryptographic integrity foundation for all subsequent replication phases. Each entry is immutable once committed and uniquely identified by its content hash. | SYNC-1, phase 1 |
| **Ledger Fanout** | The second ledger synchronization phase: one-way replication from the authoritative **CASE_MANAGER** to all **Participant Actors** via `Add(CaseLedgerEntry)` messages. A participant's replica is considered synchronized when its log tail hash matches the **CASE_MANAGER**'s. | SYNC-2, phase 2 |
| **Ledger Reconciliation** | The third ledger synchronization phase: a full sync loop with retry and backoff that detects and repairs gaps in participant replicas. It ensures eventual convergence, even after missed or delayed deliveries. | SYNC-3, phase 3 |
| **Peer Ledger Sync** | The fourth ledger synchronization phase: multi-peer synchronization that lets actors with equal standing reconcile their ledgers with each other. It supports federated and ownership-transfer scenarios where no single actor is permanently authoritative. | SYNC-4, phase 4 |
| **Genesis Hash** | A per-case SHA-256 hash derived deterministically from the `VulnerabilityCase` object. It serves as the hash-chain predecessor anchor for the first **Case Ledger Entry**, and binds the ledger to its origin case. | Initial hash, seed hash |
| **Sender Sequence** | The number a **Participant** puts on each case **Activity** it sends the **CASE_MANAGER**, as `senderSequence`: 1 for its first on a case, then one more each time. The **CASE_MANAGER** judges each sender's activities in this order, holds one that arrives after a gap for a bounded wait, and refuses with a **Refusal Notice** one that arrives after its gap was skipped, which it never applies, or that carries no number (SYNC-21, ADR-0178) | Message counter, nonce, sequence number (unqualified) |

---

## Conformance — Capability Sets

Conformance has two dimensions: a **capability set** claim (what protocol machinery the software provides) and a **role** profile (which positions the actor holds in a case).
The two are different kinds of thing.
A capability set is a property of *software*, and a **CVDRole** is a position an actor holds.
The two are named so that they never collide.
The three named sets carry a **`Case`** prefix precisely to keep them distinct from the similarly-named roles they serve (ADR-0088).

A conformance claim writes them together as `CapabilitySet [+ ...] / Role [+ ...]`.
An example is `Case Observer + Case Decision + Case Hosting / Coordinator + Case Owner`.
The obligations of each set are normative in [§13.2 Capability Sets in the specification](vultron-spec/conformance.md#132-capability-sets).
The rows below carry the names and the distinctions, not the obligations.

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Capability set** | A named group of protocol obligations an implementation takes on — a property of *software*, distinct from a **CVDRole** (a position in a case). The three named sets are **Case Observer**, **Case Decision**, and **Case Hosting**; the `Case` prefix marks each as a capability set, not a role. Capability sets are orthogonal to both **capability shapes** and conformance test **layers** (L1–L4, [§13.5 Conformance Testing Approach](vultron-spec/conformance.md#135-conformance-testing-approach)). | Conformance tier, T0/T1/T2, capability level |
| **Case Observer capability set** | The participation floor every case **Participant** MUST implement ([§13.2 Case Observer capability set](vultron-spec/conformance.md#case-observer-capability-set)). Named to echo the **Observer** role, with the `Case` prefix keeping set and role distinct. There is no sub-Observer participation level. | Observer capability set (unprefixed), Observer tier, T1 |
| **Case Decision capability set** | The **Case Owner** governance obligations, separable from **Case Hosting** ([§13.2 Case Decision capability set](vultron-spec/conformance.md#case-decision-capability-set)). Formerly the "Authority capability set"; renamed because *authority* is reserved for the **CASE_MANAGER**'s single-writer control (ADR-0088). | Authority capability set, governance authority |
| **Case Hosting capability set** | The **CASE_MANAGER** infrastructure obligations, separable from **Case Decision** ([§13.2 Case Hosting capability set](vultron-spec/conformance.md#case-hosting-capability-set)). Ledger authority follows the **CASE_MANAGER** role the implementation holds — never its hosting location or actor name (ADR-0088). | Hosting capability set (unprefixed) |

---

## Formal Protocol Concepts

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Deterministic Finite Automaton (DFA)** | A mathematical model representing a state machine with finite states, an initial state, final states, input symbols (transitions), and transition functions; the formal foundation for RM, EM, and CS models | State machine, FSM |
| **Process** | In protocol formalism, an independent entity (Participant) maintaining its own state and communicating with other processes via messages | Actor, participant |
| **Global State** | The complete system state comprising all N participants' composite states plus all messages in flight between them | System state, protocol state |
| **Message Queue** (or **Channel**) | A FIFO buffer from Participant i to Participant j containing ordered messages. Formal notation denotes it C_ij. [§2.3 Protocol Objects and Messages](vultron-spec/introduction.md#23-protocol-objects-and-messages) defines the channel as the path a message travels: inbox to inbox, routed through the CASE_MANAGER for case-scoped messages | Message buffer, transport channel |
| **Reachable State** | A state logically possible for a Participant given protocol constraints. [States](formal_protocol/states.md#unreachable-states) removes the impossible combinations, and [About the Size of the Protocol State Space](formal_protocol/state_space_size.md) counts what remains for each role | Valid state, achievable state |
| **Unreachable State** | A state impossible due to protocol constraints (e.g., RM Start/Closed states make EM and CS irrelevant); enumerated in [States](formal_protocol/states.md#unreachable-states) | Invalid state, forbidden state |
| **Ordering Preference** | A preference that one CVD event happen before another (e.g., D ≺ P: Fix Deployed Before Public Awareness); guides protocol design, and as a measure is a **Desideratum** | Success metric, outcome goal |
| **Desideratum** | An order of two events (plural *desiderata*) that a case should achieve, usually a protection before an exposure, measured against chance. [What Makes a Case Go Well](../topics/measuring_cvd/what_makes_a_case_go_well.md) defines it and lists every one; the twelve of the 2021 report are rows of that catalog, counted like the rest | Success criterion |
| **Benchmark Profile** | A named list of rules from one source, such as a law or a CVD program's policy, that a case is measured against. Each entry is an ordering desideratum, a limit on the interval between two case events, or a check that one event is in the case by its close once another is, cites its texts with their legal force, and gives a participant's case one verdict, or no verdict when the case lacks an event it needs or its source sets no number. A verdict says whether the case evidence is consistent with an entry, not whether a maker is compliant. The **EU CRA Profile** is the first. [Margins and Intervals](../topics/measuring_cvd/margins_and_intervals.md#service-level-expectations) describes it | Duty profile, compliance profile, compliance check |
| **Avoid Surprise** | Core CVD principle embedded in protocol: participants whose state changes SHOULD send messages to other participants to minimize surprise | Transparency principle, communication imperative |

---

## RM Model Details

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Report Submission (RS)** | The only RM message that directly triggers a state change in receiver (from S → R); all other RM messages announce sender's state | Initial RM message |
| **Report Received (R)** | Initial RM state when a Report arrives; recipient must validate before transitioning to Invalid or Valid | Received state, intake state |
| **Report Valid (V)** | RM state indicating validation passed; next decision is whether to Accept or Defer | Validated state, prioritization state |
| **Report/Case Accepted (A)** | RM state indicating a Participant has committed to work on the report/case; a case-participation decision (`Join(VulnerabilityCase)`), prerequisite for sending RS to other parties | Report Accepted, in-progress state, active state |
| **Report/Case Deferred (D)** | RM state indicating a Participant has deferred further action on the report/case (parking lot); a case-participation decision (`Ignore(VulnerabilityCase)`); can transition back to Accepted if priorities change | Report Deferred, parked state, backlog state |
| **Report Closed (C)** | Final RM state; recipient may ignore all messages on closed reports (no further coordination) | Terminal state, archive state |

---

## EM Model Details

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Embargo None (N)** | EM initial state; no embargo currently in effect or agreed to | Initial state, no-embargo state |
| **Embargo Proposed (P)** | EM state indicating one or more embargo proposals under negotiation | Pending state, negotiation state |
| **Embargo Active (A)** | EM state indicating embargo is in effect across all participants; only one per case | Effective state, in-force state |
| **Embargo Revise (R)** | EM state indicating active embargo with revision proposal pending; active embargo remains in force until revision accepted. The Vultron Protocol Specification names this state *Revised* ([§7.1 States](vultron-spec/tracking-models.md#71-states)); the process-model pages keep *Revise* so that the capital gives the shorthand R | Renegotiation state, revision-pending state |
| **Embargo eXited (X)** | EM terminal state after embargo terminates (by expiration, early termination, or public disclosure). The Vultron Protocol Specification names this state *Exited* ([§7.1 States](vultron-spec/tracking-models.md#71-states)); the process-model pages keep *eXited* so that the capital gives the shorthand X | Expired state, terminated state |
| **Embargo Proposal (EP)** | EM message type proposing embargo terms (e.g., expiration date) | Embargo offer |
| **Embargo Termination (ET)** | EM message type terminating embargo immediately; has immediate effect regardless of other pending messages | Embargo end, embargo expiration |
| **Embargo Grammar** | Regular expression `(p[pr]*r)*(p[pr]*a[par]*t)?` describing every EM history the EM transition table admits. The **Embargo Register** further requires an open proposal for each `r` or `a` that leaves EM where it was | DFA language, EM language |

---

## CS Model Details

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Vendor Fix Path** | Participant-specific CS submodel tracking vendor awareness (v/V), fix readiness (f/F), fix deployment (d/D); one path per Vendor | Vendor progression, fix progression |
| **Public State** | Participant-agnostic CS submodel tracking public awareness (p/P), exploit public (x/X), attacks observed (a/A); shared across all participants | Global state, pxa state |
| **Vendor Awareness (V)** | CS event: transition from vendor unaware (v) to vendor aware (V); typically triggered by Report Submission | V event, vendor notification |
| **Fix Readiness (F)** | CS event: transition from fix not ready (f) to fix ready (F); indicates vendor has completed fix development | F event, fix development complete |
| **Fix Deployed (D)** | CS event: transition from fix not deployed (d) to fix deployed (D); indicates vendor/deployer has applied fix | D event, fix application |
| **Public Awareness (P)** | CS event: transition from public unaware (p) to public aware (P). It indicates that the vulnerability is known outside the immediate parties. [§2.4 State, Embargo and Disclosure](vultron-spec/introduction.md#24-state-embargo-and-disclosure) distinguishes it from **Publication**: awareness may arise with no Participant publishing anything | P event, disclosure |
| **Exploit Public (X)** | CS event: transition from exploit not public (x) to exploit public (X); indicates exploit code publicly available | X event, exploit disclosure |
| **Attacks Observed (A)** | CS event: transition from attacks not observed (a) to attacks observed (A); indicates active exploitation in the wild | A event, active attack |
| **vfd·· notation** | Compact notation for CS states where lowercase/uppercase in each position represents specific substate (v=vendor unaware, V=aware, f=fix not ready, F=ready, etc.) | State shorthand, state code |
| **pxa notation** | Public state substates abbreviated as p/P (public aware), x/X (exploit public), a/A (attacks observed) | Public substate |
| **Ephemeral State** | CS constraint: exploit public without vulnerability public (···pX·) cannot exist; immediately resolves to ···PX· | Transient state, immediate transition |

---

## Relationships

**Protocol Structure:**

- A **Communicating Hierarchical State Machine** consists of N independent **Processes** (Participants) coordinating via message passing.
- Each **Process** maintains a **Composite State** = (**RM State**, **EM State**, **Case State**), where the **Case State** is the compound of the VFD and PXA machines.
- The **Global State** includes all **Composite States** plus message queues (**Channels**) between processes.

**State Transitions:**

- RM transitions are mostly independent; only **Report Submission (RS)** directly changes receiver RM state.
- EM transitions are global; exactly one **EM State** per case affects all participants.
- CS transitions are hybrid: **Vendor Fix Path** is per-Vendor; **Public State** is global.
- **Embargo Consent** (PEC) transitions are per-Participant and per-embargo.
  They are side effects of EM activities and deadlines.
  Neither a termination nor an activation of longer terms writes any row except the Case Owner's own.

**Message Protocol:**

- **State-Change Notification**: each state transition SHOULD emit a **Message Type** to other participants.
- RM messages: RS is unique (triggers receiver state); others announce sender status (RI, RV, RD, RA, RC).
- EM messages: all trigger global EM state updates (EP, EA, ER, EV, EC, EJ, ET).
- CS messages: announce **CS Events** (CV, CF, CD, CP, CX, CA).
- All valid messages receive acknowledgments (RK, EK, CK, GK); errors generate (RE, EE, CE, GE).

**Constraints:**

- **Precondition**: Participant must be in RM Accepted (A) to send RS.
- **Single Embargo**: exactly one **Embargo Active (A)** per case.
- **Public Embargo Boundary**: no EM negotiation when **Public Awareness (P)** or **Exploit Public (X)** or **Attacks Observed (A)** occur.
- **Reachable States**: most theoretical **Composite States** are **Unreachable** due to constraints; [About the Size of the Protocol State Space](formal_protocol/state_space_size.md) gives the counts.

**Success Metrics:**

- **Desiderata** define CVD success, the twelve **Ordering Preferences** of the 2021 report among them; **Embargo Active** is a primary mechanism for achieving the Defense desiderata over public awareness (D ≺ P, F ≺ P).

**Architecture Integration:**

- A **Port** is implemented by one or more **Adapters**.
- **Inbound Activities** are matched by **ActivityPatterns** to extract **MessageSemantics**, which is not a formal protocol **Message Type**: the two are many-to-many (ADR-0083).
- **Outbound Activities** are constructed by **Factory Functions** (not by core calling `from_core()`).
- **CasePersistence** and **CaseOutboxPersistence** replace the broad **DataLayer** interface for core use cases.
- **Rehydration** converts raw persisted dicts (from **DataLayer**) into typed domain objects.
- A **Participant** has zero or more **CVDRoles** (represented as `list[CVDRole]`).
- A Behavior Tree (**BT**) **Node** reads from and writes to the **Blackboard** and may emit **Outbound Activities**.

**Call-Out Points and Capability Shapes:**

- A **Fuzzer Node** in the simulator is the placeholder form of a **Call-Out Point**.
- A **Call-Out Point** is fulfilled in production by a **capability** of the appropriate **capability shape**.
- An **Evaluator** records a domain decision; a **Retriever** fetches external data; a **Composer** generates content; an **Actuator** fires a side effect in an external system. These four are the **capability shapes**.
- A **Sentinel** monitors a condition and fires a trigger when the condition is met. It answers no **Call-Out Point**, so it is a call-in pattern rather than a **capability shape**.
- An **Advisory Review Decision** is produced by a **Reviewer** (an Evaluator **capability**) and determines whether an **Advisory** draft requires revision before the BT submits it.

**Status and Dimensions:**

- A **CaseStatus** is composed of one or more **Dimension Objects** (one per state machine: RM, EM, VFD, PXA).
- A **ParticipantStatus** contains an RM **Dimension Object**; **Embargo Consent** rows live on the participant record, not in any status.
- **Dimension Objects** are immutable; each state transition produces a new **Dimension Object** rather than mutating the existing one.

---

## Flagged Ambiguities

1. **"State" (multiple meanings)**:
    - The **Case State (CS)** — the six-dimensional VfDpxa lattice, 32 compound states ([§8.3 Case State as a Compound Tuple](vultron-spec/tracking-models.md#83-case-state-as-a-compound-tuple)).
    - An **EM State** — a single Embargo Management state (None, Proposed, Active, Revise, eXited).
    - An **RM State** — a single Report Management state (Start, Received, Invalid, Valid, Accepted, Deferred, Closed).
    - A **Composite State** — a participant's complete state tuple in the formal protocol, (q^rm, q^em, q^cs).
    - A **Case Status** — the case's shared, canonical state as [§2.3 Protocol Objects and Messages](vultron-spec/introduction.md#23-protocol-objects-and-messages) defines it.
    - **Recommendation**: Always qualify: "Case State lattice," "EM State," "RM State," "Composite State," or "Case Status."

2. **"Message" vs. "Activity" vs. "Message Type"**:
    - A **Message Type** is a formal protocol category (e.g., RS, EP, CV) from the 28-message set.
    - An **Activity** is the ActivityStreams 2.0 JavaScript Object Notation (JSON) wire format carrying a **Message Type**.
    - A **State-Change Notification** is the abstract principle that every transition should generate a message.
    - **Recommendation**: Use "Message Type" for protocol formalism; "Activity" for wire transport; "Semantic Type" for the extracted intent.

3. **"Participant" vs. "Actor" vs. "Process"**:
    - An **Actor** is any URI-identified federated peer (federation concept).
    - A **Participant** is an **Actor** actively engaged in a specific **Case**.
    - A **Process** is a formal state machine in the mathematical protocol specification.
    - **Recommendation**: Use "Actor" for federation; "Participant" for case-specific engagement; "Process" for formal protocol math.

4. **"Reachable" vs. "Valid"**:
    - **Reachable** = logically possible given protocol constraints (state might not occur in practice but conforms to rules).
    - **Valid** = permissible per protocol rules (state satisfies all constraints).
    - **Unreachable** = impossible due to hard constraints (violates protocol rules).
    - **Recommendation**: Use "Reachable State" for logical possibility; "Valid Transition" for rule compliance.

5. **"CS Event" vs. "Message Type"**:
    - A **CS Event** (V, F, D, P, X, A) is a formal state transition in the **Case State** lattice.
    - A **Message Type** (CV, CF, CD, CP, CX, CA) is the protocol message announcing that event.
    - Not all **CS Events** are announced (e.g., a Vendor may internally transition Vfd→VFd without sending CF).
    - **Recommendation**: Use "CS Event" for state transitions; "Message Type" for protocol announcements.

6. **"Activity" direction** — The term **Activity** is used for both **Inbound** and **Outbound**. Both follow the same ActivityStreams 2.0 format, but the context (inbox vs. outbox, received vs. constructed) determines meaning.
    - **Recommendation**: Always qualify as "inbound **Activity**" or "outbound **Activity**" when direction matters.

7. **"Factory" scope** — The term **Factory** can mean:
    - The set of **Factory Functions** in the `vultron/wire/as2/factories/` package (the public API)
    - A single **Factory Function** (e.g., `create_report()`)
    - Never use "factory" to mean "the place where activities are made" — always say **Factory Function** or **factories package**.

8. **"Port" (hexagonal vs. TCP)** — In this domain, **Port** always means a hexagonal architecture interface contract, never a TCP port. No TCP concepts are in scope.

9. **"Deprecated" methods** — `get()` and `by_type()` on **DataLayer** are called "deprecated" but still exist in the codebase. This means they are marked for removal and are being gradually replaced by **Narrow Ports** (**CasePersistence**, **CaseOutboxPersistence**) and **Rehydration**. "Deprecated" ≠ "removed yet."

10. **"Narrow" vs. "broad" ports** — A **Narrow Port** is small, typed, domain-specific (e.g., `CasePersistence` with `read_by_id()`, `list_by_status()`). A broad port is generic and untyped (e.g., `DataLayer` with `get(table, id)`, `by_type(type)`). The goal is to replace broad ports with **Narrow Ports** to improve type safety and reduce coupling.

11. **"Report" vs. "Case"**:
    - A **Report** is a one-time vulnerability notification from a **Reporter**.
    - A **Case** is the ongoing coordination container with state machines and participants.
    - Multiple **Reports** may consolidate into one **Case**; one **Report** may split into multiple **Cases**.
    - **Recommendation**: "Report" = inbound notification; "Case" = coordination entity with state machines.

12. **"Embargo" vs. "Embargo Consent"**:
    - An **Embargo** is a shared agreement (one per **Case**) that all parties will not disclose until a certain date.
    - **Embargo Consent** is each **Participant**'s individual agreement to or refusal of each embargo, one row per embargo in the **Embargo Register**.
    - **Recommendation**: If discussing terms/dates, say "Embargo"; if discussing one party's stance, say "Embargo Consent".

13. **"Case Owner" vs. "Case Manager" (role) vs. "Case Actor" (prototype identity) vs. "case actor service"**:
    - A **Case Owner** is a human **Participant** (e.g., Reporter) with a **CVDRole.CASE_OWNER** value; the decision-maker and administrator of the **Case**.
    - **Case Manager** (`CVDRole.CASE_MANAGER`) is the **role** that carries single-writer authority over the canonical case ledger. It is the *only* protocol-salient signal of authority: an actor is the authority for a case **iff** it holds this role in the case roster.
    - A **Case Actor** is the *concrete actor the prototype/demo implements to hold `CASE_MANAGER`* — a specific identity labeled `case-actor`. It is **not** a synonym for the authority and **not** an identity to match on: its name and URL are cosmetic and carry no protocol meaning (ADR-0088).
    - A **case actor service** is the provisioning endpoint (`case_actor_service_url`) that spawns `case-actor` identities — a hosting concern, not the authority.
    - **Recommendation**: In protocol-normative prose, name the authority **"the CASE_MANAGER"** (the role holder), never "the CaseActor".
      Reserve **"CaseActor"** for the prototype/demo actor that enacts the role, and **"case actor service"** for the provisioning endpoint.
      Never determine authority, recognition, or routing from the `case-actor` name or URL shape.
      Never compare `actor_id` against a computed `case_actor_id` to decide authority.
      Gate on the role instead (CM-24-009, CM-02-011).

14. **"Participant Case Replica" vs. "Case State"**:
    - A **Participant Case Replica** is a local copy of case state on a participant's node.
      It must be seeded via **Trust Bootstrap**, and it must maintain **Eventual Consistency** with the **CASE_MANAGER**'s authoritative state.
    - **Case State (CS)** is the formal six-dimensional state model (VfDpxa lattice) tracking vulnerability awareness and readiness.
    - **Recommendation**: Use "Participant Case Replica" for participant-local state copies; "Case State" for the formal model.

15. **"CVDRole" vs. "CVDRolesFlag"**:
    - **CVDRole** is a StrEnum (string enum) representing individual, atomic roles; participants hold zero or more roles as `list[CVDRole]`; this is the **preferred** representation for all new code.
    - **CVDRolesFlag** is a legacy Flag enum (bitmask) that only the `vultron.bt` simulator layer uses.
      It existed before the migration to list-based roles, and it is retained for backward compatibility only.
    - **Recommendation**: Always use `list[CVDRole]` in new code; never use **CVDRolesFlag** outside the `vultron.bt` simulator. When discussing roles, say "CVDRole" or "role list," never "CVDRoles" (plural, deprecated name).

16. **"Call-Out Point" vs. "Fuzzer Node"**:
    - A **Call-Out Point** is the abstract concept — a BT location requiring external input.
    - A **Fuzzer Node** is the concrete simulator-layer stub that occupies that location until a real **capability** is wired in.
    - **Recommendation**: Use "**Call-Out Point**" when discussing design or integration seams; use "**Fuzzer Node**" only when discussing the simulator implementation.

17. **"Composer" vs. "Actuator"** (capability shape classification):
    - A **Composer** reads context, runs a generation process, and writes a content artifact to the blackboard (e.g., advisory draft text).
    - An **Actuator** receives a trigger, calls an external system, and confirms the side effect; no artifact is placed on the blackboard.
    - Misclassification risk: nodes that "do something" to an external system look like Composers if you only notice they dispatch outbound calls. The discriminator is whether a content artifact lands on the blackboard. If not, it is an **Actuator** capability shape.
    - **Recommendation**: Before classifying a node as Composer, verify it writes a content artifact to the blackboard. If the only output is a SUCCESS/FAILURE confirming an external side effect, it is an **Actuator** capability shape.

18. **"Coordination Agent" vs. "Capability shape"**:
    - A **Capability shape** is the current term for the abstract interface contract at a call-out point (Evaluator, Retriever, Composer, Actuator).
    - **Coordination Agent** was the previous term. It is deprecated because "agent" has acquired connotations of large language model (LLM)-based autonomous systems, which was not the original intent.
    - **Recommendation**: Use "capability shape" in all new text. When reading older code or docs, treat "Coordination Agent" as a synonym for "capability shape."

19. **"Dimension Object" vs. "status field"**:
    - A **Dimension Object** (per ADR-0036) is an immutable `BaseModel` containing the state of one machine; it is a first-class structured type, not a flat field.
    - "Status field" is informal language that may mean a flat scalar (`rmState: "ACCEPTED"`) or a **Dimension Object** (`rm: {"state": "ACCEPTED"}`); both appear in real ledger snapshots.
    - **Recommendation**: Say "**Dimension Object**" when referring to the structured sub-model; say "flat legacy field" when referring to the pre-ADR-0036 serialization. When extracting state from JSONL, probe both shapes (see 2026-07-22 learning on three nesting shapes).

20. **"Revise" / "eXited" vs. "Revised" / "Exited"** (EM state names):
    - The Vultron Protocol Specification names two EM states *Revised* and *Exited* ([§7.1 States](vultron-spec/tracking-models.md#71-states)).
    - The process-model pages and the `EM` enum name the same states *Revise* and *eXited*, so that the capital letter gives the shorthand R and X.
    - **Recommendation**: Both sets of names are correct and name the same states. Follow the convention of the page you are on; do not "correct" one to the other.

21. **"Vendor" vs. "Supplier", "Deployer" vs. "User"** (standards alignment):
    - SSVC version 2 and later calls the **Vendor** role *Supplier*; ISO/IEC 29147 and ISO/IEC 30111 call the **Deployer** role *User*.
    - This documentation follows the *CERT Guide to CVD* and uses **Vendor** and **Deployer**.
      This page records the standards' names so that a reader who maps one vocabulary onto the other knows they are the same roles.
    - **Recommendation**: Write **Vendor** and **Deployer** in Vultron prose; mention *Supplier* or *User* only when citing the standard that uses it.

22. **"Reject" (the Activity) vs. a refused assertion**:
    - A `Reject` **Activity** sent by a **Participant** answers a request, such as an `Offer` or an `Invite`.
      It is a case event, and the **CASE_MANAGER** ledgers it like the matching `Accept`.
    - A refused assertion is the **CASE_MANAGER**'s **Ledger Admission** verdict that an inbound assertion does not enter the ledger, and it is never ledgered (CLP-04-007).
    - **Recommendation**: Use "Accept" and "Reject" only for the **Activities**; write "admitted" and "refused" for the ledger verdict, never "accepted" and "rejected" (CLP-02-012).

23. **"Rehydrate" vs. "retrieve" vs. "reconstruct"**:
    - **Rehydration** reads the actor's own stored record into a typed object and computes nothing.
    - **Retrieval** fetches an object the actor lacks from the actor that holds it (AKM-05-007).
    - **Reconstruction** derives data that was never stored, received, or fetched, and it is usually a defect (CBT-05-008).
    - Rehydrating a record whose reference fields were dehydrated to ids fills them from what the store holds now, so it can differ from what was sent; a sent body is read from its sealed copy (OX-07-004), and a received one from its archived copy (DL-06-004).
    - **Recommendation**: Write "rehydrate" for a store read and "retrieve" or "fetch" for dereferencing an id; keep "reconstruct" for data that is derived, and name what a deliberate computation computes.

---

## Reference Implementation Vocabulary

The sections below name the classes, ports, and patterns of the Python reference implementation in this repository.
They are for the people who build against the implementation or work on it.
The protocol itself does not depend on any of them.
The [Concept Taxonomy](vultron-taxonomy.md) explains the boundary: `vultron/core/` implements `vultron-core`, and is not the same thing.

---

## Hexagonal Architecture & Abstraction

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Port** | An interface contract that abstracts a capability; core modules depend on ports, not concrete implementations | Interface, contract, API |
| **Adapter** | A concrete implementation of a port; lives in the adapter layer and translates between external systems and the core domain | Implementation, provider |
| **Narrow Port** | A port with a small, typed, domain-specific interface (e.g., `CasePersistence`, `CaseOutboxPersistence`, `ActivityTranslator`) designed for a single responsibility; replaces broad generic ports for improved type safety and testability | Constrained port, domain port, semantic port |
| **Broad Port** | A port with a large, generic, untyped interface (e.g., legacy `DataLayer` with `get(table, id)`, `by_type(type)`) that couples core to lower-level storage details; marked for replacement by **Narrow Ports** | Generic port, legacy port |
| **Driven Port** | A port that exposes an outbound dependency; core calls it to reach adapters (e.g., `DataLayer`, `ActivityTranslator`) | Dependency port, outbound port |
| **Driving Port** | A port that exposes an inbound boundary; adapters call it to reach core (e.g., use cases, handlers) | Inbound port, entry point |
| **Hexagonal Architecture** | Layered design where core business logic has no imports from wire format, adapter, or external framework layers | Ports and adapters, onion architecture |
| **Validate-at-Edge** | The architectural principle that loose wire-layer types are promoted to strict core types at system entry boundaries. Core logic operates on guaranteed-field types rather than defensively guarding every field (ADR-0032). | Edge validation, boundary validation |
| **Two-Branch Hierarchy** | *Retired by ADR-0099.* The former pattern where domain objects existed in two structurally incompatible shapes sharing a common base class: the **core branch** (strict, required-field constraints) and the **wire branch** (lenient, permitting loose AS2 fields). ADR-0099 replaced it with **one object model**: the classes under `vultron/core/models/` are the model and AS2 is a serialization of them. The shared base is gone, core now has two roots of its own (`CoreRecord` and `CoreObject`), and a domain type's `as_*` name is an alias of its core class. The wire classes that remain (`as_Base` and its subclasses) inherit nothing from core. | Domain/wire split, core/wire hierarchy |

---

## Activity & Wire Format

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Activity** | Defined in [§2.3 Protocol Objects and Messages](vultron-spec/introduction.md#23-protocol-objects-and-messages): the wire form of a Vultron message, an ActivityStreams 2.0 Activity; represents a state change notification (Create, Accept, Reject, etc.) | Message, notification, AS2 object |
| **Inbound Activity** | An **Activity** received at the inbox from a remote actor; must be parsed, pattern-matched, and semantically extracted | Received message |
| **Outbound Activity** | An **Activity** constructed by a use case and queued in an outbox for delivery to remote actors. It MUST give the recipient every object it cannot already hold, inline or by a reference it can dereference, per **Actor Knowledge Model**, and a non-empty `to:` field (the reference implementation inlines every object) | Sent message, outgoing activity |
| **ActivityPattern** | A template for matching an inbound **Activity** structure; used to extract semantic intent (e.g., a `CreateReport` vs an `AcceptInvite`) | Matcher, pattern, discriminator |
| **Semantic Extraction** | The process of mapping an inbound **Activity** structure to a domain-level **MessageSemantics** enum value | Pattern matching, dispatch, intent detection |
| **MessageSemantics** | A domain-level enum of message intents (e.g., `CREATE_REPORT`, `ACCEPT_INVITE_TO_EMBARGO_ON_CASE`) | Message type, semantic type, intent |
| **Factory Function** | A public, type-safe constructor function that builds outbound **Activities**; ensures validation and returns plain AS2 types; located in `vultron/wire/as2/factories/` | Activity constructor, builder |
| **from_core()** / **to_core()** | Projection methods that translate between a domain object and its wire counterpart. Historically defined on the wire vocabulary class and callable only from adapters, never from core use cases (ARCH-01-001). ADR-0082 was going to relocate projection off the wire classes into adapter-side translator modules driven by a core↔wire **Pairing Registry** (ARCH-12-005); **ADR-0099 cancels that relocation** — with one object model there is nothing to translate, so these methods are deleted along with the paired classes rather than moved. | Wire constructor, projection method |
| **Pairing Registry** | **Canceled by ADR-0099**; never built. ADR-0082 (#2937) proposed it as the single declarative statement of core↔wire type correspondence (ARCH-23-001). A pairing registry exists to reconcile two classes that mean the same thing, and ADR-0099 deletes the second class instead — so there is no pair to record. Do not revive #2937. It replaces four undeclared sources — the bare-*key* collision between `VOCABULARY` and `CORE_VOCABULARY`, `_WIRE_ACTOR_TO_CORE`, `_NORMALIZE_WIRE_TO_CORE`, and the three chained registries — after which resolving a wire counterpart by key coincidence is forbidden. | Core-wire pairing, translation registry |
| **Activity Translator** (port) | A narrow driven port that core use cases call to construct outbound **Activities** from domain objects. Adapters with wire imports implement it, which preserves core layer isolation (inverse of `from_core()` anti-pattern) | Wire adapter port, activity constructor port |
| **WireParsePort** | **Rejected by ADR-0099**; never built. ADR-0082 (#2938) proposed it as the inbound counterpart to `WireRenderPort` — a driven port core calls to project a received wire object to its core form, replacing the `getattr(obj, "to_core", None)` duck-typing that lets core reach for a wire capability without an import the ratchet can see. ADR-0099 rejected it on three grounds: it does not exist, its own AC-2 requires the canceled **Pairing Registry**, and its single-method shape has no store access so it could only fabricate placeholders. `rehydrate()` owns ID-to-object materialization instead (VM-06-007). | Wire parse port, inbound translation port |

---

## Persistence & Data Access

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **DataLayer** | A broad, generic persistence port that core modules use to store and read case data; provides raw `dict` access | Persistence, storage, database |
| **CasePersistence** | A narrow, typed persistence port for case-specific queries; replaces broad `get()`/`by_type()` with domain-specific methods like `read_by_id()` and `list_by_status()` | Case DAO, case repository |
| **CaseOutboxPersistence** | A narrow, typed persistence port for outbox (outbound activity queue) queries; separate from case data | Outbox DAO, outbox repository |
| **Auto-Rehydration** | The design contract that `dl.read()` and `dl.list_objects()` MUST return fully typed, rehydrated domain objects (never raw storage records or dehydrated string references), eliminating the need for `model_validate()` coercion in use cases | Automatic deserialization, typed retrieval, reconstruction |
| **Rehydration** | Reading an actor's own stored record into a typed domain object (a Pydantic model). It parses what was stored and computes nothing. A field that persistence dehydrated to an id is filled from what the store holds at read time, so rehydrating a record is not a faithful copy of a body that was sent or received; that is why the outbox relays the sealed body and never a re-read (OX-07-004) | Deserialization, model coercion, casting, reconstruction |
| **Retrieval** | Getting an object the actor does not hold by dereferencing its id: fetching it from the actor that holds it, as AKM-05-007 requires. A case object comes from the case's **CASE_MANAGER** and a profile from its actor. An actor never retrieves from itself (AKM-05-011), and an object the protocol requires inline is refused when missing, not retrieved (CBT-05-008). Not the **Retriever** capability shape, which queries an external source | Lookup, rehydration, reconstruction |
| **Reconstruction** | Deriving or synthesizing data from something other than what was stored, received, or fetched, such as presenting a store read as a body that was sent, or filling missing protocol data from domain knowledge. Usually a defect (CBT-05-008, OX-07-005). A deliberate computation that is part of the protocol, such as computing a chain tail hash, names what it computes | Rehydration, retrieval |
| **Compatibility Method** | A deprecated method (`get()`, `by_type()`) still present for backward compatibility but marked for removal | Escape hatch, legacy method |
| **Actor Knowledge Model** | The architectural invariant that an **Actor**'s knowledge of the world is bounded only by what it has **received** via AS2 **Activities**. Recipients cannot access senders' DataLayers. Therefore an outbound **Activity** MUST carry an object the recipient does not hold inline, or by a reference the recipient can dereference | Knowledge boundary, isolation invariant |
| **Bare Object URI** | An anti-pattern in outbound **Activities** where an object is referenced as a bare string URI (e.g., `object_="urn:uuid:abc123"`) instead of a full inline object. It causes recipient pattern-matching failure when the recipient holds no record of the referenced object and cannot dereference it, as the reference implementation mostly cannot | String reference, bare ID |
| **Dead Letter Record** | A persistence record created when an inbound activity's `object_` URI cannot be resolved after rehydration; stored for administrative review and retry rather than raising an error. | Dead letter queue entry, failed delivery record |
| **OfferRecord** | A core state record capturing domain facts from a received `Offer(VulnerabilityReport)` activity; stored so core can recover these facts without re-reading the wire Activity. | — |
| **ReportCaseLink** | A persisted mapping from a vulnerability report to its associated case replica. Stores the trust anchors established during **Trust Bootstrap** — specifically, which actor the report was originally submitted to and which actor holds `CASE_MANAGER` (is authoritative) for the resulting case — so that subsequent messages can be validated against those known-good identities. | — |
| **Outbox Terminal State** | The condition reached when the delivery mechanism exhausts its retry budget for an outbound Activity. The Activity is moved to the dead-letter store and no further delivery is attempted. | Delivery failure, max retries exceeded |
| **HeldLedgerAnnounce** | A received out-of-order `Add(CaseLedgerEntry)` that a participant holds, as the body that arrived, until its entry's hash-chain predecessor commits, then replays through its own inbox, enabling order-independent convergence (SYNC-10-004, SYNC-14-001, SYNC-14-009). | Gap buffer, LedgerGapBuffer, out-of-order buffer |
| **PendingAssertionStore** | An in-memory store tracking outbound log-entry assertions emitted but not yet confirmed by a canonical `Add(CaseLedgerEntry)` round-trip; suppresses duplicate near-term re-emits within a configurable timeout window (SYNC-11). | — |
| **ProtocolPair** | A value type tracking whether a protocol request/reply handshake (e.g., `Offer` → `Accept/Reject`) is still open or closed; used by both durable ledger queries and ephemeral assertion suppression. | Handshake state, open request |

---

## Behavior Trees

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **BT** | A Behavior Tree; a state machine implementation using py_trees that orchestrates domain logic and protocol events | State machine, tree, orchestrator |
| **Node** | A component in a **BT** that extends `Behavior` and implements a single domain action (e.g., create a participant, attach a note) | Action, task |
| **Blackboard** | Global shared state storage for **BT** nodes to read/write data during execution; keys use `{noun}_{id_hash}` format, a hash of the whole object id, to avoid py_trees path parsing issues | Shared memory, context |
| **BTTestScenario** | A deep-module test harness that eliminates boilerplate setup; allows BT node tests to be written without repeating blackboard initialization | Test fixture, test helper |
| **Trunk-Removed Branches Model** | The prototype BT architecture that mirrors the canonical simulation BT structure by exposing individual subtrees as event-driven use cases triggered by incoming **Activities**, rather than a continuous-tick monolithic root tree | Branched event model, handler-first BTs |
| **Protocol-Significant Behavior** | Any action that affects protocol-observable state (emitting an **Activity**, transitioning RM/EM/CS, cascading consequences); MUST be implemented as BT nodes/subtrees, never as procedural code outside the tree | Domain logic, tree-resident behavior |
| **Cascading Consequences** | Automated downstream behaviors triggered by primary protocol events via BT subtrees; examples include submit-report → case creation → participant setup → embargo initialization → notifications (anti-pattern: post-BT procedural calls) | Event cascade, automation chain |
| **Call-Out Point** | A BT node location where automated protocol execution cannot proceed without external input from a human, skill, or LLM agent. It is implemented as a **Fuzzer Node** stub in the simulator layer | Decision point, human-in-the-loop seam |
| **Fuzzer Node** | A stub BT node in the legacy simulation (`vultron/bt/`) that stands in for unimplemented real-world decision logic by returning probabilistic SUCCESS/FAILURE. Each one represents a **Call-Out Point** awaiting a real **capability** | Stub node, random node |
| **Capability shape** | One of four abstract interface contracts that characterize how a **Call-Out Point** interacts with the protocol; describes the interaction pattern without prescribing the implementation. A concrete **capability** may be a function, a human workflow, or an LLM agent. The four shapes are **Evaluator**, **Retriever**, **Composer**, and **Actuator**, defined in [Annex G.1 The Four Capability Shapes in the specification](vultron-spec/annex-g-capability-shapes.md#g1-the-four-capability-shapes). The **Sentinel** pattern is not a capability shape — it is a call-in pattern (ADR-0097). See ADR-0024 and ADR-0097. | Coordination Agent (deprecated), "the five shapes" |
| **Capability** | A specific named call-out point with its own blackboard contract (input keys, output keys, and types); implements a **capability shape** for a particular domain context. Example: `EvaluateReportCredibility` is an Evaluator capability. | Call-out node, capability instance |
| **Capability implementation** | The factory backend fulfilling a **capability** at runtime; may be a Python function, a human workflow, a rules engine, or an LLM agent. The implementation choice is made at deployment time, not at design time. | Backend, factory backend |
| **Sentinel** | A **call-in integration pattern** (not a **capability shape**): a process that monitors a condition over time and, when it is met, acts on its own initiative. The protocol never consults it, so it has no **Call-Out Point**, no blackboard contract, and no backend factory. For this reason, it sits outside the capability-shape taxonomy (ADR-0097, BT-18-013). The discriminator is *who initiates*, not whether the information is external. A Sentinel may be a case **Participant** (typically holding **Observer**) that reads case state via `Add(CaseLedgerEntry)` and acts by sending protocol messages. It may also be operator-side machinery with no case identity that calls one actor's trigger endpoints. Its design questions belong to Agentic Participants (#2450); the issues themselves remain under the Capability Shapes epic (#1147). | Guard agent, check agent, "Sentinel capability", "Sentinel shape", "external-only monitor" |
| **Evaluator** | A **capability shape** that receives a situation and returns a structured recommendation or decision (e.g., `ReviewAdvisoryDraft`); its output gates downstream BT execution | Decision agent, reviewer agent |
| **Retriever** | A **capability shape** that receives a query and returns structured facts from an external source (e.g., CVE ID lookup, SSVC scoring); also used for binary yes/no external queries | Fetch agent, lookup agent |
| **Composer** | A **capability shape** that receives context and generates a new content artifact (e.g., drafting advisory text); output is written to the blackboard | Generator agent, authoring agent |
| **Actuator** | A **capability shape** that receives a trigger and invokes an external system to cause a side effect (notification dispatch, state write, queue mutation, API call). It answers *yes* when the side effect is confirmed, *no* when it decides not to act, and *error* when it cannot confirm the side effect or its credential is rejected (ADR-0183). Each call acts on one target and carries an idempotency id derived from the act and the target, so a re-run repeats no side effect. It produces no content artifact | Side-effect agent, executor |
| **StatusAdoptionGate** | A BT authorization gate that determines whether a received **CaseStatus** update should be adopted by the receiving actor; guards the `add_participant_status_tree` path for received-side status canonicalization (ADR-0210). Adopting a P, X or A value also authorizes the **Embargo** teardown it calls for, so no second gate asks again (ADR-0166). | Seam 1, StatusUpdateGuard |
| **EmbargoTeardownAuthorizationGate** | Retired by ADR-0166; not a live gate. It was a second BT gate that decided whether an adopted **CaseStatus** update could trigger **Embargo** teardown. Adopting a P, X or A value now also authorizes the teardown it calls for, which runs in the same act; see **StatusAdoptionGate**. | Seam 2, SideEffectsGuard |
| **GuardedCommit** | A Behavior Tree subtree pattern that gates case ledger entry persistence on a CASE_MANAGER role check, ensuring only the actor holding the CASE_MANAGER role commits entries to the canonical log. | — |
| **Intake** | The received-side Behavior Tree's first write: one shared node, supplied by `create_receive_activity_tree` right after the tree's door guards (CLP-10-010, CLP-10-017). Once the doors have admitted the message, and before any precondition guard, commit, or effect runs, it records the received **Activity** exactly as received. It stores the activity as a `ReceivedActivityRecord`, keyed by an id that the receiver derives (never the sender's id), in the `HELD` stage, with each proof the inbox verified on it and the key it verified against (SIG-03-004). When intake finds a `HELD` record that an earlier run left with no verdict, it moves the record to `HANDLED`, so every later stage reads the run as a re-run (ADR-0214). That record is the message's one staged record (ADR-0214): the same row carries a body the inbox is holding for a later replay, and a resend is answered from it by the seen-before door before intake runs. Intake's write is not the message's final stage. After the handling tree, the outcome stage maps the handler's verdict onto what the receiver keeps (CLP-10-073): an applied or skipped message is archived with its sealed body, a refused one keeps only its **Receipt Stub**, a deferred one stays in holding, and a delivery that produced no verdict at all is left in holding, so it runs again. The archive is the received body as the parser sealed it, and nothing derived from it. Every load parses that body again, so core reads a read-only view of it, and a reply embeds the body itself (ADR-0149). It decides nothing, ledgers nothing, and writes no core record. An object carried inline in the activity is a message shaped like that object. After the guards, an effect node writes the record that core keeps, from the event's copy. Not the RM **Report Received (R)** state, for which "intake state" is an alias to avoid. | Intake stage, store-what-arrived step, receipt record |
| **Receipt Stub** | All that remains of a received message the receiver refused (CLP-10-018, ADR-0214). It is the same `ReceivedActivityRecord` row, in its `REFUSED` stage, holding the receipt and not the message: who sent it, the sender's id for it, the time it arrived, why it was refused, and the digest of the body it gave up. It records no verified proofs, since the message was not accepted (SIG-03-005). The body itself is not kept, so the receiver no longer holds the content of a message it declined, including a copy that was never addressed to it. The digest is what still tells a resend of the same body from a reused id (IE-10-002), and a resend of the same body is refused again with the stub's reason, at the seen-before door, with nothing re-run. A message no use case handles leaves one too (CLP-10-074). Written only by the outcome stage, after the handling tree, so a node in the run that embeds the refused body — the refusal notice — still finds it. | Refusal record, refusal archive |
| **Received Path** | Which of three situations a received message arrived in, decided once per message by the **Case Manager** role alone (ADR-0153). The *manager* path is a receiver holding `CVDRole.CASE_MANAGER` in the case, the *participant replica* path is a receiver holding a replica of the case without that role, and the *no case yet* path is a receiver holding no replica. No other role is a path: Case Owner, Vendor and the rest are permission rules inside a path, so a new role adds rules and never a path. A door stage after the addressee check asks the question, the sender guard reads that answer instead of asking again, and a message type whose declaration names no branch for the receiver's path is refused there. | Receiver role, manager/replica split |
| **Idempotency Guard** | A Behavior Tree precondition node that detects a duplicate inbound Activity and short-circuits processing silently, ensuring that receiving the same Activity more than once has no additional effect on case state. | Duplicate check, dedup guard |
| **Causal Gate** | A precondition that blocks a protocol step until a specific prior event has provably occurred; ensures steps execute in causal order rather than relying on timing assumptions. Commonly used in demo scenario checks but applicable wherever causal ordering must be enforced (ADR-0058). | Causal check, timing guard |

---

## Use-Case Layer

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **VultronEvent** | The base domain event type for received-side use cases; carries extracted semantic information from an inbound wire Activity and drives the dispatcher into the appropriate Behavior Tree handler. Contrast with **TriggerRequest**, which represents local actor intent rather than a received remote notification. | Event, handler event |
| **TriggerRequest** | The base request type for trigger-side use cases, representing a local actor's intent to initiate a protocol action (e.g., propose an embargo, submit a report). Contrast with **VultronEvent**, which represents an inbound remote notification rather than local intent. | Trigger, use case request |
| **UseCaseResult** | The typed return envelope from a use-case execution; communicates outcome and any emitted Activities back to the driving adapter. Has two subtypes: **HandlerResult** (received-side) and **TriggerResult** (trigger-side) (ADR-0040). Defined in `vultron/core/models/use_case_result.py`; every received-side, query and trigger-side use case returns a subtype of it (ADR-0110, #3831). | Use case output, result envelope |
| **HandlerResult** | The **UseCaseResult** subtype returned by received-side use cases (processing an inbound Activity). It carries a **HandlerDisposition** and a reason, which is required when refused, forbidden when applied, and optional when skipped or deferred. Its purpose is to route the handler's own verdict to **InboxOutcome**, which is otherwise assembled from behavior-tree bookkeeping and cannot see it (ADR-0095, #2255). Every received handler returns one, with the disposition its own verdict warrants. The dispatcher carries it to **InboxOutcome**, whose status the inbox pipeline derives from it (#3373). When no use case handles the activity's **Semantic Type**, the dispatcher returns its own `REFUSED` result marked `unhandled` (SE-05-005). | Handler output, received-side result |
| **HandlerDisposition** | The closed `StrEnum` vocabulary on a **HandlerResult**. `APPLIED` means local state changed. `SKIPPED` is a correct no-op: a duplicate or otherwise idempotent re-delivery of a message the receiver was entitled to act on. `DEFERRED` means parked for later replay, as the ledger-sync buffer nodes do for an out-of-order entry. `REFUSED` means an inbound assertion was rejected (HP-01-005). This includes a message the receiver holds no role or addressing to act on, such as a **CASE_MANAGER**-addressed message at an actor that is not the case's CASE_MANAGER. `APPLIED` and `SKIPPED` both map to `InboxOutcome.status == "processed"`. `DEFERRED` maps to `"deferred"` and `REFUSED` to `"rejected"`. `deferred` has three producers. `DeferCheckNode` defers before dispatch, for missing case context. `DereferenceCheckNode` defers before dispatch, while an object the activity names is being fetched (AKM-05-007). A handler defers after dispatch (ADR-0095). Defined in `vultron/core/models/use_case_result.py`. | Handler status, handler outcome |
| **TriggerResult** | The fieldless **UseCaseResult** subtype at the root of the trigger-side result hierarchy in `vultron/core/models/use_case_result.py` (ADR-0110). Each trigger use case returns the subtype whose fields are exactly its verb's response-body keys: `ActivityResult` (`activity`, `emitting_actor_id`) with `NoteResult` (`+ note`) and `CaseResult` (`+ case_id`) beneath it, `StatusResult` (`activity_id`, `status_id`), `OfferResult` (`offer`), `RoleOfferResult` (`activity_id`, `activity`) and `SyncLogEntryResult` (`log_entry_id`, `entry_hash`, `log_index`, `emitting_actor_id`); every subtype forbids unknown keys (UCORG-05-016). The captured JSON payloads stay `dict`s, and the demo layer's `WireActivityResult` is the wire-typed view of the same body (UCORG-05-014). | Trigger output, trigger-side result |
| **InboxOutcome** | The typed result of `process_payload()` for one inbound payload: an `InboxOutcomeStatus` of `processed` / `deferred` / `rejected`, plus an optional context ID, activity ID and failure reason, and an `unhandled` flag (IO-01-001…008). Once dispatch runs, the status follows the handler's **HandlerDisposition**, and a dispatch where no handler ran is never `processed` (IO-01-006, UCORG-05-012). An activity whose **Semantic Type** the registry recognizes but no use case handles is `rejected` with `unhandled` set. The inbox logs it as "no use case found" at `INFO`, not `WARNING` (SE-05-005, IO-01-008). It reports the **processing** verdict. This is distinct from the **acceptance** verdict, which the inbox endpoint answers synchronously as Hypertext Transfer Protocol (HTTP) 400 or 202. The 202 is sent before any handler runs, so it makes no claim about processing. | Inbox result, dispatch outcome |

---

## Domain Model — CVD Coordination

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **CVDRole** | A StrEnum representing individual, atomic CVD roles (REPORTER, VENDOR, DEPLOYER, COORDINATOR, OBSERVER, CASE_OWNER, CASE_MANAGER, CVE_NUMBERING_AUTHORITY). Participants hold zero or more roles, represented as `list[CVDRole]`. It is the preferred representation for new code (it replaces the legacy bitmask). There is no FINDER value. An actor that discovers and reports a vulnerability holds REPORTER. **Finder** is a domain concept, recorded as metadata on the **Report** or in a case **Note**. A `"finder"` value is refused like any value that names no role, and is never read as REPORTER (ADR-0078, ADR-0175). | Role value, role enum |
| **Dimension Object** | A small immutable `BaseModel` capturing the state of exactly one state machine (RM, EM, VFD, or PXA) at a point in time. It replaces flat fields in `CaseStatus`/`ParticipantStatus` per ADR-0036 | Status sub-object, state fragment |
| **Advisory** | A public disclosure document summarizing a vulnerability's details, remediation, and affected parties; produced by the publication pipeline via a Draft → Review → Submit sequence | Security advisory, disclosure document, bulletin |
| **Advisory Review Decision** | A record produced by a **Reviewer** (Evaluator **capability**) capturing whether an **Advisory** draft needs revision. The `needs_revision` flag gates the BT pipeline. To block submission for a decision it made, the Evaluator MUST answer *no* with its reason (BT-18-007, ADR-0183) | Review result, review outcome |
| **Publication Intent** | A domain object recording a participant's decision about *how* and *when* to disclose a vulnerability (e.g., which advisory platform, embargo exit condition); gates the BT publish pipeline | Disclosure intent, publish intent |
| **CVDRolesFlag** | Legacy bitmask-based Flag enum using bitwise arithmetic to represent combined roles. It is retained for backward compatibility with the `vultron.bt` simulator layer only. **Do not use in new code** — use `list[CVDRole]` instead | Bitmask roles, legacy roles |
| **CASE_OWNER** | The **CVDRole** value marking the **Case Owner** (BTND-05-001); distinct from the **CASE_MANAGER** role, which carries single-writer authority (see **Case Manager**) | Owner role |
| **CASE_MANAGER** | The **CVDRole** value marking the **Case Manager** — the **single-writer authority** over the canonical case ledger. Whichever **Participant** holds it performs ongoing case replica synchronization and manages the case on behalf of the **Case Owner** (ADR-0088). Authority derives from the role and nothing else, never from the enacting actor's name or URL. It is often held alongside the COORDINATOR role (CBT-01-003). The concrete actor that enacts it (a **Case Actor**) may be any Actor type, though the demo uses Service | Case synchronizer, "the service actor", "the CaseActor authority" |
| **Embargo Initialization** | The automatic creation of a **Case**'s first **Embargo** when the case is created: the **Default Embargo**, or the Reporter's proposed terms when they win. With an **Actor Default** they win only when they are the shorter (EP-04-003); with none, they win at any length, because the **Protocol Default** is never a candidate (EP-04-006). Seeding gives an `AGREED` **Embargo Consent** row for it to the **Case Owner** (CM-13-006) and to the **Reporter**, whose submission accepted the terms (CM-14-005, CM-14-012). | Default embargo creation, embargo bootstrap |
| **Role Delegation** | The protocol sequence where a **Case Owner** offers a `CVDRole` other than **CASE_OWNER** or **CASE_MANAGER** to another **Participant** (via **Offer** activity). The **CASE_MANAGER** records the offer and forwards it. The Participant answers the **CASE_MANAGER** (via **Accept** or **Reject** activity) | Role handoff, role transfer |
| **VulnerabilityCase** | The canonical core domain type for a vulnerability coordination case; stores participants, reports, statuses, ledger links, and embargo state; distinct from the lifecycle-staged subtypes. | Coordination case, case object |
| **CaseParticipant** | The canonical core domain type mapping a long-lived **Actor** to a specific **Case**. It carries case roles, participant statuses, and one embargo consent row per embargo in the case's **Embargo Register**. An Actor may participate in many Cases, with different roles and statuses in each, so `CaseParticipant` is the per-case binding that scopes an Actor's protocol obligations and state to a single coordination context. | Participant record, actor-case mapping |
| **VulnerabilityItem** | The case's entry for one vulnerability, in the shape of the identity fields of a CSAF 2.1 vulnerability entry: a list of `ids` (each a `system_name` and an `identifier` that holds CSAF's `text`, a CVE ID among them under the system `CVE`), an optional `name` that holds the entry's `title`, `vul_notes` that hold the entry's `notes`, and `references`. It holds none of CSAF's per-vulnerability state. A **Case** lists one VulnerabilityItem for each vulnerability it coordinates. | Record, VulnerabilityRecord (hard to tell apart from VulnerabilityReport), Vuln record, CVE record |
| **CaseReference** | A typed reference attached to a VulnerabilityCase, to an external resource or a **Note** of the case: an object with its own id whose `url` is an AS2 Link to the resource, with the CVE JSON schema reference tags (e.g., `"patch"`, `"vendor-advisory"`, `"exploit"`) as the Link's `rel` link relation types. Its `visibility` states whether the resource is `private`, `public_not_disclosing` or `public_disclosing`, the last when it would let an adversary reproduce the vul in short order. | External link, reference |
| **Product** | A **Vendor**'s product, held on that vendor's **CaseParticipant** record: a CSAF 2.1 full product name in the pinned schema's own structure, with its `name`, its `branches` below the vendor and its `product_identification_helper` (such as a CPE or package URLs), plus the product's own id, which statements about it point at. A combined product is a CSAF product path that joins held products by CSAF relationship categories such as `installed_on`, and is held on the record of its beginning product's vendor. Participants offer a Product and the **CASE_MANAGER** admits or declines it, as for a **VulnerabilityItem**. | Affected product (a product is affected only by a statement about it), component, asset |
| **Product Status** | One author's statement of the status of a **Vendor**'s **Product** for one of the case's **VulnerabilityItem**s, held on the vendor's **CaseParticipant** record beside every other author's statements. It names its author (`attributed_to`, the vendor's own status included), its product and its vulnerability item, and states its content in the CSAF 2.1 record format: the CSAF product status lists the product is in (such as `known_affected` or `fixed`), CSAF remediations and CSAF flags. An author sends it to the **CASE_MANAGER**, which admits it whole or refuses it whole on checks alone and never judges whether it is true; an author's later status supersedes only its own. | Affected status (an affected product is one a status puts in an affected list), VEX statement |

---

## Lifecycle-Staged Types

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Lifecycle-Staged Type** | A narrowed `VulnerabilityCase` subtype that enforces a specific lifecycle milestone's invariants at construction. It promotes a general `VulnerabilityCase` to a more specific shape at a read boundary, making illegal field combinations unrepresentable (ADR-0033). Examples include **IncomingReport** and **EmbargoedCase**. | — |
| **IncomingReport** | A lifecycle-staged `VulnerabilityCase` subtype representing the pre-bootstrap stage: a case with at least one report but no participants assigned yet. | New report, pending case |
| **EmbargoedCase** | A lifecycle-staged `VulnerabilityCase` subtype representing the active-embargo stage: a case with a non-None active embargo and EM state ∈ {ACTIVE, REVISE}. | Active embargo case, embargo-locked case |

---

## Architecture Compliance & Violations

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **ARCH-03-001** | Architectural rule: core modules MUST NOT import from the wire layer (AS2, activity constructors, wire vocab) | Architecture constraint, import rule |
| **Hexagonal Violation** | A break of the hexagonal architecture rule where core calls wire-layer constructors (e.g., `from_core()` called from use cases); must be fixed | Layer boundary break, import violation |

---

## Specification Taxonomy

| Term | Definition | Aliases to avoid |
|------|-----------|-----------------|
| **Spec Kind Taxonomy** | The five-kind classification for Vultron specification files (ADR-0134, which partially supersedes ADR-0038). Who must obey a rule decides its kind, and naming code never does. `protocol` is the Vultron layer: message forms on the wire, which messages are sent and when, what a receiver does given its state, and the underlying state machines. `foundation` covers rules inherited from ActivityStreams 2.0, ActivityPub, or HTTP, tagged with the standard. `architecture` covers recommended structure that carries over to other languages but is not required for compliance, such as behavior trees and hexagonal boundaries. `project` covers this codebase only: deployment choices, operating limits, how a receiver records what it receives, and internals. `process` covers how this project is run: CI config, GitHub workflow, agent conventions, and spec authoring rules. | Four-tier spec taxonomy, spec classification |

---

## Further Reading

- [Vultron Protocol Specification](vultron-spec/index.md) — the normative definitions of the protocol terms above, starting at [§2 Terminology](vultron-spec/introduction.md#2-terminology-ni)
- [Concept Taxonomy](vultron-taxonomy.md) — what each Vultron concept covers and excludes
- [Protocol Quick Reference](quick_reference.md) — the five state machines and the message set on one page
- [Documentation Conventions](conventions.md) — the call-out boxes and normative-page banners this documentation uses
- [Annex C Notation Reference](vultron-spec/annex-c-notation.md) — the mathematical and diagram notation used in the formal treatment
- [Process Models](../topics/process_models/index.md) — the RM, EM, and CS models explained
- [Formal Protocol](formal_protocol/index.md) — the protocol as a communicating hierarchical state machine
- [*A State-Based Model for Multi-Party Coordinated Vulnerability Disclosure*](https://resources.sei.cmu.edu/library/asset-view.cfm?assetid=735513){:target="_blank"} (CMU/SEI-2021-SR-021) — the source of the Case State model
- [*Designing Vultron: A Protocol for Multi-Party Coordinated Vulnerability Disclosure*](https://resources.sei.cmu.edu/library/asset-view.cfm?assetid=887198){:target="_blank"} — the source of the formal protocol
- [*The CERT Guide to Coordinated Vulnerability Disclosure*](https://certcc.github.io/CERT-Guide-to-CVD){:target="_blank"} — the source of the CVD role names

{% include-markdown "../start/_paths/how-vultron-works/reference__glossary.md" %}
