<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

!!! info "Reject product update offer"

    Declines the update, with `inReplyTo` naming the offer and the reason in `summary`. The product is not changed.

    - **When…** the CASE_MANAGER declines a participant's product update
    - **Send:** `Reject(Offer(Update(Product))[target=VulnerabilityCase])`
    - **Send to:** a participant
    - **Sent by:** the CASE_MANAGER
    - **Reference:** [Reject product update offer](../../case_management.md#reject-product-update-offer)

    ??? example "Example activity"

        ```python exec="true" idprefix=""
        from vultron.wire.as2.vocab.examples.vocab_examples import render_example

        print(render_example("reject_product_update_offer"))
        ```
