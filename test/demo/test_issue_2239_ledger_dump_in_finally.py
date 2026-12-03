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

"""Regression tests for ISSUE-2239: an escaping assertion must not destroy the
scenario's case-ledger artifacts.

Before the fix, ``_phase_dump_case_ledgers`` was the last plain statement in
every ``run_*_demo()``.  An exception escaping any earlier phase — for example
one of the unguarded ``wait_for_case_participants`` calls — skipped the dump
entirely.  ``main()``'s ``finally: assert_demo_success()`` still raised, so the
demo job failed with an **empty** ``devlogs/`` directory; the separate
invariant-harness job then died on artifact download and reported nothing about
the protocol.

Two guarantees are asserted here:

1. A scenario that dies *after* the case exists still dumps every ledger it had
   (``TestDumpRunsAfterMidPhaseFailure``).
2. A scenario that dies *before* the case exists still produces a dump manifest,
   so the case-log artifact always exists and the invariant harness reports a
   real result rather than an artifact-download error
   (``TestManifestWrittenWhenScenarioDiesEarly``).

See ``specs/demo-ci.yaml`` DEMOCI-10 and ``specs/multi-actor-demo.yaml``
DEMOMA-23.
"""

import contextlib
import importlib
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, patch

import pytest

from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from test.support.signatures import signature_of
from vultron.demo.helpers import story_cast
from vultron.demo.helpers.ledger_dump import DUMP_MANIFEST_FILENAME
from vultron.demo.helpers.story import Story, StoryState, story
from vultron.demo.helpers.vendor_story import cast as vendor_cast
from vultron.errors import DemoFailureError
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

#: Clear the process-global failure accumulator around every test.
pytestmark = pytest.mark.usefixtures("fresh_demo_failures")

#: What the scenario does before a case exists, as a patch target: a bare name
#: is read off the scenario's own module, a dotted one is taken as written.
#: Every scenario is written as composition (#5533–#5536), so each opens with
#: the shared cast opening its story runs against, which is the first thing
#: that can die: :data:`_CAST_ONE` for the coordinator-first half,
#: :data:`_VENDOR_CAST_ONE` for the vendor-first one.  That opening is named
#: on the shared helper module rather than on the scenario's, which holds only
#: the factory that closes over it — and the factory runs *before*
#: ``run_story`` enters the harness, so breaking it would test nothing about
#: the dump.  Every scenario of the tree is listed: one that slipped out of
#: the table would leave the artifact promise unchecked for the half of the
#: tree that dies in that opening
#: (:func:`test_every_registered_scenario_is_in_the_table`).
_CAST_ONE = "vultron.demo.helpers.coordinated_story.cast.open_coordinated_cast"
_VENDOR_CAST_ONE = "vultron.demo.helpers.vendor_story.cast.open_vendor_cast"

# (module path, run function name, devlogs sub-directory name, first step)
SCENARIOS: list[tuple[str, str, str, str]] = [
    ("vultron.demo.scenario.rv_demo", "run_rv_demo", "rv", _VENDOR_CAST_ONE),
    (
        "vultron.demo.scenario.rv_csaf_demo",
        "run_rv_csaf_demo",
        "rv-csaf",
        _VENDOR_CAST_ONE,
    ),
    (
        "vultron.demo.scenario.rvv_demo",
        "run_rvv_demo",
        "rvv",
        _VENDOR_CAST_ONE,
    ),
    ("vultron.demo.scenario.rcv_demo", "run_rcv_demo", "rcv", _CAST_ONE),
    (
        "vultron.demo.scenario.rcv_reject_demo",
        "run_rcv_reject_demo",
        "rcv-reject",
        _CAST_ONE,
    ),
    (
        "vultron.demo.scenario.rcvcv_demo",
        "run_rcvcv_demo",
        "rcvcv",
        _CAST_ONE,
    ),
    (
        "vultron.demo.scenario.rcv_embargo_demo",
        "run_rcv_embargo_demo",
        "rcv-embargo",
        _CAST_ONE,
    ),
    (
        "vultron.demo.scenario.rcvv_embargo_demo",
        "run_rcvv_embargo_demo",
        "rcvv-embargo",
        _CAST_ONE,
    ),
    (
        "vultron.demo.scenario.rccv_extension_demo",
        "run_rccv_extension_demo",
        "rccv-extension",
        _CAST_ONE,
    ),
    (
        "vultron.demo.scenario.rvcv_extension_demo",
        "run_rvcv_extension_demo",
        "rvcv-extension",
        _VENDOR_CAST_ONE,
    ),
    (
        "vultron.demo.scenario.rccv_handoff_demo",
        "run_rccv_handoff_demo",
        "rccv-handoff",
        _CAST_ONE,
    ),
    (
        "vultron.demo.scenario.rvcv_handoff_demo",
        "run_rvcv_handoff_demo",
        "rvcv-handoff",
        _VENDOR_CAST_ONE,
    ),
]


