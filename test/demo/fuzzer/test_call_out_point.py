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
"""Tests for vultron.demo.fuzzer.call_out_point and related exemplars.

Verifies:
- CallOutBackendFactory type alias is importable and callable (BT-18-004)
- The four shape mixin classes are importable, and no Sentinel mixin exists
  (BT-18-013)
- Each exemplar node subclasses the correct shape mixin (BT-18-001)
- Exemplar nodes that declare outputs have them written to the blackboard on yes
  (BT-18-002, BT-18-003)
"""

import py_trees
import pytest
from py_trees.common import Status
from py_trees.ports import PortInformation

from test.support.call_out import refused_class, tick_call_out
from vultron.core.behaviors.call_out.capability import (
    ActuatorCapability,
    Capability,
    ComposerCapability,
    EvaluatorCapability,
    RetrieverCapability,
)
from vultron.core.behaviors.call_out.guard import SynchronousCallOut
from vultron.core.behaviors.call_out_point import CallOutBackendFactory
from vultron.demo.fuzzer.base import AlwaysSucceed as _AlwaysSucceed
from vultron.demo.fuzzer.call_out_point import (
    ActuatorCallOutPoint,
    ComposerCallOutPoint,
    EvaluatorCallOutPoint,
    RetrieverCallOutPoint,
)
from vultron.demo.fuzzer.embargo import (
    CurrentEmbargoAcceptable,
    EmbargoTimerExpired,
    EvaluateEmbargoProposal,
    ExitEmbargoForOtherReason,
    ExitEmbargoWhenDeployed,
    ExitEmbargoWhenFixReady,
    OnEmbargoAccept,
    OnEmbargoExit,
    OnEmbargoReject,
    ReasonToProposeEmbargoWhenDeployed,
    SelectEmbargoOfferTerms,
    StopProposingEmbargo,
    WantToProposeEmbargo,
    WillingToCounterEmbargoProposal,
)
from vultron.demo.fuzzer.messaging import FollowUpOnErrorMessage
from vultron.demo.fuzzer.report_management.acquire_exploit import (
    DevelopExploit,
    EvaluateExploitPriority,
    FindExploit,
    HaveExploit,
    PurchaseExploit,
)
from vultron.demo.fuzzer.report_management.assign_vul_id import (
    AssignId,
    IdAssignable,
    IdAssigned,
    InScope,
    RequestId,
)
from vultron.demo.fuzzer.report_management.close_report import (
    OtherCloseCriteriaMet,
    PreCloseAction,
)
from vultron.demo.fuzzer.report_management.deploy_fix import (
    DeployFix,
    DeployMitigation,
    MitigationAvailable,
    MitigationDeployed,
    MonitorDeployment,
    MonitoringRequirement,
    NoNewDeploymentInfo,
    PrioritizeDeployment,
)
from vultron.demo.fuzzer.report_management.develop_fix import CreateFix
from vultron.demo.fuzzer.report_management.monitor_threats import (
    MonitorAttacks,
    MonitorExploits,
    MonitorPublicReports,
)
from vultron.demo.fuzzer.report_management.prioritize import (
    EnoughPrioritizationInfo,
    GatherPrioritizationInfo,
    NoNewPrioritizationInfo,
    OnAccept,
    OnDefer,
)
from vultron.demo.fuzzer.report_management.publication import (
    PrepareExploit,
    PrepareFix,
    PrepareReport,
    Publish,
    ReprioritizeExploit,
    ReprioritizeFix,
    ReprioritizeReport,
)
from vultron.demo.fuzzer.report_management.report_to_others import (
    AllPartiesKnown,
    ChooseRecipient,
    IdentifyCoordinators,
    IdentifyVendors,
    InjectCoordinator,
    InjectOther,
    InjectParticipant,
    InjectVendor,
    PolicyCompatible,
    RecipientEffortExceeded,
    RemoveRecipient,
    SetRcptQrmR,
    TotalEffortLimitMet,
)
from vultron.demo.fuzzer.report_management.validate import (
    EvaluateReportCredibility,
    EvaluateReportValidity,
    GatherValidationInfo,
    NoNewValidationInfo,
)


