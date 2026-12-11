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
"""Read the ledger files a caller names and derive each case's history
(CEH-02-003, CEH-02-010)."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from vultron.measure.history.derive import case_event_history
from vultron.measure.history.model import CaseEventHistories
from vultron.measure.ledger import read_case_ledgers


def read_case_event_histories(paths: Iterable[Path]) -> CaseEventHistories:
    """Read the ledger files the caller names and derive each case's history.

    The layer globs for nothing: *paths* is the whole input (CEH-02-003,
    CEH-02-010).

    Raises:
        LedgerReadError: When a named file cannot be read at all.
    """
    read = read_case_ledgers(paths)
    return CaseEventHistories(
        histories={
            case_id: case_event_history(ledger)
            for case_id, ledger in read.cases.items()
        },
        unusable_rows=read.unusable_rows,
    )
