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


"""Hold a received case's active embargo before the case is saved (EMB-18-003).

A case that names an embargo its store cannot read breaks the invariant the
EP-05-001/EP-05-003 comparison rests on, so every path that saves a received case —
the announce seed and the create replica store — calls
:func:`store_carried_embargo` *first*.  It stores the
``EmbargoEvent`` the sender carried inline (``_case_for_wire``, AKM-02-004)
and refuses a bare reference the store lacks, rather than letting the case
land pointing at nothing.

Without the stored record a replica held a case pointing at an object it
could not read: the manager's teardown then failed to announce
(``terminate_embargo`` reads the ``EmbargoEvent`` first and raised), and every
participant kept an embargo already torn down, with EM stuck at ACTIVE.

:func:`carried_entry_embargo` and :func:`entry_embargo` are the same rule for
a ledger entry that names an embargo, for the replica slots that apply it.
Every path checks the inline copy and the record already held under its id
alike (:func:`hold_embargo_for_case` for a case, EMB-18-004): its ``context``
must be the case or one of the case's reports (EP-04-009, EP-04-021).
"""

from datetime import datetime

from pydantic import ValidationError

from vultron.core.models._helpers import project_wire_snapshot_to_core
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.ports.datalayer import DataLayer
from vultron.core.services.embargo_ordering import read_embargo_event
from vultron.core.states.embargo_register import (
    ACTIVATED_REGISTER_STATUSES,
)
from vultron.errors import VultronNotFoundError, VultronValidationError


def store_carried_embargo(
    case_obj: VulnerabilityCase, store: CasePersistence | DataLayer
) -> None:
    """Make the embargo *case_obj* names readable in *store*, or raise.

    The embargo in force, which the register holds whole (ADR-0202), is
    stored as its own record when *store* does not hold it yet.  The
    named embargo is read back through :func:`read_embargo_event`, so a
    caller that saves the case afterwards never writes a dangling
    ``active_embargo``.  A case with no active embargo needs nothing.

    An inline embargo whose ``context`` is not *case_obj* is refused before
    anything is written: a first write wins, so a sender must not be able to
    plant another case's embargo under an id that case will later name.  The
    record *store* already holds under the named id is checked the same way.  An
    embargo about one of *case_obj*'s reports counts as the case's: a
    Reporter's proposal names its report until the case exists (EP-04-009,
    EMB-18-004).

    Raises:
        VultronValidationError: If the held record is not an
            ``EmbargoEvent``, or the inline embargo or the held record
            belongs to another case.
    """
    if (named := _named_embargo(case_obj)) is not None:
        hold_embargo_for_case(store, case_obj, named)


def start_held_embargo(
    store: CasePersistence | DataLayer, embargo_id: str, accepted_at: datetime
) -> None:
    """Store the held embargo *embargo_id* starting at *accepted_at*.

    An activation sets the embargo's start to the moment it was accepted
    (VP-05-003).  The held record follows its register entry, on the
    CASE_MANAGER and on every replica, so every node holds the same record
    and a later ``Update`` carrying it states that start.  Writes nothing
    when the record already starts then, at the same offset.

    Raises:
        VultronNotFoundError: *store* holds no record under *embargo_id*.
        VultronNotAnEmbargoError: the record is not an ``EmbargoEvent``.
    """
    held = read_embargo_event(store, embargo_id)
    if not _starts_as_sent(held.start_time, accepted_at):
        store.save(held.with_register_state(start_time=accepted_at))


def _starts_as_sent(start: datetime | None, accepted_at: datetime) -> bool:
    """Whether *start* is *accepted_at*, at the offset it was sent with.

    One instant at another offset is not the same stored string, so a held
    record so stated is rewritten: every node stores one string for the
    start (CS-13-005, CS-13-007).
    """
    return (
        start is not None
        and start == accepted_at
        and start.utcoffset() == accepted_at.utcoffset()
    )


def start_held_embargoes_as_registered(
    store: CasePersistence | DataLayer, case: VulnerabilityCase
) -> None:
    """Start each held record of *case*'s activated embargoes as its entry does.

    A case copy carries its register, each activated entry starting at the
    moment it was accepted (VP-05-003).  A replica adopting the copy may
    hold an embargo's record from before its activation, the proposal's
    start still on it, and the activation entry the copy reflects is a
    no-op there (SYNC-16-023), so :func:`start_held_embargo` would never
    run for it.  This restarts each such record, so the replica holds the
    record every other node holds.  A record *store* does not hold is
    left absent; one already starting then is not written.

    Raises:
        VultronNotAnEmbargoError: a record held under an entry's id is not
            an ``EmbargoEvent``.
    """
    for entry in case.embargo_register:
        if (
            entry.status in ACTIVATED_REGISTER_STATUSES
            and entry.start_time is not None
            and store.read(entry.id_) is not None
        ):
            start_held_embargo(store, entry.id_, entry.start_time)


