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
"""Architecture boundary test: core code must not type an AS2 spelling.

ARCH-25-002 (ADR-0099): core field names follow Python convention and the AS2
spelling lives in a Pydantic alias.  **Core code MUST NOT type an AS2
spelling** — it names ``in_reply_to``, never ``inReplyTo``.

Spec: ARCH-20-001; ARCH-25-002 (ADR-0099).  Issue #3485 AC-1 and AC-4.

Declaration versus use
----------------------
The whole difficulty is that AS2 spellings *must* appear in core — 234 core
fields carry an AS2 alias, and that is the mechanism ADR-0099 chose.  A regex
over the file would flag every one of those and be useless.  So this ratchet
distinguishes **declaring** a spelling from **using** one, by position in the
AST rather than by spelling:

Declaration — allowed:
  the value of an ``alias=`` / ``validation_alias=`` / ``serialization_alias=``
  keyword argument, including a spelling nested inside an ``AliasChoices(...)``
  or ``AliasPath(...)`` in that position.  This is the ADR's mechanism.

Prose — allowed:
  a module, class or function docstring.  Docstrings describe the wire shape to
  a reader; they are not logic.  Note that a spelling merely *embedded* in a
  longer message (``f"{semantic_type}: payloadSnapshot.actor must be …"``) is not
  flagged either, because the literal as a whole is not a spelling — only a
  literal whose entire value is one AS2 field name is.  A dict key, a
  comparison operand and a translation-table entry are always exactly that, so
  nothing real escapes.

Use — forbidden:
  everything else.  A subscript, a ``.get()`` argument, a set or tuple of keys,
  a hand-written camelCase-to-snake_case map — anything core *reads or writes*
  by its AS2 name.

Core code that genuinely has to key an AS2-shaped mapping — the ledger payload
snapshot is the real case (CLP-07-011) — asks
:mod:`vultron.core.models.wire_keys` for the spelling, which reads it from the
field's own alias or derives it with the same ``to_camel`` generator the models
use.  That keeps the declaration the single source of truth.

Ratchet pattern
---------------
``KNOWN_VIOLATIONS`` documents every site awaiting migration.  The test asserts
``actual == KNOWN_VIOLATIONS``, so adding a violation fails immediately and
fixing one fails until its entry is removed.  It is empty and should stay that
way.

The namespace URI
-----------------
The scan above is anchored on an identifier, so it cannot see the AS2
*namespace* URI — the other shape a wire constant takes when it leaks into
core.  A second, baseline-free check covers it: no module under
``vultron/core/`` may spell it at all.  See the comment above
``test_core_does_not_reference_the_as2_namespace``.
"""

import ast
import re
from pathlib import Path

from test.architecture import _corpus, _fact_record
from test.architecture._fact_record import FileFacts
from vultron.wire.as2.vocab.base.base import ACTIVITY_STREAMS_NS

_CORE_ROOT = _corpus.REPO_ROOT / "vultron" / "core"

#: An identifier-shaped camelCase word: one or more lowercase-initial segments
#: followed by at least one capitalised segment, and nothing else.  Anchored at
#: both ends deliberately — see "Declaration versus use" above.
#:
#: The anchoring also excludes the case-state pattern strings under
#: ``vultron/core/case_states/`` (``"v..P.."``, ``"vfDPx"``): they carry capitals
#: but are not identifiers, so they never match and need no exemption.
_AS2_SPELLING = re.compile(r"^[a-z][a-z0-9]*(?:[A-Z][a-z0-9]*)+$")

#: Keyword arguments whose value declares an AS2 spelling rather than using one.
_ALIAS_KEYWORDS = frozenset(
    {"alias", "validation_alias", "serialization_alias"}
)

# ---------------------------------------------------------------------------
# Known sites awaiting migration.  Entries are ``(repo-relative path, spelling)``
# and every entry MUST carry a comment saying why it cannot be derived from a
# field alias yet.
# ---------------------------------------------------------------------------
KNOWN_VIOLATIONS: frozenset[tuple[str, str]] = frozenset()


def _alias_declaration_literals(tree: ast.AST) -> set[int]:
    """Return ``id()`` of every string literal declaring a Pydantic alias.

    Walks the whole keyword value, so ``AliasChoices("rmState", "rm_state",
    "rm")`` is covered as well as a bare ``serialization_alias="rmState"``.
    """
    declared: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for keyword in node.keywords:
            if keyword.arg not in _ALIAS_KEYWORDS:
                continue
            for sub in ast.walk(keyword.value):
                if isinstance(sub, ast.Constant) and isinstance(
                    sub.value, str
                ):
                    declared.add(id(sub))
    return declared


