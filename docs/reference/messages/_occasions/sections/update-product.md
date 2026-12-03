<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

## Update product { #update-product }

Carries the revised product in full, with the case as its context. It follows the update offer's entry and its `Accept`.

=== "Details"

    - **When…** the CASE_MANAGER admits a participant's update of a product a vendor's participant record holds
    - **Send:** `Update(Product)`
    - **Send to:** a participant
    - **Sent by:** internal to the CASE_MANAGER
    - **Mapping status:** [none](../../index.md#mapping-status)

    Each participant learns of it from the case ledger, so it is addressed to nobody.

=== "Example activity"

    ```python exec="true" idprefix=""
    from vultron.wire.as2.vocab.examples.vocab_examples import render_example

    print(render_example("update_product"))
    ```
