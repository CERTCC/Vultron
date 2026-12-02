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

"""Tests for SqliteDataLayer CRUD operations.

Covers: create, read, update, delete, save, exists, ping, all, get_all,
by_type, count_all, clear_table, and clear_all.
Fixtures (dl, record_factory, created_record, tmp_db_url) come from conftest.
"""

import os
from collections.abc import Callable
from logging import LogRecord

import pytest

from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import actor_db_url
from vultron.adapters.driven.db_record import Record
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.rm import RM
from vultron.errors import VultronAlreadyExistsError

#: The author's time a raw stored row states (ADR-0176).
_AT = authored_at().isoformat()

# ---------------------------------------------------------------------------
# Initialisation
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_database_initialization_creates_db_file(tmp_db_url: str) -> None:
    """Creating a file-backed SqliteDataLayer creates that actor's SQLite file.

    The configured URL is a *template*, not a location: under ADR-0073 each actor
    gets its own file, discriminated by slug (``mydb.sqlite`` →
    ``mydb-test-actor.sqlite``).  So the file to assert on is the resolved
    per-actor URL, not the template — asserting the template passes only while a
    single shared database exists.
    """
    actor_id = "https://test.example/api/v2/actors/test-actor"
    instance = SqliteDataLayer(tmp_db_url, actor_id=actor_id)
    db_path = actor_db_url(tmp_db_url, actor_id).replace("sqlite:///", "")
    assert os.path.exists(db_path)
    instance.close()


def test_database_initialization_in_memory() -> None:
    """In-memory DataLayer can be created and is operational."""
    instance = SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id="https://test.example/api/v2/actors/test-actor",
    )
    assert instance.ping()
    instance.close()


# ---------------------------------------------------------------------------
# create / read / get
# ---------------------------------------------------------------------------


