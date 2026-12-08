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
"""``shown_entry`` looks a preview reference up only when it is shown (#3889)."""

import pytest

from vultron.core.models.redacted import Redacted
from vultron.wire.csaf._shown import shown_entry

TABLE = {"urn:uuid:p1": "product one", "": "never looked up"}


def test_a_shown_reference_names_its_entry() -> None:
    assert shown_entry(TABLE, "urn:uuid:p1") == "product one"


def test_an_unlisted_reference_names_no_entry() -> None:
    assert shown_entry(TABLE, "urn:uuid:p2") is None


@pytest.mark.parametrize(
    "value",
    [None, "", Redacted(), 7],
    ids=["absent", "blank", "withheld", "not-text"],
)
def test_a_reference_not_shown_is_never_a_blank_key(value: object) -> None:
    """A blank-string fallback would have found the ``""`` entry."""
    assert shown_entry(TABLE, value) is None
