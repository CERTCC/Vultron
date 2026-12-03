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

"""Tests for the shared scenario harness (ISSUE-2239, DEMOMA-23).

These exercise the real ``demo_step`` / ``demo_check`` context managers rather
than patching them out with ``nullcontext`` — patching them out is what let the
gap in ADR-0058's gating primitive go unnoticed, and it would defeat the point
here, since the harness's whole job is to control what happens when a phase
raises.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast
from unittest.mock import MagicMock
from urllib.parse import unquote

import pytest
from pydantic.alias_generators import to_camel

import vultron.demo.helpers.harness as harness_module
from vultron.demo.helpers.harness import (
    StepMark,
    scenario_harness,
)
from vultron.demo.helpers.ledger_dump import (
    DUMP_MANIFEST_FILENAME,
    STEP_MARKS_FILENAME,
)
from vultron.demo.scenario.registry import discover_scenarios
from vultron.demo.utils import (
    DataLayerClient,
    demo_check,
    demo_step,
    reset_demo_failures,
)
from vultron.errors import DemoFailureError, DemoScenarioStepError


@pytest.fixture(autouse=True)
def devlogs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Point the dump at a temporary devlogs root and isolate failure state."""
    monkeypatch.setenv("DEVLOGS_DIR", str(tmp_path))
    reset_demo_failures()
    yield tmp_path
    reset_demo_failures()


def _manifest(devlogs: Path, demo_name: str = "unit") -> dict[str, Any]:
    return json.loads(
        (devlogs / demo_name / DUMP_MANIFEST_FILENAME).read_text(
            encoding="utf-8"
        )
    )


class TestDumpAlwaysRuns:
    def test_dump_runs_on_the_happy_path(self, devlogs: Path) -> None:
        dump = MagicMock()
        with scenario_harness("unit") as harness:
            harness.dump_with(dump)
        dump.assert_called_once_with()

    def test_dump_runs_when_the_body_raises(self, devlogs: Path) -> None:
        dump = MagicMock()
        # PT012: the body runs in the context manager under test.
        with pytest.raises(RuntimeError, match="phase blew up"):  # noqa: PT012
            with scenario_harness("unit") as harness:
                harness.dump_with(dump)
                raise RuntimeError("phase blew up")
        dump.assert_called_once_with()

    def test_manifest_written_when_no_dump_was_registered(
        self, devlogs: Path
    ) -> None:
        with pytest.raises(RuntimeError):
            with scenario_harness("unit"):
                raise RuntimeError("died before the case existed")

        payload = _manifest(devlogs)
        assert payload["demoName"] == "unit"
        assert payload["ledgerFileCount"] == 0
        assert payload["actors"] == []
        assert "before a case existed" in payload["reason"]

    def test_no_crash_manifest_when_the_dump_succeeds(
        self, devlogs: Path
    ) -> None:
        """A dump that ran is never retroactively reported as having crashed.

        The real dump writes its own manifest, so the harness's backstop must
        fire only on the failing path — otherwise every run whose dump wrote no
        manifest (a stubbed dump, in practice) gets stamped with the
        "dump crashed" reason it never earned.
        """
        with scenario_harness("unit") as harness:
            harness.dump_with(MagicMock())

        assert not (devlogs / "unit" / DUMP_MANIFEST_FILENAME).exists()

    def test_manifest_written_when_the_dump_itself_crashes(
        self, devlogs: Path
    ) -> None:
        """A dump that dies before recording anything still leaves an artifact."""
        # PT012: the body runs in the context manager under test.
        with pytest.raises(RuntimeError, match="original cause"):  # noqa: PT012
            with scenario_harness("unit") as harness:
                harness.dump_with(MagicMock(side_effect=OSError("no disk")))
                raise RuntimeError("original cause")

        payload = _manifest(devlogs)
        assert payload["ledgerFileCount"] == 0
        assert payload["reason"]


