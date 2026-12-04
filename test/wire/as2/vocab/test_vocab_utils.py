#  Copyright (c) 2024-2025 Carnegie Mellon University and Contributors.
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
import inspect
import json
import os
import tempfile
import unittest
from collections.abc import Callable
from typing import Any

import pytest

import vultron.wire.as2.vocab.examples.vocab_examples as examples
from test.support.objects import make
from test.support.signatures import signature_of
from vultron.core.models._helpers import format_timestamp
from vultron.wire.as2.vocab.base.base import as_Base
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

# Rendering helpers and the CLI entry point, not vocabulary examples. Only
# ``main`` and ``example_names`` are load-bearing here: the others take a
# required argument, so ``_requires_arguments`` would exclude them anyway.
#: Module plumbing reachable from ``vocab_examples`` that is not an example
#: factory: the generator's entry point and table helpers, and the writers.
_NOT_EXAMPLES = frozenset(
    {
        "main",
        "json2md",
        "obj_to_file",
        "print_obj",
        "build_examples",
        "check_tables",
        "example_filename",
        "example_uuid",
        "example_names",
        "build_example",
        "render_example",
    }
)


def _candidate_example_funcs() -> list:
    """Every example function reachable from ``vocab_examples``."""
    funcs = []
    for name, obj in vars(examples).items():
        if name.startswith("_") or name in _NOT_EXAMPLES:
            continue
        if not inspect.isfunction(obj):
            continue
        if not obj.__module__.startswith("vultron.wire.as2.vocab.examples"):
            continue
        funcs.append(obj)
    return sorted(funcs, key=lambda f: f.__name__)


def _requires_arguments(func: Callable[..., object]) -> bool:
    return any(
        p.default is inspect.Parameter.empty
        and p.kind
        in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
        for p in signature_of(func).parameters.values()
    )


def _example_funcs() -> list:
    """Every zero-argument example function reachable from ``vocab_examples``.

    The ``markdown_exec`` blocks under ``docs/`` render these through
    ``render_example`` (#5893), so this list is what keeps the docs build
    from being the only place a broken example is detected.
    """
    return [
        f for f in _candidate_example_funcs() if not _requires_arguments(f)
    ]


class Foo(as_Base):
    bar: str = "baz"


def _frozen_report() -> as_VulnerabilityReport:
    """A report object carrying both timestamps."""
    return make(
        as_VulnerabilityReport,
        name="FDR-0000001",
        id_="https://vultron.example/reports/FDR-0000001",
        content="I found a vulnerability!",
        attributed_to="https://vultron.example/users/finndervul",
    )


class TestRenderedTimestamps(unittest.TestCase):
    """The renderers show an object's ``published``/``updated`` as built.

    An activity's proof asserts its ``published`` (``signing.authored_time``),
    so the renderer strips neither time; the generator pins both through
    ``_example_scope``.  ``Foo`` above declares neither, so these tests use a
    real domain object that carries both timestamps.
    """

    def test_frozen_wire_object_carries_both_timestamps(self) -> None:
        report = _frozen_report()
        assert report.published is not None
        assert report.updated is not None

    def test_json2md_keeps_timestamps_of_frozen_model(self) -> None:
        report = _frozen_report()

        rendered = examples.json2md(report)
        payload = json.loads(
            rendered.removeprefix("```json").removesuffix("```")
        )

        assert report.published is not None
        assert report.updated is not None
        assert payload["published"] == format_timestamp(report.published)
        assert payload["updated"] == format_timestamp(report.updated)
        assert payload["name"] == "FDR-0000001"

    def test_json2md_does_not_mutate_the_object_it_renders(self) -> None:
        """The examples are shared singletons served live by the example API.

        Changing one in place would change it for every other consumer too
        (the shared-singleton hazard of issue #1328), so rendering MUST
        leave its argument alone.
        """
        report = _frozen_report()
        published, updated = report.published, report.updated

        examples.json2md(report)

        assert report.published == published
        assert report.updated == updated

    def test_obj_to_file_keeps_timestamps_of_frozen_model(self) -> None:
        report = _frozen_report()
        with tempfile.TemporaryDirectory() as tmpdirname:
            filename = os.path.join(tmpdirname, "report.json")
            examples.obj_to_file(report, filename)

            with open(filename) as f:
                payload = json.load(f)

        assert report.published is not None
        assert report.updated is not None
        assert payload["published"] == format_timestamp(report.published)
        assert payload["updated"] == format_timestamp(report.updated)
        assert payload["name"] == "FDR-0000001"


