"""Console presentation regressions. No Tk window, ADS, or controller thread."""
import queue
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from ifov_console.app import ConsoleApp, DEMO_BANNER


class Value:
    def __init__(self, value=''):
        self.value = value

    def set(self, value):
        self.value = value

    def get(self):
        return self.value


def app_stub(kind='ads', mode='idle', unified=True):
    app = ConsoleApp.__new__(ConsoleApp)
    app.controller = SimpleNamespace(kind=kind, connected=True, unified=unified,
                                     runtime_mode=mode, mode_switching=False, events=queue.Queue())
    app._runtime_mode = mode
    app._mode_switching = False
    app._disconnecting = False
    app.status = None
    app.closing = False
    app.taught_job = None
    for name in ('banner', 'mode_status', 'notice', 'laser_action', 'laser_checks', 'connection'):
        setattr(app, name, Value())
    app.values = {'scan': Value()}
    app.idle_laser_panel = Mock()
    app.live_laser_panel = Mock()
    app.isolated_bench = Mock()
    app.update_controls = Mock()
    app.root = Mock()
    app.log_box = Mock()
    app.log_lines = []
    return app


def status(heartbeat=False):
    return SimpleNamespace(udiScan=123, has=lambda bit: bit == 0 and heartbeat)


class ConsoleDisplayTests(unittest.TestCase):
    def test_enters_board_isolation_only_after_fresh_station_checks_and_confirmation(self):
        app = app_stub(mode='real')
        app.controller.target_is_local = True
        app.controller.request_runtime_mode = Mock()
        app.controller.release_laser_hold = Mock()
        app.isolation_problem = Mock(return_value='振镜从站未就绪')
        app.isolated_bench.confirmed.get.return_value = True
        app.toggle_isolation()
        app.controller.request_runtime_mode.assert_not_called()
        self.assertEqual(app.notice.get(), '振镜从站未就绪')

        app.isolation_problem.return_value = None
        app.isolated_bench.confirmed.get.return_value = False
        app.toggle_isolation()
        app.controller.request_runtime_mode.assert_not_called()

        app.isolated_bench.confirmed.get.return_value = True
        app.toggle_isolation()
        app.controller.request_runtime_mode.assert_called_once_with('isolated', isolation_confirmed=True)

    def test_demo_runtime_never_claims_a_real_plc_confirmation(self):
        app = app_stub(kind='demo', mode='real', unified=False)
        app.apply_runtime_mode({'mode': 'real', 'switching': False})
        self.assertIn(DEMO_BANNER, app.banner.get())
        self.assertIn(DEMO_BANNER, app.mode_status.get())
        self.assertIn(DEMO_BANNER, app.notice.get())
        self.assertNotIn('PLC 已确认', app.notice.get())
        self.assertNotIn('PLC 当前模式', app.mode_status.get())

    def test_demo_banner_survives_mode_transition_display(self):
        app = app_stub(kind='demo', unified=False)
        app.apply_runtime_mode({'mode': 'real', 'switching': True})
        self.assertIn(DEMO_BANNER, app.banner.get())

    def test_real_runtime_keeps_actual_mode_confirmation(self):
        app = app_stub(mode='real')
        app.apply_runtime_mode({'mode': 'real', 'switching': False})
        self.assertNotIn(DEMO_BANNER, app.banner.get())
        self.assertIn('PLC 已确认真实控制', app.notice.get())

    def test_real_connection_requests_mode_without_starting_laser(self):
        app = app_stub()
        app.controller.request_runtime_mode = Mock()
        app.controller.submit = Mock()
        app.controller.begin_laser_hold = Mock()
        app.controller.events.put(('connected', 'ads'))
        app.controller.events.put(('runtime_mode', {'mode': 'idle', 'confirmed': True}))
        app.pump()
        app.controller.request_runtime_mode.assert_called_once_with('real')
        self.assertFalse(app.real_mode_ready())
        app.controller.runtime_mode = 'real'
        app.controller.events.put(('runtime_mode', {'mode': 'real', 'confirmed': True, 'requested': 'real'}))
        app.pump()
        self.assertTrue(app.real_mode_ready())
        app.controller.request_runtime_mode.assert_called_once_with('real')
        app.controller.begin_laser_hold.assert_not_called()
        app.controller.submit.assert_not_called()

    def test_idle_event_does_not_switch_mode_outside_real_connection(self):
        cases = [app_stub(kind='demo'), app_stub(unified=False), app_stub(mode='isolated'), app_stub()]
        cases[-1]._disconnecting = True
        for app in cases:
            app.controller.request_runtime_mode = Mock()
            app.controller.events.put(('runtime_mode', {'mode': 'idle', 'confirmed': True}))
            app.pump()
            app.controller.request_runtime_mode.assert_not_called()

    def test_demo_command_and_hold_events_are_marked_in_log_and_notice(self):
        app = app_stub(kind='demo', mode='real', unified=False)
        app.controller.events.put(('ack', {'command': 31, 'result': 0, 'message': '命令已接受'}))
        app.controller.events.put(('laser_hold', '已请求单次出光；PLC 上限 5 秒，松开提前停止。'))
        app.pump()
        self.assertEqual(len(app.log_lines), 2)
        self.assertTrue(all('  [演示] ' in line for line in app.log_lines))
        self.assertTrue(app.laser_action.get().startswith('[演示] '))
        self.assertTrue(app.notice.get().startswith('[演示] '))

    def test_real_command_log_is_not_marked_as_demo(self):
        app = app_stub(mode='real')
        app.controller.events.put(('ack', {'command': 31, 'result': 0, 'message': '命令已接受'}))
        app.pump()
        self.assertNotIn('[演示]', app.log_lines[0])
        self.assertEqual(app.notice.get(), '命令已接受')

    def test_demo_prefix_is_not_duplicated(self):
        app = app_stub(kind='demo')
        app.log(app.display_message('已请求单次出光'))
        self.assertEqual(app.log_lines[0].count('[演示]'), 1)

    def test_unified_idle_and_isolated_do_not_report_failed_production_heartbeat(self):
        for mode, expected in [('idle', '统一待机'), ('isolated', '隔离测试模式')]:
            for heartbeat in (False, True):
                with self.subTest(mode=mode, heartbeat=heartbeat):
                    text = app_stub(mode=mode).scan_text(status(heartbeat))
                    self.assertIn(expected, text)
                    self.assertIn('生产控制会话未启动', text)
                    self.assertNotIn('心跳 正常', text)
                    self.assertNotIn('已过期', text)

    def test_real_heartbeat_normal_requires_the_plc_status_bit(self):
        app = app_stub(mode='real')
        self.assertIn('生产 HMI 心跳 未建立 / 已过期', app.scan_text(status(False)))
        self.assertIn('生产 HMI 心跳 正常', app.scan_text(status(True)))

    def test_mode_transition_does_not_label_a_previous_heartbeat_as_normal(self):
        app = app_stub(mode='real')
        app._mode_switching = True
        self.assertIn('生产控制会话暂停', app.scan_text(status(True)))
        self.assertNotIn('心跳 正常', app.scan_text(status(True)))

    def test_disconnect_does_not_label_cached_heartbeat_as_normal(self):
        app = app_stub(mode='real')
        app.controller.connected = False
        text = app.scan_text(status(True))
        self.assertIn('当前状态未知', text)
        self.assertNotIn('心跳 正常', text)

    def test_simulated_heartbeat_is_explicitly_simulated(self):
        app = app_stub(kind='demo', mode='real', unified=False)
        self.assertEqual(app.scan_text(status(True)), '模拟扫描计数 123   模拟 HMI 心跳 正常')

    def test_mode_confirmation_updates_existing_overview_text(self):
        app = app_stub(mode='real')
        app.status = status(True)
        app.apply_runtime_mode({'mode': 'idle', 'switching': False})
        self.assertIn('统一待机', app.values['scan'].get())
        self.assertNotIn('心跳 正常', app.values['scan'].get())


if __name__ == '__main__':
    unittest.main()