def _declared_doc(node_cls: type[Capability]) -> str:
    """The docstring of the core declaration *node_cls* binds to (BT-18-021)."""
    declaration = node_cls.declaration()
    assert declaration is not None, f"{node_cls.__name__} binds to nothing"
    assert declaration.__module__.startswith("vultron.core."), declaration
    return declaration.__doc__ or ""


# ---------------------------------------------------------------------------
# CallOutBackendFactory type alias
# ---------------------------------------------------------------------------


def test_call_out_backend_factory_importable() -> None:
    assert CallOutBackendFactory is not None


def test_call_out_backend_factory_is_callable_type() -> None:
    """A factory matching the signature satisfies the type alias."""

    def factory(n: str) -> EvaluateReportCredibility:
        return EvaluateReportCredibility(n)

    node = factory("TestNode")
    assert isinstance(node, py_trees.behaviour.Behaviour)
    assert node.name == "TestNode"


# ---------------------------------------------------------------------------
# Shape mixin imports
# ---------------------------------------------------------------------------


def test_evaluator_mixin_importable() -> None:
    assert EvaluatorCallOutPoint is not None


def test_retriever_mixin_importable() -> None:
    assert RetrieverCallOutPoint is not None


def test_composer_mixin_importable() -> None:
    assert ComposerCallOutPoint is not None


def test_actuator_mixin_importable() -> None:
    assert ActuatorCallOutPoint is not None


def test_no_sentinel_mixin_exported() -> None:
    """Sentinel is a call-in pattern, not a shape, so it has no mixin (BT-18-013)."""
    from vultron.demo.fuzzer import call_out_point

    assert not [n for n in dir(call_out_point) if "sentinel" in n.lower()]


# ---------------------------------------------------------------------------
# Shape hierarchy — exemplar nodes subclass correct mixin
# ---------------------------------------------------------------------------


def test_evaluate_report_credibility_is_evaluator() -> None:
    assert issubclass(EvaluateReportCredibility, EvaluatorCallOutPoint)


def test_evaluate_report_validity_is_evaluator() -> None:
    assert issubclass(EvaluateReportValidity, EvaluatorCallOutPoint)


def test_gather_validation_info_is_retriever() -> None:
    assert issubclass(GatherValidationInfo, RetrieverCallOutPoint)


def test_on_accept_is_actuator() -> None:
    assert issubclass(OnAccept, ActuatorCallOutPoint)


def test_on_defer_is_actuator() -> None:
    assert issubclass(OnDefer, ActuatorCallOutPoint)


def test_prepare_report_is_composer() -> None:
    assert issubclass(PrepareReport, ComposerCallOutPoint)


# ---------------------------------------------------------------------------
# All exemplar nodes are py_trees Behaviours
# ---------------------------------------------------------------------------


_ALL_EXEMPLARS = [
    EvaluateReportCredibility,
    EvaluateReportValidity,
    GatherValidationInfo,
    OnAccept,
    OnDefer,
    PrepareReport,
]


@pytest.mark.parametrize("node_cls", _ALL_EXEMPLARS)
def test_exemplar_is_behaviour(node_cls: type[Capability]) -> None:
    node = node_cls()
    assert isinstance(node, py_trees.behaviour.Behaviour)


@pytest.mark.parametrize("node_cls", _ALL_EXEMPLARS)
def test_exemplar_has_blackboard_contract_docstring(
    node_cls: type[Capability],
) -> None:
    """The declaration an exemplar binds to documents its contract (BT-18-001)."""
    assert "Blackboard contract" in _declared_doc(node_cls)


# ---------------------------------------------------------------------------
# Actuator — no declared outputs
# ---------------------------------------------------------------------------


def test_on_accept_output_keys_empty() -> None:
    assert OnAccept.contract.outputs == {}


def test_on_defer_output_keys_empty() -> None:
    assert OnDefer.contract.outputs == {}


@pytest.mark.spec("BT-18-006")
@pytest.mark.spec("BT-18-010")
def test_binary_retriever_answers_by_verdict_alone() -> None:
    """A binary Retriever declares no outputs and answers yes or no only."""
    node = NoNewValidationInfo()
    assert issubclass(NoNewValidationInfo, RetrieverCallOutPoint)
    assert NoNewValidationInfo.contract.outputs == {}
    assert tick_call_out(node) in (Status.SUCCESS, Status.FAILURE)


