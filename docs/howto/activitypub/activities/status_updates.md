---
stakeholder_type: [platform-developer]
level: 400
page_type: how-to
subject: protocol
---

# How to Post a Status Update or a Case Note

Use this guide to tell the other participants something.
For example, tell them that your fix is ready or that the vulnerability is now public.
You can also send anything that needs narrative instead of a state change.

A status update is one `as:Add(ParticipantStatus)` that carries your new status inline and adds it to your own status history, `<participant>/statuses`.
A note is sent the same way: one `as:Add` that carries the note inline.
You finish with the update committed to the case ledger and replicated to every participant.

---

## Prerequisites

{% include-markdown "./_demo_prerequisites.md" %}

- A case you are seated on, and the id of your own `CaseParticipant` record, whose status history is that id followed by `/statuses`.
- For a participant status, the dimension you are reporting: `vfState` and `dState` apply only to a Vendor or a Deployer.
  The letters in these fields are the substates of the [CVD Case State Model](../../../topics/process_models/cs/cs_model.md#cvd-case-substates).

---

## Report your own progress

Use a participant status for anything that is true of you rather than of the case.

{% include-markdown "./_vfd_one_activity.md" trailing-newlines=false %}

In every case, send `Add(ParticipantStatus)` whose `target` is your own status history, `<participant>/statuses`, with the new status inline as its `object` ([ADR-0204](../../../adr/0204-the-case-ledger-and-status-histories-are-named-ordered-collections.md)).
Set both the activity's `context` and the status's `context` to the case your participant record belongs to.
The CASE_MANAGER acts on the case of the participant whose history you target.
It refuses a status whose `context` names another case (HP-08-008).
A receiver refuses any activity whose parts name different cases, with HTTP 422 (HP-08-015).

The protocol names `Add(ParticipantStatus)` as the one form.
A received `Create(ParticipantStatus)` is not a protocol message (VAM-01-019), and this implementation's inbox refuses it as an unrecognized activity (VAM-01-017).

### Report that a vendor now knows

Set `vfState` from `vf` to `Vf`.
That is Vendor Awareness (CV).

{% include-markdown "../../../reference/messages/_occasions/embeds/vendor-awareness.md" %}

### Report that a fix is ready

Set `vfState` from `Vf` to `VF`.
That is Fix Readiness (CF).

{% include-markdown "../../../reference/messages/_occasions/embeds/fix-readiness.md" %}

### Report that a fix is deployed

Set `dState` from `d` to `D`.
That is Fix Deployed (CD).

{% include-markdown "../../../reference/messages/_occasions/embeds/fix-deployed.md" %}

Send only your own status.
Participant status is self-declaratory.
If a participant asserts the state of another participant, that is a protocol violation, outside the narrow externally-evidenced exceptions (PRM-06-001, ADR-0121).
The CASE_MANAGER refuses an `Add(ParticipantStatus)` that targets another participant's status history, whatever it carries, and commits nothing (RSH-08-007).

The only exceptions are the on-behalf assertions (PRM-06-003, PRM-06-004).
A CASE_MANAGER or Case Owner may move a vendor from `vf` to `Vf`, or a deployer from `d` to `D`, if the status changes nothing else.
A sender other than the record's participant, the CASE_MANAGER or the Case Owner is refused with no answer (HP-01-006).
A CASE_MANAGER or Case Owner whose on-behalf status asserts more than that gets a `Reject` naming why (CLP-05-001).

---

## Report something true of the case

Public awareness, exploit publication, and observed attacks are properties of the vulnerability rather than of any one participant.
You report your own view of them in your participant status.

Public Awareness (CP), Exploit Public (CX) and Attacks Observed (CA) all set `pxaState` in the case status that your participant status embeds.
Which one you are sending is determined by which letter in it changes case.

Send `Add(ParticipantStatus)` targeting your own status history, `<participant>/statuses`, with the new status inline as its `object`, and make the change to `pxaState` in its embedded case status.
Only the CASE_MANAGER sends `Add(CaseStatus)`, inside a case ledger entry, as its record of the case status it adopted (RSH-04-001).
A receiver refuses an `Add(CaseStatus)` from any other sender (RSH-04-005).

### Report that the vulnerability is public

Change `p` to `P` in `pxaState`.
That is Public Awareness (CP).

{% include-markdown "../../../reference/messages/_occasions/embeds/participant-public-awareness.md" %}

### Report that an exploit is public

Change `x` to `X`.
That is Exploit Public (CX).

{% include-markdown "../../../reference/messages/_occasions/embeds/participant-exploit-public.md" %}

### Report that attacks are happening

Change `a` to `A`.
That is Attacks Observed (CA).

{% include-markdown "../../../reference/messages/_occasions/embeds/participant-attacks-observed.md" %}

### Say why it is public

You can add a `publicStateBasis` to the embedded case status, with an entry for each thing you observed.
You can give more than one entry for a flag, for example one saying you posted it and one saying you saw it posted elsewhere, each with its link.
For `P` and `X`, set `madePublicBy` to say who made the information public: `SENDER` if you did, `PARTICIPANT` with the other participant's actor id in `participant`, `OUTSIDE` for someone outside the case, or `UNKNOWN`.
You can also set `madePublicHow` for `P` and `X` to say how it was made public: `DELIBERATE` if it was published on purpose, `UNINTENTIONAL` if it leaked or was published by mistake, or `UNKNOWN`.
It is separate from `madePublicBy`: you can say you made it public yourself, by mistake.
Leave `madePublicBy` and `madePublicHow` out of a basis for `A`, because attacks are observed, not published.
Each entry can add a `summary` and `evidence` links, each a `CaseReference`.
Each evidence reference states its resource's `visibility`: `public_not_disclosing` for most published evidence, and `public_disclosing` for a published proof of concept or write-up that would let an adversary reproduce the vul.
The Case Owner decides whether your evidence links become references of the case, and may delegate that choice to the CASE_MANAGER (CM-34-012).
The reference implementation delegates it, and its CASE_MANAGER adds each link the case does not hold yet (CM-34-013).
A flag you raise with no basis reads as made public by an unknown party, in a way not known, and your status is not refused for what your bases say (RSH-09-015, RSH-09-017, RSH-09-019, RSH-09-020).
Link evidence for each flag you raise, so the Case Owner can judge your claim (RSH-07-008).
Unless you are the Case Owner, a claim with no evidence, or with evidence that is not verified to support it, is declined: it stays on your record, but the case does not adopt it and its embargo stays in force (RSH-07-009).
The reference implementation counts evidence for `X` as evidence for `P` too, and does not yet check what your evidence says: it treats any evidence you link as verified (RSH-07-010).
The fields are listed in [Public-state basis](../../../reference/messages/cs.md#public-state-basis).

### What happens to your report

Your report is your view of the case status, not a change to it.
The CASE_MANAGER takes your participant status whole or refuses it whole (RSH-09-002).
If it cannot accept one value, it records nothing in the update.
Its refusal notice names every value it refused and why.

The CASE_MANAGER adds the status to your status history; the newest status there is your current one.
It chooses whether to adopt the reported `pxaState` for the case.
It adopts the Case Owner's own report without asking for approval (RSH-07-006).
The protocol's default is that it adopts any other participant's report only with the Case Owner's authorization (RSH-07-001).
The reference implementation does not yet send that request.
Its server is configured with the permissive policy instead, so it adopts a report that links its evidence without asking (RSH-07-010).
If it adopts the change, the CASE_MANAGER commits it as an `Add(CaseStatus)` entry to the case ledger.
That case status carries your bases, with `SENDER` written as `PARTICIPANT` and your actor id (RSH-09-018).
While an embargo is active or proposed, it then ends or abandons the embargo (RSH-03-001, RSH-03-007).
The protocol only recommends ending an embargo for observed attacks (VP-09-003); the reference implementation always does.
The Reporter + Vendor (`rv`) demo and the `status-updates` demo report public awareness this way.

---

## Post a note to the case

Use a note when the case needs narrative that no status field carries — a question, an answer, or a condition that needs human attention.
A note goes to the case participants, not to the public.

To post a note, send one `Add(Note)` to the CASE_MANAGER, targeting the case, with the note carried inline as its `object`.
Set the note's `context` to the case as well: the CASE_MANAGER refuses a note whose `context` names another case, or names none (HP-08-007).
Give each note a new id: an `Add(Note)` introduces a note, so the CASE_MANAGER refuses one whose note id it already holds, whatever the note says (HP-08-006).
Changing a posted note would be an `Update(Note)`, which this implementation does not handle yet.
A redelivery of the same `Add(Note)` changes nothing.

The CASE_MANAGER stores the note, attaches it to the case and commits an `add_note_to_case` entry to the case ledger.
The CASE_MANAGER accepts a note only from an active participant whose closure the case does not record (CM-23-018).
It refuses a note from any other sender, including a closed participant.
A refused note is not stored, attached, committed or sent on.

A participant's replica accepts a note only from the CASE_MANAGER.
`Add(Note)` is the one message that attaches a note (VAM-01-011).

{% include-markdown "../../../reference/messages/_occasions/embeds/add-note-to-case.md" %}

A received `Create` of a note is not a protocol message, and this implementation's inbox refuses it as an unrecognized activity (VAM-01-017).

This implementation does not support withdrawing a note.
The case ledger is append-only, and the protocol does not yet define what removing ledgered content means.
So every receiver refuses a `Remove(Note)`, the CASE_MANAGER included, and the note stays in the case (CM-30-003).

{% include-markdown "../../../reference/messages/_occasions/embeds/remove-note-from-case.md" %}

The formal message set does not name this activity.
It is in the General Inquiry (GI) umbrella, which is a placeholder, not a description.
See [Why `GI` expands](../../../topics/activity_vocabulary_design.md#why-gi-expands-and-why-the-expansion-has-no-end).

If the note is a fault report rather than ordinary case discussion, see [How to Report a Protocol Fault](error.md).

---

## Verify

| What you sent | What to confirm |
|---|---|
| `Add(ParticipantStatus)` | Your status history carries the new status, on every replica. |
| `Add(ParticipantStatus)` carrying a `pxaState` | Once the CASE_MANAGER adopts it, the case status carries the new `pxaState`, on every replica. |
| `Add(Note)` | The note appears on the case, on every replica. |

Each of these is committed by the CASE_MANAGER and fanned out, so checking your own store alone does not confirm the update landed.

---

## See it end to end

!!! example "Try it: `vultron-demo status-updates`"

    {% include-markdown "./_demo_status_updates.md" %}

    Or with Docker Compose:

    ```bash
    DEMO=status-updates docker compose -f docker/docker-compose.yml run --rm demo
    ```

    The scenario adds a note, then reports public awareness in a participant status and checks that the case status adopted it.

---

## Further reading

- [Case State (CS) Messages](../../../reference/messages/cs.md) — the wire format and a rendered example for each status activity, and which dimensions are participant-scoped
- [General Inquiry (GI) Messages](../../../reference/messages/general.md) — the wire format for the note lifecycle
- [Vultron AS Objects](../../../reference/activitypub/objects.md) — the ActivityStreams (AS) `CaseStatus`, `ParticipantStatus`, and `CaseParticipant` objects these activities carry
- [Activity Vocabulary Design](../../../topics/activity_vocabulary_design.md) — why the `Create` and `Add` split exists, and when an implementation may send only the `Add`
