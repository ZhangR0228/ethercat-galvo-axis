import unittest
from ifov_console.laser_diagnostics import CHECKS, blockers, summary, rejection_message, read_checks
from ifov_console.protocol import LASER_RUNTIME_GATES


class LaserDiagnosticsTests(unittest.TestCase):
    def test_online_station_does_not_hide_unverified_hardware(self):
        data = {key: 0 for key, *_ in CHECKS}
        data['op'] = 8
        self.assertNotIn('激光从站 OP', blockers(data))
        self.assertNotIn('主站通信', blockers(data))
        self.assertIn('硬件允许输入', blockers(data))
        self.assertIn('失联关断验证', rejection_message(data))

    def test_disconnected_or_missing_readings_are_unknown(self):
        self.assertIn('尚未取得', summary(None))
        self.assertIn('未知', summary({'op': 8}))
        self.assertEqual(blockers({'op': 8}), [])
        message = rejection_message({'op': 8})
        self.assertIn('尚缺', message)
        self.assertNotIn('未通过', message)

    def test_changed_readings_do_not_claim_rejected_command_succeeded(self):
        data = {key: expected for key, _, _, expected, _ in CHECKS}
        self.assertEqual(blockers(data), [])
        self.assertIn('PLC 拒绝', rejection_message(data))
        self.assertIn('最近回读均通过', rejection_message(data))

    def test_new_plc_reports_physical_permit_without_manual_confirmations(self):
        data = {key: expected for key, _, _, expected, _ in CHECKS}
        data.update(runtime_gates=True, commissioned=0, interlock=0, permit=0)
        self.assertEqual(blockers(data), ['硬件允许输入'])
        self.assertNotIn('激光工程确认', summary(data))
        self.assertNotIn('独立联锁反馈映射', summary(data))
        data['runtime_gates'] = False
        self.assertIn('激光工程确认', blockers(data))
        self.assertIn('独立联锁反馈映射', blockers(data))

    def test_read_checks_uses_plc_capability_to_select_legacy_conditions(self):
        class Transport:
            def __init__(self, capabilities):
                self.capabilities = capabilities
                self.batches = []

            def _read_sum(self, fields):
                self.batches.append([symbol for symbol, _ in fields])
                values = {symbol: expected for _, symbol, _, expected, _ in CHECKS}
                values['GVL_IFOV_HMI.xLaserDebugCommissioned'] = 0
                values['GVL_IFOV.xLaserInterlockLinked'] = 0
                values['GVL_IFOV_HMI.stStatus.udiCapabilities'] = self.capabilities
                return [values[symbol].to_bytes(size, 'little') for symbol, size in fields]

        modern = Transport(LASER_RUNTIME_GATES)
        self.assertEqual(blockers(read_checks(modern)), [])
        self.assertNotIn('GVL_IFOV_HMI.xLaserDebugCommissioned', modern.batches[-1])
        self.assertNotIn('GVL_IFOV.xLaserInterlockLinked', modern.batches[-1])
        self.assertEqual(blockers(read_checks(Transport(0))), ['激光工程确认', '独立联锁反馈映射'])

    def test_fault_and_only_plc_admission_alarm_bits_explain_rejection(self):
        class Transport:
            def __init__(self, fault, status):
                self.values = {name: expected for _, name, _, expected, _ in CHECKS}
                self.values['GVL_IFOV.uiLaserFault'] = fault
                self.values['GVL_IFOV.iLaserStatus'] = status

            def _read_sum(self, fields):
                return [self.values[name].to_bytes(size, 'little') for name, size in fields]

        self.assertEqual(blockers(read_checks(Transport(0, 0x001F), LASER_RUNTIME_GATES)), [])
        for alarm in (0x0100, 0x0200, 0x0300):
            with self.subTest(alarm=alarm):
                checks = read_checks(Transport(13, alarm | 7), LASER_RUNTIME_GATES)
                self.assertEqual(checks['alarms'], alarm)
                self.assertEqual(blockers(checks), ['PLC 激光故障码', '激光从站报警位'])


if __name__ == '__main__':
    unittest.main()
