#!/usr/bin/env python
#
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
"""Tests for :class:`~vultron.core.models.ledger_position.LedgerPosition`."""

import pytest

from vultron.core.models.ledger_position import LedgerPosition

_AT = LedgerPosition(log_index=3, entry_hash="ab" * 32)


@pytest.mark.spec("SYNC-16-025")
@pytest.mark.parametrize(
    ("log_index", "entry_hash", "conflicts"),
    [
        (3, "cd" * 32, True),
        (3, "ab" * 32, False),
        (2, "cd" * 32, False),
        (4, "cd" * 32, False),
    ],
    ids=["same-index-other-hash", "same-entry", "before", "after"],
)
def test_a_position_names_another_entry_only_at_its_own_index(
    log_index: int, entry_hash: str, conflicts: bool
) -> None:
    assert _AT.names_another_entry_at(log_index, entry_hash) is conflicts
