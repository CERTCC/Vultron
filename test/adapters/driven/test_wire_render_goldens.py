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

"""Golden render output for every ``CORE_VOCABULARY`` entry (#3490 AC-2).

The goldens were captured from ``As2WireRenderAdapter.render()`` *before* it
stopped resolving a wire counterpart (ARCH-25-001, ADR-0099), so this test is the
evidence that the one-object-model render is a behaviour-preserving change.
The ``VultronNote`` and ``VultronActivity``-family entries were added after:
the port refused them until ARCH-25-004 (ADR-0099) moved them onto ``CoreObject``.
Later ``main`` changes were then regenerated in: ``CoreActorCollection`` was
deleted (#3563), actors derived an absent inbox/outbox from their id
(#3616), a participant carries its ``joined`` fact (#4046), and a case's
embargoes live in its ``embargoRegister`` (ADR-0122, #4290), a consent row
is an AS2 object of its own (ADR-0122, #4713), a case always names its
owner, so it carries its seeded status and genesis hash (#5092), an actor
no longer derives the inbox/outbox its profile does not state (#5177),
every timestamp takes the fixed six-digit form (ADR-0167, #5452), an
authored case status carries no ``updated`` (CM-29-006, #5749), and the
top-level ``@context`` is the AS2-then-Vultron list that nested objects do
not restate (VM-10-001, VM-10-004, #6006), a case reference's ``url`` is
an ``as:Link`` (#6249), and a seeded first status takes its object's own
``published`` rather than the clock (ADR-0176, #5758), and an embargo
policy names its actor in ``attributedTo`` and carries no ``inbox``
(ADR-0194, #6410), a case proposal is a core class (ARCH-25-003,
#6722), an embargo carries its own ``status`` (ADR-0202, #6481), and a
participant record carries its product statuses (CM-37-002, #6781), and a
case status carries its public-state basis (SDO-03-011, #6895).

Two value classes are generated afresh on every construction by nested
defaults and are normalised before comparison: minted ``urn:uuid:`` ids and
wall-clock timestamps.  Every timestamp the fixture pins is compared exactly.

Regenerate (only when a render change is intended and reviewed)::

    PYTHONPATH=. uv run python test/adapters/driven/test_wire_render_goldens.py
"""

import json
import re
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from test.support.core_vocab import build_core_vocab
from vultron.adapters.driven.wire_render import As2WireRenderAdapter

GOLDEN_PATH = Path(__file__).parent / "golden" / "wire_render_core_vocab.json"

_PINNED = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
_PINNED_PREFIX = "2026-01-02T03:04:05"
_UUID_URN = re.compile(r"urn:uuid:[0-9a-f-]{36}")
_TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})?"
)


def _normalise(value: object) -> object:
    if isinstance(value, dict):
        return {k: _normalise(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalise(v) for v in value]
    if isinstance(value, str):
        value = _UUID_URN.sub("urn:uuid:<minted>", value)
        return _TIMESTAMP.sub(
            lambda m: (
                m.group(0)
                if m.group(0).startswith(_PINNED_PREFIX)
                else "<clock>"
            ),
            value,
        )
    return value


@cache
def _render_all() -> dict[str, Any]:
    built, unconstructible = build_core_vocab(
        "golden", {"published": _PINNED, "updated": _PINNED}
    )
    assert not unconstructible, (
        "every CORE_VOCABULARY entry must be covered by the render goldens; "
        f"could not construct: {unconstructible}"
    )
    adapter = As2WireRenderAdapter()
    return {name: _normalise(adapter.render(obj)) for name, obj in built}


def _golden() -> dict[str, Any]:
    golden: dict[str, Any] = json.loads(GOLDEN_PATH.read_text())
    return golden


def test_goldens_cover_every_core_vocabulary_entry() -> None:
    assert set(_render_all()) == set(_golden())


@pytest.mark.parametrize("name", sorted(_render_all()))
def test_render_matches_golden(name: str) -> None:
    assert _render_all()[name] == _golden()[name]


if __name__ == "__main__":
    GOLDEN_PATH.parent.mkdir(exist_ok=True)
    GOLDEN_PATH.write_text(
        json.dumps(_render_all(), indent=2, sort_keys=True) + "\n"
    )
    print(f"wrote {GOLDEN_PATH}")
