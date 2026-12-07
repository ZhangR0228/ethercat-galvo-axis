"""Mock-only isolated profile tests. Never constructs AdsTransport or opens ADS."""
import json
from pathlib import Path
import queue
import struct
import threading
import time
from types import SimpleNamespace
import unittest

from ifov_console.isolated_bench import (
    IsolatedBenchController, PROFILE_MAGIC, PROFILE_VERSION, SAMPLE_COUNT,
    PROFILE_FIELDS, SNAPSHOT_FIELDS, analyze_samples,
)


def recorded_rows():
    # Recorded with the laser physically disconnected; independent reference
    # data lets these tests damage real observations rather than mirror the PLC.
    path = Path(__file__).parent/'evidence/isolated_verify_20261121_2015/observations.json'
    return json.loads(path.read_text(encoding='utf-8'))['samples']


class FakeTransport:
    def __init__(self):
        self.profile = dict(magic=PROFILE_MAGIC, version=PROFILE_VERSION, cycles=SAMPLE_COUNT)
        self.values = {key: 0 for key, _, _ in SNAPSHOT_FIELDS}
        self.values.update(op=8, slave_status=3)
        self.owner = self.mode = 0
        self.rows = recorded_rows()
        self.writes = []
        self.closed = False
        self.started_at = None
        self.stuck = False
        self.fail_trigger = False
        self.cancel_stays_high = False
        self.missing_profile = False

    def connect(self): return self.read_status()
    def close(self): self.closed = True
    def read_status(self): return SimpleNamespace(udiOwnerSession=self.owner, uiMode=self.mode)

    def _advance(self):
        if self.values['run'] and not self.stuck and time.monotonic()-self.started_at >= .025:
            self.values.update(cycles=SAMPLE_COUNT, run=0, done=1, duty=0, flags=0, segment=0)

    def _read_sum(self, fields):
        self._advance()
        values = {symbol:self.values[key] for key, symbol, _ in SNAPSHOT_FIELDS}
        if not self.missing_profile:
            values.update({symbol:self.profile[key] for key, symbol, _ in PROFILE_FIELDS})
        return [values[symbol].to_bytes(size, 'little') for symbol, size in fields]

    def write_trigger(self, value):
        self.writes.append(value)
        if value:
            self.started_at = time.monotonic()
            self.values.update(run=1, cycles=100, duty=100, flags=0x301, segment=1)
            if self.fail_trigger:
                raise RuntimeError('Trigger write outcome unknown')
        else:
            if self.values['run']:
                self.values['aborted'] = 1
                self.values['done'] = 1
            self.values['run'] = 0
            if not self.cancel_stays_high:
                self.values.update(duty=0, flags=0, segment=0)

    def read(self, name, size):
        column = name.removeprefix('MAIN.a').lower()
        if column == 'time': column = 'time_ns'
        fmt = 'Q' if column == 'time_ns' else 'H'
        value = struct.pack('<'+str(SAMPLE_COUNT)+fmt, *(row[column] for row in self.rows))
        assert len(value) == size
        return value


