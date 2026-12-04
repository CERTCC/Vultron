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

"""Architecture gate (DEMOMA-05-001, CBT-01-005): no demo builds a report
submission or a case introduction itself.

A demo that builds ``Offer(VulnerabilityReport)`` with
``rm_submit_report_activity`` and posts it into the receiver's inbox skips
the reporter's ``submit-report`` trigger.  The trigger is where the reporter
writes the pending ``ReportCaseLink`` naming the receiver, so the reporter
then refuses the receiver's ``Create(VulnerabilityCase)`` introduction,
because no trust anchor names the receiver (CBT-01-011).  A demo that builds that
``Create(VulnerabilityCase)`` with ``create_case_activity`` spoofs the
receiver's introduction.  Both stayed hidden because each demo still got the
reporter a case another way (#4675).

Submit through ``vultron.demo.helpers.workflow.reporter_submits_report`` and
check the introduction with ``verify_reporter_trusts_introduction``.  This
covers all of ``vultron/demo/``, exchange demos included: their exemption
from DEMOMA-00-002's no-inbox-post rule does not extend to forging these two activities.
"""

import ast
from pathlib import Path

import pytest

from test.architecture import _corpus

_DEMO_DIR = _corpus.REPO_ROOT / "vultron" / "demo"

#: The wire factories that build the two activities only a trigger may send.
_FORGED_FACTORIES = frozenset(
    {"rm_submit_report_activity", "create_case_activity"}
)


def _forged_activity_calls(tree: ast.AST) -> list[tuple[int, str]]:
    """Return ``(line, factory)`` for every reference to a forbidden factory.

    Any reference counts, not only a call: an import (aliased or not), a bare
    name passed as a value (``partial(rm_submit_report_activity, ...)``) and
    an attribute (``factories.create_case_activity``).  A demo has no reason
    to name either factory at all, so a call through an alias cannot slip by.
    """
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            found.extend(
                (node.lineno, alias.name)
                for alias in node.names
                if alias.name in _FORGED_FACTORIES
            )
        elif isinstance(node, ast.Name) and node.id in _FORGED_FACTORIES:
            found.append((node.lineno, node.id))
        elif (
            isinstance(node, ast.Attribute) and node.attr in _FORGED_FACTORIES
        ):
            found.append((node.lineno, node.attr))
    return sorted(found)


def _demo_paths() -> list[Path]:
    """The demo modules, unparsed.

    A parameter holds paths, not trees: pytest keeps every parameter for the
    whole session, so a tree parameter would outlive the corpus's
    per-module tree scope (#6944).
    """
    return list(_corpus.paths_under(_DEMO_DIR))


def test_demo_corpus_is_non_empty() -> None:
    """A zero-target gate proves nothing."""
    assert _demo_paths(), f"no demo modules under {_DEMO_DIR}"


@pytest.mark.spec("DEMOMA-05-001")
@pytest.mark.parametrize(
    "path", _demo_paths(), ids=lambda v: str(v.relative_to(_DEMO_DIR))
)
def test_demo_does_not_forge_a_submission_or_introduction(path: Path) -> None:
    offenders = _forged_activity_calls(_corpus.tree_of(path))
    assert not offenders, (
        f"{path.relative_to(_DEMO_DIR)} builds an activity only a trigger may"
        " send, at "
        + ", ".join(f"line {ln} ({name})" for ln, name in offenders)
        + "; submit through reporter_submits_report and check the receiver's"
        " introduction with verify_reporter_trusts_introduction"
        " (DEMOMA-05-001, CBT-01-005, #4675)."
    )


def test_gate_detects_both_forged_activities() -> None:
    """The detector fires on the shapes it exists to forbid."""
    source = (
        "def step(c):\n"
        "    offer = rm_submit_report_activity(report, actor=f, to=v)\n"
        "    create = factories.create_case_activity(case, actor=v, to=[f])\n"
        "    post_to_inbox_and_wait(c, v, offer)\n"
    )
    assert [
        name
        for _, name in _forged_activity_calls(_corpus.parse_inline(source))
    ] == ["rm_submit_report_activity", "create_case_activity"]


def test_gate_detects_an_aliased_or_passed_factory() -> None:
    """An alias or a factory passed as a value is caught at its import."""
    source = (
        "from functools import partial\n"
        "from vultron.wire.as2.factories import (\n"
        "    rm_submit_report_activity as _offer,\n"
        ")\n"
        "from vultron.wire.as2 import factories\n"
        "make = partial(_offer, report)\n"
        "build = getattr(factories, 'x') or factories.create_case_activity\n"
    )
    assert [
        name
        for _, name in _forged_activity_calls(_corpus.parse_inline(source))
    ] == ["rm_submit_report_activity", "create_case_activity"]


def test_gate_ignores_other_factories() -> None:
    """Factories a demo may use, and their aliases, are not flagged."""
    source = (
        "from vultron.wire.as2.factories import (\n"
        "    rm_validate_report_activity as validate,\n"
        "    add_report_to_case_activity,\n"
        ")\n"
        "a = validate(offer, actor=v)\n"
        "b = add_report_to_case_activity(report, actor=v, target=c)\n"
    )
    assert _forged_activity_calls(_corpus.parse_inline(source)) == []
