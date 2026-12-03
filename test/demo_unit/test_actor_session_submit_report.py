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

"""``ActorSession.submit_report`` sends each optional key only when given.

The trigger body model ignores unknown keys (TRIG-03-002), so the one way a
proposal is silently lost is a body that spells the key differently or sends it
when nothing was proposed.  The kwargs ratchet pins the spelling; this pins
the presence rule for the Reporter's terms (#3971), the attached CSAF document,
the report summary and the report name (#6198), and the wire form of the
instant.
"""

from typing import Any

import pytest

from test.support.future_dates import FAR_FUTURE
from test.support.objects import make
from vultron.demo.actor_session import ActorSession, binding as session_module
from vultron.demo.utils import DataLayerClient
from vultron.wire.as2.vocab.base.objects.actors import as_Actor

_NODE = "http://vendor:7999/api/v2"
_REPORTER = make(
    as_Actor, id_=f"{_NODE}/actors/finndervul", name="Finn der Vul"
)


@pytest.fixture
def posted(monkeypatch: pytest.MonkeyPatch) -> dict[Any, Any]:
    """Capture the body ``ActorSession`` hands to the trigger transport."""
    captured: dict = {}

    def fake_post_to_trigger(
        *,
        client: DataLayerClient,
        actor_id: str,
        behavior: str,
        body: dict[str, Any],
        path_prefix: str,
    ) -> dict[str, dict[str, str]]:
        captured.update(behavior=behavior, body=body)
        return {"offer": {"type": "Offer"}}

    monkeypatch.setattr(
        session_module, "post_to_trigger", fake_post_to_trigger
    )
    return captured


def _session() -> ActorSession:
    return ActorSession(
        client=DataLayerClient(base_url=_NODE), actor=_REPORTER
    ).quiet()


def test_no_terms_sends_no_proposed_end_key(posted: dict[Any, Any]) -> None:
    _session().submit_report(
        report_name="n", report_content="c", recipient_id=f"{_NODE}/actors/v"
    )

    assert posted["behavior"] == "submit-report"
    assert "proposed_embargo_end_time" not in posted["body"]
    assert "csaf_document" not in posted["body"]
    assert "report_summary" not in posted["body"]


def test_terms_are_sent_as_an_iso_instant(posted: dict[Any, Any]) -> None:
    end = FAR_FUTURE  # far-future; tests ISO-format round-trip, not a specific value

    _session().submit_report(
        report_name="n",
        report_content="c",
        recipient_id=f"{_NODE}/actors/v",
        proposed_embargo_end_time=end,
    )

    assert posted["body"]["proposed_embargo_end_time"] == end.isoformat()
    assert posted["body"]["proposed_embargo_end_time"].endswith("+00:00")


@pytest.mark.spec("DEMOMA-26-011")
def test_csaf_document_and_summary_are_passed_through(
    posted: dict[Any, Any],
) -> None:
    """AC-2: csaf_document and report_summary, when supplied, reach the body."""
    csaf_doc = {"document": {"title": "Test"}}

    _session().submit_report(
        report_name="n",
        report_content="c",
        recipient_id=f"{_NODE}/actors/v",
        csaf_document=csaf_doc,
        report_summary="Brief summary",
    )

    assert posted["body"]["csaf_document"] is csaf_doc
    assert posted["body"]["report_summary"] == "Brief summary"


@pytest.mark.spec("DEMOMA-26-011")
def test_csaf_document_without_report_name(posted: dict[Any, Any]) -> None:
    """AC-4: A report with csaf_document and no report_name omits that key."""
    csaf_doc = {"document": {"title": "CSAF Report"}}

    _session().submit_report(
        report_content="c",
        recipient_id=f"{_NODE}/actors/v",
        csaf_document=csaf_doc,
    )

    assert posted["body"]["csaf_document"] is csaf_doc
    assert "report_name" not in posted["body"]
