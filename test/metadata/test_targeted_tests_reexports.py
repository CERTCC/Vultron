"""``targeted-tests`` follows re-exports inside ``vultron`` (#6222, PAD-18-002).

A test that reaches a changed module only through a module that re-exports
it must be selected. Each test builds a small fixture package on disk and
reads it through :func:`build_index`, as the command does.
"""

from pathlib import Path

import pytest

from vultron.metadata.planning.targeted_tests import (
    build_index,
    follow_reexports,
    widen_index,
)
from vultron.metadata.planning.targeted_tests.index import (
    importers,
    module_exports,
    module_reader,
)
from vultron.metadata.specs.backstop import FileChange, index_test_file

SOURCE = """\
def changed_fn():
    return 1


def other_fn():
    return 2
"""

#: The fixture package: ``vultron/pkg/source.py`` defines the two functions,
#: and every other module re-exports them in a different form.
PACKAGE = {
    "vultron/__init__.py": "",
    "vultron/pkg/__init__.py": "",
    "vultron/pkg/source.py": SOURCE,
    "vultron/pkg/star.py": "from vultron.pkg.source import *  # noqa: F403\n",
    "vultron/pkg/relative_star.py": "from .source import *  # noqa: F403\n",
    "vultron/pkg/chain.py": "from vultron.pkg.star import *  # noqa: F403\n",
    "vultron/pkg/named.py": "from vultron.pkg.source import changed_fn\n",
    "vultron/pkg/renamed.py": (
        "from vultron.pkg.source import changed_fn as renamed_fn\n"
    ),
    "vultron/pkg/declared.py": (
        'from vultron.pkg.source import changed_fn\n__all__ = ["changed_fn"]\n'
    ),
    "vultron/pkg/marked.py": (
        "from vultron.pkg.source import changed_fn  # noqa: F401\n"
    ),
    "vultron/pkg/aliased.py": (
        "from vultron.pkg.source import changed_fn as changed_fn\n"
    ),
    "vultron/pkg/used.py": (
        "from vultron.pkg.source import changed_fn\n\n\n"
        "def wrapper():\n    return changed_fn()\n"
    ),
    "vultron/pkg/shadowed.py": (
        "from vultron.pkg.source import *  # noqa: F403\n\n\n"
        "def changed_fn():\n    return 3\n"
    ),
    "vultron/pkg/limited.py": (
        '__all__ = ["other_fn"]\n\n\n'
        "def other_fn():\n    return 4\n\n\n"
        "def changed_fn():\n    return 5\n"
    ),
    "vultron/pkg/through_limited.py": (
        "from vultron.pkg.limited import *  # noqa: F403\n"
    ),
    "vultron/pkg/module_alias.py": "import vultron.pkg.source as src\n",
    "vultron/pkg/alias_listed.py": (
        'import vultron.pkg.source as src\n__all__ = ["src"]\n'
    ),
    "vultron/pkg/alias_marked.py": (
        "import vultron.pkg.source as src  # noqa: F401\n"
    ),
    "vultron/pkg/marked_inline.py": (
        "from vultron.pkg.source import (\n"
        "    changed_fn,  # noqa: F401\n"
        "    other_fn,\n"
        ")\n"
    ),
    "vultron/pkg/marked_other.py": (
        "from vultron.pkg.source import (\n"
        "    changed_fn,\n"
        "    other_fn,  # noqa: F401\n"
        ")\n"
    ),
    "vultron/pkg/marked_statement.py": (
        "from vultron.pkg.source import (  # noqa: F401\n"
        "    other_fn,\n"
        "    changed_fn,\n"
        ")\n"
    ),
    "vultron/pkg/cycle_a.py": "from vultron.pkg.cycle_b import *  # noqa: F403\n",
    "vultron/pkg/cycle_b.py": "from vultron.pkg.cycle_a import *  # noqa: F403\n",
}


def _write(root: Path, files: dict[str, str]) -> None:
    for path, text in files.items():
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)


def _selected(
    root: Path, test_source: str, lines: frozenset[int] = frozenset({1, 2})
) -> bool:
    """Whether a test with *test_source* is selected for a ``changed_fn`` edit."""
    _write(root, {**PACKAGE, "test/test_probe.py": test_source})
    change = FileChange("vultron/pkg/source.py", SOURCE, lines)
    return importers(change, build_index(root)) == ["test/test_probe.py"]


