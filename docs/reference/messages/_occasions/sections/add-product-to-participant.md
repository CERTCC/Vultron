<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

## Add product to participant { #add-product-to-participant }

Carries the product in full, with the vendor's participant record as its target and the case as its context. It follows the product offer's entry and its `Accept`.

=== "Details"

    - **When…** the CASE_MANAGER admits a participant's offer of a new product for a vendor
    - **Send:** `Add(Product)[target=CaseParticipant]`
    - **Send to:** a participant
    - **Sent by:** internal to the CASE_MANAGER
    - **Mapping status:** [none](../../index.md#mapping-status)

    Each participant learns of it from the case ledger, so it is addressed to nobody.

=== "Example activity"

    ```python exec="true" idprefix=""
    from vultron.wire.as2.vocab.examples.vocab_examples import render_example

    print(render_example("add_product_to_participant"))
    ```
