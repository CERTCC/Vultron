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

"""Each desideratum carries its theme, and no code branches on its origin (#6990).

The measures group desiderata by the protection each puts before an
exposure; where a desideratum was first listed is a record for the docs
catalog alone, so no scope or score treats the 2021 twelve as a group.
"""

import ast
from pathlib import Path

import pytest

from vultron.measure.baselines import (
    CATALOG,
    CONTESTED,
    DEFENSIVE,
    EXTENDED,
    ORIGINAL,
    ModelName,
    Origin,
    Theme,
)

_VULTRON = Path(__file__).resolve().parents[3] / "vultron"
_MEASURE = _VULTRON / "measure"

#: The theme of every desideratum, by notation (Epic #6989).
_THEMES: dict[str, Theme] = {
    **{
        rf"${n}$": Theme.DEFENSE
        for n in (
            r"\evD \prec \evP",
            r"\evF \prec \evP",
            r"\evD \prec \evX",
            r"\evD \prec \evA",
            r"\evF \prec \evX",
            r"\evF \prec \evA",
            r"\evF_i \prec \evP",
            r"(\evF \lor \evM) \prec \evP",
            r"(\evF \lor \evM) \prec \evX",
            r"(\evF \lor \evM) \prec \evA",
            r"(\evFpub \lor \evMpub) \prec \evX",
            r"(\evFpub \lor \evMpub) \prec \evA",
            r"\evDtpub \prec \evA",
            r"\evF \prec \evM",
            r"\evF \prec \evDt",
            r"\evFpub \prec \evMpub",
            r"\evFpub \prec \evDtpub",
        )
    },
    **{
        rf"${n}$": Theme.AWARENESS
        for n in (
            r"\evV \prec \evP",
            r"\evV \prec \evX",
            r"\evV \prec \evA",
            r"\evAc_i \prec \evP",
            r"\evAc_i \prec \evX",
            r"\evAc_i \prec \evA",
            r"\evVa_i \prec \evP",
        )
    },
    **{
        rf"${n}$": Theme.WARNING
        for n in (
            r"\evP \prec \evX",
            r"\evP \prec \evA",
            r"\evX \prec \evA",
        )
    },
    **{
        rf"${n}$": Theme.EMBARGO
        for n in (
            r"\evE \prec \evP",
            r"\evE \prec \evX",
            r"\evE \prec \evA",
            r"\evExOwn \prec \evP",
            r"\evExOwn \prec \evX",
            r"\evExOwn \prec \evA",
            r"\evF_i \prec \evExOwn",
        )
    },
    **{
        rf"${n}$": Theme.HANDLING
        for n in (
            r"\evAc_i \prec \evF_i",
            r"\evV_i \prec \evF_j",
            r"\evF_i \prec \evC_i",
            r"\evF_i, \evD_i \prec \evC_i",
            r"\evP, \evEx \prec \evC_i",
        )
    },
}


def test_every_desideratum_has_a_theme() -> None:
    catalog = CATALOG
    missing = [d.notation for d in catalog if not isinstance(d.theme, Theme)]
    assert not missing, f"desiderata without a theme: {missing}"
    assert {d.notation: d.theme for d in catalog} == _THEMES


def test_every_theme_has_a_desideratum() -> None:
    assert {d.theme for d in CATALOG} == set(Theme)


def test_each_desideratum_records_the_source_that_first_listed_it() -> None:
    assert {d.origin for d in ORIGINAL} == {Origin.REPORT_2021}
    assert {d.origin for d in EXTENDED} == {Origin.PROCESS_MODELS}
    assert {d.origin for d in DEFENSIVE} == {Origin.DEFENSIVE_FACTS}
    # No measure tells the twelve apart: they take chance from the same
    # model as the rest (ADR-0234).
    assert {d.model for d in ORIGINAL} == {ModelName.ONE_VENDOR}


def test_the_contested_desiderata_are_v_i_before_f_j_and_fix_first() -> None:
    assert {d.notation for d in CONTESTED} == {
        r"$\evV_i \prec \evF_j$",
        r"$\evF \prec \evM$",
        r"$\evF \prec \evDt$",
        r"$\evFpub \prec \evMpub$",
        r"$\evFpub \prec \evDtpub$",
    }


def _is_origin(node: ast.AST) -> bool:
    """Whether *node* is ``<x>.origin``, a member of :class:`Origin`, or a
    class pattern that matches on ``origin=``."""
    if isinstance(node, ast.MatchClass):
        return "origin" in node.kwd_attrs
    if not isinstance(node, ast.Attribute):
        return False
    return node.attr == "origin" or (
        isinstance(node.value, ast.Name) and node.value.id == "Origin"
    )


