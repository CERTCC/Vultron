---
source: NOTES-as2-vocabulary-alignment--one-meaning-for-origin-and-inreplyto-for-answers
timestamp: '2026-12-08T18:56:16.299242+00:00'
title: One Meaning for origin, and inReplyTo for Answers
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — #6245, #6463 and #6419 closed
**Superseded by:** CM-16-004, CM-24-002, CM-24-012; ActivityPattern.origin_ in vultron/wire/as2/extractor/_pattern.py

---

## One Meaning for origin, and inReplyTo for Answers

Issue: #6245.

**Decision.**

- `Remove` names the collection it removes from in `origin`, everywhere.
  `Remove(Note)` moves from `target` to `origin`; the participant `Remove` is
  replaced (last bullet).
- `Offer(CaseParticipant)` (the CASE_MANAGER's recommendation forward, ADR-0026)
  links the recommender's `Offer(Actor)` with `inReplyTo`, not `origin`.
- `Add(VulnerabilityReport)` and `CaseProposal` drop the Vultron `offerId` for
  `inReplyTo` (the report Offer); `offerActorId` is read from that Offer or the
  report's `attributedTo`.
- `Remove(CaseParticipant)` is replaced by the Case Owner's `Remove(<Actor>,
  origin=<case>)` (§ "The Owner Sends Its Removal or Reinstatement"), and
  `Remove(EmbargoEvent)` by an `Update` (§ "Embargo End Is an Update With a
  Termination Object"), so this section moves only `Remove(Note)`, whose path has no
  sender (CM-30-003).

**AS2 basis.** VOC Remove: "the actor is removing the object… [from] the origin";
Ex 28 uses origin, Ex 27 and ActivityPub use target (issues #534, #664 open; the
editor's interim advice is to read origin first). VOC `inReplyTo`: "entities for
which this object is considered a response".

**Today.** `Remove(Note)` names the case in `origin`, and
`ActivityPattern.origin_` matches it as `target_` matches `target` (#6463);
`Offer(CaseParticipant)` names the recommender's Offer in `inReplyTo`;
`Add(VulnerabilityReport)` and `CaseProposal` name the report Offer in `inReplyTo`
(#6419).

**Touches.** CM-16-004, CM-24-002, CM-24-012, the delegated-authorship
helper `vultron/core/behaviors/delegated_authorship.py`. The Owner's
`Remove(<Actor>, origin=<case>)` (§ "The Owner Sends Its Removal or
Reinstatement") matches on `origin_`.
