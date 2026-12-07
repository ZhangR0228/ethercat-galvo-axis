import ctypes as C
import struct
import unittest
from types import SimpleNamespace
from ifov_console.ads import AdsTransport, AdsError, AmsAddr, ULONG
from ifov_console.protocol import HAS_OPERATOR_AXIS_LIMITS, HAS_WORK_AREA, HAS_XY_WORK_TRAVEL, Status, STATUS_MAGIC, VERSION
from ifov_console.app import ConsoleApp
from unittest.mock import Mock
import tkinter as tk


class SnapshotTests(unittest.TestCase):
    def make(self, frames, errors=(0, 0, 0), short=False, outer_error=0):
        transport = object.__new__(AdsTransport)
        transport.addr = AmsAddr()
        transport.local_port = 1
        transport._handle = lambda name: 10 if name.endswith('Guard') else 11
        frames = iter(frames)
        def call(port, address, group, count, length, output, req_len, request, actual):
            self.assertEqual((group, count, req_len), (0xF080, 3, 36))
            self.assertEqual(C.string_at(request, 36), struct.pack('<IIIIIIIII',
                0xF005, 10, 4, 0xF005, 11, C.sizeof(Status), 0xF005, 10, 4))
            first, last, version = next(frames)
            s = Status(); s.udiMagic = STATUS_MAGIC; s.uiVersion = version; s.udiScan = 123
            reply = struct.pack('<III', *errors) + struct.pack('<I', first) + bytes(s) + struct.pack('<I', last)
            C.memmove(output, reply, len(reply))
            C.cast(actual, C.POINTER(ULONG))[0] = len(reply) - int(short)
            return outer_error
        transport.dll = SimpleNamespace(AdsSyncReadWriteReqEx2=call)
        return transport

    def test_stable_snapshot(self):
        self.assertEqual(self.make([(2, 2, VERSION)]).read_status().udiScan, 123)

    def test_xy_work_origins_preserve_effective_limits_and_workspace(self):
        transport=object.__new__(AdsTransport)
        transport.has_work_area=transport.has_operator_axis_limits=transport.has_xy_work_travel=True
        status=Status(udiMagic=STATUS_MAGIC,uiVersion=VERSION,udiCapabilities=HAS_WORK_AREA|HAS_OPERATOR_AXIS_LIMITS|HAS_XY_WORK_TRAVEL)
        fields={'GVL_IFOV_HMI.udiStatusGuard':struct.pack('<I',2),
                'GVL_IFOV_HMI.stStatus':bytes(status),
                'GVL_IFOV.xWorkOriginReady':b'\x01',
                'GVL_IFOV.stConfig.xWorkAreaSet':b'\x01'}
        fields.update({name:struct.pack('<d',value) for name,value in (
            ('GVL_IFOV.lrWorkOrigin',100),('GVL_IFOV.lrWorkOriginY',-20),
            ('GVL_IFOV.stConfig.lrWorkXMin',-8),('GVL_IFOV.stConfig.lrWorkXMax',10),
            ('GVL_IFOV.stConfig.lrWorkYMin',-5),('GVL_IFOV.stConfig.lrWorkYMax',4),
            ('GVL_IFOV.stConfig.lrAxisMin',93),('GVL_IFOV.stConfig.lrAxisMax',108),
            ('GVL_IFOV.stAxisYConfig.lrAxisMin',-25),('GVL_IFOV.stAxisYConfig.lrAxisMax',-16),
        )})
        transport._read_sum=lambda keys:[fields[name] for name,_ in keys]
        result=transport.read_status()
        self.assertEqual((result.work_origin,result.work_origin_y),(100.,-20.))
        self.assertEqual(result.work_area,(-8.,10.,-5.,4.))
        self.assertEqual(result.axis_limits,(93.,108.,-25.,-16.))

    def test_retry_changed_or_odd_guard(self):
        self.assertEqual(self.make([(2, 4, VERSION), (5, 5, VERSION), (6, 6, VERSION)]).read_status().udiScan, 123)

    def test_uninitialized_or_torn_snapshots_rejected(self):
        for frame in ((0, 0, VERSION), (3, 3, VERSION), (2, 4, VERSION)):
            with self.subTest(frame=frame), self.assertRaises(RuntimeError):
                self.make([frame] * 3).read_status()

    def test_short_response_or_wrong_version_rejected(self):
        with self.assertRaises(RuntimeError): self.make([(2, 2, VERSION)], short=True).read_status()
        with self.assertRaises(RuntimeError): self.make([(2, 2, 99)]).read_status()

    def test_subcommand_and_transport_errors_rejected(self):
        for index in range(3):
            errors = [0, 0, 0]; errors[index] = 1808
            with self.subTest(index=index), self.assertRaises(AdsError):
                self.make([(2, 2, VERSION)], errors=errors).read_status()
        with self.assertRaises(AdsError): self.make([(2, 2, VERSION)], outer_error=1861).read_status()

    def test_unknown_or_lost_focus_releases_hold(self):
        for issue in (KeyError('popdown'), tk.TclError('destroyed'), None):
            app = SimpleNamespace(root=Mock(), release_mark=Mock())
            if issue is None: app.root.focus_displayof.return_value = None
            else: app.root.focus_displayof.side_effect = issue
            ConsoleApp._focus_check(app)
            app.release_mark.assert_called_once_with()


if __name__ == '__main__': unittest.main()
