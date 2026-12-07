"""Mock-only tests. This module never constructs the native ADS transport."""
import copy
import os
from pathlib import Path
import struct
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest

from ifov_console.ads import AdsError
from ifov_console.job_format import Job, JobPoint
from ifov_console.isolated_signals import (
    IsolatedSignalController, PROFILE_FIELDS, SNAPSHOT_FIELDS, WRITABLE,
    analyze_samples, load_signal_job, validate_signal_job, _validate_write,
    _TargetMutex, _SignalAdsTransport, SAMPLE_CAPACITY, PULSE_POINTS, MAX_POINTS, ERRORS,
)


def make_job(gates=(0, 1, 1, 0)):
    return Job(1000, [JobPoint(i*.1, 0, 0, i*.2, -i*.1, 1 if g else 0, g, 1, i)
                      for i, g in enumerate(gates)])


def make_rows(gates, segments, power_permille=100):
    pattern = [(0x8000, 0, 0)]*100 + [(0, 0, 0)]*50 + [(0x200, 0, 0)]*50
    pattern += [(0x301, power_permille, s) if g else (0x200, 0, 0) for g, s in zip(gates, segments)]
    pattern += [(0, 0, 0)]*100
    result = []
    for i, (flags, duty, segment) in enumerate(pattern):
        prev = pattern[max(0, i-2)][0]
        status = 31 if prev == 0x301 else 7 if prev == 0x200 else 3
        result.append(dict(cycle=i+1, time_ns=1000000000+i*1000000, status=status,
                           ack=(65000+i-2) & 65535, frames=i, seq=(65000+i) & 65535,
                           flags=flags, duty=duty, segment=segment, ec=8, master=0, wc=0))
    return result


class FakeTransport:
    def __init__(self):
        self.profile = dict(magic=0x49534F31, version=5, cycles=6000)
        self.values = {key: 0 for key, _, _ in SNAPSHOT_FIELDS}
        self.values.update(op=8, slave_status=3, loaded_at_ns=1000000000, now_ns=2000000000)
        self.data = {}
        self.writes = []
        self.rows = []
        self.closed = False
        self.hold = False
        self.ignore_cancel = False
        self.stale_completion = False
        self.reject_old_request = False
        self.fail_commit = False
        self.corrupt_capture = False
        self.misreported_power = None
        self.capture_power_override = None
        self.terminal_error = 0
        self.on_write = None
        self.owner = self.mode = 0

    def connect(self): pass
    def close(self): self.closed = True
    def read_status(self): return SimpleNamespace(udiOwnerSession=self.owner, uiMode=self.mode)

    def _read_sum(self, fields):
        mapping = {name: self.profile[key] for key, name, _ in PROFILE_FIELDS} if self.profile else {}
        mapping.update({name: self.values[key] for key, name, _ in SNAPSHOT_FIELDS})
        result = []
        for name, size in fields:
            if name not in mapping:
                raise AdsError(1808, name)
            result.append(mapping[name].to_bytes(size, 'little'))
        return result

    def read(self, name, size):
        key = 'time_ns' if name == 'MAIN.aTime' else name[len('MAIN.a'):].lower()
        width = 8 if key == 'time_ns' else 2
        data = b''.join(row[key].to_bytes(width, 'little') for row in self.rows)
        return data + bytes(size-len(data))

    def write_signal(self, name, data):
        _validate_write(name, data)
        self.writes.append((name, data))
        self.data[name] = data
        value = int.from_bytes(data, 'little') if len(data) <= 4 else None
        if name == 'MAIN.udiSignalHeartbeat':
            self.values['heartbeat'] = value
        if name == 'MAIN.xSignalCancel' and value == 1 and not self.ignore_cancel:
            self.values.update(state=3, error=2, duty=0, flags=0, segment=0,
                               completed_id=self.values['accepted_id'])
        if name == 'MAIN.udiSignalRequestId':
            self.values.update(request_id=value, seen_id=value)
            if self.reject_old_request:
                self.values.update(state=4, error=12)
                return
            self.values.update(ordered_id=value, accepted_id=value, state=1)
            command = int.from_bytes(self.data['MAIN.uiSignalCommand'], 'little')
            count = int.from_bytes(self.data['MAIN.uiSignalPointCount'], 'little')
            power = int.from_bytes(self.data['MAIN.uiSignalPower'], 'little')
            self.values['active_power'] = power if self.misreported_power is None else self.misreported_power
            if command == 1:
                gates, segments = (1,)*5000, (1,)*5000
            else:
                gates = struct.unpack('<1000H', self.data['MAIN.aSignalGate'])[:count]
                segments = struct.unpack('<1000H', self.data['MAIN.aSignalSegment'])[:count]
            self.rows = make_rows(gates, segments, power if self.capture_power_override is None else self.capture_power_override)
            if self.corrupt_capture:
                self.rows[201]['duty'] = 101
            if self.hold:
                self.values.update(cycles=250, duty=power, flags=0x301, segment=1)
            else:
                self.values.update(state=2, error=0, cycles=len(self.rows), duty=0, flags=0, segment=0)
                if not self.stale_completion:
                    self.values['completed_id'] = value
                if self.terminal_error:
                    self.values.update(state=4, error=self.terminal_error)
            if self.fail_commit:
                raise AdsError(1861, 'commit outcome unknown')
        if self.on_write:
            self.on_write(name, data)


