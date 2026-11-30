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

"""Store a vulnerability item or case reference and list it on its case.

The one apply of an ``Add`` that brings a record into one of the case's
lists (CLP-07-021): the CASE_MANAGER's, once it has committed the ``Add`` of
an admitted offer (CM-34-005), and a replica's, as it copies the same entry
from the ledger (CM-23-044).
"""

from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_content_offer import ContentListField
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.ports.case_persistence import CasePersistence


def case_lists(
    case: VulnerabilityCase, field: ContentListField, record_id: str
) -> bool:
    """Whether *case*'s *field* already lists the record *record_id*."""
    return record_id in [_as_id(ref) for ref in getattr(case, field)]


def attach_case_content(
    dl: CasePersistence,
    case: VulnerabilityCase,
    field: ContentListField,
    record: VulnerabilityItem | CaseReference,
) -> bool:
    """Store *record* and list it on *case*'s *field*; ``True`` if it was new.

    A record the store already holds is kept, and one the case already
    lists is not listed twice, so applying the same entry again changes
    nothing.  The case is saved only when its list changes.
    """
    if dl.read(record.id_) is None:
        dl.create(record)
    if case_lists(case, field, record.id_):
        return False
    # Assigned, not appended, so the case validates the new list.
    setattr(case, field, [*getattr(case, field), record.id_])
    dl.save(case)
    return True


__all__ = ["attach_case_content", "case_lists"]