@pytest.mark.spec("PAD-18-002")
@pytest.mark.parametrize(
    "test_source",
    [
        pytest.param("import vultron.pkg.star as s\n", id="plain-alias"),
        pytest.param("import vultron.pkg.star\n", id="plain"),
        pytest.param("from vultron.pkg import star\n", id="module-object"),
        pytest.param("from vultron.pkg.star import *\n", id="star-of-star"),
        pytest.param("from vultron.pkg.star import changed_fn\n", id="name"),
        pytest.param("from vultron.pkg import relative_star\n", id="relative"),
        pytest.param("from vultron.pkg.chain import changed_fn\n", id="chain"),
        pytest.param("import vultron.pkg.chain\n", id="chain-module"),
    ],
)
def test_star_reexport_selects_the_importer(
    tmp_path: Path, test_source: str
) -> None:
    assert _selected(tmp_path, test_source)


@pytest.mark.spec("PAD-18-002")
@pytest.mark.parametrize(
    "test_source",
    [
        pytest.param("from vultron.pkg.named import changed_fn\n", id="name"),
        pytest.param(
            "from vultron.pkg.renamed import renamed_fn\n", id="renamed"
        ),
        pytest.param("from vultron.pkg import declared\n", id="all"),
        pytest.param("import vultron.pkg.marked\n", id="noqa-F401"),
        pytest.param("import vultron.pkg.aliased as a\n", id="as-itself"),
        pytest.param(
            "import vultron.pkg.marked_inline\n", id="noqa-F401-on-name-line"
        ),
        pytest.param(
            "import vultron.pkg.marked_statement\n",
            id="noqa-F401-on-first-line",
        ),
        pytest.param("import vultron.pkg.alias_listed\n", id="module-in-all"),
        pytest.param(
            "import vultron.pkg.alias_marked\n", id="module-noqa-F401"
        ),
        pytest.param(
            "from vultron.pkg.module_alias import src\n", id="module"
        ),
    ],
)
def test_named_reexport_selects_the_importer(
    tmp_path: Path, test_source: str
) -> None:
    assert _selected(tmp_path, test_source)


@pytest.mark.spec("PAD-18-002")
@pytest.mark.parametrize(
    "test_source",
    [
        # A whole-module import does not follow the module's own imports:
        # that reach is CI's (ADR-0126). Only a declared re-export counts.
        pytest.param("import vultron.pkg.used\n", id="used-not-declared"),
        pytest.param(
            "import vultron.pkg.module_alias\n", id="module-not-declared"
        ),
        # A name's own marker covers that name, not its neighbours.
        pytest.param(
            "import vultron.pkg.marked_other\n", id="noqa-on-other-name"
        ),
        pytest.param("from vultron.pkg.used import wrapper\n", id="other"),
        # The module's own definition hides the star-imported one.
        pytest.param(
            "from vultron.pkg.shadowed import changed_fn\n", id="shadowed"
        ),
        # ``__all__`` limits what a star import binds.
        pytest.param(
            "from vultron.pkg.through_limited import changed_fn\n",
            id="outside-all",
        ),
        pytest.param(
            "from vultron.pkg.star import other_fn\n", id="unchanged"
        ),
    ],
)
def test_unrelated_reexport_importer_is_not_selected(
    tmp_path: Path, test_source: str
) -> None:
    assert not _selected(tmp_path, test_source)


@pytest.mark.spec("PAD-18-002")
@pytest.mark.parametrize(
    "test_source",
    [
        pytest.param("import vultron.pkg.cycle_a\n", id="whole-module"),
        pytest.param(
            "from vultron.pkg.cycle_a import changed_fn\n", id="by-name"
        ),
    ],
)
def test_a_reexport_cycle_terminates(tmp_path: Path, test_source: str) -> None:
    assert not _selected(tmp_path, test_source)


@pytest.mark.spec("PAD-18-002")
def test_a_module_level_change_reaches_a_star_reexport_importer(
    tmp_path: Path,
) -> None:
    """An import line in the source changes what the star import binds."""
    source = "import os\n" + SOURCE
    _write(
        tmp_path,
        {
            **PACKAGE,
            "test/test_probe.py": ("from vultron.pkg.star import other_fn\n"),
        },
    )
    change = FileChange("vultron/pkg/source.py", source, frozenset({1}))
    assert importers(change, build_index(tmp_path)) == ["test/test_probe.py"]


@pytest.mark.spec("PAD-18-002")
def test_an_unreadable_module_adds_nothing() -> None:
    """A module the reader cannot resolve (missing, unparseable) is skipped."""
    test = index_test_file(
        "test/test_probe.py", "from vultron.missing import thing\n"
    )
    assert test is not None
    tests = {test.path: test}
    assert follow_reexports(tests, lambda module: None) == tests


