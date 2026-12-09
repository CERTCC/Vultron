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

"""What an ordering question asks of the walk."""

from collections.abc import Hashable
from typing import NamedTuple


class Ordering[E: Hashable](NamedTuple):
    """The ordering ``before ≺ after``."""

    before: E
    after: E


class OrderingQuery[E: Hashable](NamedTuple):
    """Every ordering in ``orderings`` holds, among walks where every ``given`` occurs.

    A desideratum is one ordering; a conjunction of desiderata (used to test
    whether one implies another) is several.  ``given`` scopes a desideratum
    to the cases it is measured over, such as cases whose embargo ends on
    its own terms.
    """

    orderings: tuple[Ordering[E], ...]
    given: frozenset[E] = frozenset()

    @property
    def watched(self) -> frozenset[E]:
        """The events whose first occurrence the walk must remember."""
        named = {e for o in self.orderings for e in o}
        return frozenset(named) | self.given

    @property
    def every(self) -> frozenset[int]:
        """The index of each ordering: the ``met`` set of a walk that meets them all."""
        return frozenset(range(len(self.orderings)))
