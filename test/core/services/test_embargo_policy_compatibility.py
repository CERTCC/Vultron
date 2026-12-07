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

"""Compatibility evaluation reads a policy's duration range (EP-03-002).

The evaluation that checks a proposed embargo against the target actor's
published ``EmbargoPolicy`` (EP-03-001) finds a duration outside the
declared ``minimum_duration``–``maximum_duration`` range incompatible, and
one inside it compatible.  A bound the policy does not declare limits
nothing.

No evaluator exists yet: EP-03 is production scope, and #424 tracks
building it.  The evaluator's name is this test's contract:
``vultron.core.services.embargo_compatibility.duration_is_compatible(policy,
duration) -> bool``.  Building it under that name makes every case below
run, and the strict ``xfail`` then fails loudly until it is removed.  #424
records the same name, so building it under another one is a change to this
test, made in the same pull request.
"""

import importlib
from collections.abc import Callable
from datetime import timedelta
from typing import cast

import pytest

from test.support.objects import make
from vultron.core.models.embargo_policy import EmbargoPolicy

_ACTOR = "https://example.org/actors/ep-03-002-vendor"

_Evaluator = Callable[[EmbargoPolicy, timedelta], bool]


def _evaluator() -> _Evaluator:
    """The compatibility evaluator's duration check.

    Raises:
        ModuleNotFoundError: while no evaluator is built (#424).
    """
    module = importlib.import_module(
        "vultron.core.services.embargo_compatibility"
    )
    return cast(_Evaluator, module.duration_is_compatible)


def _policy(
    minimum: timedelta | None = None, maximum: timedelta | None = None
) -> EmbargoPolicy:
    return make(
        EmbargoPolicy,
        attributed_to=_ACTOR,
        preferred_duration=timedelta(days=45),
        minimum_duration=minimum,
        maximum_duration=maximum,
    )


_DAYS = timedelta(days=1)


@pytest.mark.spec("EP-03-002")
@pytest.mark.xfail(
    strict=True,
    raises=ModuleNotFoundError,
    reason=(
        "EP-03-002: no compatibility evaluator checks a proposed duration"
        " against the target actor's declared minimum_duration and"
        " maximum_duration. Tracked by #424."
    ),
)
@pytest.mark.parametrize(
    ("minimum", "maximum", "proposed", "compatible"),
    [
        pytest.param(30, 90, 29, False, id="below-minimum"),
        pytest.param(30, 90, 91, False, id="above-maximum"),
        pytest.param(30, 90, 30, True, id="at-minimum"),
        pytest.param(30, 90, 90, True, id="at-maximum"),
        pytest.param(30, 90, 45, True, id="within-range"),
        pytest.param(30, None, 365, True, id="no-maximum-declared"),
        pytest.param(None, 90, 1, True, id="no-minimum-declared"),
        pytest.param(None, 90, 91, False, id="only-maximum-exceeded"),
        pytest.param(30, None, 29, False, id="only-minimum-missed"),
    ],
)
def test_the_duration_is_compatible_only_within_the_declared_range(
    minimum: int | None,
    maximum: int | None,
    proposed: int,
    compatible: bool,
) -> None:
    policy = _policy(
        minimum=None if minimum is None else minimum * _DAYS,
        maximum=None if maximum is None else maximum * _DAYS,
    )

    assert _evaluator()(policy, proposed * _DAYS) is compatible
