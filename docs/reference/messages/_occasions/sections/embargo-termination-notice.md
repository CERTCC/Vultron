<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

## Tell a participant the embargo has ended { #embargo-termination-notice }

Tells one participant that the embargo has ended, with immediate effect. It carries the termination the CASE_MANAGER recorded, whose `causedBy` names the act that ended the embargo, and names that act in `inReplyTo`.

=== "Details"

    - **When…** the CASE_MANAGER tells a signatory the ledger no longer reaches that the active embargo has ended
    - **Send:** `Update(EmbargoEvent{status: TERMINATED})[context=VulnerabilityCase]`
    - **Send to:** a participant
    - **Sent by:** the CASE_MANAGER
    - **Seen in:** [How to Revise or Terminate an Embargo](../../../../howto/activitypub/activities/manage_embargo.md)
    - **Mapping status:** [direct](../../index.md#mapping-status)

    The wire form is the Embargo Termination (ET) a Case Owner sends; only its sender and addressee differ. The CASE_MANAGER's own end at the end time or on a threat signal has the same form, sent to every other participant.

=== "Example activity"

    ```python exec="true" idprefix=""
    from vultron.wire.as2.vocab.examples.vocab_examples import render_example

    print(render_example("notify_embargo_termination"))
    ```
