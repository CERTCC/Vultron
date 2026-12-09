---
source: NOTES-as2-vocabulary-alignment--an-announce-informs-and-the-case-manager-makes-the-ask
timestamp: '2026-12-08T18:56:18.442188+00:00'
title: An Announce Informs, and the CASE_MANAGER Makes the Ask
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — #6626, #6466, #6464 and #6697 closed
**Superseded by:** ADR-0199 revision 3; CM-21, CM-17-018, CM-17-026, CM-17-027; notes/ownership-transfer.md; notes/case-joining.md

---

## An Announce Informs, and the CASE_MANAGER Makes the Ask

Issues: #6626, #6466, #6464, #6697. Record: ADR-0199 revision 3.

**Decision.**

- **An `Announce` never asks.** It tells an actor outside the ledger fan-out about an
  admitted act (a removal, a reinstatement, an embargo's end), and no one answers it
  or the act it carries. An `Offer` or `Invite` is what expects an answer.
- **The decider still sends its own act**, to the CASE_MANAGER, which admits it as a
  ledger entry or refuses it (§ "The Owner Sends Its Removal or Reinstatement").
- **When the act needs an answer, the CASE_MANAGER makes the ask**: its own `Offer`
  or `Invite`, with the decider's `object` and `target`, `attributedTo` = the decider
  and `inReplyTo` = the decider's act, sent to the answering actor and committed as
  its own ledger entry once it is in the outbox. The answer names the CASE_MANAGER's
  act and goes to the CASE_MANAGER. An Owner that holds the CASE_MANAGER role sends
  the ask itself, with neither field.
- **Slots.** Both verbs carry the thing offered in `object` and the actor it is
  offered to in `target` (VOC Offer: "the target indicates the entity to which the
  object is being offered"; VOC Invite, ADR-0205).

The three flows that need an answer:

- **Ownership transfer.** The Owner sends its own `Offer(VulnerabilityCase)`,
  `target` = the transferee, to the CASE_MANAGER. The CASE_MANAGER refuses it under
  ADR-0148's rules (Owner only, one open Offer per case, the transferee an active
  participant other than the CASE_MANAGER and the Owner; CM-21-014, CM-21-019,
  CM-21-021), or ledgers it and makes its own Offer to the transferee under an id
  derived from the Owner's (CM-21-028, CM-21-029). The two Offers share one shape,
  so the receiver's path tells them apart, and at the CASE_MANAGER every received
  `Offer(VulnerabilityCase)` is an Owner's proposal (CM-21-044). The CASE_MANAGER's
  Offer is the one that is answered, closed and expired. The Owner withdraws with
  `Undo` of its own Offer, which the CASE_MANAGER resolves to the Offer it made
  (CM-21-037).
- **Case invitation, direct.** The Owner sends its own `Invite(<case preview>)`,
  `target` = the invitee, carrying the roles, to the CASE_MANAGER. It replaces the
  recommend-actor `Offer(Actor)[target=VulnerabilityCase]` the direct trigger sends
  (CM-17-007), which was an `Offer` for a decision the Owner makes. The CASE_MANAGER
  ledgers it and sends its own stub Invite (PCR-08-007, CM-17-006). Its received path
  reads the Owner's Invite by its `target`, which names an actor other than the
  CASE_MANAGER it is addressed to.
- **Case invitation, suggested.** No change of shape. A participant's
  `Offer(Actor)` is a suggestion the Owner decides, the Owner's `Accept` is its
  decision, and the CASE_MANAGER's stub Invite sets `inReplyTo` to that `Accept`.
- **Embargo proposal.** No change of shape (ADR-0113). The proposer's
  `Invite(EmbargoEvent)` is ledgered, and each other participant gets the
  CASE_MANAGER's own Invite, with its own RSVP deadline (CM-28-012), `attributedTo`
  the proposer and `inReplyTo` the proposer's Invite. Joiners (EP-09-011) and resends
  (SYNC-20) keep working because each ask is an act of its own. The creation-time
  revision (EP-04-016) and the full-case Invite are the CASE_MANAGER's own decisions,
  so they carry neither field.

**AS2 basis.** VOC Announce: "the actor is calling the target's attention the
object" — a notice, not a request. "The CASE_MANAGER says the Owner invited you"
reads as a report of an invitation, so a receiver would wait for the invitation
itself.

**History.** ADR-0199 revision 2 sent the transferee `Announce(<the Owner's
Offer>)`, answered by the Owner's Offer's id; it was not built. ADR-0148 rejected
relaying the Owner's Offer because the delivered `actor` would not be its sender and
the CASE_MANAGER would keep its record under the Owner's id; the CASE_MANAGER's own
Offer answers both.

**Today.** The ownership transfer is `ownership_transfer_tree/proposal.py`, one
received tree for both Offers (`notes/ownership-transfer.md`); the direct invite is
built (#6697): the trigger in
`vultron/core/use_cases/triggers/actor/recommendation.py` sends the Owner's Invite,
the CASE_MANAGER's tree is `invite_actor_to_case_received_tree.py` with its nodes in
`vultron/core/behaviors/case/nodes/owner_invite.py` (CM-17-018, CM-17-026), and the
Owner-recommender branch is retired (CM-17-027). The embargo relay is
`vultron/core/behaviors/embargo/invite_received_tree.py`.
`inReplyTo` on every delegated emit is #6464.

**Touches.** CM-21 (014 to 021, 025 to 029, 036, 037, 044), CM-17 (007, 017, 018,
019), PCR-08-007, CM-24-002, `notes/ownership-transfer.md`, `notes/case-joining.md`,
the glossary's **Case Ownership Transfer**, the ownership-transfer and
direct-invite demos, `docs/reference/messages/case_management.md`.