# ---------------------------------------------------------------------------
# Evaluator exemplar — its output key written on yes (BT-18-002, BT-18-003)
# ---------------------------------------------------------------------------


def test_evaluate_report_credibility_output_keys_declared() -> None:
    assert (
        "report_credibility_verdict"
        in EvaluateReportCredibility.contract.outputs
    )


def test_evaluate_report_credibility_writes_blackboard_on_success() -> None:
    """EvaluateReportCredibility writes report_credibility_verdict on yes."""
    from vultron.demo.fuzzer.base import AlwaysSucceed

    class _AlwaysSucceedEvaluator(EvaluateReportCredibility, AlwaysSucceed):
        """The production node, made to answer yes."""

    node = _AlwaysSucceedEvaluator("TestCredibility")
    node.setup()
    status = tick_call_out(node)

    assert status == Status.SUCCESS
    assert (
        "/report_credibility_verdict" in py_trees.blackboard.Blackboard.storage
    )
    val = py_trees.blackboard.Blackboard.storage["/report_credibility_verdict"]
    assert isinstance(val, str)


def test_evaluate_report_validity_output_keys_declared() -> None:
    assert "report_validity_verdict" in EvaluateReportValidity.contract.outputs


# ---------------------------------------------------------------------------
# Retriever exemplar — its output key written on yes
# ---------------------------------------------------------------------------


def test_gather_validation_info_output_keys_declared() -> None:
    assert "validation_info_gathered" in GatherValidationInfo.contract.outputs


def test_gather_validation_info_writes_blackboard_on_success() -> None:
    """GatherValidationInfo writes validation_info_gathered on yes."""
    from vultron.demo.fuzzer.base import AlwaysSucceed

    class _AlwaysSucceedRetriever(GatherValidationInfo, AlwaysSucceed):
        """The production node, made to answer yes."""

    node = _AlwaysSucceedRetriever("TestGather")
    node.setup()
    status = tick_call_out(node)

    assert status == Status.SUCCESS
    assert (
        "/validation_info_gathered" in py_trees.blackboard.Blackboard.storage
    )
    val = py_trees.blackboard.Blackboard.storage["/validation_info_gathered"]
    assert isinstance(val, str)


# ---------------------------------------------------------------------------
# Composer exemplar — its output key written on yes
# ---------------------------------------------------------------------------


def test_prepare_report_output_keys_declared() -> None:
    assert "prepared_report_artifact" in PrepareReport.contract.outputs


def test_prepare_report_writes_blackboard_on_success() -> None:
    """PrepareReport writes prepared_report_artifact on yes."""
    from vultron.demo.fuzzer.base import AlwaysSucceed

    class _AlwaysSucceedComposer(PrepareReport, AlwaysSucceed):
        """The production node, made to answer yes."""

    node = _AlwaysSucceedComposer("TestPrepare")
    node.setup()
    status = tick_call_out(node)

    assert status == Status.SUCCESS
    assert (
        "/prepared_report_artifact" in py_trees.blackboard.Blackboard.storage
    )
    val = py_trees.blackboard.Blackboard.storage["/prepared_report_artifact"]
    assert isinstance(val, str)


# ---------------------------------------------------------------------------
# AC5 — Blackboard contract for all 29 FUZZ-08d call-out-point nodes
# (BT-18-001): each subclasses the correct shape mixin and declares its
# output key with the right type annotation.
# ---------------------------------------------------------------------------

_EMBARGO_EVALUATOR_NODES = [
    (ExitEmbargoWhenDeployed, "exit_embargo_when_deployed_verdict"),
    (ExitEmbargoWhenFixReady, "exit_embargo_when_fix_ready_verdict"),
    (ExitEmbargoForOtherReason, "exit_embargo_other_reason_verdict"),
    (StopProposingEmbargo, "stop_proposing_embargo_verdict"),
    (SelectEmbargoOfferTerms, "selected_embargo_terms_verdict"),
    (WantToProposeEmbargo, "want_to_propose_embargo_verdict"),
    (WillingToCounterEmbargoProposal, "willing_to_counter_verdict"),
    (
        ReasonToProposeEmbargoWhenDeployed,
        "reason_to_propose_when_deployed_verdict",
    ),
    (EvaluateEmbargoProposal, "evaluate_embargo_proposal_verdict"),
    (CurrentEmbargoAcceptable, "current_embargo_acceptable_verdict"),
]

