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
"""Wrappable text of a given length, for the line-length tests.

Shared by ``test_line_length.py`` and ``test_wrap_doc_lines_script.py``.
"""

from __future__ import annotations


def words(n: int) -> str:
    """A line of *n* characters made of words, so it can be wrapped."""
    text = ("word " * n)[:n]
    return text if not text.endswith(" ") else text[:-1] + "x"
