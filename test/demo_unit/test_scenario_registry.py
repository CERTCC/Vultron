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
"""Ratchets over the self-registering demo scenario registry (DEMOCI-11).

The registry is the sole declaration point for the set of demo scenarios that
exist, and every committed scenario artifact is generated from it.  That makes
an *incomplete* registry the dangerous failure: a short registry renders a
short table that looks complete, which is the defect ADR-0098 exists to remove.
These tests close the three ways it could go quietly short:

* a demo module that omits the decorator (``test_registry_matches_modules_on_disk``);
* discovery that stops walking the package and reads a list instead
  (``test_discovery_walks_the_package``, ``test_no_hand_maintained_import_list``);
* a registered scenario whose derived paths do not resolve
  (``test_derived_paths_resolve``).

These read source and the filesystem, not demo artifacts, so they belong in the
ordinary unit suite.  Kept out of ``test/demo/`` deliberately — see this
package's docstring: everything collected there is auto-marked ``integration``
and so deselected by default, which would leave the registry's only guards
invisible to the ``Tests (pytest)`` tier.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from test.demo_unit._scenario_imports import imported_names, names_a_scenario
from test.support.scenario_specs import fixture_spec
from vultron.demo import cli
from vultron.demo.helpers.story import choose, story
from vultron.demo.scenario import rv_demo
from vultron.demo.scenario.registry import (
    MODULE_SUFFIX,
    SCENARIO_DIR,
    SCENARIO_PACKAGE,
    ScenarioSpec,
    discover_scenarios,
    scenario,
    scenario_module_stems,
)
from vultron.errors import DemoScenarioRegistryError

_REPO_ROOT = Path(__file__).parents[2]
_SCENARIO_DIR = _REPO_ROOT / SCENARIO_DIR
#: Every module of the registry package: an import or the ``pkgutil`` walk can
#: sit in any of them, so the source check scans them all.
_REGISTRY_SOURCES = tuple(sorted((_SCENARIO_DIR / "registry").glob("*.py")))

#: A valid path for fixture specs; which one does not matter to these tests.
_PATH = (
    ("reporter-whom-to-tell", "vendor"),
    ("vendor-after-answer", "report-fix-ready"),
)

#: A story walking :data:`_PATH`. Required on a spec, so every fixture spec
#: below carries this one; the story's content does not matter to these tests.
_STORY = story(
    choose("reporter-whom-to-tell", "vendor", by="reporter"),
    choose("vendor-after-answer", "report-fix-ready", by="vendor"),
)


def _module_stems_on_disk(directory: Path = _SCENARIO_DIR) -> set[str]:
    """Scenario demo module and package stems, read straight off the filesystem.

    A scenario is a ``<name_>_demo.py`` module or a ``<name_>_demo/`` package
    with an ``__init__.py`` (DEMOCI-11-003), so both are read.  Deliberately an
    independent ``glob`` rather than a call into the registry: comparing
    discovery against itself would pass whatever discovery did.
    """
    modules = {path.stem for path in directory.glob(f"*{MODULE_SUFFIX}.py")}
    packages = {
        path.parent.name
        for path in directory.glob(f"*{MODULE_SUFFIX}/__init__.py")
    }
    return {stem for stem in modules | packages if not stem.startswith("_")}


def test_the_on_disk_reader_sees_both_forms(tmp_path: Path) -> None:
    """The independent reader the two set checks compare against is not blind.

    Every committed scenario is still a module, so without this the package
    half of :func:`_module_stems_on_disk` would be checked by nothing, and a
    reader that missed packages would agree with a discovery that missed them
    too.
    """
    for relative in (
        "aa_demo.py",
        "bb_demo/__init__.py",
        "bb_demo/cli.py",
        "cc_demo/notes.txt",
        "_private_demo.py",
        "_private_demo/__init__.py",
        "helper.py",
    ):
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / relative).write_text("", encoding="utf-8")
    assert _module_stems_on_disk(tmp_path) == {"aa_demo", "bb_demo"}
    assert _module_stems_on_disk(), f"no scenario modules in {_SCENARIO_DIR}"


def test_registry_matches_modules_on_disk() -> None:
    """The registered set equals the scenario modules and packages on disk.

    A module that omits the ``@scenario`` decorator fails here, which is the
    check that makes the registry trustworthy as the sole declaration point
    (DEMOCI-11-001).  Without it, a forgotten decorator is indistinguishable
    from a scenario having been deleted — both just produce a shorter table.
    """
    registered = {
        f"{spec.module_stem}{MODULE_SUFFIX}" for spec in discover_scenarios()
    }
    on_disk = _module_stems_on_disk()

    missing = sorted(on_disk - registered)
    extra = sorted(registered - on_disk)
    failure = (
        "the scenario registry disagrees with the modules in "
        f"{SCENARIO_DIR}/:\n"
        f"  on disk but unregistered: {missing}\n"
        f"  registered but absent:    {extra}\n"
        "Decorate the module's main() with @scenario(...) from "
        f"{SCENARIO_PACKAGE}.registry."
    )
    assert not missing, failure
    assert not extra, failure


def test_discovery_walks_the_package() -> None:
    """``scenario_module_stems()`` sees every scenario module and package, only.

    Discovery is checked against the filesystem separately from the registry so
    that a discovery regression and a missing decorator fail as different tests
    rather than as one ambiguous set mismatch.
    """
    assert set(scenario_module_stems()) == _module_stems_on_disk()


def test_no_hand_maintained_import_list() -> None:
    """The discovery module imports no scenario demo module by name.

    Import-time registration only sees what was imported, so a hand-written
    import list here would recreate the silent omission the registry removes: a
    new demo is written, nobody adds it to the list, and every generated table
    is quietly complete-looking and wrong (DEMOCI-11-038).

    Asserted over the AST rather than by substring so that naming a module in a
    docstring or comment — as this module's own prose does — cannot satisfy or
    trip the check.
    """
    assert _REGISTRY_SOURCES, f"no registry modules under {_SCENARIO_DIR}"
    nodes = [
        node
        for path in _REGISTRY_SOURCES
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
    ]

    imported = imported_names(nodes)
    assert imported, (
        f"the registry sources import nothing: {_REGISTRY_SOURCES}"
    )

    offenders = sorted(name for name in imported if names_a_scenario(name))
    assert not offenders, (
        f"the registry imports scenario demo module(s) by name: "
        f"{offenders}. Discovery must enumerate the package with pkgutil "
        "(DEMOCI-11-002, DEMOCI-11-038); a named import list omits any module "
        "nobody remembers to add."
    )

    calls = {
        f"{getattr(node.func.value, 'id', '')}.{node.func.attr}"
        for node in nodes
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    }
    assert "pkgutil.iter_modules" in calls, (
        "the registry no longer calls pkgutil.iter_modules; "
        "package traversal is what makes discovery independent of anyone "
        "remembering to register a module (DEMOCI-11-002)."
    )


def test_an_import_of_a_scenario_submodule_names_the_scenario() -> None:
    """The shared predicate both import-list ratchets compose is not blind.

    A package scenario's submodules count: importing ``<pkg>.rcvcv_demo.cli``
    names the scenario as surely as ``rcvcv_demo`` does (DEMOCI-11-003).
    """
    assert names_a_scenario(f"{SCENARIO_PACKAGE}.rv_demo")
    assert names_a_scenario(f"{SCENARIO_PACKAGE}.rv_demo.cli")
    assert not names_a_scenario(f"{SCENARIO_PACKAGE}.registry.spec")
    assert not names_a_scenario("vultron.demo.exchange.receive_report_demo")
    tree = ast.parse(
        f"from {SCENARIO_PACKAGE} import rv_demo\n"
        f"import {SCENARIO_PACKAGE}.rcvcv_demo.cli\n"
    )
    assert [
        name
        for name in imported_names(ast.walk(tree))
        if names_a_scenario(name)
    ] == [f"{SCENARIO_PACKAGE}.rv_demo", f"{SCENARIO_PACKAGE}.rcvcv_demo.cli"]


@pytest.mark.parametrize(
    "spec", discover_scenarios(), ids=lambda spec: spec.name
)
def test_derived_paths_resolve(spec: ScenarioSpec) -> None:
    """All three of a scenario's convention-derived paths exist on disk.

    The demo path is the ``.py`` file or the package directory, whichever form
    the scenario takes; the package form is exercised end to end in
    ``test_scenario_registry_package.py``.

    The registry stores no paths, so this is the only thing standing between a
    renamed or missing file and a table that confidently describes it
    (DEMOCI-11-003).  It is the defect class the removed ``vc`` row belonged
    to: a row naming a script that had never existed.
    """
    missing = [
        path for path in spec.derived_paths if not (_REPO_ROOT / path).exists()
    ]
    assert not missing, (
        f"scenario {spec.name!r} derives path(s) that do not exist: {missing}. "
        "Rename the file to match the scenario name, or fix the name in the "
        "@scenario decorator — do not add a path override (DEMOCI-11-003)."
    )


@pytest.mark.parametrize(
    "spec", discover_scenarios(), ids=lambda spec: spec.name
)
def test_every_scenario_has_a_cli_subcommand(spec: ScenarioSpec) -> None:
    """Each registered scenario is reachable from ``vultron-demo``.

    Since ISSUE-3475 ``vultron/demo/cli/`` generates one sub-command per
    registered scenario rather than hand-wiring a ``@main.command`` block each
    (DEMOCI-11-011), so this can no longer fail by someone forgetting a block —
    it fails if discovery and command registration disagree.

    DEMOCI-11-044's "exactly one" has two further halves, neither of which
    ``main.commands`` can answer, because it is a dict keyed by command name: a
    scenario *cannot* resolve to two entries, and a hand-declared block would
    silently replace the generated one rather than coexist with it. Those are
    ``test_no_scenario_subcommand_is_hand_declared`` (source-level) and
    ``test_scenario_subcommands_are_exactly_the_registered_set`` (the reverse
    direction), both in ``test_scenario_cli_factory.py``.
    """
    assert spec.name in cli.main.commands, (
        f"scenario {spec.name!r} is registered but vultron/demo/cli/ exposes "
        f"no '{spec.name}' sub-command, so nothing can run it. The CLI builds "
        "one per registered scenario; check discover_scenarios() and "
        "_make_scenario_command()."
    )


def test_scenario_rejects_a_name_that_contradicts_its_module() -> None:
    """A copy-pasted decorator that kept the old ``name`` is rejected.

    This is the one drift a path check cannot catch: all three derived paths
    still resolve, because they point at the module the decorator was copied
    *from*.  Comparing the declared name against the declaring module is what
    catches it.

    The fixture declares ``rv``'s own story, so the offered spec matches the
    registered one exactly and the module check is what rejects it; a spec
    that differed in any field would be rejected one step earlier, by the
    already-registered check, and this test would pass without exercising what
    it names.
    """
    decorate = scenario(
        name="rv",
        label="rv",
        participants="Reporter + Vendor",
        feature="Baseline two-actor CVD",
        in_pr_set=True,
        story=rv_demo.STORY,
    )

    def impostor() -> None:
        """Stand in for a copy-pasted main() in the wrong module."""

    impostor.__module__ = f"{SCENARIO_PACKAGE}.rvv_demo"

    with pytest.raises(DemoScenarioRegistryError, match="derives the module"):
        decorate(impostor)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", "RV"),
        ("name", "rv_demo"),
        ("name", ""),
        # `$` matches before a trailing newline, so an `re.match(r"...$")`
        # would accept this and the failure would surface later, in the
        # module-name comparison, pointing the author at the wrong thing.
        ("name", "xy\n"),
        ("label", "  "),
        ("participants", ""),
        ("feature", ""),
        # A single trailing newline is the likeliest spelling of the
        # split-the-row mistake, and `len(value.splitlines()) > 1` is 1 for it
        # — so a line-count guard passes and --check then blesses a table whose
        # last column has been dropped.
        ("label", "XY\n"),
        ("participants", "Reporter + Vendor\n"),
        ("feature", "Something\n"),
        ("feature", " Something"),
        # Genuinely multi-line, the case the line-count guard does catch.
        ("feature", "Something\nelse"),
        # `markdownlint-cli2 --fix` rewrites each of these inside a table cell
        # (MD049 for the underscores, MD034 for the URL), which would leave it
        # and the demo-scenarios-sync hook undoing each other forever.
        ("feature", "Embargo extension per _RFC 9116_"),
        ("feature", "See https://example.org/spec"),
        ("participants", "Reporter + <Vendor>"),
    ],
)
def test_scenario_spec_rejects_malformed_fields(
    field: str, value: str
) -> None:
    """A spec that would render a broken path or a broken cell is refused."""
    fields = {
        "name": "xy",
        "label": "XY",
        "participants": "Reporter + Vendor",
        "feature": "Something",
        "in_pr_set": True,
        "path": _PATH,
        "story": _STORY,
    }
    fields[field] = value
    with pytest.raises(DemoScenarioRegistryError):
        ScenarioSpec(**fields)  # type: ignore[arg-type]


def test_scenario_spec_rejects_non_boolean_in_pr_set() -> None:
    """``in_pr_set`` must be a real bool, not merely truthy.

    The CI matrix filter is ``select(.full_suite_only == false)``, an exact
    comparison, so a truthy non-boolean would silently drop the scenario from
    the PR matrix rather than fail anywhere.
    """
    with pytest.raises(DemoScenarioRegistryError, match="non-boolean"):
        ScenarioSpec(
            name="xy",
            label="XY",
            participants="Reporter + Vendor",
            feature="Something",
            in_pr_set=1,  # type: ignore[arg-type]
            path=_PATH,
            story=_STORY,
        )


def test_derived_paths_follow_the_documented_conventions() -> None:
    """Hyphens become underscores in module and harness paths, not in the page.

    Spelled out on a hyphenated name because that is where the two conventions
    differ, and a renderer or harness generator that applied one rule to all
    three would still pass a same-shaped check on an unhyphenated scenario.
    """
    spec = fixture_spec(
        name="rvcv-handoff",
        label="RVCV-handoff",
        participants="Reporter + Vendor1 → Coordinator + Vendor2",
        feature="Case-ownership transfer to coordinator",
        in_pr_set=True,
        path=_PATH,
        story=_STORY,
    )
    assert spec.demo_path == "vultron/demo/scenario/rvcv_handoff_demo.py"
    assert (
        spec.harness_path
        == "test/ci/invariants/test_rvcv_handoff_invariants.py"
    )
    assert spec.narrative_path == "docs/topics/scenarios/rvcv-handoff.md"
    assert spec.full_suite_only is False