_RM_EVALUATOR_NODES = [
    (EnoughPrioritizationInfo, "enough_prioritization_info_verdict"),
    (EvaluateExploitPriority, "exploit_priority_verdict"),
    (PurchaseExploit, "purchase_exploit_verdict"),
    (IdAssignable, "id_assignable_verdict"),
    (InScope, "in_scope_verdict"),
    (OtherCloseCriteriaMet, "other_close_criteria_met_verdict"),
    (PrioritizeDeployment, "deployment_priority_verdict"),
    (DeployMitigation, "deploy_mitigation_verdict"),
    (MonitoringRequirement, "monitoring_requirement_verdict"),
    (DeployFix, "deploy_fix_verdict"),
    # NOTE: PrioritizePublicationIntents is intentionally absent here — its
    # output is a structured PublicationIntentDecision (not a str verdict) as
    # of Production Collapse 2 (ADR-0028). Its structured output is covered by
    # test/core/behaviors/report/test_publication_tree.py, mirroring how
    # EvaluateExploitStrategy (Collapse 1) is covered by its own tree test.
    (ReprioritizeExploit, "reprioritize_exploit_verdict"),
    (ReprioritizeFix, "reprioritize_fix_verdict"),
    (ReprioritizeReport, "reprioritize_report_verdict"),
    (AllPartiesKnown, "all_parties_known_verdict"),
    (RecipientEffortExceeded, "recipient_effort_exceeded_verdict"),
    (PolicyCompatible, "policy_compatible_verdict"),
    (TotalEffortLimitMet, "total_effort_limit_met_verdict"),
]

_RM_RETRIEVER_NODES = [
    (GatherPrioritizationInfo, "prioritization_info_gathered"),
    (RequestId, "assigned_id"),
    (IdentifyVendors, "identified_vendors"),
    (IdentifyCoordinators, "identified_coordinators"),
    (ChooseRecipient, "chosen_recipient"),
]

# Nodes whose contract outputs declare str values
_RM_RETRIEVER_STR_NODES = [
    (GatherPrioritizationInfo, "prioritization_info_gathered"),
    (RequestId, "assigned_id"),
    (ChooseRecipient, "chosen_recipient"),
]

# Nodes whose contract outputs declare list values (multi-actor ID collections)
_RM_RETRIEVER_LIST_NODES = [
    (IdentifyVendors, "identified_vendors"),
    (IdentifyCoordinators, "identified_coordinators"),
]

_RM_BINARY_RETRIEVER_NODES = [
    IdAssigned,
    MitigationDeployed,
    MitigationAvailable,
    HaveExploit,
    FindExploit,
    MonitorAttacks,
    MonitorExploits,
    MonitorPublicReports,
    NoNewValidationInfo,
    NoNewPrioritizationInfo,
    NoNewDeploymentInfo,
]

_EMBARGO_BINARY_RETRIEVER_NODES = [
    EmbargoTimerExpired,
]


@pytest.mark.parametrize(("node_cls", "output_key"), _EMBARGO_EVALUATOR_NODES)
def test_embargo_node_subclasses_evaluator(
    node_cls: type[EvaluatorCapability], output_key: str
) -> None:
    assert issubclass(node_cls, EvaluatorCallOutPoint)


@pytest.mark.parametrize(("node_cls", "output_key"), _EMBARGO_EVALUATOR_NODES)
def test_embargo_node_output_key_declared(
    node_cls: type[EvaluatorCapability], output_key: str
) -> None:
    assert output_key in node_cls.contract.outputs


@pytest.mark.parametrize(("node_cls", "output_key"), _EMBARGO_EVALUATOR_NODES)
def test_embargo_node_output_key_type_is_str(
    node_cls: type[EvaluatorCapability], output_key: str
) -> None:
    assert node_cls.contract.outputs[output_key] is str