def _named_embargo(case_obj: object) -> EmbargoEvent | None:
    """The embargo in force *case_obj*'s register holds, or ``None``.

    The register holds each embargo whole (ADR-0202).
    """
    # A received event's ``case`` property is a cast, so the object handed
    # in may be a bare reference stub with no case fields.
    if not isinstance(case_obj, VulnerabilityCase):
        return None
    return case_obj.active_embargo


def create_held_embargo(
    store: CasePersistence | DataLayer, embargo: EmbargoEvent
) -> None:
    """Create *embargo*'s held record: its terms, with no register state.

    The register's copy carries the embargo's ``status``, ``replaces`` and
    ``termination``; the held record never does, so every store holds the
    same record for one embargo (ADR-0202).

    Raises:
        VultronAlreadyExistsError: *store* already holds a record under
            *embargo*'s id.
    """
    store.create(embargo.with_register_state())


def hold_embargo_for_case(
    store: CasePersistence | DataLayer,
    case: VulnerabilityCase,
    embargo: EmbargoEvent | str,
) -> EmbargoEvent:
    """Hold *embargo* in *store* as *case*'s, and return the held record.

    An inline ``EmbargoEvent`` is stored, as its terms with no register
    state, when *store* lacks it; a bare id must already resolve.  The
    inline copy and the held record must both be *case*'s, about *case* or
    one of its reports (EMB-18-004), and the inline copy is checked before
    anything is written.

    Raises:
        VultronNotFoundError: *embargo* is a bare id *store* does not hold.
        VultronValidationError: the inline copy or the held record belongs
            to another case, or the held record is not an ``EmbargoEvent``.
    """
    record, held = _vet_embargo_for_case(store, case, embargo)
    if held:
        return record
    create_held_embargo(store, record)
    return _held_embargo(store, _case_subjects(case), case.id_, record.id_)


def embargo_for_case(
    store: CasePersistence | DataLayer,
    case: VulnerabilityCase,
    embargo: EmbargoEvent | str,
) -> EmbargoEvent:
    """The record :func:`hold_embargo_for_case` would hold, writing nothing.

    The stored record when *store* holds one, else the inline copy, checked
    as that function checks them (EMB-18-003, EMB-18-004): a reading of the
    embargo a notice names before anything is written.

    Raises:
        As :func:`hold_embargo_for_case`.
    """
    return _vet_embargo_for_case(store, case, embargo)[0]


def _vet_embargo_for_case(
    store: CasePersistence | DataLayer,
    case: VulnerabilityCase,
    embargo: EmbargoEvent | str,
) -> tuple[EmbargoEvent, bool]:
    """Check *embargo* is *case*'s, writing nothing.

    Returns the record *store* holds under its id and ``True``, or, for an
    inline copy *store* lacks, that copy and ``False``.

    Raises:
        As :func:`hold_embargo_for_case`.
    """
    subjects = _case_subjects(case)
    if isinstance(embargo, EmbargoEvent):
        _require_this_case(subjects, case.id_, embargo.id_, embargo.context)
        if store.read(embargo.id_) is None:
            return embargo, False
        embargo_id = embargo.id_
    else:
        embargo_id = embargo
    return _held_embargo(store, subjects, case.id_, embargo_id), True


def _held_embargo(
    store: CasePersistence | DataLayer,
    subjects: frozenset[str],
    case_id: str,
    embargo_id: str,
) -> EmbargoEvent:
    """The ``EmbargoEvent`` *store* holds under *embargo_id*, for the case.

    The record a case would name is the stored one, so its ``context`` is
    checked as an inline copy's is (EMB-18-004): it must be one of
    *subjects*, the case or a report it holds, since a Reporter's proposal
    names its report before the case exists and keeps its id once it is
    about the case (EP-04-004, EP-04-009).  Writes nothing.

    Raises:
        VultronNotFoundError: *store* holds no record under *embargo_id*.
        VultronValidationError: the held record is not an ``EmbargoEvent``,
            or its ``context`` is not one of *subjects*.
    """
    embargo = read_embargo_event(store, embargo_id)
    _require_this_case(subjects, case_id, embargo_id, embargo.context)
    return embargo


def _case_subjects(case: VulnerabilityCase) -> frozenset[str]:
    """The ``context`` values an embargo of *case* may carry (EP-04-009)."""
    reports = (
        r if isinstance(r, str) else r.id_ for r in case.vulnerability_reports
    )
    return frozenset((case.id_, *reports))


