<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

## Public awareness in a participant status { #participant-public-awareness }

Announces, in the sender's own participant status, evidence that the vulnerability is known to the public.

=== "Details"

    - **When…** a Participant learns that the public knows of the vulnerability
    - **Send:** `Add(ParticipantStatus)[target=OrderedCollection, context=VulnerabilityCase]`
    - **Send to:** the CASE_MANAGER
    - **Sent by:** the CASE_MANAGER or the Case Owner or the participant status's author
    - **Distinguished by:** `caseStatus.pxaState` = `Pxa`
    - **Seen in:** [How to Post a Status Update or a Case Note](../../../../howto/activitypub/activities/status_updates.md)
    - **Formal definition:** [Public Awareness (CP)](../../../formal_protocol/messages.md#cs-message-types)
    - **Mapping status:** [collapse](../../index.md#mapping-status)

    A participant status is a snapshot of every dimension the sender holds, so it can also carry an unchanged `vfState` or `dState`; the dimension that changed makes the occasion. The report is the sender's view of the case status, not a change to it. The CASE_MANAGER adds the status to the sender's status history `<participant>/statuses` (ADR-0204) and chooses whether to adopt the reported `pxaState` for the case, by default only with the Case Owner's authorization. Only an adopted value changes the case status, and while an embargo is active or proposed, it ends or abandons the embargo. The embedded case status may state a `publicStateBasis`, the sender's observations of why P, X or A holds, several for one flag if it has them: for P and X, who made it public (`madePublicBy`: `SENDER`, `PARTICIPANT` with its `participant` id, `OUTSIDE` or `UNKNOWN`) and how (`madePublicHow`: `DELIBERATE`, `UNINTENTIONAL` or `UNKNOWN`), and for each a `summary` and `evidence` as case references. Each is recorded as received, and a raised flag with no basis reads as made public by an unknown party, in a way not known (SDO-03-011, SDO-03-014, SDO-03-016, RSH-09-015, RSH-09-019). A sender other than the Case Owner should link evidence for each flag it raises: the Case Owner declines to adopt a claim with none, or whose evidence is not verified to support it (RSH-07-008 to RSH-07-010).

=== "Example activity"

    ```python exec="true" idprefix=""
    from vultron.wire.as2.vocab.examples.vocab_examples import render_example

    print(render_example("add_public_awareness_to_participant"))
    ```
