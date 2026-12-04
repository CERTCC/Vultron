<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

## Announce embargo termination { #announce-embargo-termination }

Tells every active participant, and every signatory the ledger no longer reaches, that the embargo has ended. It carries the ledgered Update inline and names it in `inReplyTo`. It proposes nothing.

=== "Details"

    - **When…** the CASE_MANAGER has committed the Update that ended the active embargo
    - **Send:** `Announce(Update(EmbargoEvent{status: TERMINATED})[context=VulnerabilityCase])[context=VulnerabilityCase]`
    - **Send to:** a participant
    - **Sent by:** the CASE_MANAGER
    - **Seen in:** [How to Revise or Terminate an Embargo](../../../../howto/activitypub/activities/manage_embargo.md)
    - **Mapping status:** [none](../../index.md#mapping-status)

    It is sent on every termination, the end time included. A participant whose ledger stream is paused, because it was removed or has closed the case, applies the end from it; any other participant takes the end from the ledger entry.

=== "Example activity"

    ```python exec="true" idprefix=""
    from vultron.wire.as2.vocab.examples.vocab_examples import render_example

    print(render_example("announce_embargo_termination"))
    ```
