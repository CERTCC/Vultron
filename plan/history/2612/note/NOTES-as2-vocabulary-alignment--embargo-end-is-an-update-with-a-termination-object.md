---
source: NOTES-as2-vocabulary-alignment--embargo-end-is-an-update-with-a-termination-object
timestamp: '2026-12-08T18:56:17.365158+00:00'
title: Embargo End Is an Update With a Termination Object
type: note
---

**Archived:** 2026-12-08
**Reason:** delivered — #6246, #6480 to #6483 and #6897 closed
**Superseded by:** ADR-0201, ADR-0212; EMB-13-011 to EMB-13-016; terminate_embargo_activity in vultron/wire/as2/factories/embargo/lifecycle.py

---

## Embargo End Is an Update With a Termination Object

Issue: #6246. Records: ADR-0201, ADR-0212.

**Built (embargo wire type).** An embargo is sent as `["EmbargoEvent", "Event"]`
and the embargo patterns match `EmbargoEvent` only, so a plain `Event` is no
embargo (#6480).

**Built (embargo state).** `EmbargoEvent` stores `status`, `replaces` and, once
terminated, `termination` (cause required, `summary`); the case's
`embargoRegister` is a list of whole embargoes, with no entry type (#6481). The
Owner's decisions are `Update`s (#6625). The end's `Update` and the termination's
`summary` are built (#6482), and so is the `Announce(<the Update>)` (#6483). The
termination names no act; the `Update`'s `inReplyTo` names its cause (#6897).

**Decision.**

- **The embargo is its own wire type.** `"type": ["EmbargoEvent", "Event"]`, a
  Vultron subtype of AS2 `Event` read like ADR-0196's `Refuse`; every added field
  gets a JSON-LD term (ADR-0201).
- **The embargo stores its own state.** `EmbargoEvent` gains `status` (ADR-0212's
  statuses), `replaces` and, once terminated, its termination: the cause kind
  (`END_TIME_REACHED`, `THREAT_SIGNAL` with its P/X/A signals, `FIX_READY`,
  `FIX_DEPLOYED`, `OTHER`), the causing act's id when known, and the human reason in
  `summary`. The case's register becomes its ordered list of embargoes; ADR-0212's
  statuses, triggers and invariants range over the embargoes' own fields (ADR-0212).
  The termination is a field of the embargo, with no id of its own: a later dispute
  names the `Update` act.
- **The end is `Update(EmbargoEvent)`** setting `status` terminated and the
  termination. `END_TIME_REACHED` is a cause like the others, so the `EARLY` /
  `END_TIME_REACHED` enum goes. The CASE_MANAGER ledgers every such `Update`.
  Its own endings (end time, threat signal) are its own `Update`; the Case
  Owner's early ending is its own `Update(EmbargoEvent)`, which the CASE_MANAGER
  refuses (a `THREAT_SIGNAL` cause from the Owner) or admits as the ledger entry
  (ADR-0199 revision 2, ADR-0212).
- **Every signatory is told by `Announce(<the Update>)`**, sent to every active
  participant and every signatory the ledger fan-out skips. It keeps the teardown
  notice's purpose (everyone the embargo may have bound learns it ended) and replaces
  the separate direct copy to an unreached signatory (CM-31-009). A paused signatory
  applies the end from it; replaying the entry carrying the same act changes nothing.
  It is sent on every termination, end time included, so an unreached signatory now
  hears of an expiry too, and the announced act carries no other case content
  (CM-31-031). The shorter-revision notice (CM-31-030) announces the act that made
  the revision active, by the same rule.
- `Remove(EmbargoEvent)` and `REMOVE_EMBARGO_EVENT_FROM_CASE` are retired.

**AS2 basis and prior art.** `Remove` would say the embargo left the case, but it
stays on the case, terminated. FEP-8a8e ("A common approach to using the Event object
type", draft) sends event cancellation as `Update(Event)` with `eventStatus`, after
schema.org; it has no "concluded" status or structured cause. VOC Announce can carry
an activity ("Sally announced that she had arrived at work"). VOC `summary`: "a
natural language summarization of the object".

**Built (#6482).** The end is
`Update(EmbargoEvent{status: TERMINATED, termination})[context=VulnerabilityCase]`,
semantic type `TERMINATE_EMBARGO_ON_CASE` (`TerminateEmbargoOnCasePattern`, the
`object_status` discriminator of #6625), built by `terminate_embargo_activity`
(`vultron/wire/as2/factories/embargo/lifecycle.py`) and received by
`terminate_embargo_on_case_tree`. The termination's cause is required, so an
`Update` with none is refused at the parse edge (EMB-13-011, EMB-13-012). The
CASE_MANAGER's own end names its cause in the `Update`'s `inReplyTo`
(RF-08-005); the Owner's early end is admitted as the ledger entry, or refused
for a `THREAT_SIGNAL` cause or a non-Owner sender (EMB-13-013, EMB-13-014). A
replica stores the termination the ledgered `Update` carries (EMB-13-016).

**Built (#6483).** After a termination commits, `AnnounceEmbargoChangeNode`
(`vultron/core/behaviors/embargo/nodes/ending_notice.py`, a subclass of the shared
`EmitAnnounceAdmittedActNode`) sends one `Announce(<the Update>)` to
`embargo_end_recipients`; the CASE_MANAGER's own `Update` is addressed to nobody. A
shorter revision is `Announce(<the activating Update>)` to the unreached signatories.
The receivers are `ANNOUNCE_EMBARGO_TERMINATION` and `ANNOUNCE_EMBARGO_ACTIVATION`
(replica path alone); `Announce(EmbargoEvent)` is retired.
