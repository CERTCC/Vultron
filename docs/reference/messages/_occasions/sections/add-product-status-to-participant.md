<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

## Add product status to participant { #add-product-status-to-participant }

Carries the author's product status in full, in CSAF's product status lists, remediations and flags, with the vendor's participant record as its target and the case as its context. The CASE_MANAGER admits it whole or refuses it whole; every author's statuses stay side by side.

=== "Details"

    - **When…** a participant states the status of a vendor's product for one of the case's vulnerability items
    - **Send:** `Add(ProductStatus)[target=CaseParticipant]`
    - **Send to:** the CASE_MANAGER
    - **Sent by:** the CASE_MANAGER or the Case Owner or an active participant (usually: vendor, coordinator)
    - **Mapping status:** [none](../../index.md#mapping-status)

=== "Example activity"

    ```python exec="true" idprefix=""
    from vultron.wire.as2.vocab.examples.vocab_examples import render_example

    print(render_example("add_product_status_to_participant"))
    ```
