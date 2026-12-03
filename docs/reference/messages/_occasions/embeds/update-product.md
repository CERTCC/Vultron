<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

!!! info "Update product"

    Carries the revised product in full, with the case as its context. It follows the update offer's entry and its `Accept`.

    - **When…** the CASE_MANAGER admits a participant's update of a product a vendor's participant record holds
    - **Send:** `Update(Product)`
    - **Send to:** a participant
    - **Sent by:** internal to the CASE_MANAGER
    - **Reference:** [Update product](../../case_management.md#update-product)

    ??? example "Example activity"

        ```python exec="true" idprefix=""
        from vultron.wire.as2.vocab.examples.vocab_examples import render_example

        print(render_example("update_product"))
        ```
