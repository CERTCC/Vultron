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

"""Tests for ``committing_actor_id``, the sync-log-entry verb's edge lookup.

The driving adapter finds the actor the commit runs as before any tree runs,
since the runner needs it to pick the tree's store and a trigger use case
reads no store before its tree runs (BT-25-009, ADR-0032).
"""

from collections.abc import Iterator

import pytest

from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.adapters.driving.fastapi.routers.demo_triggers.case_authority import (
    committing_actor_id,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronCanonicalEntryError, VultronNotFoundError
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_FOREIGN_CM_ID = "https://elsewhere.example/actors/other-cm"


@pytest.fixture
def actor_and_dl() -> Iterator[tuple[as_Service, SqliteDataLayer]]:
    actor = make(as_Service, name="Requester")
    reset_datalayer(actor.id_)
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor.id_)
    dl.clear_all()
    dl.create(actor)
    yield actor, dl
    dl.clear_all()
    reset_datalayer(actor.id_)


def _seed_case(
    dl: SqliteDataLayer, case_manager_id: str | None
) -> as_VulnerabilityCase:
    """A case managed by *case_manager_id*, or one with no roster at all.

    ``attributed_to`` mints the per-case genesis hash (CLP-08-005); it names
    no authority, so the rosterless case's names an actor hosted elsewhere.
    """
    case = make(
        as_VulnerabilityCase,
        name="Sync Case",
        attributed_to=case_manager_id or _FOREIGN_CM_ID,
    )
    if case_manager_id is not None:
        cm = make(
            as_CaseParticipant,
            attributed_to=case_manager_id,
            context=case.id_,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        case.actor_participant_index[case_manager_id] = cm.id_
        case.case_participants.append(cm.id_)
        dl.create(cm)
    dl.create(case)
    return case


@pytest.mark.spec("CM-24-001")
def test_a_hosted_case_manager_commits(
    actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    actor, dl = actor_and_dl
    cm_actor = make(as_Service, name="Hosted Case Manager")
    case = _seed_case(dl, cm_actor.id_)

    assert (
        committing_actor_id(actor.id_, case.id_, case.id_, dl) == cm_actor.id_
    )


def test_a_case_without_a_resolvable_authority_is_committed_by_the_requester(
    actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    actor, dl = actor_and_dl
    case = _seed_case(dl, None)

    assert committing_actor_id(actor.id_, case.id_, case.id_, dl) == actor.id_


@pytest.mark.spec("CLP-10-014")
def test_an_unhosted_case_manager_is_refused(
    actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """The case's CASE_MANAGER is on another container: no tree may run as
    it (BT-05-005, ADR-0109), so the edge refuses before any tree runs."""
    actor, dl = actor_and_dl
    case = _seed_case(dl, _FOREIGN_CM_ID)

    with pytest.raises(VultronCanonicalEntryError, match="not hosted on this"):
        committing_actor_id(actor.id_, case.id_, case.id_, dl)


def test_an_unknown_requester_is_not_found(
    actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    _, dl = actor_and_dl
    case = _seed_case(dl, None)

    with pytest.raises(VultronNotFoundError):
        committing_actor_id(
            "https://example.org/actors/nobody", case.id_, case.id_, dl
        )
