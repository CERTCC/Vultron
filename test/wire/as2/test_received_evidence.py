#!/usr/bin/env python

#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
"""The received evidence is the body as it arrived, sealed at parse (VM-08-002).

``parse_activity`` serializes the body before anything expands or validates it
and seals that text onto the parsed activity.  These tests pin the three ways the
evidence could stop being what arrived: taken too late (after the parser's own
expansion rewrote the body), reachable through the parsed object graph, or
reachable through the caller's ``dict`` (ISSUE-3584).
"""

import copy
import math
from collections.abc import Callable
from typing import Any

import pytest

from test.support.objects import authored_at, make
from vultron.core.models.base import CoreObject
from vultron.errors import VultronWiringError
from vultron.wire.as2 import parser
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_TransitiveActivity,
)

ACTOR = "https://example.org/actors/finder"
REPORT_ID = "https://example.org/reports/r1"


def _offer_report() -> dict[str, Any]:
    return {
        "@context": "https://www.w3.org/ns/activitystreams",
        "type": "Offer",
        "id": "https://example.org/activities/offer-1",
        "actor": ACTOR,
        "published": "2026-01-02T03:04:05+00:00",
        "object": {
            "type": "VulnerabilityReport",
            "published": "2026-01-01T00:00:00+00:00",
            "id": REPORT_ID,
            "name": "r",
            "content": "the sender's words",
            "attributedTo": ACTOR,
        },
        "to": ["https://example.org/actors/vendor"],
    }


@pytest.mark.spec("VM-08-002")
def test_evidence_is_taken_before_the_parser_expands_the_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Expansion that rewrites the body in place cannot reach the evidence.

    ``_expand_inline_object`` is the parser's first step after the evidence is
    taken; a version of it that mutates its input stands in for any later
    rewrite, and the evidence must still be the body as it arrived.
    """
    body = _offer_report()
    received = copy.deepcopy(body)
    expand = parser._expand_inline_object

    def rewriting_expand(data: dict[str, Any]) -> dict[str, Any]:
        data["object"]["content"] = "rewritten by expansion"
        return expand(data)

    monkeypatch.setattr(parser, "_expand_inline_object", rewriting_expand)

    activity = parse_activity(body)
    assert isinstance(activity, as_TransitiveActivity)
    assert isinstance(activity.object_, CoreObject)

    assert activity.object_.content == "rewritten by expansion"
    assert activity.received_evidence == received


@pytest.mark.spec("VM-08-005")
def test_mutating_the_parsed_nested_object_leaves_the_evidence() -> None:
    """The nested core object is mutable by design; the evidence is not."""
    body = _offer_report()
    activity = parse_activity(body)
    assert isinstance(activity, as_TransitiveActivity)
    report = activity.object_
    assert isinstance(report, CoreObject)

    report.content = "edited after parse"

    assert activity.received_evidence == body


@pytest.mark.spec("VM-08-005")
def test_mutating_the_callers_body_after_parse_leaves_the_evidence() -> None:
    """The evidence is a copy, not a view of the ``dict`` the caller passed."""
    body = _offer_report()
    received = copy.deepcopy(body)
    activity = parse_activity(body)

    body["object"]["content"] = "edited by the caller"
    body["actor"] = "https://example.org/actors/impostor"

    assert activity.received_evidence == received


@pytest.mark.spec("VM-08-002")
def test_each_read_of_the_evidence_is_a_fresh_copy() -> None:
    """What one reader does to its copy is invisible to the next reader."""
    activity = parse_activity(_offer_report())

    first = activity.received_evidence
    assert first is not None
    first["object"]["content"] = "edited by a reader"

    assert activity.received_evidence == _offer_report()


@pytest.mark.spec("VM-08-002")
def test_evidence_is_sealed_once() -> None:
    """Resealing the same text is a no-op; different text is refused."""
    activity = parse_activity(_offer_report())
    sealed = activity.received_evidence_json
    assert sealed is not None

    activity.seal_received_evidence(sealed)
    with pytest.raises(ValueError, match="sealed once"):
        activity.seal_received_evidence('{"type": "Offer"}')

    assert activity.received_evidence_json == sealed


@pytest.mark.spec("VM-08-002")
@pytest.mark.parametrize("value", [math.nan, math.inf, object()])
def test_body_that_is_not_json_is_refused(value: object) -> None:
    """A body holding a non-JSON value did not arrive as JSON; refuse it."""
    body = _offer_report()
    body["summary"] = value

    with pytest.raises(VultronParseValidationError, match="not JSON"):
        parse_activity(body)


@pytest.mark.spec("VM-08-002")
@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(lambda b: b.__setitem__(5, "x"), id="non-string-key"),
        pytest.param(
            lambda b: b.__setitem__("to", tuple(b["to"])), id="tuple-value"
        ),
    ],
)
def test_body_that_json_would_rewrite_is_refused(
    mutate: Callable[[dict[str, Any]], object],
) -> None:
    """A value ``json.dumps`` rewrites would seal a body that never arrived."""
    body = _offer_report()
    mutate(body)

    with pytest.raises(VultronParseValidationError, match="round trip"):
        parse_activity(body)


@pytest.mark.spec("VM-08-002")
def test_sealed_evidence_takes_part_in_equality() -> None:
    """Pydantic compares private attributes, so evidence is part of ``==``.

    A parsed activity therefore differs from an otherwise identical copy that
    carries no evidence, such as one rebuilt from storage.  Two parses of the
    same body still compare equal.
    """
    activity = parse_activity(_offer_report())
    unsealed = activity.model_copy()
    unsealed._received_evidence = None

    assert activity == parse_activity(_offer_report())
    assert activity != unsealed


@pytest.mark.spec("VM-08-002")
def test_an_activity_built_in_process_carries_no_evidence() -> None:
    """Only a received activity has received evidence."""
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Offer,
    )

    activity = make(as_Offer, actor=ACTOR, object_=REPORT_ID)

    assert activity.received_evidence is None
    assert activity.received_evidence_json is None


@pytest.mark.spec("VM-08-002")
def test_the_extracted_event_carries_the_evidence_text_unchanged() -> None:
    """The event core dispatches on carries the sealed text, not a rendering."""
    from vultron.semantic_registry import extract_event

    activity = parse_activity(_offer_report())

    event = extract_event(activity)

    assert event.received_evidence == activity.received_evidence_json
    assert event.received_body() == _offer_report()


@pytest.mark.spec("VM-08-002")
def test_an_event_from_an_activity_without_evidence_carries_none() -> None:
    """No evidence is invented for an activity that was not received."""
    from vultron.semantic_registry import extract_event
    from vultron.wire.as2.factories import rm_submit_report_activity
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    activity = rm_submit_report_activity(
        make(as_VulnerabilityReport, id_=REPORT_ID, name="r", content="c"),
        to="https://example.org/actors/vendor",
        actor=ACTOR,
        at=authored_at(),
    )

    event = extract_event(activity)

    assert event.received_evidence is None
    with pytest.raises(VultronWiringError, match="no received evidence"):
        event.received_body()


@pytest.mark.spec("VM-08-002")
@pytest.mark.parametrize("evidence", ["not json", "[1, 2]", '"text"'])
def test_an_event_refuses_evidence_that_is_not_a_json_object(
    evidence: str,
) -> None:
    """Received evidence is the text of a body, which is always an object."""
    from pydantic import ValidationError

    from vultron.core.models.events.base import MessageSemantics, VultronEvent

    with pytest.raises(ValidationError, match="received_evidence"):
        VultronEvent(
            semantic_type=MessageSemantics.UNKNOWN,
            activity_id="https://example.org/activities/a1",
            actor_id=ACTOR,
            received_evidence=evidence,
        )


@pytest.mark.spec("DL-06-004")
def test_an_inlined_copy_dumps_as_the_received_body_on_the_as2_path() -> None:
    """``inlined_as_received`` makes the copy's AS2 form the sealed body,
    keys the vocabulary does not name included; its storage dump, and the
    original's AS2 dump, are unchanged (ADR-0149)."""
    body = {**_offer_report(), "x-peerExtension": {"kept": True}}
    parsed = parse_activity(copy.deepcopy(body))

    inlined = parsed.inlined_as_received()

    assert inlined.model_dump(by_alias=True, mode="json") == body
    assert "x-peerExtension" not in parsed.model_dump(by_alias=True)
    assert inlined.model_dump(mode="json") == parsed.model_dump(mode="json")


