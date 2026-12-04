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

"""A unit of fact-record build work that fails inside its child process.

``test_fact_record_collection.py`` hands it to a parallel build in place of
``_fact_record._facts_of_paths``.  A spawned child imports the function's
module by name, so it lives here, in a module that imports nothing: the
test module imports the root ``conftest.py``, and with it ``vultron``.
"""

from collections.abc import Sequence
from pathlib import Path


class ChildBuildFailed(RuntimeError):
    """Raised by :func:`fail_in_child` inside a build's child process."""


def fail_in_child(paths: Sequence[Path]) -> dict[Path, object]:
    """Fail as a child whose share of the build raises."""
    raise ChildBuildFailed(f"a child failed on {len(paths)} files")
