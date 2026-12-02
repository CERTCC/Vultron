"""Tests for vultron.demo.fuzzer.report_management.publication."""

import py_trees
import pytest

from test.support.call_out import tick_call_out
from vultron.demo.fuzzer.base import (
    AlmostAlwaysFail,
    AlmostAlwaysSucceed,
    AlwaysSucceed,
    OftenSucceed,
    UsuallyFail,
    UsuallySucceed,
    WeightedBehavior,
)
from vultron.demo.fuzzer.call_out_point import (
    ActuatorCallOutPoint,
    ComposerCallOutPoint,
    EvaluatorCallOutPoint,
)
from vultron.demo.fuzzer.report_management.publication import (
    AllPublished,
    DraftAdvisoryArtifact,
    ExploitReady,
    NoPublishExploit,
    NoPublishFix,
    NoPublishReport,
    PrepareExploit,
    PrepareFix,
    PrepareReport,
    PrioritizePublicationIntents,
    PublicationIntentsSet,
    Publish,
    ReprioritizeExploit,
    ReprioritizeFix,
    ReprioritizeReport,
    ReviewAdvisoryDraft,
    ReviseAdvisoryDraft,
    SubmitAdvisoryArtifact,
)

_ALL_NODES = [
    AllPublished,
    PublicationIntentsSet,
    PrioritizePublicationIntents,
    Publish,
    NoPublishExploit,
    ExploitReady,
    PrepareExploit,
    ReprioritizeExploit,
    NoPublishFix,
    PrepareFix,
    ReprioritizeFix,
    NoPublishReport,
    PrepareReport,
    ReprioritizeReport,
    # Production Collapse 4 nodes (ADR-0030 / BT-20-004)
    DraftAdvisoryArtifact,
    ReviewAdvisoryDraft,
    ReviseAdvisoryDraft,
    SubmitAdvisoryArtifact,
]


@pytest.mark.parametrize("node_cls", _ALL_NODES)
def test_node_is_behaviour(node_cls: type[WeightedBehavior]) -> None:
    """Each node must be a py_trees Behaviour."""
    node = node_cls()
    assert isinstance(node, py_trees.behaviour.Behaviour)


@pytest.mark.parametrize("node_cls", _ALL_NODES)
def test_node_has_docstring(node_cls: type[WeightedBehavior]) -> None:
    """Each node must have a non-empty docstring (BT-16-007)."""
    assert node_cls.__doc__
    assert node_cls.__doc__.strip()


@pytest.mark.parametrize("node_cls", _ALL_NODES)
def test_node_name_defaults_to_class_name(
    node_cls: type[WeightedBehavior],
) -> None:
    """Default name must be the class name."""
    node = node_cls()
    assert node.name == node_cls.__name__


@pytest.mark.parametrize("node_cls", _ALL_NODES)
def test_node_name_custom(node_cls: type[WeightedBehavior]) -> None:
    """Custom name must be respected."""
    node = node_cls(name="custom")
    assert node.name == "custom"


@pytest.mark.parametrize("node_cls", _ALL_NODES)
def test_update_returns_status(node_cls: type[WeightedBehavior]) -> None:
    """update() must return a valid py_trees Status."""
    node = node_cls()
    node.setup()
    status = tick_call_out(node)
    assert status in (
        py_trees.common.Status.SUCCESS,
        py_trees.common.Status.FAILURE,
        py_trees.common.Status.RUNNING,
    )


# --- Base type assertions ---


def test_all_published_base_type() -> None:
    assert issubclass(AllPublished, AlmostAlwaysFail)


def test_publication_intents_set_base_type() -> None:
    assert issubclass(PublicationIntentsSet, UsuallyFail)


def test_prioritize_publication_intents_base_type() -> None:
    assert issubclass(PrioritizePublicationIntents, AlwaysSucceed)


def test_prioritize_publication_intents_is_evaluator() -> None:
    """Surviving Collapse-2 Evaluator subclasses the Evaluator shape mixin."""
    from vultron.demo.fuzzer.call_out_point import EvaluatorCallOutPoint

    assert issubclass(PrioritizePublicationIntents, EvaluatorCallOutPoint)


