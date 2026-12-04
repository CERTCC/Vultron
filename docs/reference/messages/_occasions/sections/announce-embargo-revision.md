<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

## Announce shorter embargo { #announce-embargo-revision }

Tells each signatory the ledger no longer reaches that a shorter revision now binds it. It carries the ledgered Update that activated the revision inline and names it in `inReplyTo`. It proposes nothing.

=== "Details"

    - **When…** a revision that ends no later than the embargo it replaced has gone into force
    - **Send:** `Announce(Update(EmbargoEvent{status: ACTIVE})[context=VulnerabilityCase])[context=VulnerabilityCase]`
    - **Send to:** a participant
    - **Sent by:** the CASE_MANAGER
    - **Seen in:** [How to Revise or Terminate an Embargo](../../../../howto/activitypub/activities/manage_embargo.md)
    - **Mapping status:** [none](../../index.md#mapping-status)

=== "Example activity"

    ```python exec="true" idprefix=""
    from vultron.wire.as2.vocab.examples.vocab_examples import render_example

    print(render_example("announce_embargo_revision"))
    ```
