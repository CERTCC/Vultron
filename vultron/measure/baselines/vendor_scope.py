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

"""The desiderata of a vendor's scope, and the contested ones it leaves out.

:func:`scope_desiderata` is the one list the measures score: case advice
sums it, a vendor's case score scores it, and the case shadow tool shows
it.  :data:`CONTESTED` names the desiderata outside every scope.
"""

from functools import cache

from vultron.measure.baselines.catalog import Desideratum, fits_vendor
from vultron.measure.baselines.desiderata import (
    CATALOG,
    DEFENSIVE,
    V_I_BEFORE_F_J,
)
from vultron.measure.baselines.implication_search import count_once

_FIX_FIRST_NOTATIONS = frozenset(
    {
        r"$\evF \prec \evM$",
        r"$\evF \prec \evDt$",
        r"$\evFpub \prec \evMpub$",
        r"$\evFpub \prec \evDtpub$",
    }
)

FIX_FIRST: tuple[Desideratum, ...] = tuple(
    d for d in DEFENSIVE if d.notation in _FIX_FIRST_NOTATIONS
)
"""``F ≺ M``, ``F ≺ Dt``, ``Fpub ≺ Mpub`` and ``Fpub ≺ Dtpub``: a fix before
a lesser defense, in catalog order."""

CONTESTED: frozenset[Desideratum] = frozenset({V_I_BEFORE_F_J, *FIX_FIRST})
"""The desiderata outside every vendor's scope, because they are contested.

``V_i ≺ F_j`` asks every vendor to be aware before another vendor's fix is
ready, and whether that is desirable is still open (#6502).

The :data:`FIX_FIRST` desiderata are met when the lesser defense never
comes, and the chance walk may end without it, more often the sooner it
ends.  So a move that ends the case sooner, such as closing a report
never accepted, gains on all four, and case advice would show it as
harm-free.  They stay out of the scope until that is settled (#7281);
Epic #7293 sets the direction.
"""


@cache
def scope_desiderata(deployer: bool = False) -> tuple[Desideratum, ...]:
    """The desiderata of a vendor's scope, in catalog order, each group of
    equivalent ones once (ADR-0200).

    Every desideratum of every theme but the :data:`CONTESTED` ones, less
    each one equivalent to one before it (:func:`count_once`): ``E ≺ P``
    stands for the three ``E`` desiderata, ``Ex_own ≺ P`` for the three
    ``Ex_own`` ones, and the twelve's ``F ≺ P`` for ``F_i ≺ P``, the same
    ordering for each vendor.  *deployer* is whether the vendor also
    deploys: it keeps the desiderata that fit it
    (:func:`~vultron.measure.baselines.catalog.fits_vendor`), so a
    deploying vendor's own completion goal holds its deployment.  This is
    the one list of the desiderata the measures score: case advice sums
    it, a vendor's case score scores it, and the case shadow tool's
    Desiderata table shows it, so a desideratum added to the catalog
    reaches all three at once.  Computed on first use:
    finding the equivalent pairs walks the model.
    """
    return count_once(
        d for d in CATALOG if d not in CONTESTED and fits_vendor(d, deployer)
    )