def test_create_inserts_record(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    record = record_factory()
    dl.create(record)
    got = dl.get(record.type_, record.id_)
    assert got is not None
    assert got["id_"] == record.id_
    assert got["type_"] == record.type_
    assert got["data_"] == record.data_


def test_create_raises_on_duplicate_id(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    record = record_factory()
    dl.create(record)
    with pytest.raises(VultronAlreadyExistsError):
        dl.create(record)


def test_get_returns_none_for_nonexistent_type(dl: SqliteDataLayer) -> None:
    assert dl.get("nonexistent_table", "no_id") is None


def test_get_returns_none_for_missing_id(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    record = record_factory()
    dl.create(record)
    assert dl.get(record.type_, "no_such_id") is None


def test_read_returns_object(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    from vultron.wire.as2.vocab.base.objects.object_types import as_Note

    note = make(as_Note, content="Test Content")
    dl.save(note)
    result = dl.read(note.id_)
    assert result is not None
    assert result.id_ == note.id_  # type: ignore[union-attr]


def test_read_returns_none_for_missing_id(dl: SqliteDataLayer) -> None:
    assert dl.read("urn:uuid:does-not-exist") is None


@pytest.mark.spec("OID-02-004")
def test_read_does_not_resolve_a_bare_uuid(dl: SqliteDataLayer) -> None:
    """A bare UUID is not a key: the row under ``urn:uuid:<uuid>`` is not found."""
    from vultron.wire.as2.vocab.base.objects.object_types import as_Note

    note = make(as_Note, content="Bare UUID test")
    dl.save(note)
    bare = note.id_.removeprefix("urn:uuid:")
    assert bare != note.id_
    assert dl.read(bare) is None
    found = dl.read(note.id_)
    assert found is not None
    assert found.id_ == note.id_  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# update / save / delete
# ---------------------------------------------------------------------------


def test_update_updates_existing_record_data(
    dl: SqliteDataLayer, created_record
) -> None:
    rec = created_record
    new_data = rec.data_.copy()
    new_data["field"] = "new_value"
    updated_record = Record(id_=rec.id_, type_=rec.type_, data_=new_data)

    updated = dl.update(id_=updated_record.id_, record=updated_record)
    assert updated
    got = dl.get(updated_record.type_, updated_record.id_)
    assert got is not None
    assert got["data_"]["field"] == "new_value"


def test_update_returns_false_for_non_existing_id(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    non_existing = record_factory(id_="no_such_id")
    updated = dl.update(id_=non_existing.id_, record=non_existing)
    assert not updated


# ---------------------------------------------------------------------------
# Normalisation: wire-shaped StorableRecord payloads (#2283)
# ---------------------------------------------------------------------------


def test_create_wire_shaped_storable_record_reads_back_as_core(
    dl: SqliteDataLayer,
) -> None:
    """A wire-shaped StorableRecord reads back as a core ParticipantStatus.

    Write-side normalisation was removed with extra="forbid" (#2940): the row
    is stored verbatim (wire ``rmState``), and the wire→core projection now happens
    on read.  dl.read() must therefore return a core ParticipantStatus whose
    RM ladder position is preserved — a wire-shaped input must not corrupt what
    a core reader sees.
    """
    from vultron.core.ports.datalayer import StorableRecord

    wire_data = {
        "id_": "urn:uuid:ps-wire-create-001",
        "type_": "ParticipantStatus",
        "rmState": "RECEIVED",
        "context": "urn:uuid:test-case-01",
        "published": _AT,
        "updated": _AT,
    }
    storable = StorableRecord(
        id_="urn:uuid:ps-wire-create-001",
        type_="ParticipantStatus",
        data_=wire_data,
    )

    dl.create(storable)
    stored = dl.read("urn:uuid:ps-wire-create-001")

    assert isinstance(stored, ParticipantStatus)
    assert stored.rm is not None
    assert stored.rm.state == RM.RECEIVED


def test_update_wire_shaped_storable_record_reads_back_as_core(
    dl: SqliteDataLayer,
) -> None:
    """A wire-shaped update reads back as a core ParticipantStatus (#2940).

    Same class of concern as create() — the update path stores the record
    verbatim and the wire→core projection happens on read, so a wire-shaped
    payload must not corrupt the RM ladder a core reader sees.
    """
    from vultron.core.ports.datalayer import StorableRecord

    seed = Record(
        id_="urn:uuid:ps-wire-update-001",
        type_="ParticipantStatus",
        data_={
            "id_": "urn:uuid:ps-wire-update-001",
            "context": "urn:uuid:test-case-02",
        },
    )
    dl.create(seed)

    wire_data = {
        "id_": "urn:uuid:ps-wire-update-001",
        "type_": "ParticipantStatus",
        "rmState": "RECEIVED",
        "context": "urn:uuid:test-case-02",
        "published": _AT,
        "updated": _AT,
    }
    storable = StorableRecord(
        id_="urn:uuid:ps-wire-update-001",
        type_="ParticipantStatus",
        data_=wire_data,
    )

    updated = dl.update("urn:uuid:ps-wire-update-001", storable)
    assert updated

    stored = dl.read("urn:uuid:ps-wire-update-001")
    assert isinstance(stored, ParticipantStatus)
    assert stored.rm is not None
    assert stored.rm.state == RM.RECEIVED


def test_retired_embargo_adherence_row_does_not_read_back_as_clean_core(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    """A stored row still carrying the retired embargo_adherence key does not
    read back as a clean core ParticipantStatus (ADR-0122, ARCH-12-003).

    Pins the observed dl.read() behaviour for a row written before consent
    left the status, so that a future change to the read path cannot silently
    change it, and that the row is not *silently* dark: hydration logs a
    WARNING naming the row, so an unreadable row stays distinguishable from a
    missing one.
    """
    import logging

    from vultron.core.ports.datalayer import StorableRecord

    retired_data = {
        "id_": "urn:uuid:ps-retired-001",
        "type_": "ParticipantStatus",
        "context": "urn:uuid:test-case-retired",
        "embargo_adherence": True,
    }
    storable = StorableRecord(
        id_="urn:uuid:ps-retired-001",
        type_="ParticipantStatus",
        data_=retired_data,
    )
    dl.create(storable)

    with caplog.at_level(
        logging.WARNING, logger="vultron.adapters.driven.datalayer_sqlite"
    ):
        result = dl.read("urn:uuid:ps-retired-001")
    # extra="forbid" refuses the retired key; the read path returns None
    # rather than handing back an object that silently dropped it.
    assert result is None
    warnings = [
        r
        for r in caplog.records
        if "urn:uuid:ps-retired-001" in r.getMessage()
    ]
    assert warnings, caplog.text
    assert all(r.levelno == logging.WARNING for r in warnings)
    assert "embargo_adherence" in warnings[0].getMessage()


def test_save_inserts_new_object(dl: SqliteDataLayer) -> None:
    from vultron.wire.as2.vocab.base.objects.object_types import as_Note

    note = make(as_Note, content="Save test")
    dl.save(note)
    result = dl.read(note.id_)
    assert result is not None


def test_save_overwrites_existing_object(dl: SqliteDataLayer) -> None:
    from vultron.wire.as2.vocab.base.objects.object_types import as_Note

    note = make(as_Note, content="Original content")
    dl.save(note)
    note2 = make(as_Note, id_=note.id_, content="Updated content")
    dl.save(note2)
    result = dl.read(note.id_)
    assert result is not None
    assert result.content == "Updated content"  # type: ignore[union-attr]


def test_delete_removes_record_and_returns_true(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    record = record_factory()
    dl.create(record)
    deleted = dl.delete(record.type_, record.id_)
    assert deleted
    assert dl.get(record.type_, record.id_) is None


def test_delete_returns_false_for_nonexistent_record(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    record = record_factory()
    assert not dl.delete(record.type_, record.id_)


# ---------------------------------------------------------------------------
# all / get_all / by_type / count_all
# ---------------------------------------------------------------------------


def test_all_returns_all_records_for_table(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    record1 = record_factory(id_="id1", data_={"field": "value1"})
    record2 = record_factory(id_="id2", data_={"field": "value2"})
    dl.create(record1)
    dl.create(record2)

    all_records = dl.all("test_table")
    assert len(all_records) == 2
    ids = {rec.id_ for rec in all_records}  # type: ignore[union-attr]
    assert "id1" in ids
    assert "id2" in ids
    for rec in all_records:
        assert isinstance(rec, Record)


def test_all_without_table_returns_dict_of_objects(
    dl: SqliteDataLayer,
) -> None:
    from vultron.wire.as2.vocab.base.objects.object_types import as_Note

    note = make(as_Note, content="All test")
    dl.save(note)
    result = dl.all()
    assert isinstance(result, dict)
    assert note.id_ in result


def test_get_all_returns_list_of_dicts(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    rec = record_factory()
    dl.create(rec)
    result = dl.get_all("test_table")
    assert isinstance(result, list)
    assert len(result) == 1
    assert result[0]["id_"] == rec.id_


def test_by_type_returns_dict(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    rec = record_factory()
    dl.create(rec)
    result = dl.by_type("test_table")
    assert isinstance(result, dict)
    assert rec.id_ in result


def test_count_all_returns_dict_with_counts(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    rec = record_factory()
    dl.create(rec)
    counts = dl.count_all()
    assert isinstance(counts, dict)
    assert "_default" in counts
    assert counts["test_table"] == 1


# ---------------------------------------------------------------------------
# clear_table / clear_all
# ---------------------------------------------------------------------------


def test_clear_table_removes_all_records(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    record = record_factory()
    dl.create(record)
    dl.clear_table(record.type_)
    assert dl.get(record.type_, record.id_) is None
    assert len(dl.all(record.type_)) == 0


def test_clear_all_removes_all_records(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    record1 = record_factory(id_="id1", type_="table1")
    record2 = record_factory(id_="id2", type_="table2")
    dl.create(record1)
    dl.create(record2)
    dl.clear_all()
    assert dl.get(record1.type_, record1.id_) is None
    assert dl.get(record2.type_, record2.id_) is None


# ---------------------------------------------------------------------------
# exists / ping
# ---------------------------------------------------------------------------


def test_exists_returns_false_for_nonexistent_type(
    dl: SqliteDataLayer,
) -> None:
    assert not dl.exists("nonexistent_table", "no_id")


def test_exists_returns_true_after_create(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    record = record_factory()
    dl.create(record)
    assert dl.exists(record.type_, record.id_)


def test_exists_returns_false_for_missing_id(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    record = record_factory()
    dl.create(record)
    assert not dl.exists(record.type_, "no_such_id")


def test_exists_returns_false_after_delete(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> None:
    record = record_factory()
    dl.create(record)
    dl.delete(record.type_, record.id_)
    assert not dl.exists(record.type_, record.id_)


def test_ping_returns_true(dl: SqliteDataLayer) -> None:
    assert dl.ping() is True


# ---------------------------------------------------------------------------
# Log-level contract (SL-04-007)
# ---------------------------------------------------------------------------


class TestPersistenceLogLevels:
    """DataLayer store/save/update lines are persistence internals → DEBUG.

    SL-04-007: these fire on every write and drown out the CVD protocol
    story on the INFO channel.  The higher-level "Created X" messages that
    surround them remain at INFO.
    """

    _CRUD_LOGGER = "vultron.adapters.driven.datalayer_sqlite.crud"

    def _datalayer_records(
        self, caplog: pytest.LogCaptureFixture
    ) -> list[LogRecord]:
        return [
            r
            for r in caplog.records
            if r.getMessage().startswith("DataLayer ")
        ]

    def test_create_logs_stored_at_debug(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        import logging

        instance = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        try:
            with caplog.at_level(logging.DEBUG, logger=self._CRUD_LOGGER):
                instance.create(Record(id_="urn:x:1", type_="Note", data_={}))
        finally:
            instance.close()

        records = self._datalayer_records(caplog)
        assert records, "Expected a 'DataLayer stored' log entry"
        assert all(r.levelno == logging.DEBUG for r in records)

    def test_save_logs_saved_at_debug(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        import logging

        instance = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        try:
            with caplog.at_level(logging.DEBUG, logger=self._CRUD_LOGGER):
                instance.save(Record(id_="urn:x:2", type_="Note", data_={}))
        finally:
            instance.close()

        records = self._datalayer_records(caplog)
        assert records, "Expected a 'DataLayer saved' log entry"
        assert all(r.levelno == logging.DEBUG for r in records)

    def test_no_datalayer_lines_reach_info(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        import logging

        instance = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        try:
            with caplog.at_level(logging.INFO, logger=self._CRUD_LOGGER):
                instance.create(Record(id_="urn:x:3", type_="Note", data_={}))
                instance.save(Record(id_="urn:x:3", type_="Note", data_={}))
        finally:
            instance.close()

        assert not self._datalayer_records(caplog)
