<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

!!! info "Offer product update"

    Offers the act itself: an `Update` carrying the product's id, its name and only the other fields it changes, with the case as the `Offer`'s target. An admitted update replaces each single-valued field it supplies and keeps each held entry of an identification helper list.

    - **When…** a Participant proposes a change to a product a vendor's participant record holds, such as a new package URL
    - **Send:** `Offer(Update(Product))[target=VulnerabilityCase]`
    - **Send to:** the CASE_MANAGER
    - **Sent by:** an active participant
    - **Reference:** [Offer product update](../../case_management.md#offer-product-update)

    ??? example "Example activity"

        ```python exec="true" idprefix=""
        from vultron.wire.as2.vocab.examples.vocab_examples import render_example

        print(render_example("offer_product_update"))
        ```