def test_an_activity_with_no_evidence_cannot_be_inlined_as_received() -> None:
    """An activity this process built has no received body to embed."""
    built = parse_activity(_offer_report()).model_copy()
    unsealed = type(built).model_validate(built.model_dump(by_alias=True))

    with pytest.raises(ValueError, match="no received evidence"):
        unsealed.inlined_as_received()


@pytest.mark.spec("VM-08-002", "VM-08-010")
def test_an_unsealed_copy_carries_no_evidence_proofs_or_inline_flag() -> None:
    """The copy routing resolves references on starts with nothing sealed,
    and the activity it was copied from keeps all of it (ADR-0224)."""
    from vultron.core.models.verified_proof import VerifiedProof

    proof = VerifiedProof(
        author_id=ACTOR,
        verification_method=f"{ACTOR}#key-1",
        public_key_multibase="z6MkexampleKey",
    )
    parsed = parse_activity(_offer_report())
    parsed.seal_verified_proofs((proof,))
    inlined: Any = parsed.inlined_as_received()

    copy_: Any = inlined.unsealed_copy()

    assert copy_.received_evidence_json is None
    assert copy_.verified_proofs == ()
    assert copy_.model_dump(by_alias=True, mode="json") != (
        inlined.model_dump(by_alias=True, mode="json")
    ), "no longer dumps as the received body"
    assert copy_.object_ is not inlined.object_
    assert inlined.received_evidence_json == parsed.received_evidence_json
    assert inlined.verified_proofs == (proof,)
