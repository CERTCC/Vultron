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

"""The demo seeder's active embargo follows EP-04, not a field default.

``seed_case_participants_for_demo`` compensates for the CaseProposal round
trip and seeds the embargo ``InitializeDefaultEmbargoNode`` would have
created.  With ``EmbargoEvent.end_time`` required (#3404) the seeder has to
state a duration, and the one it states is resolved the same way the tree
resolves it: the ``embargo_policy`` on the owner's profile if it has one,
otherwise the protocol default (EP-04-005, EP-04-006).  The tree reads that
profile from the received Create (CP-01-010); the seeder, which has no
Create, reads the owner's own record from the store it seeds.
"""

from collections.abc import Generator
from datetime import timedelta
from typing import cast

import pytest

from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.config.app import get_config
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_policy import EmbargoPolicy
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import EmbargoConsentState
from vultron.demo.helpers.seeding import seed_case_participants_for_demo
from vultron.errors import VultronOwnRecordMissingError

_TOLERANCE = timedelta(seconds=2)


@pytest.fixture
def owner_and_dl() -> Generator[tuple[VultronService, SqliteDataLayer]]:
    owner = make(VultronService, name="Seeded Vendor")
    reset_datalayer(owner.id_)
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=owner.id_)
    dl.clear_all()
    dl.create(owner)
    try:
        yield owner, dl
    finally:
        dl.close()
        reset_datalayer(owner.id_)


def _seed(owner: VultronService, dl: SqliteDataLayer) -> EmbargoEvent:
    case = make(VulnerabilityCase, name="Seeded case", attributed_to=owner.id_)
    dl.create(case)
    seed_case_participants_for_demo(
        case_id=case.id_,
        vendor_actor_id=owner.id_,
        reporter_actor_id=None,
        report_id=None,
        dl=dl,
    )
    stored = cast(VulnerabilityCase, dl.read(case.id_))
    assert stored.current_status.em.state == EM.ACTIVE
    embargo_id = stored.active_embargo_id
    assert embargo_id is not None
    embargo = dl.read(embargo_id)
    assert isinstance(embargo, EmbargoEvent)
    return embargo


def _duration(embargo: EmbargoEvent) -> timedelta:
    assert embargo.start_time is not None
    return embargo.end_time - embargo.start_time


@pytest.mark.spec("EP-04-005")
@pytest.mark.spec("EP-04-010")
def test_seeded_embargo_without_policies_uses_the_protocol_default(
    owner_and_dl: tuple[VultronService, SqliteDataLayer],
) -> None:
    """No published policy and no proposal: the protocol default applies."""
    owner, dl = owner_and_dl
    embargo = _seed(owner, dl)

    expected = get_config().actor.protocol_default_embargo_duration
    assert abs(_duration(embargo) - expected) <= _TOLERANCE


def _with_policy(owner: VultronService, days: int) -> VultronService:
    return owner.model_copy(
        update={
            "embargo_policy": make(
                EmbargoPolicy,
                attributed_to=owner.id_,
                preferred_duration=timedelta(days=days),
            )
        }
    )


@pytest.mark.spec("EP-04-006")
@pytest.mark.spec("EP-01-004")
def test_seeded_embargo_uses_the_owners_profile_policy(
    owner_and_dl: tuple[VultronService, SqliteDataLayer],
) -> None:
    """A published actor default is the candidate; the protocol default is not."""
    owner, dl = owner_and_dl
    dl.save(_with_policy(owner, 30))
    embargo = _seed(owner, dl)

    assert abs(_duration(embargo) - timedelta(days=30)) <= _TOLERANCE


@pytest.mark.spec("EP-04-006")
def test_a_policy_record_beside_the_profile_is_not_the_actor_default(
    owner_and_dl: tuple[VultronService, SqliteDataLayer],
) -> None:
    """A free-standing ``EmbargoPolicy`` is not read: only the profile field.

    The store-wide policy scan is retired (#4027), so a record naming the
    owner that the profile does not carry leaves the protocol default.
    """
    owner, dl = owner_and_dl
    dl.create(
        make(
            EmbargoPolicy,
            attributed_to=owner.id_,
            preferred_duration=timedelta(days=30),
        )
    )
    embargo = _seed(owner, dl)

    expected = get_config().actor.protocol_default_embargo_duration
    assert abs(_duration(embargo) - expected) <= _TOLERANCE


@pytest.mark.spec("EP-04-006")
@pytest.mark.spec("CP-09-001")
def test_seeded_embargo_uses_the_owners_policy_not_the_store_actors() -> None:
    """The owner is the case's ``attributed_to``, not the store's actor.

    The case is attributed to the vendor (CP-09-001), so the vendor's profile
    policy is the actor default and the store actor's own is not.
    """
    store_actor = make(VultronService, name="Case Actor")
    vendor = make(VultronService, name="Seeded Vendor")
    reset_datalayer(store_actor.id_)
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=store_actor.id_)
    dl.clear_all()
    try:
        dl.create(_with_policy(store_actor, 5))
        dl.create(_with_policy(vendor, 30))
        embargo = _seed(vendor, dl)
    finally:
        dl.close()
        reset_datalayer(store_actor.id_)

    assert abs(_duration(embargo) - timedelta(days=30)) <= _TOLERANCE


def test_seeding_without_the_owners_profile_raises(
    owner_and_dl: tuple[VultronService, SqliteDataLayer],
) -> None:
    """No owner record means no profile to read the default from: raise.

    The owner is the seeding actor's own record, so the miss is internal
    (#6922)."""
    _, dl = owner_and_dl
    stranger = make(VultronService, name="Not stored")
    with pytest.raises(VultronOwnRecordMissingError):
        _seed(stranger, dl)


@pytest.mark.spec("EMB-18-001")
@pytest.mark.spec("CM-14-005")
def test_seeded_embargo_records_the_owners_consent(
    owner_and_dl: tuple[VultronService, SqliteDataLayer],
) -> None:
    """The seed goes through ``EmbargoLifecycle`` (#4144).

    The creation-time write records the owner's consent, so the owner is
    a signatory (``AGREED``) to the seeded embargo, as on a case the tree created.
    """
    owner, dl = owner_and_dl
    embargo = _seed(owner, dl)

    stored = cast(VulnerabilityCase, dl.read(embargo.context))
    participant = dl.read(stored.actor_participant_index[owner.id_])
    assert isinstance(participant, CaseParticipant)
    assert participant.consent_for(embargo.id_) == EmbargoConsentState.AGREED
    assert participant.is_signatory(stored.active_embargo_id)


@pytest.mark.spec("BT-10-002")
@pytest.mark.spec("BT-10-007")
def test_seeded_case_actor_is_a_plain_service_not_a_per_case_object(
    owner_and_dl: tuple[VultronService, SqliteDataLayer],
) -> None:
    """The seeded case actor names no case and no author (ADR-0088, #4612).

    One actor per container enacts CASE_MANAGER for every case, so its record
    carries neither a ``context`` naming the case nor an ``attributed_to``.
    """
    owner, dl = owner_and_dl
    embargo = _seed(owner, dl)
    stored = cast(VulnerabilityCase, dl.read(embargo.context))
    seated = set(stored.actor_participant_index) - {owner.id_}
    assert len(seated) == 1, seated
    (case_actor_id,) = seated

    case_actor = dl.clone_for_actor(case_actor_id).read(case_actor_id)

    assert type(case_actor) is VultronService
    assert case_actor.name == "CaseActor"
    assert case_actor.context is None
    assert case_actor.attributed_to is None
