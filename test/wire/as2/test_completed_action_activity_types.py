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
"""Each semantic is carried by an activity that reports a completed act (VAM-01-008).

A received activity says what its sender has already done; it does not ask
the receiver to act.  ActivityStreams 2.0 defines each transitive activity
type that way ("indicates that the actor has accepted the object", and so
on), and Vultron's own ``Refuse`` is defined the same way.  The one AS2 type
that asks for something, ``Question``, is not used.  So every registered
pattern must name one of those completed-act types, and the registry's
phrase for each semantic states the act in the past tense.
"""

import re

import pytest

from vultron.semantic_registry import SEMANTIC_REGISTRY, SemanticEntry
from vultron.wire.as2.enums import (
    as_IntransitiveActivityType,
    as_TransitiveActivityType,
)

#: The completed-act activity types: AS2's transitive types and ``Refuse``.
_COMPLETED_ACT_TYPES = frozenset(str(t) for t in as_TransitiveActivityType)

#: Past-tense verbs a phrase may open with that do not end in ``-ed``.
_IRREGULAR_PAST = frozenset({"sent", "withdrew"})

_PHRASE = re.compile(r"^\{actor\} (?P<verb>[a-z]+)\b")

_PATTERNED = [e for e in SEMANTIC_REGISTRY if e.pattern is not None]


@pytest.mark.spec("VAM-01-008")
@pytest.mark.parametrize(
    "entry", _PATTERNED, ids=[e.semantics.name for e in _PATTERNED]
)
def test_the_pattern_names_a_completed_act_type(entry: SemanticEntry) -> None:
    assert entry.pattern is not None
    assert str(entry.pattern.activity_) in _COMPLETED_ACT_TYPES


@pytest.mark.spec("VAM-01-008")
def test_no_pattern_uses_the_question_type() -> None:
    """``Question`` asks the receiver for an answer: a request, not an act."""
    verbs = {str(e.pattern.activity_) for e in _PATTERNED if e.pattern}

    assert str(as_IntransitiveActivityType.QUESTION) not in verbs
    assert verbs, "the registry lists no patterns; the scan went blind"


@pytest.mark.spec("VAM-01-008")
@pytest.mark.parametrize(
    "entry",
    SEMANTIC_REGISTRY,
    ids=[e.semantics.name for e in SEMANTIC_REGISTRY],
)
def test_the_semantic_is_phrased_as_a_done_act(entry: SemanticEntry) -> None:
    phrase = entry.phrase
    match = _PHRASE.match(phrase)
    assert match is not None, phrase
    verb = match["verb"]

    assert verb.endswith("ed") or verb in _IRREGULAR_PAST, phrase
