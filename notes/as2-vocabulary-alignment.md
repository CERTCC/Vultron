---
title: AS2 Vocabulary Alignment — Decisions to Build
status: active
kind: plan
tracks:
  - "#6278"   # epic: participants revise, withdraw and answer their own messages
  - "#3937"   # epic: multi-case operations (split, merge)
  - "#2567"   # epic: scope decisions for speculative protocol additions
  - "#1092"   # epic: federated multi-org deployment
  - "#5410"   # epic: shared case history
  - "#6242"   # split carries participants and things
  - "#6243"   # consent as an agreed end date (provisional)
  - "#3701"   # merge spec; wire form recorded as a comment
  - "#6248"   # instrument, generator, tag
  - "#6250"   # Update forms; dead REMOVE_NOTE path
  - "#6251"   # approvals as Offer of the act
  - "#6252"   # TentativeAccept and Undo withdrawal
  - "#5089"   # fetchable ledger (deferred)
  - "#5090"   # epic: peers can fetch every object, actor and collection
  - "#6255"   # CASE_MANAGER relocation (deferred)
  - "#6256"   # Flag and case moderation (deferred)
  - "#5133"   # TLP markings (deferred)
  - "#6257"   # preview beyond the stub (deferred)
  - "#6258"   # end-date poll (deferred)
description: >
  Decisions from a review of the wire protocol against the full ActivityStreams 2.0
  vocabulary: which AS2 verbs and properties say a CVD sentence more naturally than
  what the code sends today, and what each change touches. One section per tracked
  issue; each section is self-contained so a build agent needs nothing else.
related_specs:
  - specs/case-management.yaml
  - specs/case-ledger-processing.yaml
  - specs/embargo-policy.yaml
  - specs/em-behavior.yaml
  - specs/semantic-extraction.yaml
  - specs/message-semantics-mapping.yaml
  - specs/sync-ledger-replication.yaml
  - specs/case-proposal.yaml
  - specs/message-validation.yaml
  - specs/vultron-as2-mapping.yaml
  - specs/received-status-handling.yaml
  - specs/csaf-report-content.yaml
  - specs/vocabulary-model.yaml
  - specs/case-bootstrap-trust.yaml
  - specs/vultron-protocol-spec.yaml
  - specs/architecture.yaml
  - specs/response-format.yaml
related_notes:
  - notes/activitystreams-semantics.md
  - notes/activitystreams-state-update.md
  - notes/vocabulary-registry.md
  - notes/call-out-configuration.md
  - notes/selective-disclosure.md
  - notes/stub-objects.md
relevant_packages:
  - vultron/wire/as2
  - vultron/semantic_registry
  - vultron/core/behaviors
  - vultron/adapters/driven
  - vultron/metadata/wire_context
---

# AS2 Vocabulary Alignment — Decisions to Build

The lasting rules these decisions rest on are in
[activitystreams-semantics.md](activitystreams-semantics.md) § "Choosing AS2 Terms".
This note holds the changes those rules imply for today's code. Each `##` section
below names its tracked issue, and the issue links back here.

Section format: **Decision**, **AS2 basis** (quoted from the W3C Vocabulary
`VOC`, Core `CORE`, the Primer, or the `w3c/activitystreams` errata and issues),
**Today** (where the code and specs stand), **Touches** (specs, ADRs, code), and
**Open for planning**.

Pre-1.0, every change here replaces the old wire form outright: no second accepted
form and no compatibility shim (one version only until 1.0).

---

## Split Carries Participants and Things

Issue: #6242.

**Decision.** A case split may carry content from parent to child, item by item, at
the splitter's choice:

- An item that leaves the origin is `Move(x, origin=<parent>, target=<child>)`, e.g.
  vul2's `VulnerabilityItem` goes to the child.
- An item kept in both is `Add(x, origin=<parent>, target=<child>)`, e.g. the
  original report that describes both vuls.
- A participant is carried as its **actor**: `CaseParticipant` is per (case, actor),
  so the child gets a new participant record and the parent's record closes (Move)
  or stays (Add). The `Move`'s `result` names the new and closed records.
- The Case Owner decides by fiat; the moved actor is notified, not asked. A
  Coordinator may still choose a consent-first sequence with existing verbs
  (Invite to the child, Accept, Leave the parent); nothing is built for it.
- `Move` is admissible only between cases related by a split or merge
  (`parent_cases` / `child_cases`), at any time, and only while one Owner holds both.
  After the child's ownership is transferred, the parent's Owner can no longer move
  anything into it. Any other pair of cases uses `Add` (and `Remove`) as separate
  acts. Putting an actor into a second case is `Add`.

