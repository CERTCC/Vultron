<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

## Offer product update { #offer-product-update }

Offers the act itself: an `Update` carrying the product's id, its name and only the other fields it changes, with the case as the `Offer`'s target. An admitted update replaces each single-valued field it supplies and keeps each held entry of an identification helper list.

=== "Details"

    - **When…** a Participant proposes a change to a product a vendor's participant record holds, such as a new package URL
    - **Send:** `Offer(Update(Product))[target=VulnerabilityCase]`
    - **Send to:** the CASE_MANAGER
    - **Sent by:** an active participant
    - **Mapping status:** [none](../../index.md#mapping-status)

    The CASE_MANAGER records the offer and decides it: it answers with an `Accept` when it admits the offer and a `Reject` when it declines it. An offer from a sender that is not an active participant is refused: an inert or removed participant is told why, and anyone else gets no answer. An update of a product the case does not hold is declined.

=== "Example activity"

    ```python exec="true" idprefix=""
    from vultron.wire.as2.vocab.examples.vocab_examples import render_example

    print(render_example("offer_product_update"))
    ```
