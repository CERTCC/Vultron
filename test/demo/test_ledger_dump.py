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

"""Tests for vultron.demo.helpers.ledger_dump."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import httpx2 as httpx
import pytest
from _pytest.outcomes import Failed

from test.ci.invariants import common
from vultron.demo.helpers.ledger_dump import (
    DUMP_MANIFEST_FILENAME,
    case_ledger_length,
    write_prerun_sentinel,
)
from vultron.demo.helpers.ledger_dump.manifest import _PRERUN_SENTINEL_REASON


def _read_sentinel(manifest_path: Path) -> dict[str, Any]:
    return json.loads(manifest_path.read_text(encoding="utf-8"))


class TestWritePrerunSentinel:
    """``write_prerun_sentinel`` writes a valid DEMOCI-10-015 manifest.

    Verifies AC-1, AC-3, and AC-4 of ISSUE-2312:

    - The sentinel manifest is created at the expected path.
    - Its JSON conforms to the DEMOCI-10-015 schema.
    - ``load_devlogs()`` reports a failure — not a skip — when the sentinel is
      the only artifact present (manifest-without-ledgers path, DEMOCI-10-003).
    """

    DEMO_NAME = "rv"

    def test_creates_manifest_file(self, tmp_path: Path) -> None:
        manifest_path = write_prerun_sentinel(
            self.DEMO_NAME, output_root=tmp_path
        )
        assert manifest_path.is_file(), (
            f"Expected sentinel manifest at {manifest_path}"
        )
        assert (
            manifest_path == tmp_path / self.DEMO_NAME / DUMP_MANIFEST_FILENAME
        )

    def test_manifest_conforms_to_democi_10_002_schema(
        self, tmp_path: Path
    ) -> None:
        """Manifest has all required DEMOCI-10-015 fields with correct values."""
        manifest_path = write_prerun_sentinel(
            self.DEMO_NAME, output_root=tmp_path
        )
        data = _read_sentinel(manifest_path)
        assert data["demoName"] == self.DEMO_NAME
        assert data["caseId"] is None
        assert data["ledgerFileCount"] == 0
        assert data["targetCount"] == 0
        assert isinstance(data["reason"], str)
        assert data["reason"]
        assert data["actors"] == []

    def test_sentinel_reason_string_matches_spec(self, tmp_path: Path) -> None:
        """Reason string indicates the demo-runner had not yet started."""
        manifest_path = write_prerun_sentinel(
            self.DEMO_NAME, output_root=tmp_path
        )
        data = _read_sentinel(manifest_path)
        assert data["reason"] == _PRERUN_SENTINEL_REASON
        assert "sentinel" in data["reason"].lower()
        assert "not yet started" in data["reason"].lower()

    def test_overwrites_existing_manifest(self, tmp_path: Path) -> None:
        """Sentinel overwrites any manifest already present at the path."""
        demo_dir = tmp_path / self.DEMO_NAME
        demo_dir.mkdir(parents=True, exist_ok=True)
        existing = demo_dir / DUMP_MANIFEST_FILENAME
        existing.write_text('{"old": true}', encoding="utf-8")

        manifest_path = write_prerun_sentinel(
            self.DEMO_NAME, output_root=tmp_path
        )

        data = _read_sentinel(manifest_path)
        assert "demoName" in data, "Sentinel must overwrite the prior manifest"
        assert "old" not in data

    def test_load_devlogs_fails_not_skips_on_sentinel(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """load_devlogs() reports failure — not skip — when sentinel is present.

        Verifies the DEMOCI-10-003 fail-vs-skip rule for the pre-harness path
        (AC-4 of ISSUE-2312): when the sentinel is the only artifact, the
        invariant-harness job reports a real failure instead of silently
        skipping.
        """
        write_prerun_sentinel(self.DEMO_NAME, output_root=tmp_path)
        monkeypatch.setattr(common, "_DEVLOGS_DIR", tmp_path)

        with pytest.raises(Failed) as excinfo:
            common.load_devlogs(self.DEMO_NAME)

        message = excinfo.value.msg or ""
        assert "no case-ledger" in message.lower(), (
            f"Expected failure message to mention missing ledger files; "
            f"got: {message!r}"
        )


class TestUnreplicatedActors:
    """An actor with no replica is still named in the manifest (#4248)."""

    def test_manifest_lists_unreplicated_actors(self, tmp_path: Path) -> None:
        from vultron.demo.helpers.ledger_dump import (
            LedgerDumpReport,
            write_dump_manifest,
        )

        report = LedgerDumpReport(
            demo_name="demo-x", unreplicated={"vendor": "route-v"}
        )
        path = write_dump_manifest(report, output_root=tmp_path)
        data = _read_sentinel(path)
        assert data["unreplicatedActors"] == [
            {"actorName": "vendor", "routeKey": "route-v"}
        ]
        assert data["actors"] == []

    def test_unreplicated_defaults_to_empty(self, tmp_path: Path) -> None:
        from vultron.demo.helpers.ledger_dump import LedgerDumpReport

        assert (
            LedgerDumpReport(demo_name="x").as_manifest()["unreplicatedActors"]
            == []
        )


class TestCaseActorDumpTarget:
    """The CaseActor's ledger is dumped from the dedicated container (#1876)."""

    def test_targets_the_dedicated_case_actor_container(self) -> None:
        from vultron.demo.helpers.ledger_dump import case_actor_dump_target
        from vultron.demo.utils import DataLayerClient, case_actor_id_on

        base = "http://case-actor:7999/api/v2"
        client = DataLayerClient(
            base_url=base, actor_id=case_actor_id_on(base)
        )

        target = case_actor_dump_target(client)

        assert target.actor_name == "case-actor"
        assert target.client is client
        assert target.route_key == "case-actor"

    def test_route_key_follows_the_bound_actor(self) -> None:
        """The key comes from the client's own actor id (ADR-0073)."""
        from vultron.demo.helpers.ledger_dump import case_actor_dump_target
        from vultron.demo.utils import DataLayerClient

        client = DataLayerClient(
            base_url="http://case-actor:7999/api/v2",
            actor_id="http://case-actor:7999/api/v2/actors/case-actor-2",
        )

        assert case_actor_dump_target(client).route_key == "case-actor-2"


class TestCaseLedgerLength:
    """The step-mark tail read: the canonical ledger's length, never a guess."""

    @staticmethod
    def _client(result: object) -> MagicMock:
        client = MagicMock()
        client.actor_id = "http://case-actor:7999/api/v2/actors/case-actor"
        if isinstance(result, BaseException):
            client.get_list.side_effect = result
        else:
            client.get_list.return_value = result
        return client

    def test_counts_the_entries_on_the_canonical_route(self) -> None:
        client = self._client([{}, {}, {}])
        assert case_ledger_length(client, "urn:uuid:case-1") == 3
        (path,), _ = client.get_list.call_args
        assert path.startswith("/actors/case-actor/demo/cases/")
        assert path.endswith("/log")

    def test_a_404_is_an_error_not_an_empty_ledger(self) -> None:
        request = httpx.Request("GET", "http://case-actor/x")
        not_found = httpx.HTTPStatusError(
            "404",
            request=request,
            response=httpx.Response(404, request=request),
        )
        with pytest.raises(httpx.HTTPStatusError):
            case_ledger_length(self._client(not_found), "urn:uuid:case-1")
