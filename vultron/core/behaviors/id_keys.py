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

"""Blackboard keys scoped to one object id: ``{noun}_{id_hash}``.

A key that carries a value for one object, such as the roles offered for one
recommendation, names that object so two concurrent runs keep apart
(BTND-03-004).  The id itself is opaque (MV-05-002), so the key carries a hash
of the whole id, never a part of it: two ids that share a last path segment
still get two keys.  The hash holds no ``/``, which py_trees would read as a
namespace separator (BTND-03-005), and the key is not the raw URI
(OID-03-001).
"""

from vultron.core.models.activity_ids import derived_object_id


def id_scoped_key(noun: str, object_id: str) -> str:
    """The blackboard key holding the *noun* value for the object *object_id*.

    ``{noun}_{hash}``, where the hash is the ``derived_object_id`` of the
    whole id: the same id always gives the same key, and distinct ids give
    distinct keys.  The key has no leading slash; a port remapping prefixes
    one.
    """
    return f"{noun}_{derived_object_id(object_id)}"