def test_prioritize_publication_intents_output_is_structured_record() -> None:
    """AC-3: output key is the typed PublicationIntentDecision (not str)."""
    from vultron.core.behaviors.report.publication_intent import (
        INTENT_DECISION_KEY,
        PublicationIntentDecision,
    )

    output_keys = PrioritizePublicationIntents.contract.outputs
    assert INTENT_DECISION_KEY in output_keys
    assert output_keys[INTENT_DECISION_KEY] is PublicationIntentDecision
    assert "publication_intents_verdict" not in output_keys


def test_publish_base_type() -> None:
    assert issubclass(Publish, AlmostAlwaysSucceed)


def test_no_publish_exploit_base_type() -> None:
    assert issubclass(NoPublishExploit, UsuallySucceed)


def test_exploit_ready_base_type() -> None:
    assert issubclass(ExploitReady, OftenSucceed)


def test_prepare_exploit_base_type() -> None:
    assert issubclass(PrepareExploit, AlmostAlwaysSucceed)


def test_prepare_exploit_is_composer() -> None:
    assert issubclass(PrepareExploit, ComposerCallOutPoint)


def test_prepare_exploit_output_keys_declared() -> None:
    assert "prepared_exploit_artifact" in PrepareExploit.contract.outputs


def test_prepare_exploit_output_key_type_is_str() -> None:
    assert PrepareExploit.contract.outputs["prepared_exploit_artifact"] is str


def test_prepare_exploit_docstring_has_blackboard_contract() -> None:
    declaration = PrepareExploit.declaration()
    assert declaration is not None
    assert "Blackboard contract" in (declaration.__doc__ or "")


def test_reprioritize_exploit_base_type() -> None:
    assert issubclass(ReprioritizeExploit, AlwaysSucceed)


def test_no_publish_fix_base_type() -> None:
    assert issubclass(NoPublishFix, AlmostAlwaysFail)


def test_prepare_fix_base_type() -> None:
    assert issubclass(PrepareFix, AlmostAlwaysSucceed)


def test_prepare_fix_is_composer() -> None:
    assert issubclass(PrepareFix, ComposerCallOutPoint)


def test_prepare_fix_output_keys_declared() -> None:
    assert "prepared_fix_artifact" in PrepareFix.contract.outputs


def test_prepare_fix_output_key_type_is_str() -> None:
    assert PrepareFix.contract.outputs["prepared_fix_artifact"] is str


def test_prepare_fix_docstring_has_blackboard_contract() -> None:
    declaration = PrepareFix.declaration()
    assert declaration is not None
    assert "Blackboard contract" in (declaration.__doc__ or "")


def test_reprioritize_fix_base_type() -> None:
    assert issubclass(ReprioritizeFix, AlwaysSucceed)


def test_no_publish_report_base_type() -> None:
    assert issubclass(NoPublishReport, AlmostAlwaysFail)


def test_prepare_report_base_type() -> None:
    assert issubclass(PrepareReport, AlmostAlwaysSucceed)


def test_reprioritize_report_base_type() -> None:
    assert issubclass(ReprioritizeReport, AlwaysSucceed)


# --- Success rate assertions ---


def test_all_published_success_rate() -> None:
    assert AllPublished.success_rate == pytest.approx(0.10)


def test_publication_intents_set_success_rate() -> None:
    assert PublicationIntentsSet.success_rate == pytest.approx(0.25)


def test_prioritize_publication_intents_success_rate() -> None:
    assert PrioritizePublicationIntents.success_rate == pytest.approx(1.0)


def test_publish_success_rate() -> None:
    assert Publish.success_rate == pytest.approx(0.90)


def test_no_publish_exploit_success_rate() -> None:
    assert NoPublishExploit.success_rate == pytest.approx(0.75)


def test_exploit_ready_success_rate() -> None:
    assert ExploitReady.success_rate == pytest.approx(0.70)


def test_prepare_exploit_success_rate() -> None:
    assert PrepareExploit.success_rate == pytest.approx(0.90)


def test_reprioritize_exploit_success_rate() -> None:
    assert ReprioritizeExploit.success_rate == pytest.approx(1.0)