class SignalTests(unittest.TestCase):
    def setUp(self):
        self.controllers = []

    def tearDown(self):
        for controller in self.controllers:
            controller.disconnect()
            if controller.thread:
                controller.thread.join(2)
            self.assertFalse(controller.thread and controller.thread.is_alive())

    def controller(self, fake=None, **kwargs):
        fake = fake or FakeTransport()
        controller = IsolatedSignalController(lambda *_: fake, poll_interval=.005, **kwargs)
        self.controllers.append(controller)
        return controller, fake

    def wait(self, predicate, seconds=2):
        deadline = time.monotonic()+seconds
        while not predicate():
            if time.monotonic() > deadline:
                self.fail('timed out waiting for mock worker')
            time.sleep(.002)

    def connect(self, controller):
        controller.connect()
        self.wait(lambda: controller.connected or not controller.thread.is_alive())
        self.assertTrue(controller.connected, controller.state)

    def completed(self, controller):
        self.wait(lambda: controller.last_result is not None and not controller.busy)
        return controller.last_result

    def test_production_or_previous_profile_rejected_without_any_write(self):
        for profile in (None, dict(magic=0x49534F31, version=1, cycles=1300),
                        dict(magic=0x49534F31, version=2, cycles=2000),
                        dict(magic=0x49534F31, version=3, cycles=2000),
                        dict(magic=0x49534F31, version=4, cycles=2000),
                        dict(magic=0x49534F31, version=4, cycles=6000),
                        dict(magic=0x49534F31, version=5, cycles=2000),
                        dict(magic=0, version=5, cycles=6000)):
            with self.subTest(profile=profile):
                controller, fake = self.controller()
                fake.profile = profile
                controller.connect()
                controller.thread.join(1)
                self.assertEqual(controller.state, 'error')
                self.assertEqual(fake.writes, [])

    def test_connect_is_readonly_initially_then_heartbeat_only_no_command(self):
        controller, fake = self.controller()
        self.connect(controller)
        self.assertEqual(fake.writes, [])
        self.wait(lambda: fake.writes)
        self.assertTrue(all(name == 'MAIN.udiSignalHeartbeat' for name, _ in fake.writes))
        self.assertIsNone(controller.last_result)
        self.assertEqual(controller.state, 'ready')

    def test_long_running_profile_and_idle_session_have_no_expiration(self):
        controller, fake = self.controller()
        fake.values['now_ns'] = fake.values['loaded_at_ns'] + 10*86400*1000000000
        self.connect(controller)
        self.assertNotIn('profile_remaining_ms', controller.last_snapshot)
        fake.values['now_ns'] += 365*86400*1000000000
        self.wait(lambda: controller.last_snapshot.get('now_ns') == fake.values['now_ns'])
        self.wait(lambda: fake.writes)
        self.assertTrue(controller.connected)
        self.assertEqual(controller.state, 'ready')
        self.assertIsNone(controller.last_result)
        self.assertTrue(all(name == 'MAIN.udiSignalHeartbeat' for name, _ in fake.writes))

    def test_manual_runs_remain_available_after_long_idle_intervals(self):
        controller, fake = self.controller()
        self.connect(controller)
        for request_id in range(1, 4):
            fake.values['now_ns'] += 86400*1000000000
            self.wait(lambda: controller.last_snapshot.get('now_ns') == fake.values['now_ns'])
            controller.start_pulse()
            report = self.completed(controller)
            self.assertTrue(report['successful'])
            self.assertEqual(report['request_id'], request_id)
            self.assertEqual(report['profile']['version'], 5)
            self.assertNotIn('profile_remaining_ms', report['after'])
        self.assertEqual(sum(name == 'MAIN.udiSignalRequestId' for name, _ in fake.writes), 3)

    def test_conditions_reject_without_writes(self):
        for key, value in (('permission_hardware', 1), ('axis_powered', 1), ('op', 4), ('state', 5), ('duty', 100)):
            with self.subTest(key=key):
                controller, fake = self.controller()
                fake.values[key] = value
                controller.connect(); controller.thread.join(1)
                self.assertFalse(controller.connected)
                self.assertEqual(fake.writes, [])

    def test_pulse_success_and_manual_repetition_uses_new_ids(self):
        controller, fake = self.controller()
        self.connect(controller)
        controller.start_pulse()
        first = self.completed(controller)
        self.assertTrue(first['successful'], first)
        self.assertEqual((first['points'], first['count']), (5000, 5300))
        self.assertFalse(first['physical_shutdown_verified'])
        self.assertFalse(first['actual_laser_emission_tested'])
        self.assertFalse(first['electrical_timing_verified'])
        self.assertEqual(first['power_permille'], 100)
        self.assertEqual(first['latched_power_permille'], 100)
        self.assertTrue(first['checks']['selected_duty'])
        self.assertTrue(first['checks']['latched_power'])
        time.sleep(.04)
        self.assertEqual(sum(n == 'MAIN.udiSignalRequestId' for n, _ in fake.writes), 1)
        controller.start_pulse()
        second = self.completed(controller)
        self.assertTrue(second['successful'])
        self.assertEqual(second['request_id'], first['request_id']+1)
        self.assertTrue(set(n for n, _ in fake.writes).issubset(WRITABLE))

    def test_five_second_pulse_has_5300_samples_and_full_zero_tail(self):
        controller, fake = self.controller()
        self.connect(controller); controller.start_pulse()
        report = self.completed(controller)
        rows = report['samples']
        self.assertTrue(report['successful'])
        self.assertEqual(report['profile']['cycles'], 6000)
        self.assertEqual((SAMPLE_CAPACITY, PULSE_POINTS, MAX_POINTS), (6000, 5000, 1000))
        self.assertEqual(len(rows), 5300)
        self.assertEqual(sum(r['flags'] == 0x301 for r in rows), 5000)
        self.assertEqual(rows[5200]['time_ns']-rows[200]['time_ns'], 5000000000)
        self.assertTrue(all(r['flags'] == r['duty'] == r['segment'] == 0 for r in rows[5200:]))
        self.assertEqual(int.from_bytes(fake.data['MAIN.uiSignalPointCount'], 'little'), 5000)

    def test_trajectory_limit_remains_1000_points_after_pulse_expansion(self):
        controller, fake = self.controller()
        self.connect(controller)
        controller.start_trajectory(make_job((0,)+(1,)*998+(0,)))
        report = self.completed(controller)
        self.assertTrue(report['successful'])
        self.assertEqual((report['points'], report['count']), (1000, 1300))
        with self.assertRaises(ValueError):
            controller.start_trajectory(make_job((0,)*1001))
        self.assertEqual(sum(n == 'MAIN.udiSignalRequestId' for n, _ in fake.writes), 1)

    def test_client_timeout_default_and_upper_bound_are_seven_seconds(self):
        controller, _ = self.controller()
        self.assertEqual(controller.run_timeout, 7)
        upper, _ = self.controller(run_timeout=7)
        self.assertEqual(upper.run_timeout, 7)
        for limit in (0, -1, 7.001, float('inf'), float('nan')):
            with self.subTest(limit=limit), self.assertRaisesRegex(ValueError, '7 秒'):
                IsolatedSignalController(lambda *_: FakeTransport(), run_timeout=limit)

    def test_plc_five_second_pulse_or_six_second_total_limit_is_failed_result(self):
        for code, expected in ((11, '5 秒'), (5, '6 秒')):
            with self.subTest(code=code):
                controller, fake = self.controller()
                fake.terminal_error = code
                self.connect(controller); controller.start_pulse()
                report = self.completed(controller)
                self.assertFalse(report['successful'])
                self.assertFalse(report['all_protocol_checks_passed'])
                self.assertTrue(report['final_zero_output'])
                self.assertIn(expected, report['error'])
                self.assertEqual(report['after']['error'], code)
                self.assertEqual(sum(n == 'MAIN.udiSignalRequestId' for n, _ in fake.writes), 1)

    def test_signal_point_count_accepts_only_trajectory_range_or_fixed_pulse_size(self):
        for count in (2, 1000, 5000):
            _validate_write('MAIN.uiSignalPointCount', struct.pack('<H', count))
        for count in (0, 1, 1001, 4999, 5001, 6000):
            with self.subTest(count=count), self.assertRaises(ValueError):
                _validate_write('MAIN.uiSignalPointCount', struct.pack('<H', count))

    def test_power_bounds_and_different_manual_runs_latch_selected_values(self):
        controller, fake = self.controller()
        self.connect(controller)
        selections = (2, 1000, 375)
        for index, power in enumerate(selections):
            if index == 1:
                controller.start_trajectory(make_job(), power_permille=power)
            else:
                controller.start_pulse(power_permille=power)
            report = self.completed(controller)
            self.assertTrue(report['successful'], report.get('error'))
            self.assertEqual(report['power_permille'], power)
            self.assertEqual(report['latched_power_permille'], power)
            self.assertEqual(report['after']['active_power'], power)
            self.assertTrue(report['checks']['selected_duty'])
            self.assertTrue(report['checks']['latched_power'])
            self.assertEqual({r['duty'] for r in report['samples'] if r['flags'] == 0x301}, {power})
        power_writes = [int.from_bytes(d, 'little') for n, d in fake.writes if n == 'MAIN.uiSignalPower']
        self.assertEqual(power_writes, list(selections))
        # The selected power is uploaded before the request ID commits each run.
        commits = [i for i, (n, _) in enumerate(fake.writes) if n == 'MAIN.udiSignalRequestId']
        previous = -1
        for index, commit in enumerate(commits):
            upload = [(n, d) for n, d in fake.writes[previous+1:commit] if n == 'MAIN.uiSignalPower']
            self.assertEqual(upload, [('MAIN.uiSignalPower', struct.pack('<H', selections[index]))])
            previous = commit

    def test_invalid_power_rejected_before_start_or_control_writes(self):
        controller, fake = self.controller()
        self.connect(controller)
        for power in (True, False, None, '100', 100.0, 2.5, -1, 0, 1, 1001, 65535):
            with self.subTest(power=power):
                with self.assertRaisesRegex(ValueError, '2～1000'):
                    controller.start_pulse(power_permille=power)
                with self.assertRaisesRegex(ValueError, '2～1000'):
                    controller.start_trajectory(make_job(), power_permille=power)
        self.assertFalse(controller.busy)
        self.assertEqual(controller.state, 'ready')
        self.assertTrue(all(n == 'MAIN.udiSignalHeartbeat' for n, _ in fake.writes))

    def test_wrong_latched_power_is_cancelled_and_cannot_pass(self):
        controller, fake = self.controller()
        fake.misreported_power = 999
        self.connect(controller); controller.start_pulse(power_permille=300)
        report = self.completed(controller)
        self.assertFalse(report['successful'])
        self.assertFalse(report['all_protocol_checks_passed'])
        self.assertFalse(report['checks']['latched_power'])
        self.assertEqual(report['power_permille'], 300)
        self.assertEqual(report['latched_power_permille'], 999)
        self.assertIn('锁存功率', report['error'])
        self.assertTrue(report['final_zero_output'])

    def test_wrong_captured_duty_fails_even_if_plc_latch_matches(self):
        controller, fake = self.controller()
        fake.capture_power_override = 100
        self.connect(controller); controller.start_trajectory(make_job(), power_permille=400)
        report = self.completed(controller)
        self.assertFalse(report['successful'])
        self.assertTrue(report['checks']['latched_power'])
        self.assertFalse(report['checks']['selected_duty'])
        self.assertFalse(report['checks']['command_pattern'])

    def test_latched_power_change_during_capture_fails_result(self):
        controller, fake = self.controller()
        original_read = fake.read
        def change_latched_power(name, size):
            data = original_read(name, size)
            if name == 'MAIN.aStatus':
                fake.values['active_power'] = 600
            return data
        fake.read = change_latched_power
        self.connect(controller); controller.start_pulse(power_permille=500)
        report = self.completed(controller)
        self.assertFalse(report['successful'])
        self.assertFalse(report['checks']['latched_power'])
        self.assertTrue(report['checks']['selected_duty'])
        self.assertEqual(report['latched_power_permille'], 600)

    def test_running_request_does_not_accept_power_changes_or_queue_new_power(self):
        controller, fake = self.controller()
        fake.hold = True
        self.connect(controller); controller.start_pulse(power_permille=250)
        self.wait(lambda: fake.values['state'] == 1)
        with self.assertRaises(RuntimeError):
            controller.start_pulse(power_permille=750)
        with self.assertRaises(RuntimeError):
            controller.start_trajectory(make_job(), power_permille=750)
        # Simulate an input mailbox edit: PLC's latched value remains unchanged.
        fake.data['MAIN.uiSignalPower'] = struct.pack('<H', 900)
        self.assertEqual(fake.values['active_power'], 250)
        self.assertEqual(fake.values['duty'], 250)
        self.assertEqual([int.from_bytes(d, 'little') for n, d in fake.writes if n == 'MAIN.uiSignalPower'], [250])
        controller.cancel()
        report = self.completed(controller)
        self.assertEqual(report['power_permille'], 250)
        self.assertTrue(report['cancelled'])
        self.assertTrue(report['final_zero_output'])

    def test_trajectory_only_gate_segment_and_source_unchanged(self):
        controller, fake = self.controller()
        self.connect(controller)
        job = make_job()
        original = copy.deepcopy(job)
        controller.start_trajectory(job)
        job.points.clear()  # Run owns a validated copy, not the caller's mutable list.
        report = self.completed(controller)
        self.assertTrue(report['successful'], report)
        self.assertEqual(report['points'], 4)
        self.assertEqual(report['count'], 304)
        self.assertEqual(report['preview']['xy'], [(p.galvo_x, p.galvo_y) for p in original.points])
        self.assertFalse(report['preview']['motion_sent'])
        gates = struct.unpack('<1000H', fake.data['MAIN.aSignalGate'])
        self.assertEqual(gates[:4], (0, 1, 1, 0))
        self.assertEqual(gates[4:], (0,)*996)
        self.assertFalse(any('axis' in n.lower() or 'galvo' in n.lower() or 'permit' in n.lower() for n, _ in fake.writes))

    def test_request_id_wrap_skips_zero(self):
        controller, fake = self.controller()
        fake.values.update(request_id=0xffffffff, ordered_id=0xffffffff, accepted_id=0xffffffff, completed_id=0xffffffff)
        self.connect(controller)
        controller.start_pulse()
        self.assertEqual(self.completed(controller)['request_id'], 1)

    def test_next_id_follows_ordered_id_after_external_old_request_was_rejected(self):
        controller, fake = self.controller()
        fake.values.update(request_id=1, ordered_id=100, seen_id=1, accepted_id=100,
                           completed_id=100, state=4, error=12)
        self.connect(controller); controller.start_pulse()
        report = self.completed(controller)
        self.assertEqual(report['request_id'], 101)
        self.assertTrue(report['successful'])

    def test_consumed_rejected_request_fails_immediately_without_waiting_timeout(self):
        controller, fake = self.controller()
        fake.reject_old_request = True
        self.connect(controller)
        started = time.monotonic()
        controller.start_pulse()
        report = self.completed(controller)
        self.assertLess(time.monotonic()-started, .5)
        self.assertFalse(report['successful'])
        self.assertIn('拒绝', report['error'])
        self.assertTrue(report['final_zero_output'])

    def test_ordered_id_change_during_upload_prevents_commit(self):
        controller, fake = self.controller()
        def change_order(name, data):
            if name == 'MAIN.uiSignalCommand':
                fake.values['ordered_id'] = 100
        fake.on_write = change_order
        self.connect(controller); controller.start_pulse()
        report = self.completed(controller)
        self.assertFalse(report['successful'])
        self.assertFalse(any(name == 'MAIN.udiSignalRequestId' for name, _ in fake.writes))

    def test_bad_capture_fails_never_passes(self):
        controller, fake = self.controller()
        fake.corrupt_capture = True
        self.connect(controller); controller.start_pulse()
        report = self.completed(controller)
        self.assertFalse(report['successful'])
        self.assertFalse(report['all_protocol_checks_passed'])
        self.assertFalse(report['checks']['command_pattern'])
        self.assertTrue(report['final_zero_output'])
        self.assertEqual(controller.state, 'failed')

    def test_cancel_active_confirms_zero_and_next_manual_request_is_new(self):
        controller, fake = self.controller()
        fake.hold = True
        self.connect(controller); controller.start_pulse()
        self.wait(lambda: fake.values['state'] == 1)
        controller.cancel()
        report = self.completed(controller)
        self.assertTrue(report['cancelled'])
        self.assertTrue(report['final_zero_output'])
        self.assertFalse(report['successful'])
        self.assertFalse(report['all_protocol_checks_passed'])
        fake.hold = False
        controller.start_pulse()
        second = self.completed(controller)
        self.assertTrue(second['successful'])
        self.assertEqual(second['request_id'], report['request_id']+1)

    def test_cancel_during_table_upload_prevents_commit(self):
        controller, fake = self.controller()
        fake.on_write = lambda name, data: controller.cancel() if name == 'MAIN.aSignalGate' else None
        self.connect(controller); controller.start_trajectory(make_job())
        report = self.completed(controller)
        self.assertTrue(report['cancelled'])
        self.assertTrue(report['final_zero_output'])
        self.assertFalse(any(name == 'MAIN.udiSignalRequestId' for name, _ in fake.writes))

    def test_timeout_cancels_and_never_retries(self):
        controller, fake = self.controller(run_timeout=.05)
        fake.hold = True
        self.connect(controller); controller.start_pulse()
        report = self.completed(controller)
        self.assertFalse(report['successful'])
        self.assertTrue(report['final_zero_output'])
        self.assertIn('上限', report['error'])
        self.assertEqual(sum(n == 'MAIN.udiSignalRequestId' for n, _ in fake.writes), 1)

    def test_stale_completion_id_is_not_success(self):
        controller, fake = self.controller(run_timeout=.05)
        fake.stale_completion = True
        self.connect(controller); controller.start_pulse()
        report = self.completed(controller)
        self.assertFalse(report['successful'])
        self.assertEqual(report['samples'], [])

    def test_uncertain_commit_outcome_cancels_without_retry(self):
        controller, fake = self.controller()
        fake.hold = fake.fail_commit = True
        self.connect(controller); controller.start_pulse()
        report = self.completed(controller)
        self.assertFalse(report['successful'])
        self.assertTrue(report['final_zero_output'])
        self.assertEqual(sum(n == 'MAIN.udiSignalRequestId' for n, _ in fake.writes), 1)

    def test_cancel_without_zero_readback_is_error_and_report_false(self):
        controller, fake = self.controller(run_timeout=.04)
        fake.hold = fake.ignore_cancel = True
        self.connect(controller); controller.start_pulse()
        report = self.completed(controller)
        self.wait(lambda: not controller.thread.is_alive())
        self.assertFalse(report['final_zero_output'])
        self.assertFalse(report['successful'])
        self.assertEqual(controller.state, 'error')

    def test_profile_change_before_commit_blocks_remaining_writes(self):
        controller, fake = self.controller()
        def switch(name, data):
            if name == 'MAIN.uiSignalCommand':
                fake.profile = dict(magic=0, version=5, cycles=6000)
        fake.on_write = switch
        self.connect(controller); controller.start_pulse()
        report = self.completed(controller)
        self.wait(lambda: not controller.thread.is_alive())
        self.assertFalse(report['successful'])
        self.assertEqual([n for n, _ in fake.writes], ['MAIN.xSignalCancel', 'MAIN.uiSignalCommand'])

    def test_concurrent_start_is_rejected_not_queued(self):
        controller, fake = self.controller()
        fake.hold = True
        self.connect(controller); controller.start_pulse()
        with self.assertRaises(RuntimeError):
            controller.start_pulse()
        controller.cancel()
        self.completed(controller)
        self.assertLessEqual(sum(n == 'MAIN.udiSignalRequestId' for n, _ in fake.writes), 1)

    def test_heartbeat_continues_during_running_request(self):
        controller, fake = self.controller(run_timeout=.23)
        fake.hold = True
        self.connect(controller); controller.start_pulse()
        self.completed(controller)
        self.assertGreaterEqual(sum(n == 'MAIN.udiSignalHeartbeat' for n, _ in fake.writes), 3)

    def test_load_job_crc_cycle_and_limit_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'test.ifov'
            job = make_job()
            path.write_bytes(job.pack())
            self.assertEqual(load_signal_job(path).points, job.points)
            raw = bytearray(job.pack()); raw[-1] ^= 1; path.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, 'CRC'):
                load_signal_job(path)
            raw = bytearray(job.pack()); struct.pack_into('<I', raw, 16, 2000); path.write_bytes(raw)
            with self.assertRaises(ValueError):
                load_signal_job(path)
            path.write_bytes(make_job((0,)*1001).pack())
            with self.assertRaisesRegex(ValueError, '1000'):
                load_signal_job(path)

    def test_invalid_trajectory_does_not_write_or_modify_source(self):
        controller, fake = self.controller()
        self.connect(controller)
        invalid = make_job((0,)*1001)
        original = copy.deepcopy(invalid)
        with self.assertRaises(ValueError):
            controller.start_trajectory(invalid)
        self.assertEqual(invalid, original)
        self.assertFalse(any(n != 'MAIN.udiSignalHeartbeat' for n, _ in fake.writes))
        job = make_job()
        original = copy.deepcopy(job)
        validate_signal_job(job)
        self.assertEqual(job, original)

    def test_arbitrary_writes_and_payload_sizes_rejected(self):
        for name, data in (('GVL_IFOV.xLaserPermit', b'\x01'), ('MAIN.uiSignalCommand', b'\x03\x00'),
                           ('MAIN.udiSignalRequestId', bytes(4)), ('MAIN.aSignalGate', bytes(2)),
                           ('MAIN.uiSignalPower', struct.pack('<H', 0)), ('MAIN.uiSignalPower', struct.pack('<H', 1)),
                           ('MAIN.uiSignalPower', struct.pack('<H', 1001))):
            with self.subTest(name=name), self.assertRaises(ValueError):
                _validate_write(name, data)

    def test_capture_rejects_two_ms_or_half_ms_task(self):
        for cycle_ns in (2000000, 500000):
            with self.subTest(cycle_ns=cycle_ns):
                rows = make_rows((1,)*100, (1,)*100)
                for i, row in enumerate(rows):
                    row['time_ns'] = 1000000000+i*cycle_ns
                result = analyze_samples(rows, (1,)*100, (1,)*100)
                self.assertFalse(result['all_protocol_checks_passed'])
                self.assertFalse(result['checks']['cycle_1ms'])
                self.assertEqual(result['actual_cycle_mean_us'], cycle_ns/1000)
                self.assertEqual(result['actual_cycle_min_us'], cycle_ns/1000)
                self.assertEqual(result['actual_cycle_max_us'], cycle_ns/1000)

    def test_capture_rejects_accumulated_timing_drift_with_bounded_individual_gaps(self):
        rows = make_rows((1,)*100, (1,)*100)
        for i, row in enumerate(rows):
            row['time_ns'] += i*100000  # Every interval is 1.1 ms; accumulated error is 39.9 ms.
        result = analyze_samples(rows, (1,)*100, (1,)*100)
        self.assertTrue(result['checks']['scan_gap_bounded'])
        self.assertFalse(result['checks']['cycle_1ms'])
        self.assertFalse(result['all_protocol_checks_passed'])
        self.assertEqual(result['actual_cycle_mean_us'], 1100)

    def test_capture_rejects_outlier_even_when_mean_period_is_one_ms(self):
        rows = make_rows((1,)*100, (1,)*100)
        rows[250]['time_ns'] += 600000  # Adjacent intervals become 1.6 and 0.4 ms.
        result = analyze_samples(rows, (1,)*100, (1,)*100)
        self.assertEqual(result['actual_cycle_mean_us'], 1000)
        self.assertFalse(result['checks']['scan_gap_bounded'])
        self.assertFalse(result['checks']['cycle_1ms'])
        self.assertFalse(result['all_protocol_checks_passed'])

    def test_capture_accepts_small_dc_jitter_with_one_ms_average(self):
        rows = make_rows((1,)*100, (1,)*100)
        for i, row in enumerate(rows):
            row['time_ns'] += (i % 2)*20000
        result = analyze_samples(rows, (1,)*100, (1,)*100)
        self.assertTrue(result['all_protocol_checks_passed'])
        self.assertTrue(result['checks']['cycle_1ms'])
        self.assertEqual(result['actual_cycle_min_us'], 980)
        self.assertEqual(result['actual_cycle_max_us'], 1020)

    @unittest.skipUnless(os.name == 'nt', 'Native named mutex is Windows-only')
    def test_mutex_normalizes_target_refuses_second_and_releases(self):
        port = 20000+os.getpid() % 30000
        first = _TargetMutex('127.255.254.253.1.1', port)
        try:
            with self.assertRaisesRegex(RuntimeError, '已有'):
                _TargetMutex('127.255.254.253.01.001', port)
            other = _TargetMutex('127.255.254.252.1.1', port)
            other.close()
        finally:
            first.close()
        replacement = _TargetMutex('127.255.254.253.1.1', port)
        replacement.close()
        replacement.close()  # Idempotent cleanup.

    def test_real_adapter_rejects_remote_before_lock_or_any_write(self):
        fake = FakeTransport()
        fake.is_local = False
        adapter = _SignalAdsTransport.__new__(_SignalAdsTransport)
        adapter._ads, adapter._mutex = fake, None
        with self.assertRaisesRegex(RuntimeError, '本机'):
            adapter.connect()
        self.assertTrue(fake.closed)
        self.assertEqual(fake.writes, [])

    def test_real_adapter_requires_owned_mutex_before_write(self):
        fake = FakeTransport()
        adapter = _SignalAdsTransport.__new__(_SignalAdsTransport)
        adapter._ads, adapter._mutex = fake, None
        with self.assertRaisesRegex(RuntimeError, '独占锁'):
            adapter.write_signal('MAIN.udiSignalHeartbeat', struct.pack('<I', 1))
        self.assertEqual(fake.writes, [])


if __name__ == '__main__':
    unittest.main()
