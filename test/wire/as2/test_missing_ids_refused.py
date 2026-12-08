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
"""A missing id at the wire edge is refused under its own name (#3889).

The extractor and the factories once turned a missing id into ``""``,
which failed later on a field the message never named.  Each now raises
where the id is read (ARCH-10-001, ADR-0032).
"""

from types import SimpleNamespace

import pytest

from test.support.objects import authored_at
from vultron.errors import VultronActivityConstructionError
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.extractor._builders.statuses import (
    _build_participant_status_object,
)
from vultron.wire.as2.extractor._extract import _sender_id_as_written
from vultron.wire.as2.factories import rm_engage_case_activity
from vultron.wire.as2.factories._context import required_ref_uri

CASE_ID = "https://example.org/cases/c1"


@pytest.mark.spec("ARCH-10-001")
def test_an_activity_naming_no_actor_id_is_refused() -> None:
    activity = SimpleNamespace(id_="urn:uuid:act", actor=None)
    with pytest.raises(VultronParseValidationError, match="names no actor"):
        _sender_id_as_written(activity)  # pyright: ignore[reportArgumentType]


@pytest.mark.spec("ARCH-10-001")
def test_a_participant_status_naming_no_case_is_refused() -> None:
    status = SimpleNamespace(id_="urn:uuid:status", context=None)
    with pytest.raises(VultronParseValidationError, match="no context case"):
        _build_participant_status_object(status)


@pytest.mark.parametrize(
    ("ref", "expected"),
    [(CASE_ID, CASE_ID), (SimpleNamespace(id_=CASE_ID), CASE_ID)],
    ids=["uri", "object"],
)
def test_required_ref_uri_reads_the_id(ref: object, expected: str) -> None:
    assert required_ref_uri(ref, "case") == expected


@pytest.mark.parametrize(
    "ref",
    ["", None, SimpleNamespace(id_=None)],
    ids=["blank", "none", "no-id"],
)
def test_required_ref_uri_names_what_has_no_id(ref: object) -> None:
    with pytest.raises(
        VultronActivityConstructionError, match="the case names no id"
    ):
        required_ref_uri(ref, "case")


def test_a_factory_refuses_a_case_with_no_id() -> None:
    """The caller's misuse, reported before any field is built."""
    with pytest.raises(
        VultronActivityConstructionError, match="the case names no id"
    ):
        rm_engage_case_activity("", at=authored_at())
