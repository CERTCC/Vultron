<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

!!! info "Embargo Termination (ET)"

    Ends the embargo with immediate effect, with the cause the Case Owner names. The CASE_MANAGER admits it as the ledger entry, or refuses it with a refusal notice.

    - **When…** the Case Owner ends the active embargo early
    - **Send:** `Update(EmbargoEvent{status: TERMINATED})[context=VulnerabilityCase]`
    - **Send to:** the CASE_MANAGER
    - **Sent by:** the CASE_MANAGER or the Case Owner
    - **Reference:** [Embargo Termination (ET)](../../em.md#embargo-termination)

    ??? example "Example activity"

        ```python exec="true" idprefix=""
        from vultron.wire.as2.vocab.examples.vocab_examples import render_example

        print(render_example("terminate_embargo"))
        ```
