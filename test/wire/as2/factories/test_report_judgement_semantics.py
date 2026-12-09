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
"""The factory-built RV and RI read back as VALIDATE_REPORT and INVALIDATE_REPORT.

``test_report_factories.py`` checks the factories build ``Accept(Offer)`` and
``TentativeReject(Offer)``.  These tests check the receiver's reading of
them (VAM-02-004, VAM-02-005): each built activity, and the same activity
delivered and parsed as its receiver parses it, matches its own pattern and
no other registered one, and extracts to an event of its semantics.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Any

import pytest

from test.support.objects import authored_at, make
from test.support.received import delivered_body
from vultron.core.models.events import MessageSemantics
from vultron.semantic_registry import (
    SEMANTIC_REGISTRY,
    extract_event,
    find_matching_semantics,
)
from vultron.wire.as2.factories import (
    rm_invalidate_report_activity,
    rm_submit_report_activity,
    rm_validate_report_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer
from vultron.wire.as2.vocab.base.objects.actors import as_Person
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_FINDER = "https://example.org/actors/finder"
_VENDOR = "https://example.org/actors/vendor"

_JUDGEMENTS = [
    pytest.param(
        rm_validate_report_activity,
        MessageSemantics.VALIDATE_REPORT,
        id="RV",
        marks=pytest.mark.spec("VAM-02-004"),
    ),
    pytest.param(
        rm_invalidate_report_activity,
        MessageSemantics.INVALIDATE_REPORT,
        id="RI",
        marks=pytest.mark.spec("VAM-02-005"),
    ),
]

Judgement = Callable[..., as_Activity]


@pytest.fixture
def offer() -> as_Offer:
    """The finder's ``Offer(VulnerabilityReport)`` to the vendor."""
    return rm_submit_report_activity(
        report=make(as_VulnerabilityReport, name="CVE-2026-7096"),
        to=_VENDOR,
        actor=make(as_Person, id_=_FINDER, name="Finder"),
        at=authored_at(),
    )


def _judge(factory: Judgement, offer: as_Offer, at: datetime) -> as_Activity:
    return factory(offer=offer, actor=_VENDOR, to=[_FINDER], at=at)


def _matching(activity: as_Activity) -> list[MessageSemantics]:
    """Every registered semantics whose pattern *activity* matches."""
    return [
        entry.semantics
        for entry in SEMANTIC_REGISTRY
        if entry.pattern is not None and entry.pattern.match(activity)
    ]


def _as_received(activity: as_Activity) -> as_Activity:
    """*activity* as its receiver parses the delivered body."""
    body: dict[str, Any] = delivered_body(activity)
    return parse_activity(body)


@pytest.mark.parametrize(("factory", "semantics"), _JUDGEMENTS)
def test_the_built_judgement_matches_its_pattern_alone(
    offer: as_Offer, factory: Judgement, semantics: MessageSemantics
) -> None:
    built = _judge(factory, offer, authored_at())

    assert _matching(built) == [semantics]
    assert find_matching_semantics(built) is semantics


@pytest.mark.parametrize(("factory", "semantics"), _JUDGEMENTS)
def test_the_delivered_judgement_extracts_to_its_semantics_alone(
    offer: as_Offer, factory: Judgement, semantics: MessageSemantics
) -> None:
    received = _as_received(_judge(factory, offer, authored_at()))

    assert _matching(received) == [semantics]
    event = extract_event(received)
    assert event.semantic_type is semantics
    assert event.object_id == offer.id_
    assert event.inner_object_id == getattr(offer.object_, "id_", None)