PR #6262 (issue #5132) proposes ADR-0187 and the CM-34 requirements, which rename
`VulnerabilityItem` to `VulnerabilityItem`; this note uses the proposed name
throughout.

**AS2 basis.** VOC Move: "the actor has moved object from origin to target". VOC
Add notes: "The origin can be used to identify the context from which the object
originated"; Ex 13 adds with an `origin` and nothing says the object leaves it. AS2
has no Copy, Split, Merge, Clone or Replace verb.

**Today.** ADR-0125 (accepted) copies nothing into the child but a new embargo with
the parent's end time: "No report, note, ledger entry, Participant, case status,
vulnerability record, or case reference is copied." CM-32 specifies the split; it
is not implemented (#4242).

**Touches.** A new ADR superseding ADR-0125's "nothing transfers" part; CM-32;
the consent carry-over in § "Embargo Consent Is an Agreed End Date".

**Open for planning.** Whether each carried item is its own ledger entry in both
ledgers (a Move is a removal in one and a seat in the other) and how the two stay
consistent; the sender rule for a later cleanup Move.

---

## Embargo Consent Is an Agreed End Date

Issue: #6243.

**Status: provisional.** The user stated this as design in progress, not settled
ground truth. Plan it as an Idea to be grilled before any build.

**Decision (provisional).**

- What a participant consents to is an end date: each participant record holds one
  current value, "agreed to end the embargo at X", or none — not a row per embargo
  id.
- Agreeing to Y replaces X. A participant is covered by an embargo when its agreed
  end date is on or after the embargo's end time. So agreeing to a later Y covers an
  earlier X; agreeing to an earlier Y does not cover a later X. This is the
  shortest-wins rule of the EM formal model (§ "Why the shortest proposal wins")
  applied to consent.
- At a split, the child's new participant record copies the agreed end date from
  the parent's record. The child's embargo starts with the parent's end time, so the
  carried participant is covered without answering. After the split the two
  embargoes evolve independently (the VP-10 family notice rules still apply).

**Today.** CM-18 and ADR-0212 record consent as one row per (participant, register
entry), starting `UNINVITED`, changed only by an answer to that entry.

**Touches.** CM-18, ADR-0212, CM-13, the EM formal model
(`docs/topics/process_models/em/formal_model.md` § "Why the shortest proposal
wins"), § "Split Carries Participants and Things".

**Open for planning.** Whether the change is to the consent model or only to the
split carry-over; what replaces signatory and lapsed reads (CM-18-016); the
interaction with RSVP deadlines (CM-28).

---

## Merge Wire Form

Issue: #3701 (comment).

**Decision.**

- After the merge is accepted, Case2's CASE_MANAGER commits `Update(Case2)` as the
  last entry in Case2's ledger. The updated case carries the merge relation (in the
  `parent_cases` / `child_cases` / `sibling_cases` field the merge spec picks) and a
  frozen marker. The merge offer's `Accept` names that `Update` in `result`.
- Case2's **participants** join Case1 by Invite, as ADR-0105 says, because a merge
  brings counterparties a participant never agreed to coordinate with (unlike a
  split, whose child roster comes from the parent).
- Case2's **things** (reports, vul records, notes) may be carried by
  `Move(x, origin=Case2, target=Case1)` or copied by `Add(x, origin=Case2,
  target=Case1)`, under the Move rule in § "Split Carries Participants and Things".

`Move(Case2, target=Case1)` (ActivityPub account-migration practice) was rejected:
Case2 does not go anywhere, so the sentence would be false. `movedTo` is community
usage and is not in the AS2 context.

**Today.** ADR-0105 (accepted) decides freeze-and-redirect by Owner consent. Merge has
no wire form, message semantic or code.

**Touches.** A merge spec (none exists); ADR-0105 consequences; a received
`Update(VulnerabilityCase)` handler (no `Update` has a received use case today, see
`notes/activitystreams-state-update.md` § "A Received `Update(VulnerabilityCase)` Is
Not Processed").

**Open for planning.** Whether frozen is a property or a terminal case state.

---

## Descriptive Properties: instrument, generator, tag

Issue: #6248.

**Decision.** These are descriptive: core may index them but never routes, gates or
decides on them.

- `instrument`: optional on any act, naming the artifact a decision used (an SSVC
  decision, an embargo policy, a CSAF document). Disclosure is the sender's choice.
  Later, deliberately and one act at a time, give a specific act a defined shape
  (SSVC on RM `Join`/`Ignore` first).
- `generator`: the protocol MAY carry it; the reference implementation SHOULD build
  it as a configurable on/off feature naming the implementation (and optionally its
  version). It defaults to off (confirmed by the user), because a version in every
  message tells every participant which known vulnerabilities a deployment has.
- `tag`: an object refers *by reference* to a `VulnerabilityItem`, a weakness class
  (a Link to the CWE entry), or a participant (`Mention`, e.g. "V2, please look at this
  note"). A tag never changes recipients or entitlement (CM-10-004).

**AS2 basis.** VOC `instrument`: "one or more objects used (or to be used) in the
completion of an Activity" (one example, Listen via a Service). VOC `generator`: "the
entity (e.g. an application) that generated the object". VOC `tag` (errata):
"attachment… implies association by inclusion, while [tag] implies association by
reference"; a `Mention` in `tag` is "a mention without an associated notification".

**Today.** All three are declared on `as_Object` / the activity base and never set.
Call-outs have no wire form (`notes/call-out-configuration.md`).

**Touches.** #5132 / ADR-0187 as proposed in PR #6262 (the case's own
`VulnerabilityItem` list is the inclusion side; `tag` is the reference side — plan
them together); the JSON-LD term rule.

---

## Update Versus a New Object

Issue: #6250.

**Decision.** Identity decides (the rule is in
[activitystreams-semantics.md](activitystreams-semantics.md)). Give these an
`Update` form with a received use case:

- `Update(Note)` by its author;
- `Update(VulnerabilityReport)` by its Reporter;
- `Update(CaseParticipant)` by that participant, for its own details.

`Remove(Note, origin=<case>)` takes a note out of a case.

A `VulnerabilityItem` is case content, not one participant's own object, so a
participant changes it by offering the `Update` to the CASE_MANAGER
(`Offer(Update(VulnerabilityItem))[target=case]`, CM-34-002, ADR-0187), the pattern
of § "Approvals Are Offers of the Act".

**`Update` is partial.** ADR-0187 makes an `Update` replace the fields it carries
and leave the rest, merging a list rather than replacing it (CM-34-007, CM-34-011).
Every `Update` in this note follows that meaning, including the merge freeze and the
embargo end. AS2 itself leaves `Update`'s scope open (ActivityPub makes
client-to-server `Update` partial and server-to-server a full replacement), so the
meaning is Vultron's rule, not AS2's.

**Today.** A bare `Update` is sent only by the CASE_MANAGER, as a ledger entry
(case owner, participant records, consent rows, revised vulnerability items), and no
received use case handles it: replicas apply it from the ledger. A participant's
`Update` travels only inside its `Offer(Update(VulnerabilityItem))`, which the
CASE_MANAGER receives (CM-34-002). An author's own `Update` (#6250) attaches its use
case to the semantic the CASE_MANAGER's entry already has, so one `Update` of an
object has one received path. `REMOVE_NOTE_FROM_CASE` has a received use case but no
factory or trigger, and every receiver refuses it (CM-30-003, #6430).

**Open for planning.** A revised report is an authored statement others may have
relied on; decide whether a report revision is an `Update` or a new report. Signing:
an `Update` replaces content someone signed earlier.

---

## Approvals Are Offers of the Act

Issue: #6251 (poll Idea: #6258).

**Decision.** A yes/no approval of a concrete act is `Offer(<the act>)`, answered with
`Accept` or `Reject`. The status-adoption approval (RSH-07-004, today a gate that fails
closed with no wire form) becomes the CASE_MANAGER sending the Owner
`Offer(Add(CaseStatus, target=<case>/statuses))`. `Question` is for choices and open
inquiries where no single act is proposed.

The rule behind it is ADR-0199's: an `Offer` asks another actor to decide. The
ownership transfer is the Owner's own `Offer(VulnerabilityCase)`, because the
transferee decides; the transferee answers the CASE_MANAGER's Offer made from it
(ADR-0199 revision 3).

**AS2 basis.** VOC Offer can propose an action ("Sally is offering to add a File to
Folder A"); `Question` is intransitive, with `oneOf`/`anyOf`, answers as separate
objects with `inReplyTo`, the outcome in `result`, and `closed`.

Item and reference offers, as PR #6262 proposes them (CM-34-001 to CM-34-004,
ADR-0187), follow this pattern.

**Touches.** RSH-07-004, `RequireCaseOwnerApprovalNode`, #2885 (the same gap from the
ask side), ADR-0148, CM-34 (proposed in PR #6262).

**Open for planning (separate Idea).** A `Question` poll "what is the latest end date
you would accept?", after which the CASE_MANAGER proposes the earliest answer
(shortest-wins). It must reconcile with ADR-0100, which retired the multi-candidate
embargo poll (`ChoosePreferredEmbargo`) and did not defer it; the difference is that
this poll collects each participant's bound instead of choosing among candidates.

---

## TentativeAccept and Withdrawal by Undo

Issue: #6252.

**Decision.**

- `TentativeAccept(Invite(EmbargoEvent))` is admitted as a ledgered, purely
  informational signal ("we expect to agree, pending legal review"). It is not
  consent, gives no coverage, and does not change the CM-28 RSVP lapse.
- The author of an unanswered `Offer` or `Invite` may withdraw it with
  `Undo(<that Offer or Invite>)`; an answered one cannot be withdrawn. This adds
  withdrawal of a report `Offer`, a case `Invite`, and a role `Offer`, in the shape the
  two existing withdrawals use (`UNDO_CASE_OWNERSHIP_TRANSFER`,
  `UNDO_INVITE_TO_EMBARGO_ON_CASE`).

**AS2 basis.** VOC TentativeAccept: "A specialization of Accept indicating that the
acceptance is tentative" (Ex 11). VOC Undo's example retracts an Offer; ActivityPub
requires the same actor.

**Open for planning.** The report withdrawal cut-off: a Reporter that sent one report
to several recipients (CBT-06) may withdraw from one after it was read (RV) but before
it was answered; decide whether *read* or *answered* is the cut-off. A tentative answer
extending the RSVP deadline is a separate Idea.

---

## Deferred Ideas

Each is its own Idea; none is designed here. The three wire defects the review found
are Concerns #6259, #6260 and #6261.

- **Fetchable ledger** (#5089). `GET <case>/ledger` paged by `OrderedCollectionPage` and
  `startIndex`. `Read(<case>/ledger)[ledgerPosition=N]` is then the push form of
  `GET …?startIndex=N+1`. Adds the first ledger fetch surface; needs authorization
  design.
- **CASE_MANAGER relocation** (#6255). If a case's ledger ever moves to another host,
  the sentence is `Move(Case, origin=<old manager>, target=<new manager>)`. Touches
  ledger continuity, hash chains, and every replica's recipient.
- **Flag and case moderation** (#6256). `Flag(object)` for conduct or content concerns
  ("V9 broke the embargo", "this note leaks exploit detail", abuse). Out of scope for
  the current implementation. Open: is an accusation visible to the accused
  (ledgered) or private to the CASE_MANAGER and Owner. P/X/A statuses cover the
  observable facts meanwhile. AS2 issue #609 moved to the SWICG Trust & Safety task
  force.
- **TLP and public followers** (#5133). `audience` for TLP markings — but TLP restricts
  onward sharing while `audience` names relevance, so weigh `audience` against a TLP
  marking object in `tag`. `Follow` fits only non-participants after public
  disclosure.
- **`preview` beyond the stub** (#6257). A report previewed to a prospective
  recipient, a reserved vul record, a draft advisory, what non-signatories may see
  of a gated object. A preview may mark a withheld field `Redacted`, and
  only a preview may (`notes/selective-disclosure.md`, ADR-0193).

## Sources

Where the cited specifications live, so a planner can check a quotation:

- **AS2 Vocabulary** (`VOC`): <https://www.w3.org/TR/activitystreams-vocabulary/>.
  **AS2 Core** (`CORE`): <https://www.w3.org/TR/activitystreams-core/>.
- **AS2 source, errata and issues**: <https://github.com/w3c/activitystreams>
  (`ERRATA.md`, `activitystreams2.owl`, `ns/activitystreams.jsonld`; issue numbers
  such as #534, #609, #619 are in that repository). The JSON-LD context is served at
  <https://www.w3.org/ns/activitystreams>.
- **Primer**: <https://www.w3.org/wiki/Activity_Streams/Primer>.
- **ActivityPub** (cited only for Update, Delete, Add, Remove, Undo):
  <https://www.w3.org/TR/activitypub/>.
- **FEP-8a8e** (event status): <https://codeberg.org/fediverse/fep>, file
  `fep/8a8e/fep-8a8e.md`. **schema.org `eventStatus`**:
  <https://schema.org/eventStatus>.
- **RFC 8288** (link relations, extension relation URIs):
  <https://www.rfc-editor.org/rfc/rfc8288>.
- **CSAF 2.1**: <https://github.com/oasis-tcs/csaf>. **CVE record schema** (reference
  tags): <https://github.com/CVEProject/cve-schema>. **FIRST VRDX-SIG vxref**:
  <https://github.com/FIRSTdotorg/vrdx-sig-vxref-wip>.
