"""Bounded Tk event-pump tests: fake widgets/queues, no window or ADS."""
import queue
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from ifov_console.isolated_panel import IsolatedBenchPanel
from test_console_display import app_stub, Value


class Flood:
    def __init__(self, kind, clock=None, cost=0):
        self.kind, self.clock, self.cost, self.reads = kind, clock, cost, 0

    def get_nowait(self):
        self.reads += 1
        if self.clock is not None:
            self.clock[0] += self.cost
        return self.kind, {'sequence': self.reads}


def panel_stub():
    panel = SimpleNamespace(controller=SimpleNamespace(events=queue.Queue()),
                            _test_requested=True, last_result=None,
                            _run_confirmation='confirmed', _run_kind='pulse',
                            _run_power_permille=100, _run_job_info=None,
                            refresh=Mock(), _snapshot=Mock(), _entered_mode=Mock(),
                            clear_confirmation=Mock(), progress={}, results=Mock())
    panel.results.get_children.return_value = []
    panel.result_text, panel.identity = Value(), Value()
    panel.app = SimpleNamespace(notice=Value(), log=Mock(), error=Mock())
    return panel


class PumpTests(unittest.TestCase):
    def setUp(self):
        self.clock = [0.0]
        self.clock_patch = patch('time.monotonic', side_effect=lambda: self.clock[0])
        self.clock_patch.start()
        self.addCleanup(self.clock_patch.stop)

    def app(self):
        app = app_stub()
        app.update_status = Mock(side_effect=lambda status: app.update_controls())
        return app

    def test_perpetual_status_producer_cannot_monopolize_tk(self):
        app = self.app()
        app.controller.events = Flood('status')
        app.pump()
        self.assertEqual(app.controller.events.reads, 128)
        app.update_status.assert_called_once_with({'sequence': 128})
        app.update_controls.assert_called_once()
        app.root.after.assert_called_once_with(80, app.pump)

    def test_status_drain_has_a_wall_time_budget_as_well_as_count(self):
        app = self.app()
        app.controller.events = Flood('status', self.clock, .002)
        app.pump()
        self.assertEqual(app.controller.events.reads, 4)
        app.update_status.assert_called_once_with({'sequence': 4})
        app.root.after.assert_called_once()

    def test_fifo_control_events_are_not_lost_or_reordered_by_coalescing(self):
        app = self.app()
        seen = []
        app.laser_checks, app.connection = Value(), Value()
        app.release_mark = Mock()
        app.log = lambda message: seen.append(('log', message))
        app.error = lambda error: seen.append(('error', error))
        app.apply_runtime_mode = lambda data: seen.append(('mode', data['mode']))
        events = [('status', {'sequence': 1}),
                  ('ack', dict(command=31, result=0, message='first')),
                  ('status', {'sequence': 2}), ('error', 'warning'),
                  ('runtime_mode', dict(mode='real')),
                  ('ack', dict(command=32, result=0, message='second')),
                  ('disconnected', None)]
        for event in events:
            app.controller.events.put(event)
        app.pump()
        self.assertEqual([kind for kind, _ in seen], ['log', 'error', 'mode', 'log', 'mode', 'log'])
        self.assertIn('first', seen[0][1])
        self.assertIn('second', seen[3][1])
        self.assertIn('已断开', seen[-1][1])
        app.update_status.assert_not_called()  # No pre-disconnect frame rendered afterwards.

    def test_backlog_yields_each_round_and_eventual_ack_is_processed_once(self):
        app = self.app()
        app.log = Mock()
        for sequence in range(400):
            app.controller.events.put(('status', sequence))
        app.controller.events.put(('ack', dict(command=31, result=0, message='result')))
        for _ in range(4):
            previous = app.update_status.call_count
            app.pump()
            self.assertLessEqual(app.update_status.call_count - previous, 1)
        self.assertTrue(app.controller.events.empty())
        app.log.assert_called_once()
        self.assertEqual(app.root.after.call_count, 4)

    def test_handler_exception_still_schedules_and_retains_following_event(self):
        app = self.app()
        app.error = Mock(side_effect=ValueError('render failed'))
        app.controller.events.put(('error', 'first'))
        app.controller.events.put(('ack', dict(command=31, result=0, message='next')))
        with self.assertRaises(ValueError):
            app.pump()
        app.root.after.assert_called_once_with(80, app.pump)
        self.assertEqual(app.controller.events.qsize(), 1)

    def test_status_render_exception_still_schedules(self):
        app = self.app()
        app.update_status.side_effect = ValueError('canvas failed')
        app.controller.events.put(('status', 1))
        with self.assertRaises(ValueError):
            app.pump()
        app.root.after.assert_called_once()

    def test_closed_window_is_not_rescheduled(self):
        app = self.app()
        app.closing = True
        app.connection_active = lambda: False
        app.pump()
        app.root.destroy.assert_called_once()
        app.root.after.assert_not_called()

    def test_perpetual_progress_is_bounded_and_rendered_once(self):
        panel = panel_stub()
        panel.controller.events = Flood('progress')
        IsolatedBenchPanel.pump(panel)
        self.assertEqual(panel.controller.events.reads, 128)
        panel._snapshot.assert_called_once_with({'sequence': 128})
        panel.refresh.assert_called_once()

    def test_progress_time_budget_and_parent_can_refresh_controls_once(self):
        panel = panel_stub()
        panel.controller.events = Flood('progress', self.clock, .002)
        IsolatedBenchPanel.pump(panel, refresh=False)
        self.assertEqual(panel.controller.events.reads, 4)
        panel._snapshot.assert_called_once_with({'sequence': 4})
        panel.refresh.assert_not_called()

    def test_result_and_error_order_preserved_while_progress_is_coalesced(self):
        panel = panel_stub()
        seen = []
        panel.app.log = lambda message: seen.append(('log', message))
        panel.app.error = lambda error: seen.append(('error', error))
        result = dict(successful=True, final_zero_output=True, checks={'cycle_1ms': True},
                      after={'sequence': 20}, latched_power_permille=100, request_id=4)
        events = [('progress', {'sequence': 1}), ('result', result),
                  ('progress', {'sequence': 21}), ('error', 'later error'), ('disconnected', None)]
        for event in events:
            panel.controller.events.put(event)
        IsolatedBenchPanel.pump(panel)
        self.assertEqual([kind for kind, _ in seen], ['log', 'error', 'log'])
        self.assertEqual(panel.last_result['request_id'], 4)
        panel._snapshot.assert_called_once_with({'sequence': 21})
        self.assertFalse(panel._test_requested)
        panel.refresh.assert_called_once()


if __name__ == '__main__':
    unittest.main()
