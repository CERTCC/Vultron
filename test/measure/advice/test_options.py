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

"""The options open from where a case stands, and the desiderata the
case advice judges (#6450, ADR-0235)."""

from test.measure.advice.cases import CASES
from vultron.measure.advice import CHANCE_EVENTS, open_options
from vultron.measure.baselines import (
    CONTESTED,
    EXTENDED,
    ORIGINAL,
    Desideratum,
    EventKind,
    Theme,
    scope_desiderata,
)

_K = EventKind


def _named(notation: str) -> Desideratum:
    (found,) = [d for d in (*ORIGINAL, *EXTENDED) if d.notation == notation]
    return found


def test_a_scope_holds_every_theme_but_the_contested_and_repeated_ones() -> (
    None
):
    scope = set(scope_desiderata())
    assert set(ORIGINAL) <= scope
    assert {d.theme for d in scope} == set(Theme)
    awareness = {d for d in EXTENDED if d.theme is Theme.AWARENESS}
    assert awareness <= scope
    assert not CONTESTED & scope
    # F_i ≺ P is the twelve's F ≺ P for each vendor, already in the scope.
    assert _named(r"$\evF_i \prec \evP$") not in scope


def test_a_scope_counts_each_group_of_equivalent_desiderata_once() -> None:
    scope = set(scope_desiderata())
    assert _named(r"$\evE \prec \evP$") in scope
    assert _named(r"$\evExOwn \prec \evP$") in scope
    assert _named(r"$\evF_i \prec \evExOwn$") in scope
    for dropped in (
        r"$\evE \prec \evX$",
        r"$\evE \prec \evA$",
        r"$\evExOwn \prec \evX$",
        r"$\evExOwn \prec \evA$",
    ):
        assert _named(dropped) not in scope


def test_no_open_option_is_a_chance_event() -> None:
    for case in CASES:
        kinds = {m.event.kind for m in open_options(case.prefix)}
        assert not kinds & CHANCE_EVENTS
        assert _K.P in kinds
