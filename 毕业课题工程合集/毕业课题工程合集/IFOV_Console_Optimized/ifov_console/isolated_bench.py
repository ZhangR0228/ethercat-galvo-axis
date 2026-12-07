"""One-shot client for the separately loaded, physically isolated test PLC.

No normal HMI request, process output or production permission is writable here.
Only MAIN.xBenchRun in the identified temporary profile may be written. This
client cannot load that profile or certify physical isolation/shutdown.

UI events are (kind, data): connected {profile}, state {phase, snapshot},
progress snapshot, result report, error text, and disconnected None. All I/O
runs on one worker; start/cancel/disconnect only signal that worker.
"""
from datetime import datetime
import ctypes as C
import queue
import struct
import threading
import time


PROFILE_MAGIC = 0x49534F31
PROFILE_VERSION = 1
SAMPLE_COUNT = 1300
TRIGGER = 'MAIN.xBenchRun'
PROFILE_FIELDS = (
    ('magic', 'MAIN.udiIsolatedBenchMagic', 4),
    ('version', 'MAIN.uiIsolatedBenchVersion', 2),
    ('cycles', 'MAIN.uiIsolatedBenchCycles', 2),
)
SNAPSHOT_FIELDS = (
    ('cycles', 'MAIN.nBench', 2), ('run', TRIGGER, 1),
    ('done', 'MAIN.xBenchDone', 1), ('aborted', 'MAIN.xBenchAborted', 1),
    ('duty', 'GVL_IFOV.qLaserDuty', 2), ('flags', 'GVL_IFOV.qLaserFlags', 2),
    ('segment', 'GVL_IFOV.qLaserSegment', 2),
    ('slave_status', 'GVL_IFOV.iLaserStatus', 2),
    ('master', 'GVL_IFOV.wMasterDevState', 2),
    ('op', 'GVL_IFOV.uiLaserEcState', 2), ('wc', 'GVL_IFOV.xLaserWcInvalid', 1),
    ('axis_enabled', 'GVL_IFOV.xAxisEnable', 1),
    ('axis_powered', 'GVL_IFOV.xNcPowered', 1),
    ('permission_request', 'GVL_IFOV.xLaserPermit', 1),
    ('permission_hardware', 'GVL_IFOV.xLaserHardwarePermit', 1),
    ('permission_mapping', 'GVL_IFOV.xLaserInterlockLinked', 1),
    ('permission_timing', 'GVL_IFOV.xLaserTimingVerified', 1),
    ('permission_heartbeat', 'GVL_IFOV.xLaserHeartbeatProtectionVerified', 1),
    ('permission_commissioned', 'GVL_IFOV_HMI.xLaserDebugCommissioned', 1),
)
ARRAY_NAMES = ('Status', 'Ack', 'Frames', 'Seq', 'Flags', 'Duty',
               'Segment', 'Ec', 'Master', 'Wc')
PHASES = {
    'baseline_off': (110, 145), 'mo_prepare': (160, 195),
    'mark_before_off': (210, 245), 'normal_off': (260, 295),
    'mark_before_freeze': (360, 395), 'frozen_old_command': (425, 595),
    'resume_without_reset': (610, 695), 'reset': (710, 795),
    'mo_after_reset': (810, 845), 'mark_after_reset': (860, 945),
    'off_after_reset': (960, 995), 'mo_before_jump': (1010, 1045),
    'mark_before_jump': (1060, 1095), 'sequence_jump': (1110, 1145),
    'final_reset': (1160, 1245), 'final_off': (1260, 1295),
}


def _values(transport, fields):
    raw = transport._read_sum([(name, size) for _, name, size in fields])
    if len(raw) != len(fields) or any(len(value) != spec[2] for spec, value in zip(fields, raw)):
        raise RuntimeError('隔离测试接口长度不匹配')
    return {spec[0]: int.from_bytes(value, 'little') for spec, value in zip(fields, raw)}


def verify_profile(transport):
    try:
        profile = _values(transport, PROFILE_FIELDS)
    except Exception as exc:
        raise RuntimeError('未识别到专用隔离测试工程；不会写入正式 PLC') from exc
    if profile != dict(magic=PROFILE_MAGIC, version=PROFILE_VERSION, cycles=SAMPLE_COUNT):
        raise RuntimeError('隔离测试工程身份或版本不匹配；不会写入 PLC')
    return profile


def read_snapshot(transport):
    values = _values(transport, SNAPSHOT_FIELDS)
    status = transport.read_status()
    values.update(owner=status.udiOwnerSession, mode=status.uiMode)
    return values


