#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  (“Third Party Software”). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.db_record import Record
from vultron.wire.as2.vocab.base.base import as_Base
from vultron.wire.as2.vocab.base.objects.object_types import as_Note


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    """In-memory SqliteDataLayer for unit tests."""
    instance = SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id="https://test.example/api/v2/actors/test-actor",
    )
    yield instance
    instance.clear_all()
    instance.close()


@pytest.fixture
def tmp_db_url(tmp_path: Path) -> str:
    """SQLite URL pointing to a temporary file (for integration tests)."""
    db_path = tmp_path / "test_sqlite.db"
    return f"sqlite:///{db_path}"


@pytest.fixture
def file_dl(tmp_db_url: str) -> Iterator[SqliteDataLayer]:
    """File-backed SqliteDataLayer for integration tests."""
    instance = SqliteDataLayer(
        tmp_db_url, actor_id="https://test.example/api/v2/actors/test-actor"
    )
    yield instance
    instance.clear_all()
    instance.close()


@pytest.fixture
def scoped_dl() -> Iterator[SqliteDataLayer]:
    """Actor-scoped in-memory SqliteDataLayer for enqueue_callback tests."""
    instance = SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id="https://example.org/alice",
    )
    yield instance
    instance.clear_all()
    instance.close()


@pytest.fixture
def record_factory() -> Callable[..., Record]:
    def _make(
        id_: str = "12345",
        type_: str = "test_table",
        data_: dict[str, Any] | None = None,
    ) -> Record:
        data = {"field": "value"} if data_ is None else data_
        return Record(id_=id_, type_=type_, data_=data)

    return _make


@pytest.fixture
def created_record(
    dl: SqliteDataLayer, record_factory: Callable[..., Record]
) -> Record:
    rec = record_factory()
    dl.create(rec)
    return rec


@pytest.fixture
def sample_record() -> Record:
    return Record(id_="123", type_="TestType", data_={"key": "value"})


@pytest.fixture
def base_object() -> as_Base:
    from vultron.wire.as2.vocab.base.base import as_Base

    return as_Base(id_="test-id", type_="BaseObject", name="Test Object")


@pytest.fixture
def note_object() -> as_Note:
    return make(as_Note, content="Test Content")
