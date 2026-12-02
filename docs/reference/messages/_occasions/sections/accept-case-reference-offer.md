<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

## Accept case reference offer { #accept-case-reference-offer }

Admits the offer, with `inReplyTo` naming it. The reference joins the case as the CASE_MANAGER's own `Add` entry, after the offer's entry.

=== "Details"

    - **When…** the CASE_MANAGER admits a participant's case reference offer
    - **Send:** `Accept(Offer(Add(CaseReference)[target=VulnerabilityCase]))`
    - **Send to:** a participant
    - **Sent by:** the CASE_MANAGER
    - **Mapping status:** [none](../../index.md#mapping-status)

=== "Example activity"

    ```python exec="true" idprefix=""
    from vultron.wire.as2.vocab.examples.vocab_examples import render_example

    print(render_example("accept_case_reference_offer"))
    ```