def validate_snapshot(values, *, initial=False):
    if values['owner'] or values['mode']:
        raise RuntimeError('隔离测试要求正式控制会话已释放')
    if values['axis_enabled'] or values['axis_powered']:
        raise RuntimeError('隔离测试要求运动轴保持禁能')
    if values['master'] != 0 or values['op'] != 8 or values['wc'] != 0:
        raise RuntimeError('隔离测试的 EtherCAT 通信条件不满足')
    if any(value != 0 for key, value in values.items() if key.startswith('permission_')):
        raise RuntimeError('正式激光许可必须保持关闭；隔离测试不会修改许可')
    if not 0 <= values['cycles'] <= SAMPLE_COUNT:
        raise RuntimeError('隔离测试周期计数越界')
    if initial:
        if values['run'] or values['done'] or values['aborted'] or values['cycles']:
            raise RuntimeError('该隔离测试工程已启动、结束或过期，不能重复触发')
        if values['duty'] or values['flags'] or values['segment']:
            raise RuntimeError('开始隔离测试前输出必须为零')


class _BenchAdsTransport:
    """Composition keeps the production AdsTransport write whitelist intact."""
    def __init__(self, netid='', port=851):
        from .ads import AdsTransport
        self._ads = AdsTransport(netid, port)

    def connect(self): return self._ads.connect()
    def close(self): return self._ads.close()
    def read(self, name, size): return self._ads.read(name, size)
    def _read_sum(self, fields): return self._ads._read_sum(fields)
    def read_status(self): return self._ads.read_status()

    def write_trigger(self, value):
        if value not in (0, 1):
            raise ValueError('隔离测试触发只允许 0 或 1')
        verify_profile(self)
        flag = C.c_ubyte(value)
        t = self._ads
        t.check(t.dll.AdsSyncWriteReqEx(t.local_port, C.byref(t.addr), 0xF005,
                t._handle(TRIGGER), 1, C.byref(flag)), '隔离测试触发')


def analyze_samples(rows):
    """Check the same 15 protocol properties as the reviewed 1300-cycle bench."""
    if len(rows) != SAMPLE_COUNT:
        raise ValueError('隔离测试采样数量不是 1300')
    phases = {}
    for name, (start, end) in PHASES.items():
        part = rows[start-1:end]
        phases[name] = dict(
            cycles=[start, end], duration_ms=(part[-1]['time_ns']-part[0]['time_ns'])/1e6,
            status_values=sorted({row['status'] for row in part}),
            emitting_reported_all=all(row['status'] & 16 for row in part),
            emitting_reported_any=any(row['status'] & 16 for row in part),
            sequence_fault_all=all(row['status'] & 256 for row in part),
            timeout_fault_all=all(row['status'] & 512 for row in part))
    p = phases
    checks = {
        'all_cycles_communication_ok': all(r['ec']==8 and r['master']==0 and r['wc']==0 for r in rows),
        'mark_reported_before_normal_stop': p['mark_before_off']['emitting_reported_all'],
        'normal_stop_clears_reported_output': not p['normal_off']['emitting_reported_any'],
        'mark_reported_before_freeze': p['mark_before_freeze']['emitting_reported_all'],
        'frozen_payload_identical': len({(r['seq'], r['flags'], r['duty'], r['segment']) for r in rows[399:600]})==1,
        'frozen_sequence_clears_reported_output': not p['frozen_old_command']['emitting_reported_any'],
        'frozen_sequence_latches_timeout': p['frozen_old_command']['timeout_fault_all'],
        'resume_sequence_is_contiguous': ((rows[600]['seq']-rows[599]['seq'])&65535)==1,
        'resume_does_not_reenable_without_reset': not p['resume_without_reset']['emitting_reported_any'],
        'timeout_remains_latched_after_resume': p['resume_without_reset']['timeout_fault_all'],
        'reset_clears_faults': not any(r['status'] & 768 for r in rows[709:795]),
        'mark_works_after_explicit_reset': p['mark_after_reset']['emitting_reported_all'],
        'mark_reported_before_jump': p['mark_before_jump']['emitting_reported_all'],
        'sequence_jump_latches_fault_and_clears_output': p['sequence_jump']['sequence_fault_all'] and not p['sequence_jump']['emitting_reported_any'],
        'final_off_and_fault_free': all(r['flags']==0 and r['duty']==0 and r['status']==3 for r in rows[1259:1295]),
    }
    capture_valid = (all(r['cycle']==i+1 for i, r in enumerate(rows)) and
                     all(b['time_ns'] > a['time_ns'] for a, b in zip(rows, rows[1:])) and
                     all(r['flags']==0 and r['duty']==0 and r['segment']==0 for r in rows[-5:]))
    result = dict(checks=checks, phases=phases, capture_valid=capture_valid,
                  all_protocol_checks_passed=all(checks.values()) and capture_valid)
    for name, start, end, mask, set_bit in (
        ('freeze_first_clear_feedback_ms', 401, 600, 16, False),
        ('freeze_first_timeout_feedback_ms', 401, 600, 512, True),
        ('normal_stop_clear_feedback_ms', 251, 300, 16, False),
        ('sequence_jump_clear_feedback_ms', 1101, 1150, 16, False),
    ):
        found = next((r for r in rows[start-1:end] if bool(r['status'] & mask)==set_bit), None)
        result[name] = (found['time_ns']-rows[start-1]['time_ns'])/1e6 if found else None
    return result


