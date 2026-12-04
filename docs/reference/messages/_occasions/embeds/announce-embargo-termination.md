<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

!!! info "Announce embargo termination"

    Tells every active participant, and every signatory the ledger no longer reaches, that the embargo has ended. It carries the ledgered Update inline and names it in `inReplyTo`. It proposes nothing.

    - **When…** the CASE_MANAGER has committed the Update that ended the active embargo
    - **Send:** `Announce(Update(EmbargoEvent{status: TERMINATED})[context=VulnerabilityCase])[context=VulnerabilityCase]`
    - **Send to:** a participant
    - **Sent by:** the CASE_MANAGER
    - **Reference:** [Announce embargo termination](../../em.md#announce-embargo-termination)

    ??? example "Example activity"

        ```python exec="true" idprefix=""
        from vultron.wire.as2.vocab.examples.vocab_examples import render_example

        print(render_example("announce_embargo_termination"))
        ```