@pytest.mark.parametrize(("node_cls", "output_key"), _RM_EVALUATOR_NODES)
def test_rm_evaluator_node_subclasses_evaluator(
    node_cls: type[EvaluatorCapability], output_key: str
) -> None:
    assert issubclass(node_cls, EvaluatorCallOutPoint)


@pytest.mark.parametrize(("node_cls", "output_key"), _RM_EVALUATOR_NODES)
def test_rm_evaluator_node_output_key_declared(
    node_cls: type[EvaluatorCapability], output_key: str
) -> None:
    assert output_key in node_cls.contract.outputs


@pytest.mark.parametrize(("node_cls", "output_key"), _RM_EVALUATOR_NODES)
def test_rm_evaluator_node_output_key_type_is_str(
    node_cls: type[EvaluatorCapability], output_key: str
) -> None:
    assert node_cls.contract.outputs[output_key] is str


@pytest.mark.parametrize(("node_cls", "output_key"), _RM_RETRIEVER_NODES)
def test_rm_retriever_node_subclasses_retriever(
    node_cls: type[RetrieverCapability], output_key: str
) -> None:
    assert issubclass(node_cls, RetrieverCallOutPoint)


@pytest.mark.parametrize(("node_cls", "output_key"), _RM_RETRIEVER_NODES)
def test_rm_retriever_node_output_key_declared(
    node_cls: type[RetrieverCapability], output_key: str
) -> None:
    assert output_key in node_cls.contract.outputs


@pytest.mark.parametrize(("node_cls", "output_key"), _RM_RETRIEVER_STR_NODES)
def test_rm_retriever_node_output_key_type_is_str(
    node_cls: type[ChooseRecipient | GatherPrioritizationInfo | RequestId],
    output_key: str,
) -> None:
    assert node_cls.contract.outputs[output_key] is str


@pytest.mark.parametrize(("node_cls", "output_key"), _RM_RETRIEVER_LIST_NODES)
def test_rm_retriever_node_output_key_type_is_list(
    node_cls: type[IdentifyCoordinators | IdentifyVendors], output_key: str
) -> None:
    assert node_cls.contract.outputs[output_key] is list


@pytest.mark.parametrize(("node_cls", "output_key"), _RM_RETRIEVER_NODES)
def test_rm_retriever_node_has_blackboard_contract_docstring(
    node_cls: type[RetrieverCapability], output_key: str
) -> None:
    assert "Blackboard contract" in _declared_doc(node_cls)


# ---------------------------------------------------------------------------
# Binary Retriever nodes — subclass RetrieverCallOutPoint, empty contract outputs
# (BT-18-006)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("node_cls", _RM_BINARY_RETRIEVER_NODES)
def test_rm_binary_retriever_node_subclasses_retriever(
    node_cls: type[RetrieverCapability],
) -> None:
    assert issubclass(node_cls, RetrieverCallOutPoint)


@pytest.mark.parametrize("node_cls", _RM_BINARY_RETRIEVER_NODES)
def test_rm_binary_retriever_node_output_keys_empty(
    node_cls: type[RetrieverCapability],
) -> None:
    assert node_cls.contract.outputs == {}


@pytest.mark.parametrize("node_cls", _RM_BINARY_RETRIEVER_NODES)
def test_rm_binary_retriever_node_has_blackboard_contract_docstring(
    node_cls: type[RetrieverCapability],
) -> None:
    assert "Blackboard contract" in _declared_doc(node_cls)


@pytest.mark.parametrize("node_cls", _EMBARGO_BINARY_RETRIEVER_NODES)
def test_embargo_binary_retriever_node_subclasses_retriever(
    node_cls: type[EmbargoTimerExpired],
) -> None:
    assert issubclass(node_cls, RetrieverCallOutPoint)


@pytest.mark.parametrize("node_cls", _EMBARGO_BINARY_RETRIEVER_NODES)
def test_embargo_binary_retriever_node_output_keys_empty(
    node_cls: type[EmbargoTimerExpired],
) -> None:
    assert node_cls.contract.outputs == {}


