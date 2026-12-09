#  Copyright (c) 2023 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  (“Third Party Software”). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
#
#  See LICENSE for details

import unittest

from vultron.bt.messaging.states import (
    CS_MESSAGE_TYPES,
    EM_MESSAGE_TYPES,
    GM_MESSAGE_TYPES,
    RM_MESSAGE_TYPES,
    MessageTypes,
)


class MyTestCase(unittest.TestCase):
    def setUp(self) -> None:
        pass

    def tearDown(self) -> None:
        pass

    def test_messaging_states(self) -> None:
        """Test that the MessageTypes enum is set up correctly including the aliases

        Returns:

        """
        assert MessageTypes.RS is MessageTypes.ReportSubmission
        assert MessageTypes.RI is MessageTypes.ReportInvalid
        assert MessageTypes.RV is MessageTypes.ReportValid
        assert MessageTypes.RD is MessageTypes.ReportDeferred
        assert MessageTypes.RA is MessageTypes.ReportAccepted
        assert MessageTypes.RC is MessageTypes.ReportClosed
        assert MessageTypes.RK is MessageTypes.ReportManagementAck
        assert MessageTypes.RE is MessageTypes.ReportManagementError

        assert MessageTypes.EP is MessageTypes.EmbargoProposal
        assert MessageTypes.ER is MessageTypes.EmbargoRejected
        assert MessageTypes.EA is MessageTypes.EmbargoAccepted
        # EV, EJ, EC are aliases for EP, ER, EA — embargo revision uses the same message codes
        assert MessageTypes.EV is MessageTypes.EP
        assert MessageTypes.EJ is MessageTypes.ER
        assert MessageTypes.EC is MessageTypes.EA
        assert MessageTypes.ET is MessageTypes.EmbargoTerminated
        assert MessageTypes.EK is MessageTypes.EmbargoManagementAck
        assert MessageTypes.EE is MessageTypes.EmbargoManagementError

        assert MessageTypes.CV is MessageTypes.CaseStateVendorAware
        assert MessageTypes.CF is MessageTypes.CaseStateFixReady
        assert MessageTypes.CD is MessageTypes.CaseStateFixDeployed
        assert MessageTypes.CP is MessageTypes.CaseStatePublicAware
        assert MessageTypes.CX is MessageTypes.CaseStateExploitPublished
        assert MessageTypes.CA is MessageTypes.CaseStateAttacksObserved
        assert MessageTypes.CK is MessageTypes.CaseStateAck
        assert MessageTypes.CE is MessageTypes.CaseStateError

        assert MessageTypes.GI is MessageTypes.GeneralInformationRequest
        assert MessageTypes.GK is MessageTypes.GeneralInformationAck
        assert MessageTypes.GE is MessageTypes.GeneralInformationError

    def _check_expected_in_list(
        self, expected: list[MessageTypes], actual: list[MessageTypes]
    ) -> None:
        """Check that all expected items are in the actual list

        Args:
            expected: list of expected items
            actual: list of actual items

        Returns:
            None
        """
        for e in expected:
            assert e in actual

    def test_report_management_message_types(self) -> None:
        """Check that all expected report management message types are in the list of
        report management message types

        Returns:

        """
        rm_types = [
            MessageTypes.RS,
            MessageTypes.RI,
            MessageTypes.RV,
            MessageTypes.RD,
            MessageTypes.RA,
            MessageTypes.RC,
            MessageTypes.RK,
            MessageTypes.RE,
        ]

        self._check_expected_in_list(rm_types, RM_MESSAGE_TYPES)

    def test_embargo_management_message_types(self) -> None:
        """Check that all expected embargo management message types are in the list of
        embargo management message types

        Returns:

        """
        em_types = [
            MessageTypes.EP,
            MessageTypes.ER,
            MessageTypes.EA,
            MessageTypes.EV,
            MessageTypes.EJ,
            MessageTypes.EC,
            MessageTypes.ET,
            MessageTypes.EK,
            MessageTypes.EE,
        ]

        self._check_expected_in_list(em_types, EM_MESSAGE_TYPES)

    def test_case_state_message_types(self) -> None:
        """Check that all expected case state message types are in the list of case
        state message types

        Returns:

        """
        cs_types = [
            MessageTypes.CV,
            MessageTypes.CF,
            MessageTypes.CD,
            MessageTypes.CP,
            MessageTypes.CX,
            MessageTypes.CA,
            MessageTypes.CK,
            MessageTypes.CE,
        ]

        self._check_expected_in_list(cs_types, CS_MESSAGE_TYPES)

    def test_general_information_message_types(self) -> None:
        """Check that all expected general information message types are in the list of
        general information message types

        Returns:

        """
        gi_types = [MessageTypes.GI, MessageTypes.GK, MessageTypes.GE]

        self._check_expected_in_list(gi_types, GM_MESSAGE_TYPES)


if __name__ == "__main__":
    unittest.main()
