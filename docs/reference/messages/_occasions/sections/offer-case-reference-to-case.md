<!-- Generated from SEMANTIC_REGISTRY — do not edit; edit the occasions and run `uv run msm-occasions --write` -->

## Offer case reference to case { #offer-case-reference-to-case }

Offers the act itself: an `Add` carrying the reference object, with its id, its `url` Link and its resource's `visibility`, and the case as the `Add`'s target.

=== "Details"

    - **When…** a Participant proposes a new case reference
    - **Send:** `Offer(Add(CaseReference)[target=VulnerabilityCase])`
    - **Send to:** the CASE_MANAGER
    - **Sent by:** an active participant
    - **Mapping status:** [none](../../index.md#mapping-status)

    The CASE_MANAGER records the offer and decides it: it answers with an `Accept` when it admits the offer and a `Reject` when it declines it. An offer from a sender that is not an active participant is refused: an inert or removed participant is told why, and anyone else gets no answer. An admitted reference keeps its visibility as offered. Its Link may name a Note of the case. An ambiguous reference (a `public_not_disclosing` one tagged `exploit`), or one that implies public awareness or a public exploit its sender's own status does not report, is refused whole, with a refusal notice naming what to state or each missing state, and an admitted one changes no case state.

=== "Example activity"

    ```python exec="true" idprefix=""
    from vultron.wire.as2.vocab.examples.vocab_examples import render_example

    print(render_example("offer_case_reference_to_case"))
    ```
