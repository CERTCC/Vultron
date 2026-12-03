<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

!!! info "Tell a participant the embargo has ended"

    Tells one participant that the embargo has ended, with immediate effect. It carries the termination the CASE_MANAGER recorded, whose `causedBy` names the act that ended the embargo, and names that act in `inReplyTo`.

    - **When…** the CASE_MANAGER tells a signatory the ledger no longer reaches that the active embargo has ended
    - **Send:** `Update(EmbargoEvent{status: TERMINATED})[context=VulnerabilityCase]`
    - **Send to:** a participant
    - **Sent by:** the CASE_MANAGER
    - **Reference:** [Tell a participant the embargo has ended](../../em.md#embargo-termination-notice)

    ??? example "Example activity"

        ```python exec="true" idprefix=""
        from vultron.wire.as2.vocab.examples.vocab_examples import render_example

        print(render_example("notify_embargo_termination"))
        ```