class _Cancelled(Exception):
    pass


class IsolatedBenchController:
    def __init__(self, transport_factory=None, run_timeout=5.0, poll_interval=.05):
        if not 0 < run_timeout <= 5 or not 0 < poll_interval <= .2:
            raise ValueError('隔离测试超时不得超过 5 秒，轮询间隔不得超过 200 ms')
        self._factory = transport_factory or _BenchAdsTransport
        self.run_timeout = run_timeout
        self.poll_interval = poll_interval
        self.events = queue.Queue()
        self.connected = False
        self.busy = False
        self.state = 'idle'
        self.last_snapshot = {}
        self.last_result = None
        self.thread = None
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._end = threading.Event()
        self._cancel = threading.Event()
        self._start = threading.Event()
        self._used = False

    def _state(self, phase):
        self.state = phase
        self.events.put(('state', dict(phase=phase, snapshot=dict(self.last_snapshot))))

    def connect(self, netid='', port=851):
        with self._lock:
            if self.thread and self.thread.is_alive():
                raise RuntimeError('请先断开隔离测试连接')
            self._wake.clear(); self._end.clear(); self._cancel.clear(); self._start.clear()
            self._used = False
            self.connected = self.busy = False
            self.last_result = None
            self.last_snapshot = {}
            self._state('connecting')
            self.thread = threading.Thread(target=self._run, args=(netid, int(port)),
                                           daemon=True, name='IFOV-Isolated-Bench')
            self.thread.start()

    def start(self):
        with self._lock:
            if not self.connected or self.state != 'ready' or self.busy or self._used:
                raise RuntimeError('只能在已确认的未使用隔离工程上启动一次测试')
            self._used = True
            self.busy = True
            self._start.set()
            self._state('starting')
            self._wake.set()

    def cancel(self):
        # Serialize with the sole start write: after this method returns no
        # new nonzero trigger can be issued. ADS uses a bounded call timeout.
        with self._lock:
            self._cancel.set(); self._wake.set()

    def disconnect(self):
        with self._lock:
            self._end.set(); self._wake.set()

    def _check_cancel(self):
        if self._cancel.is_set() or self._end.is_set():
            raise _Cancelled()

    def _capture(self, t, deadline):
        arrays = {}
        for name in ARRAY_NAMES:
            self._check_cancel()
            if time.monotonic() >= deadline:
                raise TimeoutError('隔离测试采样读取超时')
            arrays[name.lower()] = struct.unpack(f'<{SAMPLE_COUNT}H', t.read('MAIN.a'+name, SAMPLE_COUNT*2))
        arrays['time_ns'] = struct.unpack(f'<{SAMPLE_COUNT}Q', t.read('MAIN.aTime', SAMPLE_COUNT*8))
        self._check_cancel()
        if time.monotonic() >= deadline:
            raise TimeoutError('隔离测试采样读取超时')
        return [dict(cycle=i+1, **{key: values[i] for key, values in arrays.items()}) for i in range(SAMPLE_COUNT)]

    def _run(self, netid, port):
        t = None
        attempted = cleared = False
        terminal = 'disconnected'
        before = None
        profile = None
        failure = None
        zero_confirmed = False
        try:
            t = self._factory(netid, port)
            t.connect()
            profile = verify_profile(t)
            first = read_snapshot(t)
            validate_snapshot(first, initial=True)
            self._check_cancel()
            with self._lock:
                self.last_snapshot = first
                self.connected = True
                self._state('ready')
            self.events.put(('connected', dict(profile=profile)))
            deadline = None
            finished = False
            while True:
                self._check_cancel()
                self._wake.clear()
                verify_profile(t)
                snapshot = read_snapshot(t)
                validate_snapshot(snapshot)
                self.last_snapshot = snapshot
                self.events.put(('progress', dict(snapshot)))
                if not attempted:
                    validate_snapshot(snapshot, initial=True)
                if self._start.is_set() and not attempted:
                    # Recheck immediately before the sole nonzero trigger write.
                    self._check_cancel()
                    before = dict(snapshot)
                    deadline = time.monotonic() + self.run_timeout
                    with self._lock:
                        self._check_cancel()
                        attempted = True  # A failed write can have an unknown outcome.
                        t.write_trigger(1)
                    self._state('running')
                elif attempted and not finished:
                    if time.monotonic() >= deadline:
                        raise TimeoutError('隔离测试未在 5 秒上限内完成；已请求取消，不会重试')
                    if snapshot['aborted']:
                        raise RuntimeError('PLC 已中止隔离测试；不会重试')
                    if snapshot['done']:
                        if snapshot['cycles'] != SAMPLE_COUNT:
                            raise RuntimeError('隔离测试未完成 1300 周期')
                        t.write_trigger(0)
                        cleared = True
                        rows = self._capture(t, deadline)
                        after = read_snapshot(t)
                        validate_snapshot(after)
                        final_zero = all(after[name]==0 for name in ('run', 'duty', 'flags', 'segment'))
                        report = dict(time_local=datetime.now().astimezone().isoformat(),
                                      scope='Firmware-reported PDO status only; not electrical or optical validation',
                                      physical_shutdown_verified=False, actual_laser_emission_tested=False,
                                      profile=profile, before=before, after=after,
                                      cycles=SAMPLE_COUNT, samples=rows, final_zero_output=final_zero,
                                      **analyze_samples(rows))
                        report['successful'] = report['all_protocol_checks_passed'] and final_zero and bool(after['done']) and not after['aborted']
                        self.last_result = report
                        finished = True
                        self.busy = False
                        self._state('completed')
                        self.events.put(('result', report))
                        if not final_zero:
                            raise RuntimeError('测试结束后的零输出回读不满足，不能判定通过')
                elif finished and (snapshot['run'] or snapshot['duty'] or snapshot['flags'] or snapshot['segment']):
                    raise RuntimeError('测试结束后输出状态变化，隔离连接退出')
                self._wake.wait(self.poll_interval)
        except _Cancelled:
            terminal = 'cancelled' if self._cancel.is_set() else 'disconnected'
        except Exception as exc:
            terminal = 'error'
            failure = str(exc)
            self.events.put(('error', failure))
        finally:
            if t is not None:
                if attempted and (not cleared or self.last_result is None):
                    try:
                        # Do not write through a handle belonging to a replaced PLC.
                        verify_profile(t)
                        if not cleared:
                            t.write_trigger(0)
                        settle_deadline = time.monotonic() + .3
                        fields = tuple(spec for spec in SNAPSHOT_FIELDS
                                       if spec[0] in ('run', 'duty', 'flags', 'segment'))
                        while True:
                            output = _values(t, fields)
                            self.last_snapshot.update(output)
                            if all(value == 0 for value in output.values()):
                                zero_confirmed = True
                                break
                            if time.monotonic() >= settle_deadline:
                                raise RuntimeError('取消触发已请求，但未确认零输出；保持物理隔离')
                            time.sleep(.01)
                    except Exception as exc:
                        terminal = 'error'
                        failure = '取消触发或零输出回读未确认：'+str(exc)
                        self.events.put(('error', failure))
                try:
                    if attempted:
                        self.last_snapshot = read_snapshot(t)
                        self.events.put(('progress', dict(self.last_snapshot)))
                except Exception:
                    pass
                if attempted and self.last_result is None:
                    final_zero = zero_confirmed and bool(self.last_snapshot) and all(
                        self.last_snapshot.get(name) == 0 for name in ('run', 'duty', 'flags', 'segment'))
                    if not final_zero and terminal != 'error':
                        terminal = 'error'
                        failure = '取消后未取得有效的零输出确认；保持物理隔离'
                        self.events.put(('error', failure))
                    self.last_result = dict(
                        time_local=datetime.now().astimezone().isoformat(),
                        scope='Firmware-reported PDO status only; not electrical or optical validation',
                        physical_shutdown_verified=False, actual_laser_emission_tested=False,
                        successful=False, all_protocol_checks_passed=False, checks={},
                        cancelled=self._cancel.is_set() or self._end.is_set(), error=failure,
                        profile=profile, before=before, after=dict(self.last_snapshot),
                        cycles=self.last_snapshot.get('cycles', 0), final_zero_output=final_zero)
                    self.events.put(('result', self.last_result))
                try: t.close()
                except Exception: pass
            self.connected = self.busy = False
            self._state(terminal)
            self.events.put(('disconnected', None))
