<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

!!! info "Accept product update offer"

    Admits the update, with `inReplyTo` naming the offer. The revised product reaches the case as the CASE_MANAGER's own `Update` entry, carrying the product in full, after the offer's entry.

    - **When…** the CASE_MANAGER admits a participant's product update
    - **Send:** `Accept(Offer(Update(Product))[target=VulnerabilityCase])`
    - **Send to:** a participant
    - **Sent by:** the CASE_MANAGER
    - **Reference:** [Accept product update offer](../../case_management.md#accept-product-update-offer)

    ??? example "Example activity"

        ```python exec="true" idprefix=""
        from vultron.wire.as2.vocab.examples.vocab_examples import render_example

        print(render_example("accept_product_update_offer"))
        ```
