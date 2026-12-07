import unittest

from ifov_console.ethercat import EthercatDiagnostics, isolated_station_problem
from ifov_console.isolation_plan import AxisStroke, IsolationPlan
from ifov_console.protocol import HAS_XY_WORK_TRAVEL, Status, YAxisStatus
from ifov_console.work_travel import command_target, work_motion_problem


class IsolationPlanTests(unittest.TestCase):
    def test_one_or_more_axes_share_reversal_and_gate(self):
        x = AxisStroke("X", -100, 100)
        y = AxisStroke("Y", 40, -40)
        for axes in ((x,), (y,), (x, y), (x, y, AxisStroke("Z", 0, 2))):
            with self.subTest(axes=axes):
                plan = IsolationPlan(axes, 5200, 100, 100, 100, 100, 200)
                self.assertEqual(plan.gate_ms, 5000)
                self.assertEqual(plan.sample_at(99).power_permille, 0)
                self.assertEqual(plan.sample_at(100).power_permille, 200)
                self.assertEqual(plan.sample_at(5099).power_permille, 200)
                self.assertEqual(plan.sample_at(5100).power_permille, 0)
                self.assertEqual(plan.sample_at(5200).positions, {a.name: a.end for a in axes})
                self.assertEqual(plan.sample_at(5400).power_permille, 0)
                self.assertEqual(plan.sample_at(plan.cycle_ms).round_number, 2)
                self.assertEqual(plan.sample_at(plan.total_ms).positions, {a.name: a.start for a in axes})
                self.assertEqual(plan.sample_at(plan.total_ms).power_permille, 0)
                self.assertEqual(IsolationPlan.from_settings(plan.settings()), plan)

    def test_invalid_plan_and_zero_power(self):
        x = AxisStroke("X", -10, 10)
        with self.assertRaises(ValueError):
            IsolationPlan((x, x), 5200, 100, 100, 100, 100, 200)
        with self.assertRaises(ValueError):
            IsolationPlan((x,), 199, 100, 100, 100, 100, 200)
        self.assertEqual(IsolationPlan((x,), 5200, 0, 1, 100, 100, 0).sample_at(2500).power_permille, 0)

    def test_board_readiness_rejects_non_op_and_any_enabled_axis(self):
        status = Status()
        status.axis_y = YAxisStatus()
        status.axis_y.uiEcState = status.uiAxisEcState = status.uiLaserEcState = status.uiGalvoEcState = 8
        status.ethercat = EthercatDiagnostics(0, False, False, False, False, False)
        status.drive_words = (0x631, 0x631)
        self.assertIsNone(isolated_station_problem(status))
        status.uiGalvoEcState = 0x48
        self.assertIn("振镜", isolated_station_problem(status))
        status.uiGalvoEcState = 8
        status.drive_words = (0x631, 0x637)
        self.assertIn("禁能", isolated_station_problem(status))

    def test_work_targets_use_xy_power_up_origins_and_effective_limits(self):
        status = Status(udiCapabilities=HAS_XY_WORK_TRAVEL, lrAxisPos=101)
        status.axis_y = YAxisStatus(lrPosition=-22)
        status.work_origin, status.work_origin_y = 100, -20
        status.work_area = (-8, 10, -5, 4)
        status.axis_limits = (93, 108, -25, -16)
        self.assertEqual(command_target(status, 10, 13, 8, 0), 108)
        self.assertEqual(command_target(status, 11, 13, -5, 0), -25)
        self.assertEqual(command_target(status, 11, 15, 0, 3), -25)
        with self.assertRaises(ValueError):
            command_target(status, 10, 13, 8.001, 0)
        with self.assertRaises(ValueError):
            command_target(status, 11, 15, 0, 3.001)
        status.axis_y.lrPosition = -25.001
        self.assertIn("超出", work_motion_problem(status))
        status.udiCapabilities = 0
        self.assertIn("更新配套工程", work_motion_problem(status))
