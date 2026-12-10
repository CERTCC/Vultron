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
"""Ratchet: RDF libraries stay out of the runtime image (IMPLTS-06-003).

``rdflib`` and ``owlready2`` were removed in #3570, when nothing read the
OWL/TTL ontology under ``ontology/``. ADR-0238 makes the ontology a maintained
product again, generated from the code and checked against it, so tests and the
ontology generators under ``vultron/metadata/ontology/`` may use ``rdflib`` as a
development dependency. Nothing reads the ontology at runtime, so ``rdflib``
stays out of ``[project].dependencies``, out of every optional-dependency
extra, out of every dependency group uv installs by default, and out of every
other module under ``vultron/``. The default groups are excluded because
``docker/Dockerfile`` runs a plain ``uv sync`` for every deployed image, which
installs them; an ``rdflib`` there would reach every container. ``owlready2``
has no use and stays out everywhere.

Source: ISSUE-3570, ADR-0238.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from test.architecture import _corpus

_REPO_ROOT = _corpus.REPO_ROOT
_PYPROJECT = _REPO_ROOT / "pyproject.toml"

#: May be a development dependency, never a runtime one.
DEV_ONLY_RDF_LIBRARY = "rdflib"
#: May not be a dependency of any kind.
RETIRED_RDF_LIBRARY = "owlready2"
RDF_LIBRARIES = (DEV_ONLY_RDF_LIBRARY, RETIRED_RDF_LIBRARY)

#: The package whose modules are the ontology generators (ADR-0238), the only
#: modules under ``vultron/`` that may import rdflib.
_ONTOLOGY_TOOLING_DIRECTORY = _REPO_ROOT / "vultron" / "metadata" / "ontology"

#: uv's ``default-groups`` when ``[tool.uv]`` does not set it.
_UV_DEFAULT_GROUPS = ("dev",)

# A PEP 508 name ends at the first extras, version, marker or URL delimiter.
_REQUIREMENT_NAME_END = re.compile(r"[\s\[<>=!~;@(]")


def _dependency_name(entry: str) -> str:
    """Return the normalized project name of a PEP 508 requirement string."""
    name = _REQUIREMENT_NAME_END.split(entry.strip(), maxsplit=1)[0]
    return re.sub(r"[-_.]+", "-", name).lower()


def _imports(library: str, source: str) -> bool:
    """Return True if *source* has an ``import``/``from`` statement for *library*."""
    pattern = re.compile(
        rf"^\s*(?:import|from)\s+{re.escape(library)}\b", re.MULTILINE
    )
    return pattern.search(source) is not None


def _load_config() -> Mapping[str, Any]:
    return tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))


def _runtime_dependencies(config: Mapping[str, Any]) -> list[str]:
    """Return every dependency an installed Vultron package can pull in.

    That is ``[project].dependencies`` and every optional-dependency extra,
    but not a ``[dependency-groups]`` group, which no installed package carries.
    """
    project = config.get("project", {})
    declared = list(project.get("dependencies", []))
    for extra in project.get("optional-dependencies", {}).values():
        declared.extend(extra)
    return declared


def _default_group_names(config: Mapping[str, Any]) -> list[str]:
    """Return the dependency groups a plain ``uv sync`` installs."""
    groups = config.get("dependency-groups", {})
    default = config.get("tool", {}).get("uv", {}).get("default-groups")
    if default is None:
        return [name for name in _UV_DEFAULT_GROUPS if name in groups]
    if default == "all":
        return list(groups)
    return list(default)


def _shipped_dependencies(config: Mapping[str, Any]) -> list[str]:
    """Return every dependency a deployed image can carry.

    That is the runtime set plus every group a plain ``uv sync`` installs,
    which is how ``docker/Dockerfile`` builds every deployed stage.
    """
    declared = _runtime_dependencies(config)
    groups = config.get("dependency-groups", {})
    for name in _default_group_names(config):
        declared.extend(
            entry for entry in groups.get(name, []) if isinstance(entry, str)
        )
    return declared


def _all_dependencies(config: Mapping[str, Any]) -> list[str]:
    """Return every dependency string, runtime and development alike."""
    declared = _runtime_dependencies(config)
    for group in config.get("dependency-groups", {}).values():
        declared.extend(entry for entry in group if isinstance(entry, str))
    return declared


def _named(library: str, entries: list[str]) -> list[str]:
    return [entry for entry in entries if _dependency_name(entry) == library]


def test_dependency_discovery_is_not_vacuous() -> None:
    """A ratchet that resolves no targets must fail, not pass (DF-09-009)."""
    config = _load_config()
    runtime = _runtime_dependencies(config)
    assert runtime, (
        f"No runtime dependencies parsed from {_PYPROJECT} — parser is broken."
    )
    # A known-present dependency, so a silently-emptied list cannot pass.
    assert any(entry.startswith("pydantic") for entry in runtime)
    assert len(_all_dependencies(config)) > len(runtime), (
        "No development dependency group parsed — parser is broken."
    )


def test_rdflib_is_not_a_shipped_dependency() -> None:
    """IMPLTS-06-003: rdflib may be a non-default development group only."""
    offenders = _named(
        DEV_ONLY_RDF_LIBRARY, _shipped_dependencies(_load_config())
    )
    assert not offenders, (
        f"'rdflib' is a runtime or default-group dependency in pyproject.toml "
        f"as {offenders}. Every deployed image installs those, and nothing "
        "reads the ontology at runtime, so rdflib belongs in a dependency "
        "group uv does not install by default (IMPLTS-06-003, ADR-0238)."
    )


def test_owlready2_is_not_a_dependency() -> None:
    """IMPLTS-06-003: owlready2 may not be declared in any group."""
    offenders = _named(RETIRED_RDF_LIBRARY, _all_dependencies(_load_config()))
    assert not offenders, (
        f"'owlready2' is declared in pyproject.toml as {offenders}. It has no "
        "use in the project (IMPLTS-06-003)."
    )


def test_runtime_dependencies_exclude_dependency_groups() -> None:
    """Negative control: a dev-group entry is not read as a runtime one."""
    config = {
        "project": {
            "dependencies": ["pydantic>=2"],
            "optional-dependencies": {"extra": ["rdflib>=7"]},
        },
        "dependency-groups": {"dev": ["owlready2"]},
    }
    assert _named("rdflib", _runtime_dependencies(config)) == ["rdflib>=7"]
    assert _named("owlready2", _runtime_dependencies(config)) == []
    assert _named("owlready2", _all_dependencies(config)) == ["owlready2"]


@pytest.mark.parametrize(
    ("uv_table", "shipped"),
    [
        ({}, ["pydantic>=2", "pytest"]),
        ({"default-groups": ["ontology"]}, ["pydantic>=2", "rdflib>=7"]),
        ({"default-groups": "all"}, ["pydantic>=2", "pytest", "rdflib>=7"]),
        ({"default-groups": []}, ["pydantic>=2"]),
    ],
)
def test_shipped_dependencies_follow_uv_default_groups(
    uv_table: dict[str, Any], shipped: list[str]
) -> None:
    """A plain ``uv sync`` installs ``dev`` unless ``default-groups`` says not."""
    config = {
        "project": {"dependencies": ["pydantic>=2"]},
        "dependency-groups": {"dev": ["pytest"], "ontology": ["rdflib>=7"]},
        "tool": {"uv": uv_table},
    }
    assert _shipped_dependencies(config) == shipped


def _is_runtime_import_offender(library: str, path: Path) -> bool:
    """Return True if *path*, importing *library*, breaks IMPLTS-06-003."""
    return not (
        library == DEV_ONLY_RDF_LIBRARY
        and path.is_relative_to(_ONTOLOGY_TOOLING_DIRECTORY)
    )


@pytest.mark.parametrize(
    ("library", "relative", "offends"),
    [
        ("rdflib", "vultron/metadata/ontology/generate.py", False),
        ("rdflib", "vultron/metadata/spec_dump.py", True),
        ("rdflib", "vultron/core/models/case.py", True),
        ("owlready2", "vultron/metadata/ontology/generate.py", True),
        ("owlready2", "vultron/core/models/case.py", True),
    ],
)
def test_runtime_import_exemption_covers_rdflib_in_the_generators_only(
    library: str, relative: str, offends: bool
) -> None:
    """The exemption admits rdflib under the generators and nothing else."""
    assert (
        _is_runtime_import_offender(library, _REPO_ROOT / relative) is offends
    )


@pytest.mark.parametrize("library", RDF_LIBRARIES)
def test_rdf_library_is_not_imported_by_runtime_code(library: str) -> None:
    """No module under vultron/ may import either library.

    The ontology generators under ``vultron/metadata/ontology/`` may import
    rdflib; tests may too. Reads the shared corpus rather than walking the
    tree, per TB-13-003 — this file is one of the siblings
    `test_ratchet_hygiene.py` polices.
    """
    offenders = sorted(
        str(path.relative_to(_REPO_ROOT))
        for path, source in _corpus.sources_mentioning(
            f"import {library}",
            f"from {library}",
            under=_REPO_ROOT / "vultron",
        )
        if _imports(library, source)
        and _is_runtime_import_offender(library, path)
    )
    assert not offenders, (
        f"'{library}' is imported by runtime modules {offenders}. RDF "
        "libraries are not runtime dependencies (IMPLTS-06-003)."
    )


def test_owlready2_is_not_imported_by_tests() -> None:
    """owlready2 is no dependency at all, so a test importing it cannot run."""
    offenders = sorted(
        str(path.relative_to(_REPO_ROOT))
        for path, source in _corpus.sources_mentioning(
            f"import {RETIRED_RDF_LIBRARY}",
            f"from {RETIRED_RDF_LIBRARY}",
            under=_REPO_ROOT / "test",
        )
        if _imports(RETIRED_RDF_LIBRARY, source)
    )
    assert not offenders, (
        f"'owlready2' is imported by {offenders}, but it is not a dependency "
        "(IMPLTS-06-003)."
    )


@pytest.mark.parametrize(
    "entry",
    [
        "rdflib>=7.2.1",
        "rdflib~=7.0",
        "rdflib<8",
        "RDFLib>=7",
        "rdflib ; python_version > '3'",
        "rdflib[sparql]>=7",
        "rdflib",
    ],
)
def test_dependency_name_parses_every_specifier_form(entry: str) -> None:
    """Negative control: no PEP 508 spelling of a retired name slips past."""
    assert _dependency_name(entry) == "rdflib"


@pytest.mark.parametrize(
    "source",
    [
        "import rdflib\n",
        "from rdflib import Graph\n",
        "from rdflib.namespace import RDF\n",
        "def f():\n    from rdflib import Graph\n",
        "import rdflib as rdf\n",
    ],
)
def test_import_detection_catches_every_import_form(source: str) -> None:
    """Negative control: both statement forms are caught, not only ``import``."""
    assert _imports("rdflib", source)


def test_import_detection_ignores_prose_and_lookalikes() -> None:
    assert not _imports("rdflib", '"""Mentions rdflib in prose."""\n')
    assert not _imports("rdflib", "import rdflibx\n")


def test_ontology_ttl_files_are_retained() -> None:
    """The ontology stays in the repository as Turtle files (ADR-0238).

    If this fails, the ontology was deleted rather than replaced, which would
    also make the `docs-withheld` declaration for the ontology pages stale.
    """
    assert list((_REPO_ROOT / "ontology").glob("*.ttl")), (
        "ontology/*.ttl is empty. ADR-0238 keeps the ontology in the "
        "repository as Turtle files; the rewrite replaces the 2024 files, "
        "it does not delete the ontology."
    )
