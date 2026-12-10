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

"""The shape of a desideratum of the catalog: its theme, origin, model and query.

:mod:`~vultron.measure.baselines.desiderata` lists the catalog and computes
its baselines; :mod:`~vultron.measure.baselines.completion` holds the
completion goal.  Both build on the types here, which name no desideratum.
"""

from enum import StrEnum
from typing import NamedTuple

from vultron.measure.baselines.events import Event
from vultron.measure.baselines.walk import OrderingQuery


class ModelName(StrEnum):
    """The models a baseline is taken from."""

    ONE_VENDOR = "one vendor"
    TWO_VENDOR = "two vendors"


type Query = OrderingQuery[Event]
"""A query over the joint models' events; an original desideratum's names vendor 1."""


class Theme(StrEnum):
    """The protection a desideratum puts before an exposure (Epic #6989).

    Almost every desideratum orders a protection before one of the exposure
    events ``P``, ``X`` and ``A``; its theme is the protection that comes
    first.  The measures group desiderata by theme alone: the end and
    embargo parts of a score and the docs catalog read it, and no measure
    groups them by :class:`Origin`.  A vendor's scope is every theme, less
    the :data:`~vultron.measure.baselines.vendor_scope.CONTESTED`
    desiderata, with equivalent desiderata counted once
    (:func:`~vultron.measure.baselines.vendor_scope.scope_desiderata`).
    """

    #: A defense is in place before the exposure: a fix ready or deployed,
    #: a mitigation, a detection, or one of them published; or a fix comes
    #: before a lesser defense.
    DEFENSE = "Defense"
    #: A vendor knows of the vul, or has accepted its report, before the
    #: exposure.
    AWARENESS = "Awareness"
    #: The public learns of the vul before exploits and attacks.
    WARNING = "Warning"
    #: An embargo starts, or ends on its own terms, before the exposure.
    EMBARGO = "Embargo"
    #: A vendor handles its report: accepts it before its fix is ready,
    #: learns of the vul before another vendor's fix is ready, and closes it
    #: only once its work is done (ADR-0229).
    HANDLING = "Handling"


class Origin(StrEnum):
    """Where a desideratum was first listed.

    A record for the docs catalog only: no measure reads it, so a scope or a
    score never treats the 2021 twelve as a group (#6990), and every
    desideratum takes chance from the same model whatever its origin
    (ADR-0234).
    """

    #: The twelve of the 2021 report.
    REPORT_2021 = "2021 report"
    #: The desiderata the process models added, over the joint models.
    PROCESS_MODELS = "process models"
    #: The desiderata over the defensive case facts of ADR-0228:
    #: mitigations, detections and published fixes.
    DEFENSIVE_FACTS = "defensive facts"


class Desideratum(NamedTuple):
    """One ordering desideratum and the model its baseline comes from.

    ``notation`` is the page's LaTeX, using its event macros; ``theme`` is
    the protection it puts first; ``scope`` says which cases or vendors the
    desideratum is measured over, empty when it is every case; ``origin``
    records where it was first listed, for the docs catalog alone.
    ``deployer`` limits it to the vendors that also deploy (``True``) or to
    those that do not (``False``); ``None``, most desiderata, is every
    vendor (:func:`fits_vendor`).
    """

    notation: str
    theme: Theme
    model: ModelName
    query: Query
    origin: Origin
    scope: str = ""
    deployer: bool | None = None


def fits_vendor(desideratum: Desideratum, deployer: bool) -> bool:
    """Whether *desideratum* is one of a vendor's, given whether the vendor
    also deploys (:attr:`Desideratum.deployer`)."""
    return desideratum.deployer is None or desideratum.deployer is deployer


def process_models_desideratum(
    notation: str,
    theme: Theme,
    query: Query,
    scope: str = "",
    model: ModelName = ModelName.ONE_VENDOR,
    deployer: bool | None = None,
) -> Desideratum:
    """A desideratum the process models added (:attr:`Origin.PROCESS_MODELS`)."""
    return Desideratum(
        notation, theme, model, query, Origin.PROCESS_MODELS, scope, deployer
    )
