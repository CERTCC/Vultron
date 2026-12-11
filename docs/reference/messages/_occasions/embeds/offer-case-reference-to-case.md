<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

!!! info "Offer case reference to case"

    Offers the act itself: an `Add` carrying the reference object, with its id, its `url` Link, its resource's `visibility` and, in `attributedTo`, the actor that published the resource, and the case as the `Add`'s target.

    - **When…** a Participant proposes a new case reference
    - **Send:** `Offer(Add(CaseReference)[target=VulnerabilityCase])`
    - **Send to:** the CASE_MANAGER
    - **Sent by:** an active participant
    - **Reference:** [Offer case reference to case](../../case_management.md#offer-case-reference-to-case)

    ??? example "Example activity"

        ```python exec="true" idprefix=""
        from vultron.wire.as2.vocab.examples.vocab_examples import render_example

        print(render_example("offer_case_reference_to_case"))
        ```