class TestExceptionPropagation:
    def test_body_exception_is_not_masked_by_a_dump_failure(
        self, devlogs: Path
    ) -> None:
        # PT012: the body runs in the context manager under test.
        with pytest.raises(RuntimeError, match="original cause") as exc_info:  # noqa: PT012
            with scenario_harness("unit") as harness:
                harness.dump_with(MagicMock(side_effect=OSError("no disk")))
                raise RuntimeError("original cause")

        assert not isinstance(exc_info.value, DemoFailureError)

    def test_body_exception_carries_accumulated_failures_as_notes(
        self, devlogs: Path
    ) -> None:
        """Soft failures are still reported, without replacing the real cause."""
        # PT012: the body runs in the context manager under test.
        with pytest.raises(RuntimeError, match="original cause") as exc_info:  # noqa: PT012
            with scenario_harness("unit") as harness:
                harness.dump_with(MagicMock())
                with demo_check("a soft precondition"):
                    raise AssertionError("precondition not met")
                raise RuntimeError("original cause")

        notes = getattr(exc_info.value, "__notes__", [])
        assert any("a soft precondition" in note for note in notes)

    def test_accumulated_failures_raise_when_the_body_succeeds(
        self, devlogs: Path
    ) -> None:
        # PT012: the body runs in the context manager under test.
        with pytest.raises(DemoFailureError) as exc_info:  # noqa: PT012
            with scenario_harness("unit") as harness:
                harness.dump_with(MagicMock())
                with demo_check("a soft precondition"):
                    raise AssertionError("precondition not met")

        assert any(
            "a soft precondition" in failure
            for failure in exc_info.value.failures
        )

    def test_dump_failure_alone_fails_the_scenario(
        self, devlogs: Path
    ) -> None:
        """A successful run whose dump failed must not report success."""
        with pytest.raises(DemoFailureError) as exc_info:
            with scenario_harness("unit") as harness:
                harness.dump_with(MagicMock(side_effect=OSError("no disk")))

        assert any(
            "Dumping case ledgers" in failure
            for failure in exc_info.value.failures
        )