def _reads_origin(node: ast.AST) -> bool:
    """Whether *node*, or any expression inside it, reads an origin:
    ``d.origin.value`` and ``Origin.REPORT_2021.name`` count."""
    return any(_is_origin(n) for n in ast.walk(node))


def _decides_on(node: ast.AST) -> list[ast.expr | ast.pattern]:
    """The parts of *node* whose value decides what runs or what is picked:
    a comparison's sides, a test, a ``match`` subject, a ``case`` pattern
    and guard, a lookup key (``[k]`` or ``.get(k)``), and a ``key=``
    argument.  A key function passed by position (``groupby(ds, f)``) is
    not seen: no call in the scanned code passes one."""
    if isinstance(node, ast.Compare):
        return [node.left, *node.comparators]
    if isinstance(node, (ast.If, ast.While, ast.IfExp, ast.Assert)):
        return [node.test]
    if isinstance(node, ast.comprehension):
        return list(node.ifs)
    if isinstance(node, ast.Match):
        return [node.subject]
    if isinstance(node, ast.match_case):
        return [node.pattern, *([node.guard] if node.guard else [])]
    if isinstance(node, ast.Subscript):
        return [node.slice]
    if isinstance(node, ast.Call):
        keys: list[ast.expr | ast.pattern] = [
            k.value for k in node.keywords if k.arg == "key"
        ]
        if isinstance(node.func, ast.Attribute) and node.func.attr == "get":
            keys.extend(node.args[:1])
        return keys
    return []


def _origin_branches(source: str) -> list[int]:
    """The line of each place in *source* that decides on a desideratum's
    origin."""
    return sorted(
        {
            part.lineno
            for node in ast.walk(ast.parse(source))
            for part in _decides_on(node)
            if _reads_origin(part)
        }
    )


@pytest.mark.parametrize(
    "source",
    [
        "if d.origin is Origin.REPORT_2021: pass",
        "x = [d for d in ds if d.origin != Origin.PROCESS_MODELS]",
        "x = Origin.REPORT_2021 == d.origin",
        "x = d.origin in {Origin.REPORT_2021}",
        "match d.origin:\n    case _: pass",
        'x = d.origin.value == "2021 report"',
        "x = Origin.REPORT_2021.value == d.origin.value",
        "x = {Origin.REPORT_2021: 1}[d.origin]",
        "x = sorted(ds, key=lambda d: d.origin)",
        "if d.origin: pass",
        "x = 1 if d.origin else 2",
        "x = [d for d in ds if d.origin]",
        "while d.origin: pass",
        "assert d.origin",
        "x = LABELS.get(d.origin)",
    ],
)
def test_the_detector_finds_a_branch_on_origin(source: str) -> None:
    assert _origin_branches(source) == [1]


@pytest.mark.parametrize(
    "source",
    [
        "match d:\n    case Desideratum(origin=Origin.REPORT_2021): pass",
        "match x:\n    case Origin.REPORT_2021: pass",
        "match x:\n    case _ if d.origin: pass",
    ],
)
def test_the_detector_finds_a_case_on_origin(source: str) -> None:
    assert _origin_branches(source) == [2]


@pytest.mark.parametrize(
    "source",
    [
        "cell = d.origin.value",
        "row = (d.notation, d.origin.value)",
        'text = f"{d.origin}"',
    ],
)
def test_the_detector_lets_a_rendering_read_origin(source: str) -> None:
    assert _origin_branches(source) == []


def _desiderata_readers() -> list[Path]:
    """Every module that can hold a desideratum: the measurement layer, and
    each module elsewhere that imports it.

    ``origin`` is also an ActivityStreams property, so a module that never
    imports the layer is not scanned.
    """
    return sorted(
        path
        for path in _VULTRON.rglob("*.py")
        if _MEASURE in path.parents
        or "vultron.measure" in path.read_text(encoding="utf-8")
    )


def test_the_scan_reaches_every_reader_of_a_desideratum() -> None:
    readers = {
        p.relative_to(_VULTRON.parent).as_posix()
        for p in _desiderata_readers()
    }
    assert "vultron/measure/baselines/desiderata.py" in readers
    assert "vultron/measure/standing/desiderata.py" in readers
    assert any(r.startswith("vultron/shadow/") for r in readers)


def test_no_code_branches_on_a_desideratums_origin() -> None:
    files = _desiderata_readers()
    assert files
    found = [
        f"{path.relative_to(_VULTRON.parent)}:{line}"
        for path in files
        for line in _origin_branches(path.read_text(encoding="utf-8"))
    ]
    assert not found, (
        "the measures group desiderata by theme; read the model, not the "
        f"origin, to tell the twelve apart: {found}"
    )
