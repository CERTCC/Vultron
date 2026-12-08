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
"""Three case-management messages keep their ActivityStreams form (VAM-03).

``ENGAGE_CASE`` is ``Join(VulnerabilityCase)`` (VAM-03-003), ``DEFER_CASE`` is
``Ignore(VulnerabilityCase)`` (VAM-03-004) and ``ADD_REPORT_TO_CASE`` is
``Add(VulnerabilityReport)`` with the case as its ``target`` (VAM-03-005).
Each holds both ways: the message a sender builds has that form on the wire,
and a received message of that form, and only of that form, is read as the
semantic.  A case in a ``target`` slot travels as its URI (MV-10-009), so the
``Add``'s target on the wire is the case's id, and the pattern takes a bare
target there (SE-08).
"""

from collections.abc import Callable

import pytest

from test.support.objects import authored_at
from test.support.received import delivered_body
from vultron.core.models.enums import VultronObjectType as VOtype
from vultron.core.models.events import MessageSemantics
from vultron.semantic_registry import find_matching_semantics, lookup_entry
from vultron.wire.as2.enums import as_TransitiveActivityType as TAtype
from vultron.wire.as2.factories import (
    add_report_to_case_activity,
    rm_defer_case_activity,
    rm_engage_case_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.examples._base import case, gen_report, vendor


def _engage() -> as_Activity:
    return rm_engage_case_activity(
        case(), actor=vendor().id_, at=authored_at()
    )


def _defer() -> as_Activity:
    return rm_defer_case_activity(case(), actor=vendor().id_, at=authored_at())


def _add_report() -> as_Activity:
    return add_report_to_case_activity(
        gen_report(), target=case(), actor=vendor().id_, at=authored_at()
    )


#: (semantic, its builder, activity type, object type, target type or None)
_FORMS = [
    pytest.param(
        MessageSemantics.ENGAGE_CASE,
        _engage,
        TAtype.JOIN,
        VOtype.VULNERABILITY_CASE,
        None,
        marks=pytest.mark.spec("VAM-03-003"),
        id="engage-case",
    ),
    pytest.param(
        MessageSemantics.DEFER_CASE,
        _defer,
        TAtype.IGNORE,
        VOtype.VULNERABILITY_CASE,
        None,
        marks=pytest.mark.spec("VAM-03-004"),
        id="defer-case",
    ),
    pytest.param(
        MessageSemantics.ADD_REPORT_TO_CASE,
        _add_report,
        TAtype.ADD,
        VOtype.VULNERABILITY_REPORT,
        VOtype.VULNERABILITY_CASE,
        marks=pytest.mark.spec("VAM-03-005"),
        id="add-report-to-case",
    ),
]


def _type_of(value: object) -> object:
    return value.get("type") if isinstance(value, dict) else None


@pytest.mark.parametrize(
    ("semantics", "build", "verb", "object_type", "target_type"), _FORMS
)
def test_the_registered_pattern_has_the_form(
    semantics: MessageSemantics,
    build: Callable[[], as_Activity],
    verb: TAtype,
    object_type: VOtype,
    target_type: VOtype | None,
) -> None:
    """The receive side: the pattern the dispatcher matches names the form."""
    pattern = lookup_entry(semantics).pattern
    assert pattern is not None
    assert pattern.activity_ == verb
    assert pattern.object_ == object_type
    assert pattern.target_ == target_type


@pytest.mark.parametrize(
    ("semantics", "build", "verb", "object_type", "target_type"), _FORMS
)
def test_the_sent_message_has_the_form_and_reads_as_its_semantic(
    semantics: MessageSemantics,
    build: Callable[[], as_Activity],
    verb: TAtype,
    object_type: VOtype,
    target_type: VOtype | None,
) -> None:
    """The send side: the body on the wire has the form, and reads back."""
    body = delivered_body(build())

    assert body["type"] == str(verb)
    assert _type_of(body["object"]) == str(object_type)
    if target_type is not None:
        # A case in a ``target`` slot travels as its URI (MV-10-009,
        # AKM-02-002): the receiver already holds the case it names.
        assert body["target"] == case().id_
    assert find_matching_semantics(parse_activity(body)) is semantics


@pytest.mark.spec("VAM-03-003")
@pytest.mark.spec("VAM-03-004")
@pytest.mark.parametrize(
    ("build", "verb", "read_as"),
    [
        (_engage, "Ignore", MessageSemantics.DEFER_CASE),
        (_defer, "Join", MessageSemantics.ENGAGE_CASE),
    ],
    ids=["engage-as-ignore", "defer-as-join"],
)
def test_the_other_verb_on_the_case_is_the_other_semantic(
    build: Callable[[], as_Activity],
    verb: str,
    read_as: MessageSemantics,
) -> None:
    """Engage and defer differ by activity type alone (VAM-03-003 rationale):
    the same message with the other verb reads as the other answer."""
    body = {**delivered_body(build()), "type": verb}

    assert find_matching_semantics(parse_activity(body)) is read_as


@pytest.mark.spec("VAM-03-005")
def test_an_add_of_a_report_with_no_case_target_matches_no_semantic() -> None:
    """Without the case as ``target`` the receiver cannot tell where it goes."""
    body = delivered_body(_add_report())
    del body["target"]

    assert (
        find_matching_semantics(parse_activity(body))
        is MessageSemantics.UNKNOWN
    )
