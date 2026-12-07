import struct
import unittest
from unittest.mock import Mock

from ifov_console.ads import AdsTransport
from ifov_console.ethercat import FIELDS, al_state, drive_enable_label
from ifov_console.protocol import HAS_Y_AXIS, HAS_DRIVE_FEEDBACK, STATUS_MAGIC, VERSION, Status, YAxisStatus
from ifov_console.work_frame import WorkFrame


class EthercatDiagnosticsTests(unittest.TestCase):
    def test_reads_dev_state_and_wkc_with_the_axis_snapshot(self):
        ads = AdsTransport.__new__(AdsTransport)
        status = Status(udiMagic=STATUS_MAGIC, uiVersion=VERSION, udiCapabilities=HAS_Y_AXIS|HAS_DRIVE_FEEDBACK)
        axis_y = YAxisStatus(uiEcState=8, lrPosition=2.5)
        guard = struct.pack('<I', 2)
        diagnostics = (struct.pack('<H', 0x1000), b'\x00', b'\x01', b'\x00', b'\x00', b'\x01')
        ads._read_sum = Mock(side_effect=[
            (guard, bytes(status), guard),
            (guard, bytes(status), bytes(axis_y), *diagnostics, b'\x27\x00', b'\x40\x00', guard),
        ])

        self.assertIsNone(ads.read_status().ethercat)
        actual = ads.read_status()
        self.assertEqual(actual.axis_y.lrPosition, 2.5)
        self.assertTrue(actual.ethercat.dc_alarm)
        self.assertFalse(actual.ethercat.x_wc_invalid)
        self.assertTrue(actual.ethercat.y_wc_invalid)
        self.assertTrue(actual.ethercat.task_phasing_verified)
        self.assertEqual(actual.drive_words,(0x27,0x40))
        self.assertEqual(tuple(ads._read_sum.call_args.args[0][3:-3]), FIELDS)

    def test_preserves_reported_al_error_bits(self):
        self.assertEqual(al_state(8), 'OP')
        self.assertEqual(al_state(0x14), 'SAFEOP · 0x0014')

    def test_drive_enable_requires_valid_operational_feedback(self):
        self.assertIn('驱动已使能',drive_enable_label(0x1027,8,False))
        self.assertIn('驱动未使能',drive_enable_label(0x21,8,False))
        self.assertIn('驱动故障',drive_enable_label(0x08,8,False))
        self.assertIn('不可用',drive_enable_label(0x27,4,False))
        self.assertIn('不可用',drive_enable_label(0x27,8,True))

    def test_spot_combines_flying_axis_feedback_and_local_command(self):
        self.assertEqual(WorkFrame('x',10,11,20,8).estimate_spot(13,1,-2),(4,-2))
        self.assertEqual(WorkFrame('x',10,9,20,8).estimate_spot(7,-1,-2),(4,-2))