def _docstring_literals(tree: ast.AST) -> set[int]:
    """Return ``id()`` of every module/class/function docstring literal."""
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(
            node,
            (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef),
        ):
            continue
        body = getattr(node, "body", [])
        if not body or not isinstance(body[0], ast.Expr):
            continue
        value = body[0].value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            docstrings.add(id(value))
    return docstrings


def _spellings_used(tree: ast.AST) -> set[tuple[int, str]]:
    """Return ``(line, spelling)`` for each AS2 spelling *used* in *tree*."""
    exempt = _alias_declaration_literals(tree) | _docstring_literals(tree)
    used: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant):
            continue
        if not isinstance(node.value, str):
            continue
        if id(node) in exempt:
            continue
        if _AS2_SPELLING.match(node.value):
            used.add((node.lineno, node.value))
    return used


def _may_spell_one(facts: FileFacts) -> bool:
    """Whether a file holds a string literal shaped like an AS2 spelling.

    The fact record keeps every string literal but docstrings, which
    :func:`_spellings_used` exempts too, so a file without one needs no
    parse; the walk then exempts alias declarations.
    """
    return any(map(_AS2_SPELLING.match, facts.strings))


def test_the_record_picks_a_file_using_a_spelling() -> None:
    """Control for the narrowing: a spelling used in code is in a file the
    record picks; one only in a docstring is not."""
    used = _fact_record.facts_of_source(
        "def f(d):\n    return d['rmState']\n", "vultron.core"
    )
    documented = _fact_record.facts_of_source(
        'def f():\n    """Reads rmState."""\n', "vultron.core"
    )
    assert _may_spell_one(used)
    assert not _may_spell_one(documented)


def _collect_violations() -> frozenset[tuple[str, str]]:
    """Return ``(repo-relative path, spelling)`` for every core-logic AS2 name."""
    violations: set[tuple[str, str]] = set()
    for py_file, tree in _fact_record.trees_where(
        _may_spell_one, under=_CORE_ROOT
    ):
        rel = py_file.relative_to(_corpus.REPO_ROOT).as_posix()
        for _line, spelling in _spellings_used(tree):
            violations.add((rel, spelling))
    return frozenset(violations)


def test_core_logic_types_no_as2_spelling() -> None:
    """No module under vultron/core/ uses an AS2 spelling outside an alias.

    Spec: ARCH-25-002 (ADR-0099), ARCH-20-001.  Issue #3485 AC-1.

    See the module docstring for how a declaration is told from a use.
    """
    actual = _collect_violations()
    new_violations = actual - KNOWN_VIOLATIONS
    resolved = KNOWN_VIOLATIONS - actual

    diff_lines: list[str] = []
    if new_violations:
        diff_lines.append(
            "NEW AS2 spellings used in core logic (ARCH-25-002, ADR-0099 — name the"
            " core field and get the AS2 key from"
            " vultron.core.models.wire_keys):"
        )
        diff_lines.extend(
            f"  + {path}: {spelling!r}"
            for path, spelling in sorted(new_violations)
        )
    if resolved:
        diff_lines.append(
            "RESOLVED (remove these entries from KNOWN_VIOLATIONS):"
        )
        diff_lines.extend(
            f"  - {path}: {spelling!r}" for path, spelling in sorted(resolved)
        )

    assert actual == KNOWN_VIOLATIONS, "\n\n" + "\n".join(diff_lines)


def test_alias_declarations_are_not_flagged() -> None:
    """A field declaring an AS2 alias is a declaration, not a violation.

    Guards the discriminator itself: without it the ratchet above could be
    "passing" because it flags nothing at all, or because someone weakened it
    into a whole-file regex that had to exempt every real alias.
    """
    tree = _corpus.parse_inline(
        "from pydantic import AliasChoices, Field\n"
        "class M:\n"
        "    rm = Field(\n"
        "        validation_alias=AliasChoices('rmState', 'rm_state', 'rm'),\n"
        "        serialization_alias='rmState',\n"
        "    )\n"
        "    in_reply_to = Field(alias='inReplyTo')\n"
    )
    assert _spellings_used(tree) == set()


def test_core_logic_use_is_flagged() -> None:
    """Each shape the fixed sites had is still caught.

    One case per repaired category: the subscript write, the ``.get()`` read,
    the tuple of keys, the hand-written translation table, and the equality
    comparison.
    """
    tree = _corpus.parse_inline(
        "snapshot['offerId'] = offer_id\n"
        "value = snapshot.get('rmState')\n"
        "keys = ('rmState', 'vfState', 'dState', 'caseStatus')\n"
        "twins = {'rmState': 'rm_state'}\n"
        "flag = key == 'payloadSnapshot'\n"
    )
    assert {spelling for _line, spelling in _spellings_used(tree)} == {
        "offerId",
        "rmState",
        "vfState",
        "dState",
        "caseStatus",
        "payloadSnapshot",
    }


