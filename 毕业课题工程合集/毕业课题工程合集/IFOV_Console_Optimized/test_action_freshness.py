"""Old-intent regressions using fake clocks/transports only; never native ADS."""
import unittest
from unittest.mock import patch

from ifov_console.controller import Controller
from ifov_console.hold_to_fire import ActionIntent, StaleActionError
from ifov_console.isolated_signals import IsolatedSignalController
from ifov_console.protocol import Request, Status
from ifov_console.unified_runtime import UnifiedRuntime
from test_isolated_signals import FakeTransport, make_job
from test_unified_runtime import UnifiedFake, FakeMutex


class IntentTests(unittest.TestCase):
    def setUp(self):
        self.clock = [100.0]
        self.clock_patch = patch('time.monotonic', side_effect=lambda: self.clock[0])
        self.clock_patch.start()
        self.addCleanup(self.clock_patch.stop)

    def runtime(self):
        c = Controller()
        c.request = Request.new()
        c.kind = 'ads'
        c.connected = c.unified = True
        c.runtime_mode = 'real'
        t = UnifiedFake()
        t.mode.update(actual_mode=1, owner=c.request.udiSession, epoch=1)
        runtime = UnifiedRuntime(c, t, t.unified_profile)
        runtime.mode = 'real'
        runtime.epoch = 1
        runtime.loaded_at = t.values['loaded_at_ns']
        runtime._mutex = FakeMutex()
        c._unified_runtime = runtime
        c.status = t.read_status()
        c.status_received_at = self.clock[0]
        return c, t, runtime

    def signal(self):
        c, t = IsolatedSignalController(), FakeTransport()
        c.connected, c.state = True, 'ready'
        c._connection_loaded_at = t.values['loaded_at_ns']
        return c, t

    def execute_signal(self, c, t):
        command, c._pending = c._pending, None
        c._execute(t, command, t.profile)
        return c.last_result

    def arm_firing(self, c):
        s = Status()
        s.udiFlags = 1 | 2 | 256 | 512
        s.udiOwnerSession = c.request.udiSession
        s.uiMode, s.uiLaserEcState, s.udiCapabilities = 30, 8, 12
        c.status = s
        c.laser_hold.press(100, s, c.request.udiSession, self.clock[0], context=c.intent_context())
        c.laser_hold.phase = 'firing'
        c.laser_hold.deadline = self.clock[0] + 5
        c.request.uiMode, c.request.uiFlags = 30, 1

    def test_180_second_production_queue_never_writes_old_command(self):
        c, t, runtime = self.runtime()
        c.submit(42, 40)
        self.clock[0] += 180
        with self.assertRaises(StaleActionError):
            runtime.real_tick()
        self.assertEqual(t.production_requests, [])
        self.assertTrue(c.commands.empty())

    def test_rejected_prepare_refreshes_diagnostics_between_periodic_reads(self):
        c, t, runtime = self.runtime()
        runtime.diagnostic_at = self.clock[0] + .5
        runtime.pending = (17, 31)
        runtime.pending_at = self.clock[0]
        status = t.read_status()
        status.udiAckSession = c.request.udiSession
        status.udiAckCommand = 17
        status.uiResult = 300
        with patch.object(t, 'read_status', return_value=status), \
                patch.object(runtime, 'write_production', return_value=True), \
                patch('ifov_console.unified_runtime.read_checks', return_value={'permit': 0}) as read:
            runtime.real_tick()
        read.assert_called_once_with(t, status.udiCapabilities)
        ack, = [value for kind, value in c.events.queue if kind == 'ack']
        self.assertIn('硬件允许输入', ack['message'])

    def test_old_command_does_not_acquire_new_mode_epoch(self):
        c, t, runtime = self.runtime()
        c.submit(42, 40)
        runtime.epoch += 1
        t.mode['epoch'] += 1
        with self.assertRaises(StaleActionError):
            runtime.real_tick()
        self.assertEqual(t.production_requests, [])

    def test_stop_clears_expired_queue_and_is_not_blocked_by_ttl(self):
        c, t, runtime = self.runtime()
        c.submit(42, 40)
        self.clock[0] += 180
        c.stop_all()
        runtime.real_tick()
        self.assertTrue(c.commands.empty())
        self.assertEqual([r.uiCommand for r, _ in t.production_requests], [3])
        self.assertEqual(t.production_requests[0][0].uiFlags, 0)

    def test_disable_command_is_available_after_queue_ttl(self):
        c, t, runtime = self.runtime()
        c.submit(11, 10)
        self.clock[0] += 180
        runtime.real_tick()
        self.assertEqual(t.production_requests[-1][0].uiCommand, 11)

    def test_manual_command_expires_during_payload_before_seal(self):
        c, t, runtime = self.runtime()
        c.submit(42, 40)
        def delay(name, data):
            if name == 'MAIN.udiProductionRequestId':
                self.clock[0] += 180
        t.on_native_write = delay
        runtime.real_tick()
        self.assertEqual(t.production_requests, [])
        self.assertEqual(int.from_bytes(t.data['GVL_IFOV_HMI.udiRequestGuard'], 'little') % 2, 1)
        self.assertTrue(c.stop_now.is_set())

    def test_firing_deadline_rechecked_after_last_profile_read(self):
        c, t, runtime = self.runtime()
        self.arm_firing(c)
        from ifov_console.unified_runtime import verify_unified_profile
        def delayed_profile(transport):
            result = verify_unified_profile(transport)
            if t.native_writes and t.native_writes[-1][0] == 'MAIN.udiProductionRequestId':
                self.clock[0] = 280
            return result
        with patch('ifov_console.unified_runtime.verify_unified_profile', side_effect=delayed_profile):
            with self.assertRaises(StaleActionError):
                runtime.write_production(c.request)
        self.assertEqual(t.production_requests, [])
        self.assertFalse(c.laser_hold.firing)
        self.assertTrue(c.laser_hold.stop_requested)

    def test_release_during_payload_never_commits_gate(self):
        c, t, runtime = self.runtime()
        self.arm_firing(c)
        t.on_native_write = lambda name, data: c.release_laser_hold() if name == 'MAIN.udiProductionRequestId' else None
        runtime.write_production(c.request)
        self.assertFalse(any(r.uiFlags & 1 for r, _ in t.production_requests))

    def test_firing_transition_cannot_extend_expired_first_gate_preparation(self):
        c, t, runtime = self.runtime()
        self.arm_firing(c)
        self.clock[0] = 103.1  # 3 s preparation expired; 5 s firing timer has not.
        with self.assertRaises(StaleActionError):
            runtime.write_production(c.request)
        self.assertEqual(t.production_requests, [])

    def test_committed_gate_keeps_full_five_second_limit(self):
        c, t, runtime = self.runtime()
        self.arm_firing(c)
        runtime.write_production(c.request)
        self.assertTrue(c.laser_hold.gate_committed)
        self.clock[0] = 104.999
        runtime.write_production(c.request)
        self.assertEqual(len(t.production_requests), 2)
        self.clock[0] = 105.0
        with self.assertRaises(StaleActionError):
            runtime.write_production(c.request)
        self.assertEqual(len(t.production_requests), 2)

    def test_expiry_at_seal_stops_with_ack_instead_of_disconnect(self):
        c, t, runtime = self.runtime()
        self.arm_firing(c)
        runtime.write_production(c.request)
        t.production_requests.clear()
        self.clock[0] = 104.9
        def reach_deadline(name, data):
            if name == 'MAIN.udiProductionRequestId':
                self.clock[0] = 105.0
        t.on_native_write = reach_deadline
        runtime.real_tick()
        self.assertEqual(t.production_requests, [])
        self.assertTrue(c.stop_now.is_set())
        runtime.real_tick()
        self.assertEqual([r.uiCommand for r, _ in t.production_requests], [3])
        self.assertEqual(c.laser_hold.phase, 'spent')
        self.assertTrue(c.connected)

    def test_mode_switch_drops_pending_action_and_does_not_start_output(self):
        c, t, runtime = self.runtime()
        c.submit(42, 40)
        c.request_runtime_mode('isolated', isolation_confirmed=True)
        self.assertTrue(c.commands.empty())
        self.clock[0] += 180
        with self.assertRaises(StaleActionError):
            runtime.switch(*c._mode_request)
        self.assertEqual(t.mode_commits, [])
        self.assertEqual(t.signal_commits, [])

    def test_180_second_signal_queue_does_not_commit_and_reports_failure(self):
        c, t = self.signal()
        c.start_pulse()
        self.clock[0] += 180
        report = self.execute_signal(c, t)
        self.assertFalse(report['successful'])
        self.assertTrue(report['final_zero_output'])
        self.assertIn('过期', report['error'])
        self.assertFalse(any(name == 'MAIN.udiSignalRequestId' for name, _ in t.writes))
        self.assertTrue(all(name == 'MAIN.xSignalCancel' for name, _ in t.writes))

    def test_signal_connection_generation_change_rejects_old_operation(self):
        c, t = self.signal()
        c.start_pulse()
        c._connection_generation += 1
        report = self.execute_signal(c, t)
        self.assertFalse(report['successful'])
        self.assertFalse(any(name == 'MAIN.udiSignalRequestId' for name, _ in t.writes))

    def test_signal_preparation_expiry_does_not_commit_and_cancel_still_works(self):
        c, t = self.signal()
        c.start_trajectory(make_job())
        def delay(name, data):
            if name == 'MAIN.aSignalSegment':
                self.clock[0] += 180
        t.on_write = delay
        report = self.execute_signal(c, t)
        self.assertFalse(report['successful'])
        self.assertTrue(report['final_zero_output'])
        self.assertFalse(any(name == 'MAIN.udiSignalRequestId' for name, _ in t.writes))
        self.assertIn(('MAIN.xSignalCancel', b'\x01'), t.writes)

    def test_large_table_upload_has_independent_bounded_preparation_time(self):
        c, t = self.signal()
        c.start_trajectory(make_job((0,) + (1,) * 998 + (0,)))
        def upload(name, data):
            if name in ('MAIN.aSignalGate', 'MAIN.aSignalSegment'):
                self.clock[0] += 6
        t.on_write = upload
        report = self.execute_signal(c, t)
        self.assertTrue(report['successful'], report['error'])
        self.assertEqual(report['points'], 1000)
        self.assertEqual(report['committed_at_monotonic'] - report['intent_created_at_monotonic'], 12)

    def test_cancel_after_queueing_never_commits_even_if_time_expired(self):
        c, t = self.signal()
        c.start_pulse()
        self.clock[0] += 180
        c.cancel()
        report = self.execute_signal(c, t)
        self.assertTrue(report['cancelled'])
        self.assertTrue(report['final_zero_output'])
        self.assertFalse(any(name == 'MAIN.udiSignalRequestId' for name, _ in t.writes))

    def test_signal_facade_keeps_clicked_epoch_during_upload(self):
        c, t, runtime = self.runtime()
        c.runtime_mode = runtime.mode = 'isolated'
        t.mode.update(actual_mode=2, confirmed=1)
        c.signals.connected, c.signals.state = True, 'ready'
        c.signals.start_trajectory(make_job())
        def change_epoch(name, data):
            if name == 'MAIN.aSignalGate':
                runtime.epoch += 1
                t.mode['epoch'] += 1
        t.on_native_write = change_epoch
        command, c.signals._pending = c.signals._pending, None
        c.signals._execute(runtime.signal_transport, command, t.unified_profile)
        self.assertFalse(c.signals.last_result['successful'])
        self.assertTrue(c.signals.last_result['final_zero_output'])
        self.assertEqual(t.signal_commits, [])


if __name__ == '__main__':
    unittest.main()
