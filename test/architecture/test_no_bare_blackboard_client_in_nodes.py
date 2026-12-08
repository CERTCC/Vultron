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

"""AC-2 ratchet: BT nodes attach clients via attach_blackboard_client, never bare Client().

AST-scans ``vultron/core/behaviors/`` for ``py_trees.blackboard.Client(``
constructor calls, excluding the runner sites that #6793 already handles.

A bare ``Client(`` in node code means the node will not release its client
at the end of the tree run, leaking it into the process-global registry.
Nodes MUST attach clients through ``attach_blackboard_client()`` instead.

Per BT-25-004, #6554 AC-2.
"""

import ast

import pytest

from test.architecture import _corpus

# ---------------------------------------------------------------------------
# Allowed runner sites — #6793 already releases these on every outcome
# ---------------------------------------------------------------------------
ALLOWED_RUNNER_SITES: dict[str, str] = {
    "bridge/tree_setup.py": "BTBridge's own client, released by execute_with_setup",
    "inbox/_process_payload.py": "InboxOrchestrator's setup and result clients, released by process_payload",
}

_BEHAVIORS_ROOT = _corpus.REPO_ROOT / "vultron" / "core" / "behaviors"


def _has_bare_client_call(tree: ast.AST) -> bool:
    """Whether *tree* contains a ``py_trees.blackboard.Client(`` call.

    This matcher detects the full-qualified pattern
    ``py_trees.blackboard.Client(...)`` that the codebase uses consistently.
    It would not detect alternative import styles such as
    ``from py_trees.blackboard import Client; c = Client()``, but no such
    imports exist in ``vultron/core/behaviors/``.
    """
    for node in ast.walk(tree):
        # Match: py_trees.blackboard.Client(...)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "Client"
            and isinstance(node.func.value, ast.Attribute)
            and node.func.value.attr == "blackboard"
            and isinstance(node.func.value.value, ast.Name)
            and node.func.value.value.id == "py_trees"
        ):
            return True
    return False


def _collect_bare_client_sites() -> list[str]:
    """Return sorted list of behavior files with bare Client() calls, excluding allowed runners."""
    found: list[str] = []
    for path, tree in _corpus.files_mentioning(
        "py_trees",
        "blackboard",
        "Client",
        under=_BEHAVIORS_ROOT,
    ):
        rel = str(path.relative_to(_BEHAVIORS_ROOT)).replace("\\", "/")

        # Skip allowed runner sites
        if rel in ALLOWED_RUNNER_SITES:
            continue

        if _has_bare_client_call(tree):
            found.append(rel)
    return sorted(found)


def test_no_bare_blackboard_client_in_node_code() -> None:
    """BT nodes MUST attach clients via attach_blackboard_client, never bare Client().

    Runner sites (BTBridge, InboxOrchestrator) are explicitly allowed because
    #6793 already releases them on every outcome. Node code MUST use
    attach_blackboard_client() so the tree run can release the client.
    """
    actual = _collect_bare_client_sites()

    if actual:
        message = (
            "Bare py_trees.blackboard.Client() found in node code.\n"
            "Nodes MUST attach clients via attach_blackboard_client() so the tree\n"
            "run can release them (BT-25-004). Found in:\n"
            + "\n".join(f"  - {path}" for path in actual)
            + "\n\nAllowed runner sites (already handled by #6793):\n"
            + "\n".join(
                f"  ✓ {path}: {reason}"
                for path, reason in ALLOWED_RUNNER_SITES.items()
            )
        )
        pytest.fail(message)
