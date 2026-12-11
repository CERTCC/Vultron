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
"""Tests for writing and checking the generated ontology (ADR-0238, #6425 AC-3)."""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF

import vultron.metadata.ontology as ontology_package
from vultron.metadata.base import repo_root
from vultron.metadata.ontology import cli, sync
from vultron.metadata.ontology.layer import ONTOLOGY_IRI, WRITE_COMMAND
from vultron.metadata.ontology.sync import (
    CATALOG_PATH,
    ENTRY_PATH,
    GENERATED_LAYERS,
    desired_files,
    render_catalog,
    stale_files,
    write_ontology,
)

_CATALOG_NS = "{urn:oasis:names:tc:entity:xmlns:xml:catalog}"


@pytest.fixture(scope="module")
def desired() -> dict[str, str]:
    return desired_files()


@pytest.mark.spec("VM-11-011")
def test_committed_ontology_is_not_stale() -> None:
    """AC-3: the drift guard. Runs in the unit suite, so it also catches a
    deleted file, which the pre-commit hook's file filter cannot."""
    assert not stale_files(), (
        f"{', '.join(stale_files())} differ from a fresh generation;"
        f" run '{WRITE_COMMAND}'."
    )


@pytest.mark.spec("VM-11-010")
def test_the_generated_files_are_each_layer_the_entry_and_the_catalog(
    desired: dict[str, str],
) -> None:
    assert set(desired) == {
        *(layer.path for layer in GENERATED_LAYERS),
        ENTRY_PATH,
        CATALOG_PATH,
    }
    # A subset, not equality: a layer added by a concurrent change must not
    # fail this test, only one this list names going missing.
    assert {
        "wire-terms",
        "semantic-types",
        "occasions",
        "state-machines",
        "objects",
        "case-state-events",
        "formal-protocol",
    } <= {layer.name for layer in GENERATED_LAYERS}


@pytest.mark.spec("VM-11-013")
def test_the_entry_file_imports_every_layer(desired: dict[str, str]) -> None:
    entry = Graph().parse(data=desired[ENTRY_PATH], format="turtle")
    ontology = URIRef(ONTOLOGY_IRI)
    assert (ontology, RDF.type, OWL.Ontology) in entry
    assert set(entry.objects(ontology, OWL.imports)) == {
        layer.iri for layer in GENERATED_LAYERS
    }


@pytest.mark.spec("VM-11-014")
def test_the_catalog_resolves_each_import_to_its_layer_file(
    desired: dict[str, str],
) -> None:
    """Protégé reads the catalog beside the entry file; each import must
    resolve to the file that declares that ontology."""
    # The catalog is the generator's own output, not untrusted input.
    root = ET.fromstring(desired[CATALOG_PATH])  # noqa: S314
    assert root.tag == f"{_CATALOG_NS}catalog"
    mapping = {
        element.attrib["name"]: element.attrib["uri"]
        for element in root.iter(f"{_CATALOG_NS}uri")
    }
    directory = Path(ENTRY_PATH).parent
    entry = Graph().parse(data=desired[ENTRY_PATH], format="turtle")
    imports = set(entry.objects(URIRef(ONTOLOGY_IRI), OWL.imports))
    assert set(mapping) == {str(i) for i in imports}
    for iri, file_name in mapping.items():
        text = desired[str(directory / file_name)]
        layer = Graph().parse(data=text, format="turtle")
        assert set(layer.subjects(RDF.type, OWL.Ontology)) == {URIRef(iri)}


@pytest.mark.spec("VM-11-014")
def test_the_catalog_does_not_depend_on_layer_order() -> None:
    assert render_catalog(GENERATED_LAYERS) == render_catalog(
        tuple(reversed(GENERATED_LAYERS))
    )


@pytest.mark.spec("VM-11-010", "VM-11-011")
def test_write_then_check_round_trips(tmp_path: Path) -> None:
    """AC-3: the write command writes every file, after which the check
    passes; a changed or missing file fails it again."""
    assert set(write_ontology(tmp_path)) == set(desired_files())
    assert stale_files(tmp_path) == []
    assert write_ontology(tmp_path) == []

    layer_file = tmp_path / GENERATED_LAYERS[0].path
    layer_file.write_text(layer_file.read_text() + "# edited\n")
    (tmp_path / CATALOG_PATH).unlink()
    assert set(stale_files(tmp_path)) == {
        GENERATED_LAYERS[0].path,
        CATALOG_PATH,
    }


@pytest.mark.spec("VM-11-011")
def test_the_check_command_fails_on_a_stale_file(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sync, "stale_files", lambda: [ENTRY_PATH])
    with pytest.raises(SystemExit) as exited:
        cli.main(["--check"])
    assert exited.value.code == 1
    error = capsys.readouterr().err
    assert ENTRY_PATH in error
    assert WRITE_COMMAND in error


@pytest.mark.spec("VM-11-011")
def test_the_check_command_passes_when_in_sync(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sync, "stale_files", lambda: [])
    cli.main(["--check"])
    assert "in sync" in capsys.readouterr().out


@pytest.mark.spec("VM-11-010")
def test_the_write_command_writes_into_the_repository(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sync, "write_ontology", lambda: [ENTRY_PATH])
    cli.main(["--write"])
    assert f"Wrote {ENTRY_PATH}" in capsys.readouterr().out


def test_the_command_names_the_group_when_rdflib_is_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """rdflib is not in uv's default groups (IMPLTS-06-003), so a plain
    environment gets a fix, not a traceback."""
    monkeypatch.setitem(sys.modules, "rdflib", None)
    monkeypatch.delitem(sys.modules, "vultron.metadata.ontology.sync")
    monkeypatch.delattr(ontology_package, "sync")
    with pytest.raises(SystemExit) as exited:
        cli.main(["--check"])
    assert exited.value.code == 2
    assert "uv run --group ontology ontology" in capsys.readouterr().err


@pytest.mark.spec("VM-11-011")
def test_the_committed_files_are_under_the_repository_ontology_directory() -> (
    None
):
    for path in desired_files():
        assert (repo_root() / path).is_file(), path


@pytest.mark.spec("VM-11-010")
def test_the_write_command_reports_nothing_to_write(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sync, "write_ontology", lambda: [])
    cli.main(["--write"])
    assert "already in sync" in capsys.readouterr().out


def test_the_command_re_raises_a_missing_module_other_than_rdflib(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only a missing rdflib is the group's fix; anything else is a bug."""
    monkeypatch.setitem(sys.modules, "vultron.metadata.ontology.sync", None)
    monkeypatch.delattr(ontology_package, "sync")
    with pytest.raises(ModuleNotFoundError) as raised:
        cli.main(["--check"])
    assert raised.value.name == "vultron.metadata.ontology.sync"