def _require_this_case(
    subjects: frozenset[str], case_id: str, embargo_id: str, context: object
) -> None:
    if context not in subjects:
        raise VultronValidationError(
            f"Case '{case_id}' names embargo '{embargo_id}' whose context is"
            f" '{context}', neither this case nor one of its reports."
        )


def _entry_subjects(
    store: CasePersistence | DataLayer, case_id: str
) -> frozenset[str]:
    """The ``context`` values a ledger entry's embargo may carry.

    The reports come from the replica's stored case.  A store that does not
    hold the case yet knows no report of it, so the entry's embargo must
    name the case itself.
    """
    case = store.read(case_id)
    if isinstance(case, VulnerabilityCase):
        return _case_subjects(case)
    return frozenset((case_id,))


def _entry_embargo_id(case_id: str, embargo_data: object) -> str:
    embargo_id = (
        embargo_data.get("id") or embargo_data.get("id_")
        if isinstance(embargo_data, dict)
        else embargo_data
    )
    if not isinstance(embargo_id, str) or not embargo_id:
        raise VultronValidationError(
            f"Ledger entry on case '{case_id}' names no embargo."
        )
    return embargo_id


def _inline_entry_embargo(
    subjects: frozenset[str],
    case_id: str,
    embargo_id: str,
    embargo_data: dict[str, object],
) -> EmbargoEvent:
    try:
        embargo = EmbargoEvent.model_validate(
            project_wire_snapshot_to_core(EmbargoEvent, embargo_data)
        )
    except ValidationError as exc:
        raise VultronValidationError(
            f"Embargo '{embargo_id}' in the entry is malformed: {exc}"
        ) from exc
    _require_this_case(subjects, case_id, embargo_id, embargo.context)
    return embargo


def entry_embargo(
    store: CasePersistence | DataLayer, case_id: str, embargo_data: object
) -> EmbargoEvent:
    """The ``EmbargoEvent`` a ledger entry carries, as the entry carries it.

    For a replica slot that copies the embargo into the register: an inline
    copy is the CASE_MANAGER's record, so it is returned as carried (never
    the copy *store* may already hold); a bare id names a record *store*
    must hold (EMB-18-003).  A record *store* holds under the id must be
    this case's, as the inline copy must: about the case or one of the
    reports the replica's stored case holds (EMB-18-004).  Writes nothing.

    Raises:
        VultronNotFoundError: the entry names, by bare reference, an embargo
            *store* does not hold.
        VultronValidationError: the entry names no embargo, the inline copy
            is malformed or belongs to another case, or the held record is
            not an ``EmbargoEvent`` or belongs to another case.
    """
    embargo_id = _entry_embargo_id(case_id, embargo_data)
    subjects = _entry_subjects(store, case_id)
    if not isinstance(embargo_data, dict):
        return _held_embargo(store, subjects, case_id, embargo_id)
    embargo = _inline_entry_embargo(
        subjects, case_id, embargo_id, embargo_data
    )
    if store.read(embargo_id) is not None:
        _held_embargo(store, subjects, case_id, embargo_id)
    return embargo


def carried_entry_embargo(
    store: CasePersistence | DataLayer, case_id: str, embargo_data: object
) -> EmbargoEvent | None:
    """The ``EmbargoEvent`` a ledger entry carries that *store* still lacks.

    For a replica slot that changes the register entry the entry names: the
    record must be held in the same store (EMB-18-003).  Returns ``None``
    when *store* already holds it, else the validated inline copy for the
    caller to store once the entry has applied, so a refused entry stores
    nothing.  An inline copy and a held record must both be this case's:
    about the case or one of the reports the replica's stored case holds
    (EMB-18-004).  The inline copy is checked even when the record is held,
    as :func:`entry_embargo` checks it.  Writes nothing.

    Raises:
        VultronNotFoundError: the entry names, by bare reference, an embargo
            *store* does not hold.
        VultronValidationError: the inline copy is malformed, or it or the
            held record belongs to another case, or the held record is not
            an ``EmbargoEvent``.
    """
    embargo_id = _entry_embargo_id(case_id, embargo_data)
    subjects = _entry_subjects(store, case_id)
    inline = (
        _inline_entry_embargo(subjects, case_id, embargo_id, embargo_data)
        if isinstance(embargo_data, dict)
        else None
    )
    if store.read(embargo_id) is not None:
        _held_embargo(store, subjects, case_id, embargo_id)
        return None
    if inline is None:
        raise VultronNotFoundError("EmbargoEvent", embargo_id)
    return inline


__all__ = [
    "carried_entry_embargo",
    "create_held_embargo",
    "embargo_for_case",
    "entry_embargo",
    "hold_embargo_for_case",
    "start_held_embargo",
    "start_held_embargoes_as_registered",
    "store_carried_embargo",
]
