---
source: NOTES-as2-vocabulary-alignment--the-owner-decides-an-embargo-proposal-with-an-update
timestamp: '2026-12-08T18:56:17.916423+00:00'
title: The Owner Decides an Embargo Proposal With an Update
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — #6487 and #6625 closed
**Superseded by:** ADR-0212; MSM-07-027 to MSM-07-037; vultron/semantic_registry/embargo/decision.py

---

## The Owner Decides an Embargo Proposal With an Update

Issues: #6487, #6625. Records: ADR-0199 revision 2 and ADR-0212.

**Decision.**

- **The decider sends the act.** The Case Owner decides whether a proposed embargo
  goes into force, so it sends the act itself, to the CASE_MANAGER, which admits it
  as the ledger entry or refuses it with a refusal notice. No `Offer`, no `Accept`.
- **Activation is `Update(EmbargoEvent{id, status: ACTIVE})`**, for a first proposal
  (EA) and a revision (EC) alike, with `inReplyTo` naming the proposer's own
  `Invite(EmbargoEvent)`, not an Invite the CASE_MANAGER made from it (#6626).
  The proposal already put the embargo on the register (ADR-0212), so `Add` to the
  case is no longer true. It replaces `Add(EmbargoEvent)[target=VulnerabilityCase]`.
- **Rejection is `Update(EmbargoEvent{id, status: REJECTED})`** (ER, EJ), with the
  same `inReplyTo`. It replaces `Reject(EmbargoEvent)[target=VulnerabilityCase]`,
  so a `Reject` from the Owner only ever means its own consent,
  `Reject(Invite(EmbargoEvent))`.
- **Consent effects unchanged.** The activation marks the Owner's row `AGREED` from
  `UNINVITED`, `INVITED` or `TIMED_OUT` (MSM-07-028), an activation from a `DECLINED`
  row is refused (MSM-07-037), and a rejection changes no row (MSM-07-031). The other
  refusals stand: Owner only (MSM-07-027, MSM-07-030), an open proposal only
  (MSM-07-029, MSM-07-033), no activation at P/X/A (EMB-02-002). The rejection of the
  last revision at P/X/A still also ends the embargo in force (MSM-07-032), now the
  Owner's `Update` entry then the CASE_MANAGER's own terminating `Update`.
- **Patterns read the status.** Activation, rejection and the end (§ "Embargo End Is
  an Update With a Termination Object") share `Update(EmbargoEvent)`, so an
  `ActivityPattern` gains a way to require the `status` value its object sets. Each
  decision keeps its own semantic type, use case and tree
  (`ACTIVATE_EMBARGO_ON_CASE`, `REJECT_EMBARGO_PROPOSAL_ON_CASE`, the termination).
  An `Update(EmbargoEvent)` with no `status`, or one no pattern names, matches
  nothing.
- **An `Update` of an embargo changes only its register state**: its status, its
  termination when it ends, and for an activation its start, the moment of
  acceptance (VP-05-003). Its terms change only by a revision proposal, so an
  `Update` that carries a changed term is refused.

**AS2 basis.** VOC Update: "the actor has updated the object"; `Update` is partial
(§ "Update Versus a New Object"). FEP-8a8e sends an event's status change as
`Update(Event)`.

**Built (#6625).** Both decisions are `Update(EmbargoEvent)[context=VulnerabilityCase]`,
registered in `vultron/semantic_registry/embargo/decision.py`. `ActivityPattern`'s
`object_status` requires the status the inline embargo states itself, so the end's
`TERMINATED` pattern (#6482) adds a pattern and no new field. The CASE_MANAGER's
`OwnerUpdateKeepsEmbargoTermsNode` refuses an `Update` that changes a term, using
`EmbargoEvent.changed_terms`, which sets the register state aside and so already
admits a `TERMINATED` Update's `termination`; EMB-18-015's proposal guard uses the
same comparison. The termination that follows a rejection at P/X/A is the
CASE_MANAGER's own terminating `Update` (#6482).
