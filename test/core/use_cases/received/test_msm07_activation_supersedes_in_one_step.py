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
"""The owner's activation supersedes the embargo in force in the same step (MSM-07-008).

The Case Owner's ``Update(EmbargoEvent{status: ACTIVE})`` of an open
revision activates the revision's register entry and supersedes the entry
in force.  A register step is the case's one writer of its embargoes
(``VulnerabilityCase.apply_embargo_register_step``), so "in the same step"
is observable as the steps applied while the decision is handled: every
step that moves either entry moves both, and no step leaves a register with
one moved and not the other.  The CASE_MANAGER commits the decision as one
ledger entry, and a replica copying that entry applies it the same way.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

import pytest

from test.support.ledger import ledger_entries
from test.support.owner_decision import owner_decision_body
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_register.change import RegisterChange
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import (
    EmbargoRegisterStatus,
    RegisterTrigger,
)

from ._ledger_network import BYSTANDER, MANAGER, OWNER, LedgerNetwork
from .test_cm_embargo_acceptance import _propose_revision

_S = EmbargoRegisterStatus


@dataclass
class _Step:
    """One register step: its changes, and the two entries' statuses after."""

    changes: list[tuple[str, RegisterTrigger]]
    after: dict[str, EmbargoRegisterStatus | None] = field(
        default_factory=dict
    )


@contextmanager
def _register_steps(
    monkeypatch: pytest.MonkeyPatch, watched: tuple[str, str]
) -> Iterator[list[_Step]]:
    """Record every register step applied to any case while open."""
    steps: list[_Step] = []
    apply = VulnerabilityCase.apply_embargo_register_step

    def _recording(
        self: VulnerabilityCase,
        changes: list[RegisterChange],
        *,
        threat_signal: bool = False,
    ) -> None:
        apply(self, changes, threat_signal=threat_signal)
        steps.append(
            _Step(
                changes=[(c.embargo_id, c.trigger) for c in changes],
                after={e: self.embargo_register_status(e) for e in watched},
            )
        )

    with monkeypatch.context() as patch:
        patch.setattr(
            VulnerabilityCase, "apply_embargo_register_step", _recording
        )
        yield steps


def _assert_one_step(steps: list[_Step], prior: str, revision: str) -> None:
    """The revision's activation and the prior's supersede share each step
    that holds either, at least one such step ran, and no step leaves a
    register with one of the two moved and not the other."""
    activate = (revision, RegisterTrigger.ACTIVATE)
    supersede = (prior, RegisterTrigger.SUPERSEDE)
    deciding = [
        step
        for step in steps
        if activate in step.changes or supersede in step.changes
    ]
    assert deciding, "no register step activated the revision"
    for step in deciding:
        assert activate in step.changes, step
        assert supersede in step.changes, step
    for step in steps:
        moved = (
            step.after[revision] is _S.ACTIVE,
            step.after[prior] is _S.SUPERSEDED,
        )
        assert moved in {(False, False), (True, True)}, step


@pytest.mark.spec("MSM-07-008")
def test_the_activation_and_the_supersede_are_one_register_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    net = LedgerNetwork("https://example.org/cases/msm07-one-step")
    prior = net.initial_embargo_id
    revision = _propose_revision(net, "revision")
    net.deliver(MANAGER, to=OWNER, type_="Invite")
    _, decision = owner_decision_body(
        net.stores[OWNER],
        net.case_id,
        revision,
        owner=OWNER,
        manager=MANAGER,
        accept=True,
    )
    entries_before = len(ledger_entries(net.stores[MANAGER], net.case_id))

    with _register_steps(monkeypatch, (prior, revision)) as steps:
        verdict = net.receive(MANAGER, decision)

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    _assert_one_step(steps, prior, revision)
    case = net.case(MANAGER)
    assert case.embargo_register_status(revision) is _S.ACTIVE
    assert case.embargo_register_status(prior) is _S.SUPERSEDED
    assert case.em_state is EM.ACTIVE
    # The decision is one entry; nothing else the CASE_MANAGER committed for
    # it moves the register (carry-over rows are consent entries).
    committed = [
        e.semantic_type
        for e in ledger_entries(net.stores[MANAGER], net.case_id)[
            entries_before:
        ]
    ]
    assert committed.count("activate_embargo_on_case") == 1, committed

    with _register_steps(monkeypatch, (prior, revision)) as replica_steps:
        net.replay_ledger(BYSTANDER)

    _assert_one_step(replica_steps, prior, revision)
    replica = net.case(BYSTANDER)
    assert replica.embargo_register_status(revision) is _S.ACTIVE
    assert replica.embargo_register_status(prior) is _S.SUPERSEDED