@pytest.mark.parametrize("node_cls", _EMBARGO_BINARY_RETRIEVER_NODES)
def test_embargo_binary_retriever_node_has_blackboard_contract_docstring(
    node_cls: type[EmbargoTimerExpired],
) -> None:
    assert "Blackboard contract" in _declared_doc(node_cls)


# ---------------------------------------------------------------------------
# Composer nodes (FUZZ-08g) — subclass ComposerCallOutPoint, declare
# contract outputs, and have the artifact written to the blackboard on yes (BT-18-001/02/03)
# ---------------------------------------------------------------------------

_RM_COMPOSER_NODES = [
    (AssignId, "assigned_vul_id"),
    (CreateFix, "fix_artifact"),
    (DevelopExploit, "developed_exploit_artifact"),
    (PrepareExploit, "prepared_exploit_artifact"),
    (PrepareFix, "prepared_fix_artifact"),
    (PrepareReport, "prepared_report_artifact"),
    (FollowUpOnErrorMessage, "followup_message_artifact"),
]


@pytest.mark.parametrize(("node_cls", "output_key"), _RM_COMPOSER_NODES)
def test_rm_composer_node_subclasses_composer(
    node_cls: type[ComposerCapability], output_key: str
) -> None:
    assert issubclass(node_cls, ComposerCallOutPoint)


@pytest.mark.parametrize(("node_cls", "output_key"), _RM_COMPOSER_NODES)
def test_rm_composer_node_output_key_declared(
    node_cls: type[ComposerCapability], output_key: str
) -> None:
    assert output_key in node_cls.contract.outputs


@pytest.mark.parametrize(("node_cls", "output_key"), _RM_COMPOSER_NODES)
def test_rm_composer_node_output_key_type_is_str(
    node_cls: type[ComposerCapability], output_key: str
) -> None:
    assert node_cls.contract.outputs[output_key] is str


@pytest.mark.parametrize(("node_cls", "output_key"), _RM_COMPOSER_NODES)
def test_rm_composer_node_has_blackboard_contract_docstring(
    node_cls: type[ComposerCapability], output_key: str
) -> None:
    assert "Blackboard contract" in _declared_doc(node_cls)


def test_rm_composer_node_writes_blackboard_on_success() -> None:
    """A Composer node writes its output key to the blackboard on yes."""
    from vultron.demo.fuzzer.base import AlwaysSucceed

    class _AlwaysSucceedComposer(AssignId, AlwaysSucceed):
        """The production node, made to answer yes."""

    node = _AlwaysSucceedComposer("TestAssignId")
    node.setup()
    status = tick_call_out(node)

    assert status == Status.SUCCESS
    assert "/assigned_vul_id" in py_trees.blackboard.Blackboard.storage
    val = py_trees.blackboard.Blackboard.storage["/assigned_vul_id"]
    assert isinstance(val, str)


# ---------------------------------------------------------------------------
# Actuator nodes (FUZZ-08h) — subclass ActuatorCallOutPoint, no declared outputs,
# blackboard contract documented (BT-18-001/02/03)
# ---------------------------------------------------------------------------

_EMBARGO_ACTUATOR_NODES = [
    OnEmbargoExit,
    OnEmbargoAccept,
    OnEmbargoReject,
]

_RM_ACTUATOR_NODES = [
    OnAccept,
    OnDefer,
    PreCloseAction,
    MonitorDeployment,
    Publish,
    RemoveRecipient,
    SetRcptQrmR,
    InjectParticipant,
    InjectVendor,
    InjectCoordinator,
    InjectOther,
]

_ALL_ACTUATOR_NODES = _EMBARGO_ACTUATOR_NODES + _RM_ACTUATOR_NODES


@pytest.mark.parametrize("node_cls", _ALL_ACTUATOR_NODES)
def test_actuator_node_subclasses_actuator(
    node_cls: type[ActuatorCapability],
) -> None:
    assert issubclass(node_cls, ActuatorCallOutPoint)


@pytest.mark.parametrize("node_cls", _ALL_ACTUATOR_NODES)
def test_actuator_node_output_keys_empty(
    node_cls: type[ActuatorCapability],
) -> None:
    assert node_cls.contract.outputs == {}


