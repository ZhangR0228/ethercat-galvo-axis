from dataclasses import replace
import csv
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ifov_planner.geometry import Drawing, SvgError, load_svg, parse_path, transform_matrix
from ifov_planner.planning import Settings, plan_drawing
from ifov_planner.pipeline import compute, export_result, load_core, DEFAULT_SVG


def drawing(text):
    return Drawing(parse_path(text), Path('test.svg'), [])


class GeometryTests(unittest.TestCase):
    def test_relative_repeated_moves_and_close(self):
        paths = parse_path('M1 2 4 2 h3 v4 l-2 -1 z m10 0 l2 2')
        self.assertEqual(len(paths), 2)
        np.testing.assert_allclose(paths[0][-1].point(1), [1, 2])
        np.testing.assert_allclose(paths[1][0].point(0), [11, 2])

    def test_scientific_notation_and_smooth_controls(self):
        path = parse_path('M0 0 C1e1 0 10 10 20 10 S30 20 40 10 Q45 0 50 10 T60 10')[0]
        self.assertEqual(path[1].points[1], 30+10j)
        self.assertEqual(path[3].points[1], 55+20j)

    def test_arc_compact_flags_and_circle_radius(self):
        segment = parse_path('M0 0 A10 10 0 0110 10')[0][0]
        positions = segment.values(np.linspace(0, 1, 101))[0]
        center = segment.arc[0]
        radius = np.linalg.norm(positions-[center.real, center.imag], axis=1)
        np.testing.assert_allclose(radius, 10, atol=1e-10)
        np.testing.assert_allclose(positions[[0, -1]], [[0, 0], [10, 10]], atol=1e-10)

    def test_arc_radius_correction_and_rotation(self):
        segment = parse_path('M0 0 A1 1 30 0 0 10 0')[0][0]
        np.testing.assert_allclose(segment.point(0), [0, 0], atol=1e-10)
        np.testing.assert_allclose(segment.point(1), [10, 0], atol=1e-10)
        self.assertAlmostEqual(segment.arc[1], 5)

    def test_exact_curve_extrema_and_transform_order(self):
        path = parse_path('M0 0 C0 10 10 10 10 0', transform_matrix('translate(10,0) scale(2)'))[0]
        lo, hi = Drawing([path], Path('test.svg'), []).bounds()
        np.testing.assert_allclose(lo, [10, 0], atol=1e-12)
        np.testing.assert_allclose(hi, [30, 15], atol=1e-12)

    def test_nested_transform_use_and_hidden_geometry(self):
        xml = '<svg xmlns="http://www.w3.org/2000/svg" fill="none" stroke="black"><defs><path id="p" d="M0 0L5 0"/></defs><g transform="translate(10 2)"><use href="#p" x="3"/></g><path display="none" d="M0 0L999 999"/></svg>'
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'test.svg'
            path.write_text(xml)
            raw = load_svg(path)
        self.assertEqual(len(raw.paths), 1)
        np.testing.assert_allclose(raw.paths[0][0].point(0), [13, 2])

    def test_reject_unexpanded_visual_effects(self):
        for content in ('<path clip-path="url(#c)" d="M0 0L10 10"/>', '<text>hello</text>', '<style>.x{fill:red}</style>',
                        '<defs><style>path{display:none}</style></defs><path d="M0 0L1 1"/>',
                        '<image href="https://example.org/x.png"/>'):
            with self.subTest(content=content), tempfile.TemporaryDirectory() as temp:
                path = Path(temp)/'test.svg'
                path.write_text('<svg xmlns="http://www.w3.org/2000/svg">'+content+'</svg>')
                with self.assertRaises(SvgError):
                    load_svg(path)

    def test_reject_invalid_path_data(self):
        for text in ('L1 2', 'M0 0 L5', 'M0 0 A1 1 0 2 0 5 5', 'M0 0 R5 5'):
            with self.subTest(text=text), self.assertRaises(SvgError):
                parse_path(text)

    def test_closed_shapes_and_fill_note(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'test.svg'
            path.write_text('<svg xmlns="http://www.w3.org/2000/svg"><circle r="5"/><rect x="10" width="2" height="2"/></svg>')
            raw = load_svg(path)
        self.assertEqual(len(raw.paths), 2)
        self.assertEqual(len(raw.notes), 1)


class PlanningTests(unittest.TestCase):
    def test_exact_corner_stops_on_cycle_grid(self):
        plan = plan_drawing(drawing('M0 0 L10 0 L10 10 L20 10'), Settings(width_mm=20, hold_ms=0))
        _, x, y, vx, vy, _ = plan.arrays
        for corner in ([10, 5], [10, -5]):
            hit = np.flatnonzero(np.linalg.norm(np.column_stack((x, y))-corner, axis=1) < 1e-9)
            self.assertEqual(len(hit), 1)
            self.assertAlmostEqual(math.hypot(vx[hit[0]], vy[hit[0]]), 0, places=10)
        self.assertTrue(plan.metrics['target_acceleration_passed'])

    def test_sample_period_and_zero_rest_ends(self):
        plan = plan_drawing(drawing('M0 0 L20 0'), Settings(width_mm=20, cycle_us=2000))
        t, x, y, vx, vy, laser = plan.arrays
        np.testing.assert_allclose(np.diff(t), .002, atol=1e-12)
        np.testing.assert_array_equal([vx[0], vx[-1], vy[0], vy[-1], laser[0], laser[-1]], 0)
        np.testing.assert_allclose([x[0], x[-1]], [0, 20], atol=1e-10)

    def test_multi_subpath_travel_never_requests_laser(self):
        plan = plan_drawing(drawing('M0 0 L10 0 M20 0 L30 0'), Settings(width_mm=30, hold_ms=0))
        _, x, _, _, _, laser = plan.arrays
        travel = (x > 10+1e-8) & (x < 20-1e-8)
        self.assertTrue(np.any(travel))
        self.assertTrue(np.all(laser[travel] == 0))
        self.assertTrue(np.any(laser[x < 10] == 1))

    def test_default_svg_curvature_speed_and_discrete_acceleration(self):
        cfg = Settings()
        plan = plan_drawing(load_svg(DEFAULT_SVG), cfg)
        self.assertEqual(plan.metrics['slowdown_factor'], 1)
        xy = np.column_stack(plan.arrays[1:3])
        discrete = np.diff(np.vstack((xy[0], xy, xy[-1])), n=2, axis=0)/cfg.dt**2
        self.assertLessEqual(np.max(np.linalg.norm(discrete, axis=1)), cfg.acceleration_mm_s2*1.00001)
        self.assertLessEqual(np.max(np.hypot(plan.arrays[3], plan.arrays[4])), cfg.speed_mm_s*1.00001)
        self.assertGreater(plan.metrics['max_target_speed_mm_s'], 39)

    def test_tight_curve_acceleration_limit(self):
        raw = drawing('M0 0 A10 10 0 1 1 20 0 A10 10 0 1 1 0 0')
        cfg = Settings(width_mm=20, speed_mm_s=200, acceleration_mm_s2=100, hold_ms=0)
        plan = plan_drawing(raw, cfg)
        self.assertLessEqual(plan.metrics['max_discrete_acceleration_mm_s2'], 100.001)
        self.assertLess(plan.metrics['max_target_speed_mm_s'], 32)

    def test_offsets_flip_and_bounds(self):
        raw = drawing('M10 20 L30 40')
        cfg = Settings(width_mm=20, offset_x_mm=3, offset_y_mm=2)
        plan = plan_drawing(raw, cfg)
        np.testing.assert_allclose(plan.metrics['bounds_min_mm'], [3, -8])
        np.testing.assert_allclose(plan.metrics['bounds_max_mm'], [23, 12])
        self.assertAlmostEqual(plan.arrays[2][0], 12)

    def test_invalid_settings_and_size_guard(self):
        for cfg in (Settings(cycle_us=0), Settings(speed_mm_s=-1), Settings(tolerance_mm=float('nan')), Settings(horizon_ms=10000)):
            with self.subTest(cfg=cfg), self.assertRaises(ValueError):
                cfg.validate()
        with self.assertRaisesRegex(ValueError, '超过上限'):
            plan_drawing(drawing('M0 0L100 0'), Settings(max_samples=10))

    def test_cancellation(self):
        with self.assertRaises(InterruptedError):
            plan_drawing(drawing('M0 0L100 0'), Settings(), cancelled=lambda: True)


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = compute(DEFAULT_SVG, Settings())

    def test_reconstruction_and_constraint_gating(self):
        result = self.result
        d = result.data
        np.testing.assert_allclose(d['axis_x']+d['galvo_x'], d['target_x'], atol=1e-10)
        np.testing.assert_allclose(d['axis_vx']+d['galvo_vx'], d['target_vx'], atol=1e-10)
        self.assertTrue(result.metrics['offline_constraints_passed'])
        self.assertFalse(result.metrics['hardware_validated'])
        self.assertTrue(result.metrics['terminal_settled'])
        self.assertLessEqual(abs(d['axis_vx'][-1]), result.settings.end_velocity_tolerance)
        self.assertLessEqual(abs(d['galvo_x'][-1]), result.settings.end_x_tolerance)

    def test_unsettled_terminal_is_not_reported_as_passed(self):
        result = compute(DEFAULT_SVG, Settings(max_end_hold_ms=1))
        self.assertFalse(result.metrics['terminal_settled'])
        self.assertFalse(result.metrics['offline_constraints_passed'])

    def test_failed_constraints_are_visible_and_laser_is_gated(self):
        result = compute(DEFAULT_SVG, Settings(field_half=.5))
        d = result.data
        invalid = ~(d['galvo_in_square'] & d['galvo_speed_ok'] & d['axis_ok']).astype(bool)
        self.assertTrue(np.any(invalid))
        self.assertFalse(result.metrics['offline_constraints_passed'])
        self.assertGreater(result.metrics['suppressed_laser_cycles'], 0)
        self.assertTrue(np.all(d['laser_on'][invalid] == 0))

    def test_exports_time_units_numeric_roundtrip_and_hashes(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            export_result(self.result, output)
            with (output/'周期序列.csv').open(encoding='utf-8', newline='') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), self.result.metrics['samples'])
            timestamps = [int(row['time_us']) for row in rows]
            np.testing.assert_array_equal(np.diff(timestamps), 1000)
            self.assertEqual(int(rows[-1]['cycle_index']), len(rows)-1)
            np.testing.assert_allclose([float(row['axis_x_mm']) for row in rows], self.result.data['axis_x'], atol=1e-10)
            with np.load(output/'轨迹数据.npz', allow_pickle=False) as arrays:
                np.testing.assert_array_equal(arrays['target_x'], self.result.data['target_x'])
            info = json.loads((output/'规划信息.json').read_text(encoding='utf-8'))
            for name, digest in info['files'].items():
                self.assertEqual(hashlib.sha256((output/name).read_bytes()).hexdigest(), digest)
            self.assertFalse(any(p.name.startswith('.ifov_stage_') for p in output.iterdir()))

    def test_cancelled_export_preserves_previous_results(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            previous = output/'周期序列.csv'
            previous.write_bytes(b'previous completed job')
            with self.assertRaises(InterruptedError):
                export_result(self.result, output, cancelled=lambda: True)
            self.assertEqual(previous.read_bytes(), b'previous completed job')
            self.assertEqual(len(list(output.iterdir())), 1)

    def test_existing_nc_entry_matches_array_entry(self):
        core = load_core()
        cfg = core.Config()
        path = core.Path(core.__file__).with_name('position_velocity_joint_mpc_input.nc')
        nc = core.simulate(cfg, path)
        arrays = core.simulate_target(cfg, core.load_nc_target(cfg, path))
        for key in nc:
            np.testing.assert_array_equal(nc[key], arrays[key])

    def test_mpc_rejects_bad_time_nan_and_laser_state(self):
        core = load_core()
        cfg = core.Config()
        a = [np.array([0., .001]), np.zeros(2), np.zeros(2), np.zeros(2), np.zeros(2), np.zeros(2)]
        for index, value in ((0, np.array([0., .002])), (1, np.array([0., np.nan])), (5, np.array([0., 2.]))):
            bad = a.copy()
            bad[index] = value
            with self.subTest(index=index), self.assertRaises(ValueError):
                core.simulate_target(cfg, tuple(bad))


class DesktopSmokeTest(unittest.TestCase):
    def test_widget_worker_export_and_paging(self):
        try:
            import tkinter as tk
        except ImportError:
            self.skipTest('Tk desktop is not available')
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest('Tk desktop is not available')
        root.withdraw()
        from ifov_planner.gui import Studio
        try:
            with tempfile.TemporaryDirectory() as temp, patch('ifov_planner.gui.messagebox.showerror', side_effect=AssertionError):
                app = Studio(root, DEFAULT_SVG, Path(temp))
                root.update()
                self.assertIsNotNone(app.raw)
                app.start()
                deadline = time.monotonic()+15
                while app.result is None and time.monotonic() < deadline:
                    root.update()
                    time.sleep(.02)
                self.assertIsNotNone(app.result)
                self.assertEqual(app.progress.get(), 100)
                self.assertTrue((Path(temp)/'周期序列.csv').is_file())
                app.jump_text.set('600')
                app.jump_to()
                self.assertEqual(app.page, 4)
        finally:
            root.destroy()


if __name__ == '__main__':
    unittest.main(verbosity=2)
