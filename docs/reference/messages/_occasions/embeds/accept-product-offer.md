<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

!!! info "Accept product offer"

    Admits the offer, with `inReplyTo` naming it. The product joins the vendor's participant record as the CASE_MANAGER's own `Add` entry, after the offer's entry.

    - **When…** the CASE_MANAGER admits a participant's product offer
    - **Send:** `Accept(Offer(Add(Product)[target=CaseParticipant])[target=VulnerabilityCase])`
    - **Send to:** a participant
    - **Sent by:** the CASE_MANAGER
    - **Reference:** [Accept product offer](../../case_management.md#accept-product-offer)

    ??? example "Example activity"

        ```python exec="true" idprefix=""
        from vultron.wire.as2.vocab.examples.vocab_examples import render_example

        print(render_example("accept_product_offer"))
        ```
