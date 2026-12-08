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
"""The CS-18 module-size ratchet's baseline and its pinned exemption set.

Read by ``test_module_size_ratchet.py``.  Both hold modules under
``vultron/`` over :data:`~vultron.metadata.size_budgets.MODULE_LINE_LIMIT`
lines, and both are exact: an entry whose file is gone, or back at or under
the limit, fails until it is removed.

:data:`KNOWN_OVERSIZE_MODULES` is a ratchet.  It lists the modules over the
limit when the ratchet landed (#6730), none yet judged, so each is a defect
awaiting a split into a subpackage by concern (CS-18-005), or a judgment that
it is one coherent responsibility (CS-18-001), which moves it to the pinned
set.  Its terminal value is empty and #7026 drives it there.  Never add an
entry: split the module, or pin it with a reason.  A PR may not grow a listed
module (the ratchet's growth guard), so a change to one extracts code before
it adds code.

:data:`COHERENT_OVERSIZE_EXEMPTIONS` is a pinned exemption set, not a
ratchet: CS-18-001 lets a module that holds one responsibility exceed the
limit, so the set has no terminal value and each entry names its reason.
Pin a module here only with a reason a reviewer can check against the file;
a module still awaiting its split stays in the baseline.  A BT ``nodes/``
leaf can never be pinned: BTND-07-004 caps it with no exemption.
"""

from collections.abc import Mapping
from types import MappingProxyType

__all__ = ["COHERENT_OVERSIZE_EXEMPTIONS", "KNOWN_OVERSIZE_MODULES"]

# owner: #7026
KNOWN_OVERSIZE_MODULES: frozenset[str] = frozenset(
    {
        "vultron/adapters/driven/datalayer_sqlite/crud.py",
        "vultron/adapters/driven/datalayer_sqlite/datalayer.py",
        "vultron/adapters/driven/datalayer_sqlite/engine.py",
        "vultron/adapters/driving/fastapi/app.py",
        "vultron/adapters/driving/fastapi/inbox_queue_drain.py",
        "vultron/core/behaviors/act_keys.py",
        "vultron/core/behaviors/bridge/bt_bridge.py",
        "vultron/core/behaviors/case/receive_activity_tree.py",
        "vultron/core/behaviors/case/receive_stages/doors.py",
        "vultron/core/behaviors/embargo/decided_entries.py",
        "vultron/core/behaviors/embargo/trigger_lookups.py",
        "vultron/core/behaviors/trigger_lookups.py",
        "vultron/core/models/base/core_object.py",
        "vultron/core/models/case/vulnerability_case.py",
        "vultron/core/models/case_participant/participant.py",
        "vultron/core/models/events/actor.py",
        "vultron/core/models/events/embargo.py",
        "vultron/core/models/preview_object.py",
        "vultron/core/models/report_claims.py",
        "vultron/core/services/content_offer_admission.py",
        "vultron/core/services/report_case_inputs.py",
        "vultron/core/services/sender_sequence_order.py",
        "vultron/core/use_cases/received/case/content_offer.py",
        "vultron/core/use_cases/triggers/_base/bt.py",
        "vultron/demo/exchange/manage_participants_demo.py",
        "vultron/demo/helpers/milestones/lifecycle.py",
        "vultron/demo/in_process.py",
        "vultron/demo/recordings/traces.py",
        "vultron/errors.py",
        "vultron/measure/action_rules/authored.py",
        "vultron/measure/action_rules/model.py",
        "vultron/measure/advice/case.py",
        "vultron/measure/baselines/desiderata.py",
        "vultron/measure/history/derive.py",
        "vultron/metadata/demo_scenarios/export_ledger_types.py",
        "vultron/metadata/docs/drafts_register.py",
        "vultron/metadata/file_loading.py",
        "vultron/metadata/planning/ci_mirror/_run.py",
        "vultron/metadata/planning/pr_body_lint/checks.py",
        "vultron/metadata/planning/size_bands.py",
        "vultron/metadata/planning/size_calibration/measures.py",
        "vultron/metadata/planning/targeted_tests/index.py",
        "vultron/metadata/specs/coverage.py",
        "vultron/metadata/specs/marked_tests.py",
        "vultron/metadata/vince_data/sanitizer.py",
        "vultron/metadata/wire_context/sync.py",
        "vultron/semantic_registry/case.py",
        "vultron/shadow/readers/vultron_node.py",
        "vultron/wire/as2/embedded_acts.py",
        "vultron/wire/as2/extractor/_instances.py",
        "vultron/wire/as2/parser.py",
        "vultron/wire/as2/signing.py",
        "vultron/wire/as2/vocab/examples/_base.py",
        "vultron/wire/as2/vocab/examples/vocab_examples.py",
        "vultron/wire/csaf/projection.py",
        "vultron/wire/csaf/reader.py",
    }
)

# permanent: CS-18-001 (a coherent single-responsibility module MAY exceed
# the limit)
COHERENT_OVERSIZE_EXEMPTIONS: Mapping[str, str] = MappingProxyType(
    {
        "vultron/core/models/csaf/_internal.py": (
            "Generated from the pinned CSAF 2.1 schema by `uv run "
            "csaf-models` and never edited by hand (CSAF-05-003): one "
            "responsibility, and a split would be overwritten by the next "
            "regeneration."
        ),
    }
)