def test_no_publish_fix_success_rate() -> None:
    assert NoPublishFix.success_rate == pytest.approx(0.10)


def test_prepare_fix_success_rate() -> None:
    assert PrepareFix.success_rate == pytest.approx(0.90)


def test_reprioritize_fix_success_rate() -> None:
    assert ReprioritizeFix.success_rate == pytest.approx(1.0)


def test_no_publish_report_success_rate() -> None:
    assert NoPublishReport.success_rate == pytest.approx(0.10)


def test_prepare_report_success_rate() -> None:
    assert PrepareReport.success_rate == pytest.approx(0.90)


def test_reprioritize_report_success_rate() -> None:
    assert ReprioritizeReport.success_rate == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# Production Collapse 4 nodes (ADR-0030 / BT-20-004)
# ---------------------------------------------------------------------------


def test_draft_advisory_artifact_is_composer() -> None:
    assert issubclass(DraftAdvisoryArtifact, ComposerCallOutPoint)


def test_draft_advisory_artifact_base_type() -> None:
    assert issubclass(DraftAdvisoryArtifact, AlmostAlwaysSucceed)


def test_draft_advisory_artifact_success_rate() -> None:
    assert DraftAdvisoryArtifact.success_rate == pytest.approx(0.90)


def test_draft_advisory_artifact_output_key_declared() -> None:
    from vultron.core.behaviors.report.publish_artifact_tree import (
        DRAFT_ARTIFACT_KEY,
    )

    assert DRAFT_ARTIFACT_KEY in DraftAdvisoryArtifact.contract.outputs


def test_draft_advisory_artifact_output_key_type_is_str() -> None:
    from vultron.core.behaviors.report.publish_artifact_tree import (
        DRAFT_ARTIFACT_KEY,
    )

    assert DraftAdvisoryArtifact.contract.outputs[DRAFT_ARTIFACT_KEY] is str


def test_review_advisory_draft_is_evaluator() -> None:
    assert issubclass(ReviewAdvisoryDraft, EvaluatorCallOutPoint)


def test_review_advisory_draft_base_type() -> None:
    assert issubclass(ReviewAdvisoryDraft, AlwaysSucceed)


def test_review_advisory_draft_success_rate() -> None:
    assert ReviewAdvisoryDraft.success_rate == pytest.approx(1.0)


def test_review_advisory_draft_output_key_declared() -> None:
    from vultron.core.behaviors.report.publish_artifact_tree import (
        REVIEW_DECISION_KEY,
        AdvisoryReviewDecision,
    )

    assert REVIEW_DECISION_KEY in ReviewAdvisoryDraft.contract.outputs
    assert (
        ReviewAdvisoryDraft.contract.outputs[REVIEW_DECISION_KEY]
        is AdvisoryReviewDecision
    )


def test_revise_advisory_draft_is_composer() -> None:
    assert issubclass(ReviseAdvisoryDraft, ComposerCallOutPoint)


def test_revise_advisory_draft_base_type() -> None:
    assert issubclass(ReviseAdvisoryDraft, AlmostAlwaysSucceed)


def test_revise_advisory_draft_success_rate() -> None:
    assert ReviseAdvisoryDraft.success_rate == pytest.approx(0.90)


def test_revise_advisory_draft_output_key_declared() -> None:
    from vultron.core.behaviors.report.publish_artifact_tree import (
        DRAFT_ARTIFACT_KEY,
    )

    assert DRAFT_ARTIFACT_KEY in ReviseAdvisoryDraft.contract.outputs


def test_submit_advisory_artifact_is_actuator() -> None:
    assert issubclass(SubmitAdvisoryArtifact, ActuatorCallOutPoint)


def test_submit_advisory_artifact_base_type() -> None:
    assert issubclass(SubmitAdvisoryArtifact, AlmostAlwaysSucceed)


def test_submit_advisory_artifact_success_rate() -> None:
    assert SubmitAdvisoryArtifact.success_rate == pytest.approx(0.90)


def test_submit_advisory_artifact_no_output_keys() -> None:
    """Actuator is a side-effect node — it declares no output keys."""
    assert SubmitAdvisoryArtifact.contract.outputs == {}