def test_prose_is_not_flagged() -> None:
    """A spelling inside a sentence is prose; a bare literal is not.

    The message string is how CLP-07 and RSH-09 diagnostics name the field they
    are complaining about, and rewriting them into snake_case would stop them
    matching the spec they cite.
    """
    tree = _corpus.parse_inline(
        '"""Module docstring naming inReplyTo and payloadSnapshot."""\n'
        "def f(semantic_type):\n"
        '    """Checks payloadSnapshot.published (CLP-07-011)."""\n'
        "    raise ValueError(\n"
        "        f'{semantic_type}: payloadSnapshot.actor must be a non-empty URI'\n"
        "    )\n"
    )
    assert _spellings_used(tree) == set()


def test_scan_actually_reaches_core_modules() -> None:
    """The record holds the core tree, so a green result means something."""
    scanned = [path for path, _ in _fact_record.facts_under(_CORE_ROOT)]
    assert len(scanned) > 100
    assert Path(_CORE_ROOT / "models" / "participant_status.py") in scanned


# ---------------------------------------------------------------------------
# The namespace URI: the other shape a wire constant takes in core
# ---------------------------------------------------------------------------
#
# The scan above is anchored on an *identifier*, so it cannot see the AS2
# namespace URI — a different shape of the same mistake, and one no import
# ratchet catches either, because a copy-pasted literal is not an import
# (ARCH-01-001).  The URI is spelled in exactly one place:
# :data:`~vultron.core.models.base.context.ACTIVITY_STREAMS_NS`.  It lives in
# core for the reason ``VULTRON_CONTEXT_URI`` beside it does: under ADR-0099 the
# core classes are the objects that carry the default ``@context`` list, AS2
# first (VM-10-001, #6006), and core cannot import wire.  The wire layer
# re-exports it.  Every other core module names the constant.
#
# This check is zero-tolerance, not a ratchet: the one defining module is the
# only exemption, so the terminal value is reached (ARCH-18-005) and there is no
# baseline to carry.
#
# Loose reading: it can **invent** a violation, and it can **miss** one.  It
# invents because every occurrence counts, a docstring included, so core prose
# that quotes the URI rather than naming the constant trips it.  That is the
# intended answer — name ``ACTIVITY_STREAMS_NS``, or say "the ActivityStreams
# namespace" as ``core_object.py`` already does.  It misses
# any spelling the source text does not hold verbatim: an ``http://`` scheme, a
# literal split across two adjacent strings, or a URI assembled in an f-string.
# A plain substring scan is the right trade here — the mistake it exists to
# catch is a paste, and a paste is verbatim.

#: The one core module allowed to spell the AS2 namespace: its definition.
_AS2_NAMESPACE_HOME = "vultron/core/models/base/context.py"


def test_core_does_not_reference_the_as2_namespace() -> None:
    """No module under vultron/core/ spells the AS2 namespace URI.

    Spec: ARCH-01-001, ARCH-20-001.  Issue #3934 item 6.
    """
    violations = sorted(
        f"{rel}:{line}"
        for path, source in _corpus.sources_mentioning(
            ACTIVITY_STREAMS_NS, under=_CORE_ROOT
        )
        if (rel := path.relative_to(_corpus.REPO_ROOT).as_posix())
        != _AS2_NAMESPACE_HOME
        for line, text in enumerate(source.splitlines(), start=1)
        if ACTIVITY_STREAMS_NS in text
    )
    assert not violations, (
        "core spells the AS2 namespace URI outside its one definition"
        f" ({_AS2_NAMESPACE_HOME}); name ACTIVITY_STREAMS_NS instead"
        " (ARCH-01-001, ARCH-20-001):\n"
        + "\n".join(f"  + {v}" for v in violations)
    )


def test_the_namespace_scan_can_see_a_violation() -> None:
    """The needle is findable, so a green result above means something.

    Without this, a misspelled or renamed ``ACTIVITY_STREAMS_NS`` would make
    the check above scan for a string nothing contains, and pass everywhere —
    which is the vacuous shape it exists to replace.  The defining module is
    where the URI legitimately lives, so finding it there proves both the
    needle and the corpus walk over core.
    """
    found = [
        path.relative_to(_corpus.REPO_ROOT).as_posix()
        for path, _source in _corpus.sources_mentioning(
            ACTIVITY_STREAMS_NS, under=_CORE_ROOT
        )
    ]
    assert _AS2_NAMESPACE_HOME in found
