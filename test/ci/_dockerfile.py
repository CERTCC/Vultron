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
"""Read ``docker/Dockerfile`` by stage, for the tests that check its stages.

Shared by the hook-resolution test (the dev stage's ``PYTHONPATH``, #5571)
and the ontology-group test (which stages install the ``ontology`` group,
IMPLTS-06-003).
"""

from __future__ import annotations

import re
from pathlib import Path

DOCKERFILE = Path(__file__).resolve().parents[2] / "docker" / "Dockerfile"

# ``FROM [--flag=...]... <parent> [AS <name>]``; flags such as ``--platform``
# are not the parent image.
_FROM = re.compile(
    r"^FROM\s+(?:--\S+\s+)*(\S+)(?:\s+AS\s+(\S+))?", re.IGNORECASE
)


def instructions(text: str) -> list[str]:
    """Dockerfile instructions, one per entry, with ``\\`` continuations joined."""
    found: list[str] = []
    pending = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not pending and (not line or line.startswith("#")):
            continue
        if line.endswith("\\"):
            pending += line[:-1] + " "
            continue
        found.append(pending + line)
        pending = ""
    if pending:
        found.append(pending.strip())
    return found


def stages(text: str) -> dict[str, tuple[str, list[str]]]:
    """Each named stage's parent image and its own instruction lines."""
    parsed: dict[str, tuple[str, list[str]]] = {}
    lines: list[str] = []
    for line in instructions(text):
        match = _FROM.match(line)
        if match:
            parent, name = match.groups()
            lines = []
            parsed[name or parent] = (parent, lines)
        else:
            lines.append(line)
    return parsed


def lineage(parsed: dict[str, tuple[str, list[str]]], stage: str) -> list[str]:
    """*stage* and every stage it builds on, nearest first."""
    chain: list[str] = []
    while stage in parsed:
        chain.append(stage)
        stage = parsed[stage][0]
    return chain
