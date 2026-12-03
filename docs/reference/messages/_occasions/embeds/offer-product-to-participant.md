<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

!!! info "Offer product to participant"

    Offers the act itself: an `Add` carrying the new product in full, a CSAF full product name, with the vendor's participant record as the `Add`'s target and the case as the `Offer`'s target.

    - **When…** a Participant proposes a new product for a vendor in a case, such as an affected product version
    - **Send:** `Offer(Add(Product)[target=CaseParticipant])[target=VulnerabilityCase]`
    - **Send to:** the CASE_MANAGER
    - **Sent by:** an active participant
    - **Reference:** [Offer product to participant](../../case_management.md#offer-product-to-participant)

    ??? example "Example activity"

        ```python exec="true" idprefix=""
        from vultron.wire.as2.vocab.examples.vocab_examples import render_example

        print(render_example("offer_product_to_participant"))
        ```