def test_every_registered_scenario_is_in_the_table() -> None:
    """The table is the whole tree, or the promise goes unchecked for the rest.

    :data:`SCENARIOS` is what parametrizes the artifact promise below, so a
    scenario missing from it is a scenario nobody checks still writes a dump
    manifest when it dies before the case exists — and the omission looks
    exactly like a green run.  Compared against the registry rather than a
    count, which cannot say *which* scenario drifted (DEMOCI-11-038).
    """
    from vultron.demo.scenario.registry import discover_scenarios

    tabled = {demo_name for _, _, demo_name, _ in SCENARIOS}
    registered = {spec.name for spec in discover_scenarios()}
    assert tabled == registered, (
        "the dump-manifest table and the scenario registry disagree; "
        f"registered but untabled: {sorted(registered - tabled)}, "
        f"tabled but not registered: {sorted(tabled - registered)}"
    )


def _client_kwargs(run_fn: Callable[..., object]) -> dict[str, MagicMock]:
    """Build a MagicMock for every ``*_client`` parameter of *run_fn*."""
    return {
        name: MagicMock()
        for name in signature_of(run_fn).parameters
        if name.endswith("_client")
    }


class TestManifestWrittenWhenScenarioDiesEarly:
    """A scenario that dies before the case exists still produces an artifact."""

    @pytest.mark.parametrize(
        ("module_path", "run_name", "demo_name", "first_step"),
        SCENARIOS,
        ids=[demo_name for _, _, demo_name, _ in SCENARIOS],
    )
    def test_manifest_written_when_first_phase_raises(
        self,
        module_path: str,
        run_name: str,
        demo_name: str,
        first_step: str,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        module: ModuleType = importlib.import_module(module_path)
        run_fn = getattr(module, run_name)
        monkeypatch.setenv("DEVLOGS_DIR", str(tmp_path))

        target = (
            first_step if "." in first_step else f"{module_path}.{first_step}"
        )
        with patch(target, side_effect=RuntimeError("phase 1 exploded")):
            with pytest.raises((RuntimeError, DemoFailureError)):
                run_fn(**_client_kwargs(run_fn))

        manifest = tmp_path / demo_name / DUMP_MANIFEST_FILENAME
        assert manifest.exists(), (
            f"{run_name} produced no dump manifest, so the case-log artifact "
            "would be empty and the invariant harness would fail on artifact "
            "download instead of reporting an invariant result"
        )

        payload = json.loads(manifest.read_text(encoding="utf-8"))
        assert payload["demoName"] == demo_name
        assert payload["ledgerFileCount"] == 0
        # The manifest is the evidence that the demo ran; without it the
        # harness cannot tell "nobody ran the demo" from "the demo produced
        # nothing".
        assert payload["reason"]


class TestDumpRunsAfterMidStoryFailure:
    """A scenario that dies after the case exists still dumps its ledgers.

    The promise is the harness's, not a phase's: ``StoryState.open_case``
    registers the scenario's dump the instant the triage returns a case
    (DEMOMA-23-003), and ``scenario_harness`` runs it on the way out however
    the run ends.  So the subject is a composed scenario driven through its
    own ``run_*_demo`` with a two-fragment story in place of its real one:
    one fragment opens the case, the next raises.  ``rvv`` stands for the
    vendor-first half, whose factory regressed once to building the opening
    inline instead of calling ``open_vendor_cast``, which left
    :class:`TestManifestWrittenWhenScenarioDiesEarly`'s patch target inert.
    """

    @staticmethod
    def _story_that_opens_then_raises(
        case: as_VulnerabilityCase, cause: Exception
    ) -> Story:
        """Two fragments: open the case, then die."""

        def the_case_opens(state: StoryState) -> None:
            state.open_case(case=case, report=MagicMock(), offer=MagicMock())

        def the_next_step_dies(_state: StoryState) -> None:
            raise cause

        return story(the_case_opens, the_next_step_dies)

    @contextlib.contextmanager
    def _stubbed_cast(self, module: ModuleType) -> Iterator[None]:
        """Let the real cast opening run without touching a container.

        The reset and the actor read-back are resolved in ``story_cast``,
        where ``open_story_cast`` looks them up; the seeder is the one name
        the family's own module binds.
        """
        actors = [MagicMock(name="reporter"), MagicMock(name="vendor")]
        with (
            patch.object(
                story_cast, "reset_datalayer", return_value={"status": "ok"}
            ),
            patch(
                "vultron.demo.helpers.seeding.reset.seed_case_actor_identity"
            ),
            patch.object(
                vendor_cast, "seed_containers", return_value=tuple(actors)
            ),
            patch.object(
                story_cast, "get_actor_by_id", side_effect=list(actors)
            ),
        ):
            yield

    def test_rvv_dumps_ledgers_when_a_later_fragment_raises(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        module = importlib.import_module("vultron.demo.scenario.rvv_demo")
        monkeypatch.setenv("DEVLOGS_DIR", str(tmp_path))

        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_="https://example.org/cases/issue-2239",
        )
        cause = RuntimeError("wait_for_case_participants timeout")

        run_fn = module.run_rvv_demo
        kwargs = _client_kwargs(run_fn)
        with (
            self._stubbed_cast(module),
            patch.object(
                module,
                "STORY",
                self._story_that_opens_then_raises(case, cause),
            ),
            patch.object(module, "dump_vendor_ledgers") as dump,
            pytest.raises(RuntimeError, match="timeout"),
        ):
            run_fn(**kwargs)

        assert dump.called, (
            "run_rvv_demo skipped the case-ledger dump when a fragment "
            "raised; the forensic artifacts the invariant harness needs were "
            "lost (ISSUE-2239, DEMOMA-23-001)"
        )
        assert dump.call_args.args[0].case is case, (
            "the dump ran on a different case from the one the story opened"
        )

    def test_dump_failure_does_not_mask_the_fragment_exception(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A broken dump must not replace the exception that caused the failure."""
        module = importlib.import_module("vultron.demo.scenario.rvv_demo")
        monkeypatch.setenv("DEVLOGS_DIR", str(tmp_path))

        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_="https://example.org/cases/issue-2239-mask",
        )
        cause = RuntimeError("the real cause")

        run_fn = module.run_rvv_demo
        kwargs = _client_kwargs(run_fn)
        with (
            self._stubbed_cast(module),
            patch.object(
                module,
                "STORY",
                self._story_that_opens_then_raises(case, cause),
            ),
            patch.object(
                module,
                "dump_vendor_ledgers",
                side_effect=OSError("devlogs volume is read-only"),
            ),
            pytest.raises(RuntimeError, match="the real cause"),
        ):
            run_fn(**kwargs)
