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
"""A local fault inside a received tree's node raises; it is never a refusal.

A handler reports ``REFUSED`` only when it rejected the inbound assertion
(HP-01-003, ADR-0095).  A DataLayer fault inside a node is the receiver's own
failure, so the node lets it leave the tree, ``BTBridge`` marks it as
internal, and the handler raises ``VultronBTInternalError`` instead
(BTND-09-004, ADR-0223).
"""

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError

from test.core.use_cases.received import test_note
from test.support.act_runner import run_in_act
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.use_cases.received.note import AddNoteToCaseReceivedUseCase
from vultron.errors import (
    VultronBTInternalError,
    VultronConfigError,
    VultronValidationError,
)
from vultron.wire.as2.factories import add_note_to_case_activity
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

_CASE_ACTOR = "https://example.org/cases/case_ie1/actor"
_CASE_ID = "https://example.org/cases/case_ie1"
_NOTE_ID = "https://example.org/notes/note-ie1"


def _add_note_with_failing_note_save(
    make_payload: Callable[..., Any], error: Exception | None = None
) -> HandlerResult:
    """Run a CASE_MANAGER's ``Add(Note)`` whose note save raises *error*.

    A store fault ("database is locked") when *error* is not given.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR)
    case = test_note.TestNoteUseCases()._setup_case_with_case_manager(
        dl, _CASE_ID, _CASE_ACTOR
    )
    note = make(
        as_Note, id_=_NOTE_ID, content="Carried inline", context=_CASE_ID
    )
    event = make_payload(
        add_note_to_case_activity(
            note,
            target=case,
            actor="https://example.org/users/finder",
            to=[dl.actor_id],
            at=authored_at(),
        ),
        receiving_actor_id=_CASE_ACTOR,
        at=dl,
    )

    real_save = dl.save

    def save(obj: PersistableModel, *args: Any, **kwargs: Any) -> None:
        if getattr(obj, "id_", None) == _NOTE_ID:
            raise error or OperationalError(
                "INSERT", {}, Exception("database is locked")
            )
        return real_save(obj, *args, **kwargs)

    dl.save = save
    return run_in_act(
        AddNoteToCaseReceivedUseCase(
            dl,
            event,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
    )


@pytest.mark.spec("HP-01-003")
def test_a_store_fault_saving_the_note_raises_instead_of_refusing(
    make_payload: Callable[..., Any],
) -> None:
    with pytest.raises(VultronBTInternalError, match="database is locked"):
        _add_note_with_failing_note_save(make_payload)


@pytest.mark.spec("BTND-09-004")
@pytest.mark.spec("HP-01-003")
def test_a_non_refusal_vultron_error_saving_the_note_raises(
    make_payload: Callable[..., Any],
) -> None:
    """A ``VultronError`` that is not a refusal is our fault, never the sender's."""
    with pytest.raises(VultronBTInternalError, match="VultronConfigError"):
        _add_note_with_failing_note_save(
            make_payload, VultronConfigError("the store's setting is unusable")
        )


@pytest.mark.spec("BTND-09-004")
def test_a_refusal_saving_the_note_still_refuses_it(
    make_payload: Callable[..., Any],
) -> None:
    """A ``VultronRefusalError`` leaving the tree is still ``REFUSED``."""
    result = _add_note_with_failing_note_save(
        make_payload, VultronValidationError("the note is invalid")
    )

    assert result.disposition is HandlerDisposition.REFUSED