@pytest.mark.parametrize("func", _example_funcs(), ids=lambda f: f.__name__)
def test_every_example_renders_as_json(func: Callable[..., Any]) -> None:
    """Every documented example must render to parseable JSON.

    The ``markdown_exec`` blocks in ``docs/`` render through
    ``render_example``, which is ``json2md`` of the built example, so a
    failure here is a broken page on the published site.
    """
    rendered = examples.json2md(func())

    assert rendered.startswith("```json")
    assert rendered.endswith("```")
    payload = json.loads(rendered.removeprefix("```json").removesuffix("```"))
    assert payload.get("type"), f"{func.__name__} rendered no AS2 type"
    # An activity is shown with the published time its proof asserts
    # (signing.authored_time): the renderer strips no top-level time.
    if "actor" in payload:
        assert payload.get("published"), f"{func.__name__} dropped published"
        assert payload["proof"]["created"] == payload["published"]


def test_example_func_discovery_is_not_vacuous() -> None:
    """Guard the ratchet above against silently collecting nothing."""
    names = {f.__name__ for f in _example_funcs()}

    assert len(names) > 50, f"only found {len(names)} example functions"
    for expected in ("gen_report", "case", "create_case", "propose_embargo"):
        assert expected in names


def test_no_example_func_is_excluded_from_the_ratchet() -> None:
    """An example that grows a required argument must fail here, not vanish.

    The ratchet parametrizes over zero-argument functions only, so without this
    check an example gaining a parameter would silently drop out of coverage
    while the suite stayed green.
    """
    excluded = [
        f.__name__
        for f in _candidate_example_funcs()
        if _requires_arguments(f)
    ]

    assert excluded == [], (
        "these example functions take required arguments, so the ratchet does "
        f"not render them: {', '.join(excluded)}"
    )


class TestVocabUtils(unittest.TestCase):
    def test_json2md(self) -> None:
        foo = Foo(bar="baz")

        txt = examples.json2md(foo)
        assert txt.startswith("```json")
        assert txt.endswith("```")
        assert "bar" in txt
        assert "baz" in txt

    def test_obj_to_file(self) -> None:
        foo = Foo(bar="baz")
        with tempfile.TemporaryDirectory() as tmpdirname:
            filename = tmpdirname + "/test.md"
            assert not os.path.exists(filename)
            examples.obj_to_file(foo, filename)
            assert os.path.exists(filename)

            with open(filename) as f:
                obj = json.load(f)
            assert obj["bar"] == "baz"


def test_rendered_example_keeps_an_inline_subclass_fields() -> None:
    """A nested subclass renders with its own fields, as a sender delivers it.

    ``Create.object`` is typed as a parent class, so a plain dump cut the inline
    ``CaseProposal`` down to that parent and dropped the ``object`` and
    ``target`` a receiver requires; the reference page showed a body no
    receiver would parse (#3745).
    """
    rendered = examples.json2md(examples.create_case_proposal())
    payload = json.loads(rendered.removeprefix("```json").removesuffix("```"))

    proposal = payload["object"]
    assert proposal["type"] == "CaseProposal"
    assert "object" in proposal
    assert "target" in proposal


if __name__ == "__main__":
    unittest.main()
