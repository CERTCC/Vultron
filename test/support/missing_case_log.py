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

"""Count the ERROR lines that report a case missing from the DataLayer.

A guard that only decides whether a write runs reads the case quietly, so a
missing case is reported once, by the write (ADR-0087 Regime 1).
"""

import logging

import pytest

__all__ = ["missing_case_errors"]


def missing_case_errors(caplog: pytest.LogCaptureFixture) -> int:
    """How many ERROR records report a case missing from the DataLayer."""
    return sum(
        1
        for record in caplog.records
        if record.levelno == logging.ERROR
        and "not found in DataLayer" in record.getMessage()
    )
