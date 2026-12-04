<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

## Offer product to participant { #offer-product-to-participant }

Offers the act itself: an `Add` carrying the new product in full, a CSAF full product name, with the vendor's participant record as the `Add`'s target and the case as the `Offer`'s target.

=== "Details"

    - **When…** a Participant proposes a new product for a vendor in a case, such as an affected product version
    - **Send:** `Offer(Add(Product)[target=CaseParticipant])[target=VulnerabilityCase]`
    - **Send to:** the CASE_MANAGER
    - **Sent by:** an active participant
    - **Mapping status:** [none](../../index.md#mapping-status)

    The CASE_MANAGER records the offer and decides it: it answers with an `Accept` when it admits the offer and a `Reject` when it declines it. An offer from a sender that is not an active participant is refused: an inert or removed participant is told why, and anyone else gets no answer. A product offered for a record that is not a vendor's, or a combined product that names a product the case does not hold, is declined.

=== "Example activity"

    ```python exec="true" idprefix=""
    from vultron.wire.as2.vocab.examples.vocab_examples import render_example

    print(render_example("offer_product_to_participant"))
    ```