class IsolatedControllerTests(unittest.TestCase):
    def setUp(self):
        self.transport = FakeTransport()
        self.controller = IsolatedBenchController(
            transport_factory=lambda netid, port:self.transport,
            run_timeout=.3, poll_interval=.002)
        self.events = []

    def tearDown(self):
        self.controller.disconnect()
        if self.controller.thread:
            self.controller.thread.join(2)
            self.assertFalse(self.controller.thread.is_alive())

    def wait(self, condition, timeout=2):
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            if condition(): return
            time.sleep(.002)
        self.fail(f'Timeout, state={self.controller.state}')

    def connect(self):
        self.controller.connect()
        self.wait(lambda:self.controller.state=='ready')

    def wait_closed(self):
        self.wait(lambda:self.controller.thread is not None and not self.controller.thread.is_alive())

    def drain(self):
        while True:
            try:self.events.append(self.controller.events.get_nowait())
            except queue.Empty:return self.events

    def test_production_project_refused_without_any_write(self):
        self.transport.missing_profile = True
        self.controller.connect(); self.wait_closed()
        self.assertEqual(self.transport.writes, [])
        self.assertEqual(self.controller.state, 'error')
        self.assertFalse(self.controller.connected)
        self.assertTrue(self.transport.closed)

    def test_wrong_profile_and_unsafe_preconditions_never_write(self):
        cases = [lambda t:t.profile.update(magic=0),
                 lambda t:t.profile.update(version=2),
                 lambda t:t.profile.update(cycles=900),
                 lambda t:t.values.update(permission_hardware=1),
                 lambda t:t.values.update(axis_enabled=1),
                 lambda t:t.values.update(wc=1),
                 lambda t:t.values.update(done=1),
                 lambda t:t.values.update(cycles=1),
                 lambda t:t.values.update(flags=0x200),
                 lambda t:setattr(t, 'owner', 123)]
        for change in cases:
            with self.subTest(change=change):
                t=FakeTransport();change(t)
                c=IsolatedBenchController(transport_factory=lambda n,p:t,poll_interval=.002)
                c.connect();c.thread.join(2)
                self.assertFalse(c.thread.is_alive())
                self.assertEqual(c.state, 'error')
                self.assertEqual(t.writes, [])

    def test_connect_is_read_only_and_does_not_start_automatically(self):
        self.connect();time.sleep(.025)
        self.assertEqual(self.transport.writes, [])
        self.assertFalse(self.controller.busy)
        self.assertIsNone(self.controller.last_result)
        self.controller.disconnect();self.wait_closed()
        self.assertEqual(self.transport.writes, [])

    def test_completed_run_checks_recording_and_cannot_restart(self):
        self.connect();self.controller.start()
        self.wait(lambda:self.controller.last_result is not None)
        report=self.controller.last_result
        self.assertTrue(report['successful'])
        self.assertTrue(report['all_protocol_checks_passed'])
        self.assertEqual(len(report['checks']), 15)
        self.assertFalse(report['physical_shutdown_verified'])
        self.assertFalse(report['actual_laser_emission_tested'])
        self.assertTrue(report['final_zero_output'])
        self.assertEqual(self.transport.writes, [1,0])
        with self.assertRaises(RuntimeError):self.controller.start()
        self.controller.disconnect();self.wait_closed()
        self.controller.connect();self.wait_closed()
        self.assertEqual(self.controller.state, 'error')
        self.assertEqual(self.transport.writes, [1,0])

    def test_protocol_failure_is_a_failed_result(self):
        self.transport.rows[450]['status'] |= 16
        self.connect();self.controller.start()
        self.wait(lambda:self.controller.last_result is not None)
        self.assertFalse(self.controller.last_result['successful'])
        self.assertFalse(self.controller.last_result['all_protocol_checks_passed'])
        self.assertFalse(self.controller.last_result['checks']['frozen_sequence_clears_reported_output'])
        self.assertEqual(self.transport.writes, [1,0])

    def test_cancellation_clears_trigger_and_never_retries(self):
        self.transport.stuck=True
        self.connect();self.controller.start()
        self.wait(lambda:self.transport.writes==[1])
        self.controller.cancel();self.wait_closed()
        self.assertEqual(self.transport.writes, [1,0])
        self.assertEqual(self.controller.state, 'cancelled')
        self.assertFalse(self.controller.last_snapshot['flags'])
        self.assertFalse(self.controller.last_result['successful'])
        self.assertFalse(self.controller.last_result['all_protocol_checks_passed'])
        self.assertTrue(self.controller.last_result['cancelled'])
        self.assertTrue(self.controller.last_result['final_zero_output'])
        with self.assertRaises(RuntimeError):self.controller.start()

    def test_cancel_with_nonzero_outputs_is_not_reported_as_stopped(self):
        self.transport.stuck=True;self.transport.cancel_stays_high=True
        self.connect();self.controller.start()
        self.wait(lambda:self.transport.writes==[1])
        self.controller.cancel();self.wait_closed()
        self.assertEqual(self.controller.state, 'error')
        self.assertEqual(self.transport.writes, [1,0])
        self.assertFalse(self.controller.last_result['successful'])
        self.assertFalse(self.controller.last_result['final_zero_output'])
        self.assertIn('未确认', self.controller.last_result['error'])

    def test_cancel_queued_start_does_not_write_trigger(self):
        self.connect()
        with self.controller._lock:
            self.controller.start()
            self.controller.cancel()
        self.wait_closed()
        self.assertEqual(self.transport.writes, [])

    def test_cancel_serializes_with_inflight_trigger_and_clears_it(self):
        entered=threading.Event();release=threading.Event();returned=threading.Event()
        original=self.transport.write_trigger
        self.transport.stuck=True
        def blocked_write(value):
            if value:
                entered.set()
                if not release.wait(1):raise TimeoutError('Test barrier expired')
            original(value)
        self.transport.write_trigger=blocked_write
        self.connect();self.controller.start()
        self.assertTrue(entered.wait(1))
        def cancel():
            self.controller.cancel();returned.set()
        thread=threading.Thread(target=cancel);thread.start()
        try:
            self.assertFalse(returned.wait(.02))
        finally:
            release.set();thread.join(1)
        self.assertTrue(returned.is_set())
        self.wait_closed()
        self.assertEqual(self.transport.writes,[1,0])
        self.assertTrue(self.controller.last_result['final_zero_output'])
        self.assertFalse(self.controller.last_result['successful'])

    def test_timeout_clears_trigger_and_reports_error(self):
        self.transport.stuck=True
        self.controller.run_timeout=.025
        self.connect();self.controller.start();self.wait_closed()
        self.assertEqual(self.controller.state, 'error')
        self.assertEqual(self.transport.writes, [1,0])
        self.assertTrue(any(k=='error' and '上限' in v for k,v in self.drain()))
        self.assertFalse(self.controller.last_result['successful'])
        self.assertFalse(self.controller.last_result['all_protocol_checks_passed'])
        self.assertTrue(self.controller.last_result['final_zero_output'])

    def test_failed_trigger_write_still_attempts_clear(self):
        self.transport.fail_trigger=True
        self.connect();self.controller.start();self.wait_closed()
        self.assertEqual(self.controller.state, 'error')
        self.assertEqual(self.transport.writes, [1,0])

    def test_profile_change_before_start_has_zero_writes(self):
        self.connect()
        self.transport.profile['magic']=0
        self.controller.start();self.wait_closed()
        self.assertEqual(self.controller.state, 'error')
        self.assertEqual(self.transport.writes, [])


class AnalysisTests(unittest.TestCase):
    def test_recorded_reference_passes_all_fifteen_checks(self):
        result=analyze_samples(recorded_rows())
        self.assertTrue(result['all_protocol_checks_passed'])
        self.assertEqual(sum(result['checks'].values()),15)

    def test_capture_damage_is_not_reported_as_passed(self):
        rows=recorded_rows();rows[100]['time_ns']=rows[99]['time_ns']
        self.assertFalse(analyze_samples(rows)['all_protocol_checks_passed'])
        rows=recorded_rows();rows[-1]['flags']=1
        self.assertFalse(analyze_samples(rows)['all_protocol_checks_passed'])


if __name__=='__main__':unittest.main()