#: The repository root, for the check against the real examples package.
ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.spec("PAD-18-002")
def test_an_embargo_example_change_selects_its_examples_test() -> None:
    """The #6222 case: the test reaches ``embargo.py`` via ``vocab_examples``.

    The real test file and the real ``vultron`` modules, followed as
    :func:`build_index` follows them, but with that one file indexed: the
    whole tree's index took 11.5 s alone, over the unit budget, to answer
    for one file (#6855). The test imports no test-side module, so there is
    nothing for :func:`widen_index` to fold in.
    """
    path = "vultron/wire/as2/vocab/examples/embargo.py"
    source = (ROOT / path).read_text(encoding="utf-8")
    line = next(
        n
        for n, text in enumerate(source.splitlines(), start=1)
        if text.startswith("def activate_embargo(")
    )
    test = "test/wire/as2/vocab/test_vocab_embargo_examples.py"
    indexed = index_test_file(test, (ROOT / test).read_text(encoding="utf-8"))
    assert indexed is not None
    assert not indexed.test_imports, "widen_index has helpers to fold in"
    index = follow_reexports(
        widen_index({test: indexed}, {}), module_reader(ROOT)
    )
    change = FileChange(path, source, frozenset({line}))
    assert importers(change, index) == [test]


# ---------------------------------------------------------------------------
# Reading one module (module_exports)
# ---------------------------------------------------------------------------


def test_a_package_resolves_a_relative_import_from_itself() -> None:
    found = module_exports(
        "vultron.pkg",
        "from .source import *\nfrom . import sub\nfrom .. import up\n",
        package=True,
    )
    assert found is not None
    assert found.stars == ("vultron.pkg.source",)
    assert found.named["sub"] == ("vultron.pkg", "sub")
    # ``vultron`` itself is a package a re-export can come from.
    assert found.named["up"] == ("vultron", "up")


def test_a_relative_import_above_the_root_is_ignored() -> None:
    found = module_exports("vultron.mod", "from ... import far\n")
    assert found is not None
    assert found.named == {}


def test_non_vultron_imports_are_ignored() -> None:
    found = module_exports(
        "vultron.mod",
        "import os.path as p\nfrom pydantic import *\nfrom os import sep\n",
    )
    assert found is not None
    assert (found.named, found.stars) == ({}, ())


def test_every_form_of_all_is_read() -> None:
    found = module_exports(
        "vultron.mod",
        "__all__ = ['a']\n__all__ += ('b', 1)\n__all__: list[str] = ['c']\n"
        "__all__ = sorted(__all__)\n",
    )
    assert found is not None
    assert found.all_names == frozenset({"a", "b", "c"})


def test_without_all_a_star_import_skips_private_names() -> None:
    found = module_exports("vultron.mod", "def _private():\n    pass\n")
    assert found is not None
    assert found.all_names is None
    assert not found.star_binds("_private")
    assert found.star_binds("public")


def test_an_unparseable_module_has_no_exports() -> None:
    assert module_exports("vultron.mod", "def broken(:\n") is None


@pytest.mark.spec("PAD-18-002")
def test_a_star_import_of_a_missing_module_adds_nothing(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        {
            **PACKAGE,
            "vultron/pkg/dangling.py": "from vultron.pkg.gone import *\n",
            "test/test_probe.py": (
                "from vultron.pkg.dangling import changed_fn\n"
            ),
        },
    )
    change = FileChange("vultron/pkg/source.py", SOURCE, frozenset({1, 2}))
    assert importers(change, build_index(tmp_path)) == []


@pytest.mark.spec("PAD-18-002")
@pytest.mark.parametrize(
    "reexport",
    [
        pytest.param("from vultron import top  # noqa: F401\n", id="from"),
        pytest.param("import vultron.top as top  # noqa: F401\n", id="alias"),
    ],
)
def test_a_reexport_from_the_root_package_is_followed(
    tmp_path: Path, reexport: str
) -> None:
    """A module re-exporting a top-level ``vultron`` module (#6222)."""
    _write(
        tmp_path,
        {
            "vultron/__init__.py": "",
            "vultron/top.py": SOURCE,
            "vultron/pkg/__init__.py": "",
            "vultron/pkg/root.py": reexport,
            "test/test_probe.py": "import vultron.pkg.root\n",
        },
    )
    change = FileChange("vultron/top.py", SOURCE, frozenset({1, 2}))
    assert importers(change, build_index(tmp_path)) == ["test/test_probe.py"]