@pytest.mark.parametrize("node_cls", _ALL_ACTUATOR_NODES)
def test_actuator_node_has_blackboard_contract_docstring(
    node_cls: type[ActuatorCapability],
) -> None:
    assert "Blackboard contract" in _declared_doc(node_cls)


@pytest.mark.parametrize("node_cls", _ALL_ACTUATOR_NODES)
def test_actuator_node_is_behaviour(
    node_cls: type[ActuatorCapability],
) -> None:
    node = node_cls()
    assert isinstance(node, py_trees.behaviour.Behaviour)


def test_actuator_node_does_not_write_blackboard_on_success() -> None:
    """An Actuator cannot declare output keys, so it writes none (BT-18-028).

    A class that declares one is refused when it is created.  Contrast with
    Composer/Evaluator/Retriever nodes, which DO give their keys on *yes*.
    """
    from vultron.demo.fuzzer.base import AlwaysSucceed

    with refused_class("BT-18-028"):

        class _AlwaysSucceedActuator(ActuatorCallOutPoint, AlwaysSucceed):
            OUTPUT_PORTS = {
                "actuator_test_key": PortInformation(
                    data_type=str, required=True
                )
            }


# ---------------------------------------------------------------------------
# BT-18-001 behavior contracts — acquire_exploit nodes write typed values to
# the blackboard when ticked to SUCCESS inside a real py_trees Selector tree.
#
# EvaluateExploitStrategy (Collapse 1) is covered by its own tree test at
# test/core/behaviors/report/test_acquire_exploit_strategy_tree.py.
# The three nodes below are the remaining acquire_exploit call-out points
# with non-empty contract outputs: EvaluateExploitPriority (AlwaysSucceed base),
# DevelopExploit (OftenSucceed — deterministic wrapper required per BT Factory
# Determinism rule), and PurchaseExploit (RarelySucceed — same rule).
# ---------------------------------------------------------------------------


class _DeterministicDevelopExploit(DevelopExploit, _AlwaysSucceed):
    """DevelopExploit with AlwaysSucceed override for deterministic test ticks."""


class _DeterministicPurchaseExploit(PurchaseExploit, _AlwaysSucceed):
    """PurchaseExploit with AlwaysSucceed override for deterministic test ticks."""


def _make_always_succeed_selector(
    node: SynchronousCallOut,
) -> py_trees.composites.Selector:
    """Wrap *node* in a minimal Selector so setup_with_descendants() applies."""
    return py_trees.composites.Selector(
        name="TestSelector", memory=False, children=[node]
    )


_ACQUIRE_EXPLOIT_CONTRACT_NODES = [
    (EvaluateExploitPriority, "exploit_priority_verdict", str),
    (_DeterministicDevelopExploit, "developed_exploit_artifact", str),
    (_DeterministicPurchaseExploit, "purchase_exploit_verdict", str),
]


@pytest.mark.parametrize(
    ("node_cls", "output_key", "expected_type"),
    _ACQUIRE_EXPLOIT_CONTRACT_NODES,
)
def test_acquire_exploit_node_writes_blackboard_on_success(
    node_cls: type[
        EvaluateExploitPriority
        | _DeterministicDevelopExploit
        | _DeterministicPurchaseExploit
    ],
    output_key: str,
    expected_type: type[str],
) -> None:
    """BT-18-001: ticking a call-out point to SUCCESS writes the declared type.

    Creates a real Selector tree, ticks it once to SUCCESS, and asserts that
    the blackboard key holds an instance of the declared output type.
    Probabilistic nodes (DevelopExploit, PurchaseExploit) use deterministic
    subclasses that inherit the production contract but answer *yes* via
    AlwaysSucceed.
    """
    node = node_cls(node_cls.__name__)
    tree = _make_always_succeed_selector(SynchronousCallOut(node))
    tree.setup_with_descendants()
    tree.tick_once()

    assert tree.status == Status.SUCCESS
    assert f"/{output_key}" in py_trees.blackboard.Blackboard.storage
    val = py_trees.blackboard.Blackboard.storage[f"/{output_key}"]
    assert isinstance(val, expected_type)
