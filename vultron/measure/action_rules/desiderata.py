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
"""The case-advice desiderata an action rule may name, and what a rule claims
for each one it names (ADR-0235, ADR-0229).

* :func:`case_advice_desiderata` is the case-advice list, by plain name
  (:func:`desideratum_name`).
* :func:`defense_goals` names the desiderata a defense option serves.
* :class:`Claim` is what a rule claims its action does to one desideratum it
  names: that it serves it, or that it breaks it nowhere the rule matches.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from functools import cache
from types import MappingProxyType

from vultron.measure.action_rules.options import DEFENSE_OPTION_EVENTS
from vultron.measure.baselines import (
    Desideratum,
    scope_desiderata,
)
from vultron.measure.baselines.defenses import AVAILABILITIES


def desideratum_name(desideratum: Desideratum) -> str:
    """*desideratum*'s notation without LaTeX: ``F_i≺ExOwn``, ``(F∨M)≺P``."""
    return (
        desideratum.notation.strip("$")
        .replace(r"\ev", "")
        .replace(r" \prec ", "≺")
        .replace(r" \lor ", "∨")
    )


@cache
def case_advice_desiderata() -> Mapping[str, Desideratum]:
    """The case-advice desiderata list, by plain name, in catalog order.

    The desiderata each vendor's scope sums
    (:func:`~vultron.measure.baselines.scope_desiderata`): ``E≺P``
    stands for the three ``E`` desiderata and ``ExOwn≺P`` for the three
    ``ExOwn`` ones.  Computed on first use, as that list is.
    """
    return MappingProxyType(
        {desideratum_name(d): d for d in scope_desiderata()}
    )


def defense_goals(option: str) -> tuple[str, ...]:
    """The case-advice desiderata the defense option *option* serves, by
    plain name, in catalog order: each whose left side holds the fact it
    publishes, or the available fact it makes true with it (CEH-12-008).

    Raises:
        KeyError: *option* is not a defense option.
    """
    published = DEFENSE_OPTION_EVENTS[option]
    caused = {published} | {
        a.available for a in AVAILABILITIES if a.published is published
    }
    return tuple(
        name
        for name, desideratum in case_advice_desiderata().items()
        if any(
            event.kind in caused
            for ordering in desideratum.query.orderings
            for event in ordering.firsts
        )
    )


class Claim(StrEnum):
    """What a rule claims its action does to one desideratum it names
    (ADR-0235, ADR-0229)."""

    #: The action meets the desideratum or improves its odds.
    SERVES = "serves"
    #: The action neither breaks the desideratum nor raises the risk to it,
    #: wherever the rule matches.
    BREAKS_NONE = "breaks no goal"
