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

"""Note-domain trigger activity construction for TriggerActivityAdapter."""

import logging
from datetime import datetime

from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import OUTBOUND_DUMP_KWARGS
from vultron.core.models.activity_ids import derived_activity_id
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.ports.case_persistence import CasePersistence
from vultron.errors import (
    VultronAlreadyExistsError,
    VultronOwnRecordMissingError,
)
from vultron.wire.as2.factories import (
    add_note_to_case_activity,
)
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

from ._base import _addressing, _already_sealed, _create_and_seal

logger = logging.getLogger(__name__)


def _note_for_wire(dl: CasePersistence, note_id: str) -> as_Note:
    """Return the stored note *note_id* as the wire ``as_Note`` activities carry.

    Note is unpaired AS2 vocabulary: ``as_Note`` is a wire class of its own, so
    the core ``VultronNote`` that ``dl.read()`` returns for a stored note
    (DL-05-001) is not what ``_AddNoteToCaseActivity``'s ``as_Note``-typed
    ``object`` field accepts, although a generic ``as_Add`` admits any
    ``CoreObject``. ``Create`` gets the same wire note so the two agree. The translation
    belongs here on the adapter side (ARCH-20-001) and goes through the core
    object's AS2 rendering (ARCH-25-001, ADR-0099).

    Raises:
        VultronOwnRecordMissingError: when no object is stored under *note_id*, a
            note this act created (#6922).
        VultronValidationError: when the stored object is not a ``CoreObject``
            and so has no AS2 rendering.
        pydantic.ValidationError: when the stored object renders to something
            ``as_Note`` refuses (it is not a note).
    """
    stored = dl.read(note_id)
    if stored is None:
        raise VultronOwnRecordMissingError("Note", note_id)
    if isinstance(stored, as_Note):
        return stored
    return as_Note.model_validate(As2WireRenderAdapter().render(stored))


class _NotesMixin:
    """Trigger activity methods for Note objects."""

    _dl: CaseOutboxPersistence

    def create_note(
        self,
        name: str,
        content: str,
        context_id: str,
        attributed_to: str,
        in_reply_to: str | None = None,
        note_id: str | None = None,
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist a Note object; return ``(note_id, note_dict)``.

        The note is authored at *at*, the act's instant (ADR-0176).

        A *note_id* the caller derived names the note a re-run's first run
        stored, so the note stored is handed back as it is and nothing is
        stored twice (ID-04-004).  Without one the id is minted.
        """
        if note_id is not None and self._dl.read(note_id) is not None:
            stored = _note_for_wire(self._dl, note_id)
            logger.debug(
                "create_note: note '%s' is already stored; returning it",
                note_id,
            )
            return note_id, stored.model_dump_json(**OUTBOUND_DUMP_KWARGS)
        note = as_Note(
            name=name,
            content=content,
            context=context_id,
            attributed_to=attributed_to,
            in_reply_to=in_reply_to,
            published=at,
            updated=at,
        )
        if note_id is not None:
            note = note.model_copy(update={"id_": note_id})
        try:
            self._dl.create(note)
        except VultronAlreadyExistsError:
            logger.warning(
                "create_note: note '%s' already exists — skipping", note.id_
            )
        return note.id_, note.model_dump_json(**OUTBOUND_DUMP_KWARGS)

    def add_note_to_case(
        self,
        note_id: str,
        case_id: str,
        actor: str,
        to: list[str] | None = None,
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist an ``Add(Note)[target=VulnerabilityCase]`` activity.

        The ``Add`` carries the stored note inline as its ``object``, so the
        receiver gets the note itself and not a URI it cannot dereference
        (VAM-01-015).  The id is derived from *actor* and the note, because
        one note is attached once: a re-run hands back the body the first run
        sealed rather than queuing a second ``Add`` (ID-04-004, OX-06-002).

        Returns ``(activity_id, activity_body)``.

        Raises:
            VultronOwnRecordMissingError: when *note_id* is not in the DataLayer.
        """
        activity_id = derived_activity_id("note-added", actor, note_id)
        sealed = _already_sealed(self._dl, activity_id)
        if sealed is not None:
            return sealed
        activity = add_note_to_case_activity(
            note=_note_for_wire(self._dl, note_id),
            target=case_id,
            **_addressing(actor, to, activity_id),
            at=at,
        )
        return _create_and_seal(self._dl, activity, "add_note_to_case")
