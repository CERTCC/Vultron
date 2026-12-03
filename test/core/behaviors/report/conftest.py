"""
Fixtures for test/core/behaviors/report tests.

Imports as_VulnerabilityCase (and related wire-layer types) as a side effect so
that the global vocabulary registry is populated before any test in this
directory runs.  Without this import the registry may be empty when tests run
in isolation, causing TinyDB's record_to_object() to fall back to returning a
raw Document instead of a deserialized domain object.
"""

import pytest

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.objects import make
from test.support.participant_status import advance_participant_rm
from test.support.received import MakePayload, received_event
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.report import VulnerabilityReport
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole

# imported for vocabulary registration side-effect
from vultron.wire.as2.vocab.objects.vulnerability_case import (  # noqa: F401
    as_VulnerabilityCase,
)


@pytest.fixture
def case_with_participant(
    bt_scenario: BTTestScenario,
    report: VulnerabilityReport,
    actor: VultronService,
) -> VulnerabilityCase:
    """A VulnerabilityCase in which ``actor`` is a participant at RM.RECEIVED.

    This is the shape a real case replica has once ``Create(VulnerabilityCase)``
    has been delivered to this actor's own store (ADR-0041, CBT-01-002): the case
    is present *and* the actor appears in ``actor_participant_index``.  Both
    halves are required for the case-scoped ``RM.VALID`` transition, so nodes and
    trees that reach RM.VALID need this fixture rather than a bare case
    (ISSUE-2548).  ``RM.RECEIVED`` is the state a receiver holds before
    ``validate-report`` runs, making ``RECEIVED → VALID`` a legal move.
    """
    obj = make(
        VulnerabilityCase,
        name="Test Case for TEST-001",
        vulnerability_reports=[report.id_],
        attributed_to=actor.id_,
    )
    participant = make(
        CaseParticipant,
        id_=f"{obj.id_}/participants/vendor",
        attributed_to=actor.id_,
        context=obj.id_,
        case_roles=[CVDRole.VENDOR],
    )
    advance_participant_rm(participant, RM.RECEIVED, actor.id_, obj.id_)
    obj.add_participant(participant)
    bt_scenario.dl.create(participant)
    bt_scenario.dl.create(obj)
    return obj


@pytest.fixture
def make_payload() -> MakePayload:
    """Return a helper that extracts the received event for an AS2 activity."""
    return received_event
