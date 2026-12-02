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
failure, so the handler must raise ``VultronBTInternalError`` instead.  Today
the node's broad ``except Exception`` in ``update()`` turns the fault into a
bare ``FAILURE``, which the verdict reading takes for a refusal (#3768): the
test is a strict ``xfail`` until that contract is fixed.
"""

from typing import Any

import pytest
from sqlalchemy.exc import OperationalError

from test.core.use_cases.received import test_note
from test.support.act_runner import run_in_act
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.use_cases.received.note import AddNoteToCaseReceivedUseCase
from vultron.errors import VultronBTInternalError
from vultron.wire.as2.factories import add_note_to_case_activity
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

_CASE_ACTOR = "https://example.org/cases/case_ie1/actor"
_CASE_ID = "https://example.org/cases/case_ie1"
_NOTE_ID = "https://example.org/notes/note-ie1"


def _add_note_with_failing_note_save(make_payload: Any) -> Any:
    """Run a CASE_MANAGER's ``Add(Note)`` whose note save hits a store fault."""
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

    def save(obj: Any, *args: Any, **kwargs: Any) -> Any:
        if getattr(obj, "id_", None) == _NOTE_ID:
            raise OperationalError(
                "INSERT", {}, Exception("database is locked")
            )
        return real_save(obj, *args, **kwargs)

    dl.save = save  # type: ignore[method-assign]
    return run_in_act(
        AddNoteToCaseReceivedUseCase(
            dl,
            event,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
    )


@pytest.mark.spec("HP-01-003")
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="#3768: SaveNoteNode's broad catch turns the store fault into a"
    " refusal",
)
def test_a_store_fault_saving_the_note_raises_instead_of_refusing(
    make_payload: Any,
) -> None:
    with pytest.raises(VultronBTInternalError):
        result = _add_note_with_failing_note_save(make_payload)
        assert result.disposition is not HandlerDisposition.REFUSED, (
            f"store fault reported to the sender as a refusal: {result.reason}"
        )