class TestUnwritableDevlogsRoot:
    """The dump root is not always writable, and that must not lose the cause.

    This is the shape that turned the ``Tests (pytest)`` job red: the default
    devlogs root pointed at a container path, so on a CI runner every write
    raised. A dump that cannot write anywhere is still only ever a *reported*
    failure — never a substitute for the scenario's own exception
    (DEMOCI-10-004, DEMOMA-23-004).
    """

    @pytest.fixture
    def unwritable(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> Path:
        """Point DEVLOGS_DIR under a regular file, so every mkdir raises."""
        blocker = tmp_path / "not-a-directory"
        blocker.write_text("", encoding="utf-8")
        monkeypatch.setenv("DEVLOGS_DIR", str(blocker / "devlogs"))
        return blocker

    def test_manifest_failure_does_not_mask_the_body_exception(
        self, unwritable: Path
    ) -> None:
        """The no-dump-registered path writes its manifest bare — guard it."""
        with pytest.raises(RuntimeError, match="original cause"):
            with scenario_harness("unit"):
                raise RuntimeError("original cause")

    def test_manifest_failure_does_not_mask_a_registered_dump_failure(
        self, unwritable: Path
    ) -> None:
        # PT012: the body runs in the context manager under test.
        with pytest.raises(RuntimeError, match="original cause"):  # noqa: PT012
            with scenario_harness("unit") as harness:
                harness.dump_with(MagicMock(side_effect=OSError("no disk")))
                raise RuntimeError("original cause")

    def test_backstop_failure_does_not_replace_the_dump_error(
        self, unwritable: Path
    ) -> None:
        """The recorded failure is the dump's, not the backstop manifest's."""
        with pytest.raises(DemoFailureError) as exc_info:
            with scenario_harness("unit") as harness:
                harness.dump_with(MagicMock(side_effect=OSError("no disk")))

        assert any(
            "no disk" in failure for failure in exc_info.value.failures
        ), exc_info.value.failures

    def test_unwritable_root_is_reported_not_raised(
        self, unwritable: Path
    ) -> None:
        """A clean body with an unwritable root fails loudly, via the accumulator."""
        with pytest.raises(DemoFailureError) as exc_info:
            with scenario_harness("unit"):
                pass

        assert exc_info.value.failures


class TestFailureAccumulatorReset:
    def test_harness_clears_failures_from_a_previous_run(
        self, devlogs: Path
    ) -> None:
        with demo_check("stale failure from an earlier run"):
            raise AssertionError("stale")

        with scenario_harness("unit") as harness:
            harness.dump_with(MagicMock())


#: The actors of the fake ``rv`` case: the report's author, the case owner,
#: and an actor the case does not seat.
REPORTER = "urn:actor:reporter"
VENDOR = "urn:actor:vendor"
STRANGER = "urn:actor:stranger"


class _CaseActorStore(DataLayerClient):
    """A CaseActor client reading a fixed store of JSON records.

    The deciding-role checks read the canonical case, a participant record,
    and (when the case names its report by id) the report.
    """

    records: dict[str, object]

    def dl_path(self, key: str = "", actor_id: str | None = None) -> str:
        return key

    def get(self, path: str, **kwargs: object) -> dict:
        # A malformed record may be any JSON value; the check must refuse it.
        return cast(dict, self.records[unquote(path)])


def _rv_store(
    *,
    reports: list[object] | None = None,
    vendor_roles: tuple[str] | tuple[str, str] = ("vendor",),
) -> _CaseActorStore:
    """The ``rv`` case: the Reporter and the Vendor, each seated."""
    return _CaseActorStore(
        records={
            "urn:case": {
                "actorParticipantIndex": {
                    REPORTER: "urn:participant:reporter",
                    VENDOR: "urn:participant:vendor",
                },
                "vulnerabilityReports": (
                    [{"id": "urn:report", "attributedTo": REPORTER}]
                    if reports is None
                    else reports
                ),
            },
            "urn:participant:reporter": {"caseRoles": ["reporter"]},
            "urn:participant:vendor": {"caseRoles": list(vendor_roles)},
            "urn:report": {"id": "urn:report", "attributedTo": REPORTER},
        }
    )


class TestStepMarks:
    """A scenario reports each declared step; the harness marks the ledger tail.

    The marks tell the shared-prefix check where each branch point falls in
    the ledger (DEMOCI-11-017).  ``rv``'s path is the root, then
    ``vendor-after-answer``.
    """

    @pytest.fixture(autouse=True)
    def _registered(self) -> None:
        # The harness reads the declared path from the registry.
        discover_scenarios()

    @pytest.fixture
    def tails(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> list[tuple[object, str]]:
        """The canonical ledger's length on each read, in order."""
        reads: Iterator[int] = iter([7, 9])
        calls: list[tuple[object, str]] = []

        def length(client: object, case_id: str) -> int:
            calls.append((client, case_id))
            return next(reads)

        monkeypatch.setattr(harness_module, "case_ledger_length", length)
        return calls

    @staticmethod
    def _marks(devlogs: Path, demo_name: str = "rv") -> list[dict[str, Any]]:
        return json.loads(
            (devlogs / demo_name / STEP_MARKS_FILENAME).read_text(
                encoding="utf-8"
            )
        )["steps"]

    def test_each_step_marks_the_ledger_tail_there(
        self, devlogs: Path, tails: list[tuple[object, str]]
    ) -> None:
        client = _rv_store()
        with scenario_harness("rv") as harness:
            harness.reach_step("reporter-whom-to-tell", "vendor", by=REPORTER)
            harness.follow_ledger(client, "urn:case")
            harness.reach_step(
                "vendor-after-answer", "report-fix-ready", by=VENDOR
            )
        assert harness.marks == [
            StepMark("reporter-whom-to-tell", "vendor", 0),
            StepMark("vendor-after-answer", "report-fix-ready", 7),
        ]
        assert tails == [(client, "urn:case")]
        assert self._marks(devlogs) == [
            {
                "branchPoint": "reporter-whom-to-tell",
                "choice": "vendor",
                "ledgerTail": 0,
            },
            {
                "branchPoint": "vendor-after-answer",
                "choice": "report-fix-ready",
                "ledgerTail": 7,
            },
        ]

    def test_the_marks_are_written_when_the_body_raises(
        self, devlogs: Path
    ) -> None:
        # PT012: the body runs in the context manager under test.
        with pytest.raises(RuntimeError, match="later phase"):  # noqa: PT012
            with scenario_harness("rv") as harness:
                harness.reach_step(
                    "reporter-whom-to-tell", "vendor", by=REPORTER
                )
                raise RuntimeError("later phase")
        assert [step["branchPoint"] for step in self._marks(devlogs)] == [
            "reporter-whom-to-tell"
        ]

    @pytest.mark.parametrize(
        "step",
        [
            ("vendor-after-answer", "report-fix-ready"),
            ("reporter-whom-to-tell", "coordinator"),
        ],
    )
    def test_a_step_that_is_not_the_next_declared_one_is_refused(
        self, devlogs: Path, step: tuple[str, str]
    ) -> None:
        with pytest.raises(DemoScenarioStepError, match="declared path"):
            with scenario_harness("rv") as harness:
                harness.reach_step(*step, by=REPORTER)

    def test_a_step_past_the_end_of_the_path_is_refused(
        self, devlogs: Path, tails: list[tuple[object, str]]
    ) -> None:
        # PT012: the body runs in the context manager under test.
        with pytest.raises(DemoScenarioStepError, match="already reached"):  # noqa: PT012
            with scenario_harness("rv") as harness:
                harness.reach_step(
                    "reporter-whom-to-tell", "vendor", by=REPORTER
                )
                harness.follow_ledger(_rv_store(), "urn:case")
                harness.reach_step(
                    "vendor-after-answer", "report-fix-ready", by=VENDOR
                )
                harness.reach_step(
                    "vendor-after-answer", "report-fix-ready", by=VENDOR
                )

    def test_a_later_step_needs_a_followed_ledger(self, devlogs: Path) -> None:
        # PT012: the body runs in the context manager under test.
        with pytest.raises(DemoScenarioStepError, match="follow_ledger"):  # noqa: PT012
            with scenario_harness("rv") as harness:
                harness.reach_step(
                    "reporter-whom-to-tell", "vendor", by=REPORTER
                )
                harness.reach_step(
                    "vendor-after-answer", "report-fix-ready", by=VENDOR
                )

    def test_an_unregistered_scenario_has_no_path(self, devlogs: Path) -> None:
        with pytest.raises(DemoScenarioStepError, match="no registered"):
            with scenario_harness("unit") as harness:
                harness.reach_step(
                    "reporter-whom-to-tell", "vendor", by=REPORTER
                )


@pytest.mark.spec("DEMOCI-11-013", "DEMOCI-11-047")
class TestDecidingRole:
    """The harness fails a step whose caller lacks the role (DEMOCI-11-047).

    A participant's role is read from its record in the canonical case; the
    Reporter's, before any case exists, from submitting the report.
    """

    @pytest.fixture(autouse=True)
    def _registered(self, monkeypatch: pytest.MonkeyPatch) -> None:
        discover_scenarios()
        monkeypatch.setattr(harness_module, "case_ledger_length", lambda *_: 7)

    @staticmethod
    def _run(
        client: _CaseActorStore,
        *,
        root_by: str = REPORTER,
        step_by: str = VENDOR,
    ) -> None:
        with scenario_harness("rv") as harness:
            harness.reach_step("reporter-whom-to-tell", "vendor", by=root_by)
            harness.follow_ledger(client, "urn:case")
            harness.reach_step(
                "vendor-after-answer", "report-fix-ready", by=step_by
            )

    def test_a_participant_without_the_role_fails_the_step(
        self, devlogs: Path
    ) -> None:
        with pytest.raises(
            DemoScenarioStepError, match="not the branch point's role 'vendor'"
        ):
            self._run(_rv_store(vendor_roles=("case_owner",)))

    def test_another_participant_fails_the_step(self, devlogs: Path) -> None:
        # The Reporter is seated, but as the Reporter, not the Vendor.
        with pytest.raises(
            DemoScenarioStepError, match="holds \\['reporter'\\]"
        ):
            self._run(_rv_store(), step_by=REPORTER)

    def test_an_actor_the_case_does_not_seat_fails_the_step(
        self, devlogs: Path
    ) -> None:
        with pytest.raises(DemoScenarioStepError, match="not a participant"):
            self._run(_rv_store(), step_by=STRANGER)

    def test_an_owner_holding_the_role_beside_case_owner_passes(
        self, devlogs: Path
    ) -> None:
        self._run(_rv_store(vendor_roles=("case_owner", "vendor")))

    def test_the_root_step_fails_when_its_actor_did_not_submit_the_report(
        self, devlogs: Path
    ) -> None:
        with pytest.raises(
            DemoScenarioStepError, match="the actor that submits the report"
        ):
            self._run(_rv_store(), root_by=STRANGER)

    def test_the_root_step_reads_a_report_named_by_id(
        self, devlogs: Path
    ) -> None:
        self._run(_rv_store(reports=["urn:report"]))

    def test_a_case_with_no_report_fails_the_root_step(
        self, devlogs: Path
    ) -> None:
        with pytest.raises(DemoScenarioStepError, match="are by \\[\\]"):
            self._run(_rv_store(reports=[]))

    def test_only_the_reporter_decides_before_the_case(
        self, devlogs: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            harness_module,
            "_declared_path",
            lambda _name: (("vendor-after-answer", "report-fix-ready"),),
        )
        with pytest.raises(DemoScenarioStepError, match="before any case"):
            with scenario_harness("rv") as harness:
                harness.reach_step(
                    "vendor-after-answer", "report-fix-ready", by=VENDOR
                )

    @pytest.mark.parametrize(
        ("snake", "match"),
        [
            ("vulnerability_reports", "has no list of reports"),
            ("actor_participant_index", "has no participant index"),
            ("case_roles", "has no list of case roles"),
            ("attributed_to", "are by \\[None\\]"),
        ],
    )
    def test_a_snake_case_key_is_not_read(
        self, devlogs: Path, snake: str, match: str
    ) -> None:
        """The store serves AS2 names only, so a snake_case key names no
        field and the step fails as for a missing one (#6046)."""
        camel = to_camel(snake)
        # An inline report with no id, so its author is read from it alone.
        report: dict[str, object] = {"attributedTo": REPORTER}
        case: dict[str, object] = {
            "actorParticipantIndex": {VENDOR: "urn:participant:vendor"},
            "vulnerabilityReports": [report],
        }
        participant: dict[str, object] = {"caseRoles": ["vendor"]}
        for record in (case, participant, report):
            if camel in record:
                record[snake] = record.pop(camel)
        client = _CaseActorStore(
            records={"urn:case": case, "urn:participant:vendor": participant}
        )
        with pytest.raises(DemoScenarioStepError, match=match):
            self._run(client)

    def test_an_inline_report_without_an_author_is_read_by_id(
        self, devlogs: Path
    ) -> None:
        self._run(_rv_store(reports=[{"id": "urn:report"}]))

    @pytest.mark.parametrize("report", [42, {"attributedTo": 42}])
    def test_a_report_naming_no_author_fails_the_root_step(
        self, devlogs: Path, report: dict[str, int] | int
    ) -> None:
        with pytest.raises(DemoScenarioStepError, match="are by \\[None\\]"):
            self._run(_rv_store(reports=[report]))

    def test_a_report_author_given_as_an_object_is_read(
        self, devlogs: Path
    ) -> None:
        self._run(_rv_store(reports=[{"attributedTo": {"id": REPORTER}}]))

    def test_the_root_step_is_checked_when_no_ledger_is_followed(
        self, devlogs: Path
    ) -> None:
        with pytest.raises(DemoScenarioStepError, match="without following"):
            with scenario_harness("rv") as harness:
                harness.reach_step(
                    "reporter-whom-to-tell", "vendor", by=REPORTER
                )

    def test_an_unchecked_root_keeps_the_failure_that_stopped_the_run(
        self, devlogs: Path
    ) -> None:
        """A soft failure before the case is the cause; it is not lost."""
        # PT012: the body runs in the context manager under test.
        with pytest.raises(  # noqa: PT012
            DemoScenarioStepError, match="without following"
        ) as exc_info:
            with scenario_harness("rv") as harness:
                harness.reach_step(
                    "reporter-whom-to-tell", "vendor", by=REPORTER
                )
                with demo_step("submit the report"):
                    raise RuntimeError("the report was refused")

        notes = getattr(exc_info.value, "__notes__", [])
        assert any("submit the report" in note for note in notes)

    @pytest.mark.parametrize(
        ("key", "value", "match"),
        [
            # The root check reads the reports first; keep them readable.
            (
                "urn:case",
                {"vulnerabilityReports": [{"attributedTo": REPORTER}]},
                "no participant index",
            ),
            ("urn:participant:vendor", {}, "no list of case roles"),
            ("urn:participant:vendor", {"caseRoles": "vendor"}, "no list"),
        ],
    )
    def test_a_record_missing_the_field_fails_the_step(
        self,
        devlogs: Path,
        key: str,
        value: dict[str, list[dict]] | dict[str, str],
        match: str,
    ) -> None:
        client = _rv_store()
        client.records[key] = value
        with pytest.raises(DemoScenarioStepError, match=match):
            self._run(client)

    def test_a_case_with_no_report_list_fails_the_root_step(
        self, devlogs: Path
    ) -> None:
        client = _rv_store()
        client.records["urn:case"] = {"actorParticipantIndex": {}}
        with pytest.raises(DemoScenarioStepError, match="no list of reports"):
            self._run(client)

    def test_a_store_that_returns_no_record_fails_the_step(
        self, devlogs: Path
    ) -> None:
        client = _rv_store()
        client.records["urn:participant:vendor"] = []
        with pytest.raises(DemoScenarioStepError, match="not a record"):
            self._run(client)
