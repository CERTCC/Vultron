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

"""The public profile's cut of a case's references (CM-05-022).

A public advisory shows what is published: the profile keeps only the held
references whose ``visibility`` is ``public_not_disclosing`` or
``public_disclosing``, on the case and on each vulnerability item
(:data:`~vultron.core.models.case_projection_profile.PUBLIC_PROFILE`).
"""

from collections.abc import Sequence

from vultron.core.models.case.vulnerability_case import VulnerabilityCase
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.preview_object import to_loose
from vultron.core.models.vulnerability_item import VulnerabilityItem


def _public_only(
    references: Sequence[str | CaseReference],
) -> list[CaseReference]:
    """The held references in *references* whose resource is public.

    A reference held by id alone states no visibility the profile can read, so
    it is left out with the private ones (CM-05-022).
    """
    return [
        reference
        for reference in references
        if isinstance(reference, CaseReference)
        and reference.visibility.is_public
    ]


def public_references(case: VulnerabilityCase) -> object:
    """The case's references whose resource is public (CM-05-022).

    A public advisory shows what is published, not a workaround the
    participants hold, a participant-only page or a case Note.
    """
    return [to_loose(ref) for ref in _public_only(case.case_references)]


def public_items(case: VulnerabilityCase) -> object:
    """The case's items, each with only its public references (CM-05-022).

    An item held by id alone holds no references to cut, so it shows as
    held.
    """
    return [
        to_loose(
            item.model_copy(
                update={"references": _public_only(item.references)}
            )
        )
        if isinstance(item, VulnerabilityItem)
        else item
        for item in case.vulnerability_items
    ]


__all__ = ["public_items", "public_references"]
