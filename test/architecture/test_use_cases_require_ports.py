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
"""Every received use case and BT trigger requires the sync and render ports.

A received tree's ledger commit renders through the ``WireRenderPort``
(ARCH-20-001) and fans its entry out through the ``SyncActivityPort``
(SYNC-02-003), and so does a BT-backed trigger's.  Both ports are required
constructor arguments, never ``X | None`` (ARCH-10-001, HP-01-001, #4187):
pyright then refuses a call that leaves one out, so no node checks for a
missing port at run time.

The dispatchers build each use case as ``use_case_class(dl, request,
**ports)``, which pyright cannot follow, so this test reads each
constructor's signature: each port is a parameter with no default, typed as
the port itself.
"""

import inspect
from annotationlib import ForwardRef
from collections.abc import Callable
from typing import Any

import pytest

from test.support.signatures import signature_of
from vultron.core.behaviors.case.received_run.runner import run_received_tree
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.ports.wire_render import WireRenderPort
from vultron.core.use_cases.triggers._base.bt import SvcBTTriggerBase
from vultron.semantic_registry import use_case_map
from vultron.subclasses import all_subclasses
from vultron.trigger_registry import entries

_PORTS: dict[str, type] = {
    "sync_port": SyncActivityPort,
    "wire_render_port": WireRenderPort,
}


def _annotation_names(annotation: object, port: type) -> bool:
    if isinstance(annotation, ForwardRef):
        return annotation.__forward_arg__ == port.__name__
    if isinstance(annotation, str):
        return annotation == port.__name__
    return annotation is port


def _port_faults(target: Callable[..., Any]) -> list[str]:
    params = signature_of(target).parameters
    faults: list[str] = []
    for name, port in _PORTS.items():
        param = params.get(name)
        if param is None:
            faults.append(f"takes no {name}")
            continue
        if param.default is not inspect.Parameter.empty:
            faults.append(f"{name} has a default ({param.default!r})")
        if not _annotation_names(param.annotation, port):
            faults.append(
                f"{name} is typed {param.annotation!r}, not {port.__name__}"
            )
    return faults


def _received_use_cases() -> list[type]:
    return sorted(set(use_case_map().values()), key=lambda uc: uc.__name__)


def _bt_triggers() -> list[type]:
    rows = {row.use_case_class for row in entries() if row.bt_backed}
    subclasses = {
        cls
        for cls in all_subclasses(SvcBTTriggerBase)
        # A test's own double of the base is not a use case.
        if not inspect.isabstract(cls)
        and cls.__module__.startswith("vultron.")
    }
    return sorted(rows | subclasses, key=lambda uc: uc.__name__)


def test_the_scans_find_the_use_cases() -> None:
    """Guard against a vacuous pass: both sets are populated."""
    assert len(_received_use_cases()) > 50
    assert len(_bt_triggers()) > 20


@pytest.mark.spec("HP-01-001")
@pytest.mark.spec("ARCH-10-001")
@pytest.mark.parametrize(
    "use_case", _received_use_cases(), ids=lambda uc: uc.__name__
)
def test_each_received_use_case_requires_both_ports(use_case: type) -> None:
    assert _port_faults(use_case) == []


@pytest.mark.spec("HP-01-001")
@pytest.mark.spec("ARCH-10-001")
@pytest.mark.parametrize("trigger", _bt_triggers(), ids=lambda t: t.__name__)
def test_each_bt_trigger_requires_both_ports(trigger: type) -> None:
    assert _port_faults(trigger) == []


@pytest.mark.spec("ARCH-10-001")
def test_the_received_tree_runner_requires_both_ports() -> None:
    """The runner is the link between a use case and its tree's bridge."""
    assert _port_faults(run_received_tree) == []
