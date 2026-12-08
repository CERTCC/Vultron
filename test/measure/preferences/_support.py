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
"""What the path-preference tests share: a case whose embargo ends 30 hours
after the first status that reports P (CEH-08-006)."""

from datetime import datetime, timedelta

from test.measure.history.builders import (
    VENDOR,
    Ledger,
    case_status,
    exit_embargo,
    publish,
    seat_vendor,
    status,
)

#: How long after the first report of P the late-exit case's embargo ends.
LATE = timedelta(hours=30)

_THREAT = {"kind": "THREAT_SIGNAL", "signals": ["P"]}


def late_exit_ledger() -> Ledger:
    """A vendor reports P, and the embargo ends 30 hours later."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add_status(
        VENDOR,
        status(
            f"{VENDOR}-P",
            VENDOR,
            "ACCEPTED",
            vf="Vf",
            roles=("VENDOR",),
            case_status=case_status(f"{VENDOR}-cs-P", "Pxa"),
        ),
    )
    adoption = publish(ledger, "Pxa")
    exit_embargo(ledger, _THREAT)
    for entry in ledger.entries[adoption:]:
        entry["published"] = (
            datetime.fromisoformat(entry["published"]) + LATE
        ).isoformat()
    return ledger


__all__ = ["LATE", "late_exit_ledger"]
