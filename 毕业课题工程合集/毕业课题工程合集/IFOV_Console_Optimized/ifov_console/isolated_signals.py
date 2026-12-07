"""Bounded signal-only client for the physically isolated test PLC v5.

No motion, production permission, HMI mailbox or arbitrary PDO writes are
exposed. Physical isolation is an operator prerequisite, not software evidence.
Events are (kind, payload): connected {profile}, state {phase, snapshot},
progress snapshot, result report, error str, disconnected None. All transport
I/O runs on the worker. Every new run requires an explicit start method call.
"""
from __future__ import annotations

import ctypes as C
from datetime import datetime
import os
from pathlib import Path
import queue
import struct
import threading
import time

from .job_format import Job
from .hold_to_fire import ActionIntent, HoldToFire, StaleActionError

SIGNAL_QUEUE_SECONDS = HoldToFire.PREPARE_SECONDS
# Table upload (at most 1000 points) has its own bounded preparation budget.
# Neither this window nor the run deadline is renewed by progress/heartbeat.
SIGNAL_PREPARE_SECONDS = 15.0

PROFILE_MAGIC = 0x49534F31
PROFILE_VERSION = 5
SAMPLE_CAPACITY = 6000
MAX_POINTS = 1000
PULSE_POINTS = 5000
PROFILE_FIELDS = (
    ('magic', 'MAIN.udiIsolatedBenchMagic', 4),
    ('version', 'MAIN.uiIsolatedBenchVersion', 2),
    ('cycles', 'MAIN.uiIsolatedBenchCycles', 2),
)
SNAPSHOT_FIELDS = (
    ('cycles', 'MAIN.nBench', 2), ('state', 'MAIN.uiSignalState', 2),
    ('error', 'MAIN.uiSignalError', 2),
    ('active_power', 'MAIN.uiActivePower', 2),
    ('accepted_id', 'MAIN.udiSignalAcceptedId', 4),
    ('completed_id', 'MAIN.udiSignalCompletedId', 4),
    ('request_id', 'MAIN.udiSignalRequestId', 4),
    ('ordered_id', 'MAIN.udiLastOrderedId', 4), ('seen_id', 'MAIN.udiSeenRequest', 4),
    ('heartbeat', 'MAIN.udiSignalHeartbeat', 4),
    ('loaded_at_ns', 'MAIN.ulLoadedAt', 8), ('now_ns', 'MAIN.ulNow', 8),
    ('duty', 'GVL_IFOV.qLaserDuty', 2), ('flags', 'GVL_IFOV.qLaserFlags', 2),
    ('segment', 'GVL_IFOV.qLaserSegment', 2),
    ('slave_status', 'GVL_IFOV.iLaserStatus', 2),
    ('master', 'GVL_IFOV.wMasterDevState', 2),
    ('op', 'GVL_IFOV.uiLaserEcState', 2), ('wc', 'GVL_IFOV.xLaserWcInvalid', 1),
    ('axis_enabled', 'GVL_IFOV.xAxisEnable', 1),
    ('axis_powered', 'GVL_IFOV.xNcPowered', 1),
    ('permission_motion', 'GVL_IFOV.xMotionPermit', 1),
    ('permission_request', 'GVL_IFOV.xLaserPermit', 1),
    ('permission_effective', 'GVL_IFOV.xEffectiveLaserPermit', 1),
    ('permission_hardware', 'GVL_IFOV.xLaserHardwarePermit', 1),
    ('permission_mapping', 'GVL_IFOV.xLaserInterlockLinked', 1),
    ('permission_timing', 'GVL_IFOV.xLaserTimingVerified', 1),
    ('permission_heartbeat', 'GVL_IFOV.xLaserHeartbeatProtectionVerified', 1),
    ('permission_commissioned', 'GVL_IFOV_HMI.xLaserDebugCommissioned', 1),
)
ARRAY_NAMES = ('Status', 'Ack', 'Frames', 'Seq', 'Flags', 'Duty', 'Segment', 'Ec', 'Master', 'Wc')
WRITABLE = {
    'MAIN.uiSignalCommand': 2, 'MAIN.uiSignalPointCount': 2, 'MAIN.uiSignalPower': 2,
    'MAIN.aSignalGate': MAX_POINTS * 2, 'MAIN.aSignalSegment': MAX_POINTS * 2,
    'MAIN.udiSignalHeartbeat': 4, 'MAIN.xSignalCancel': 1,
    'MAIN.udiSignalRequestId': 4,
}
ERRORS = {1: '请求参数无效', 2: '人工取消', 3: '通信、许可或轴状态变化',
          4: '客户端心跳超过 250 ms', 5: '运行超过 6 秒', 6: 'PLC 周期异常',
          7: '从站固件故障', 8: '运行中收到新请求',
          10: 'MO 未就绪', 11: '点射达到 5 秒时间上限', 12: '请求编号无效或过旧',
          13: '隔离请求会话或模式代次不匹配'}
SCOPE = 'Firmware PDO signal test only; not electrical, optical, or physical shutdown validation'


def _values(transport, fields):
    raw = transport._read_sum([(name, size) for _, name, size in fields])
    if len(raw) != len(fields) or any(len(v) != f[2] for f, v in zip(fields, raw)):
        raise RuntimeError('隔离信号测试接口长度不匹配')
    return {f[0]: int.from_bytes(v, 'little') for f, v in zip(fields, raw)}


def verify_profile(transport):
    try:
        profile = _values(transport, PROFILE_FIELDS)
    except Exception as exc:
        raise RuntimeError('未识别到隔离信号测试 v5 工程；不会写入正式 PLC') from exc
    if profile != dict(magic=PROFILE_MAGIC, version=PROFILE_VERSION, cycles=SAMPLE_CAPACITY):
        raise RuntimeError('隔离信号测试工程身份或版本不匹配；不会写入 PLC')
    return profile


def read_snapshot(transport):
    result = _values(transport, SNAPSHOT_FIELDS)
    status = transport.read_status()
    result.update(owner=status.udiOwnerSession, mode=status.uiMode,
                  run=result['state'] == 1,
                  done=result['state'] == 2, aborted=result['state'] in (3, 4))
    return result


def zero_output(snapshot):
    return (snapshot.get('state') != 1 and
            all(snapshot.get(k) == 0 for k in ('duty', 'flags', 'segment')))


def validate_snapshot(snapshot, *, idle=False):
    if snapshot['owner'] or snapshot['mode']:
        raise RuntimeError('正式控制会话必须已释放')
    if snapshot['axis_enabled'] or snapshot['axis_powered']:
        raise RuntimeError('隔离信号测试要求运动轴保持禁能')
    if any(v != 0 for k, v in snapshot.items() if k.startswith('permission_')):
        raise RuntimeError('正式许可必须保持关闭；信号测试不会修改许可')
    if snapshot['master'] != 0 or snapshot['op'] != 8 or snapshot['wc'] != 0:
        raise RuntimeError('隔离信号测试 EtherCAT 通信条件不满足')
    if not 0 <= snapshot['cycles'] <= SAMPLE_CAPACITY or snapshot['state'] not in range(5):
        raise RuntimeError('隔离信号测试状态或采样计数无效')
    if idle and not zero_output(snapshot):
        raise RuntimeError('开始信号测试前必须空闲且输出为零')


def validate_signal_job(job):
    """Return an independent validated copy; never truncate or resample."""
    if not isinstance(job, Job):
        raise TypeError('轨迹必须是经过校验的 IFOV Job')
    if not 2 <= len(job.points) <= MAX_POINTS:
        raise ValueError('隔离轨迹信号测试仅接受 2～1000 点，不会截断或重采样')
    return Job.unpack(job.pack())


def load_signal_job(path):
    """Read a local IFOV file, including header, CRC and 1 ms validation."""
    path = Path(path)
    if path.suffix.lower() != '.ifov':
        raise ValueError('请选择 .ifov 轨迹文件')
    # Bound the file before parsing; max valid file is 32 + 1000 * 48 bytes.
    with path.open('rb') as stream:
        raw = stream.read(32 + MAX_POINTS * 48 + 1)
    if len(raw) > 32 + MAX_POINTS * 48:
        raise ValueError('隔离轨迹文件超过 1000 点容量')
    return validate_signal_job(Job.unpack(raw))


def _validate_write(name, data):
    data = bytes(data)
    if name not in WRITABLE or len(data) != WRITABLE[name]:
        raise ValueError('只允许写入隔离信号测试的固定接口')
    value = int.from_bytes(data, 'little') if len(data) <= 4 else None
    if name == 'MAIN.xSignalCancel' and value not in (0, 1):
        raise ValueError('取消标志无效')
    if name == 'MAIN.uiSignalCommand' and value not in (1, 2):
        raise ValueError('信号命令仅允许点射或轨迹')
    if name == 'MAIN.uiSignalPointCount' and not (2 <= value <= MAX_POINTS or value == PULSE_POINTS):
        raise ValueError('信号点数超出范围')
    if name == 'MAIN.uiSignalPower':
        validate_power(value)
    if name == 'MAIN.udiSignalRequestId' and value == 0:
        raise ValueError('请求编号必须非零')
    if name == 'MAIN.aSignalGate' and any(v not in (0, 1) for v in struct.unpack('<1000H', data)):
        raise ValueError('轨迹 gate 必须为 0 或 1')
    return data


def validate_power(power_permille):
    if type(power_permille) is not int or not 2 <= power_permille <= 1000:
        raise ValueError('隔离信号功率必须是 2～1000‰ 的整数')
    return power_permille


class _TargetMutex:
    """Nonwaiting, machine-wide ownership for one local ADS runtime.

    The worker creates and releases the mutex on the same thread. An existing
    name is rejected even if its owner is currently between commands.
    """
    def __init__(self, netid, port):
        if os.name != 'nt':
            raise RuntimeError('隔离信号测试互斥仅支持 Windows；不会连接写入')
        parts = str(netid).strip().split('.')
        if len(parts) != 6 or any(not p.isdigit() or not 0 <= int(p) <= 255 for p in parts):
            raise ValueError('互斥目标 AMS Net ID 无效')
        port = int(port)
        if not 1 <= port <= 65535:
            raise ValueError('互斥目标 ADS 端口无效')
        # Keep the existing mutex namespace across protocol versions, so old
        # and new local clients cannot own the same runtime simultaneously.
        self.name = 'Global\\IFOV_IsolatedSignals_v2_'+'_'.join(str(int(p)) for p in parts)+f'_{port}'
        self._handle = None
        self._kernel = C.WinDLL('kernel32', use_last_error=True)
        self._kernel.CreateMutexW.argtypes = [C.c_void_p, C.c_int, C.c_wchar_p]
        self._kernel.CreateMutexW.restype = C.c_void_p
        self._kernel.ReleaseMutex.argtypes = [C.c_void_p]
        self._kernel.ReleaseMutex.restype = C.c_int
        self._kernel.CloseHandle.argtypes = [C.c_void_p]
        self._kernel.CloseHandle.restype = C.c_int
        C.set_last_error(0)
        handle = self._kernel.CreateMutexW(None, True, self.name)
        error = C.get_last_error()
        if not handle:
            raise RuntimeError(f'不能获取隔离测试独占锁（Windows {error}）；不会写入')
        if error == 183:  # ERROR_ALREADY_EXISTS: this call did not gain ownership.
            self._kernel.CloseHandle(handle)
            raise RuntimeError('该本机 ADS 目标已有隔离信号控制台连接；请先断开另一实例')
        self._handle = handle

    @property
    def acquired(self):
        return self._handle is not None

    def close(self):
        if self._handle is None:
            return
        handle, self._handle = self._handle, None
        released = self._kernel.ReleaseMutex(handle)
        release_error = C.get_last_error() if not released else 0
        closed = self._kernel.CloseHandle(handle)
        close_error = C.get_last_error() if not closed else 0
        if not released or not closed:
            raise RuntimeError(f'释放隔离测试独占锁失败（Windows {release_error}/{close_error}）')


class _SignalAdsTransport:
    """A separate restricted adapter; production AdsTransport is unchanged."""
    def __init__(self, netid='', port=851):
        from .ads import AdsTransport
        self._ads = AdsTransport(netid, port)
        self._mutex = None
        self._intent_commit_check = None

    def connect(self):
        try:
            status = self._ads.connect()
            if not self._ads.is_local:
                raise RuntimeError('隔离信号测试只允许连接本机 ADS Runtime；不支持远程目标')
            verify_profile(self)
            self._mutex = _TargetMutex(self._ads.resolved_net_id, self._ads.server_port)
            return status
        except Exception:
            try: self.close()
            except Exception: pass
            raise

    def close(self):
        try:
            return self._ads.close()
        finally:
            if self._mutex is not None:
                mutex, self._mutex = self._mutex, None
                mutex.close()

    def read(self, name, size): return self._ads.read(name, size)
    def _read_sum(self, fields): return self._ads._read_sum(fields)
    def read_status(self): return self._ads.read_status()

    def write_signal(self, name, data):
        data = _validate_write(name, data)
        if self._mutex is None or not self._mutex.acquired:
            raise RuntimeError('尚未取得本机隔离测试独占锁；不会写入')
        verify_profile(self)
        t = self._ads
        buffer = C.create_string_buffer(data, len(data))
        handle = t._handle(name)
        if name == 'MAIN.udiSignalRequestId':
            if self._intent_commit_check is None:
                raise RuntimeError('测试提交缺少本次操作期限')
            self._intent_commit_check()
        t.check(t.dll.AdsSyncWriteReqEx(t.local_port, C.byref(t.addr), 0xF005,
                handle, len(data), buffer), '隔离信号测试写入 '+name)


def analyze_samples(rows, gates, segments, power_permille=100):
    """Compare commanded PDOs; delayed firmware bits are not pin measurements."""
    power_permille = validate_power(power_permille)
    count = len(gates)
    expected = [(0x8000, 0, 0)] * 100 + [(0, 0, 0)] * 50 + [(0x200, 0, 0)] * 50
    expected += [(0x301, power_permille, s) if g else (0x200, 0, 0) for g, s in zip(gates, segments)]
    expected += [(0, 0, 0)] * 100
    complete = len(rows) == len(expected)
    deltas_ns = [b['time_ns']-a['time_ns'] for a, b in zip(rows, rows[1:])]
    mean_ns = sum(deltas_ns)/len(deltas_ns) if deltas_ns else None
    cycle_bounds = bool(deltas_ns) and all(500000 <= delta <= 1500000 for delta in deltas_ns)
    checks = {
        'capture_count': complete,
        'time_monotonic': len(rows) > 1 and all(b['time_ns'] > a['time_ns'] for a, b in zip(rows, rows[1:])),
        'scan_gap_bounded': cycle_bounds,
        'cycle_1ms': cycle_bounds and 950000 <= mean_ns <= 1050000,
        'communication_ok': bool(rows) and all(r['ec'] == 8 and r['master'] == 0 and r['wc'] == 0 for r in rows),
        'sequence_contiguous': len(rows) > 1 and all(((b['seq']-a['seq']) & 65535) == 1 for a, b in zip(rows, rows[1:])),
        'command_pattern': complete and all((r['flags'], r['duty'], r['segment']) == e for r, e in zip(rows, expected)),
        'selected_duty': complete and all(r['duty'] == e[1] for r, e in zip(rows, expected)),
        'ready_before_gate': complete and rows[199]['status'] & 0x31f == 7,
        'no_firmware_fault': complete and all(r['status'] & 0x300 == 0 for r in rows[150:]),
        'final_tail_zero': complete and all(r['flags'] == r['duty'] == r['segment'] == 0 for r in rows[-100:]),
        'final_feedback_off': complete and all(r['status'] & 0x31f == 3 for r in rows[-50:]),
        'ack_progress': complete and ((rows[-1]['ack'] - rows[150]['ack']) & 65535) > 0,
    }
    # Only require emission feedback for the stable interior of a long ON run.
    # A 1 ms gate can pass through before a separate input PDO reports it.
    windows = []
    start = None
    for i, gate in enumerate(list(gates) + [0]):
        if gate and start is None:
            start = i
        if not gate and start is not None:
            if i-start >= 20:
                windows.append((200+start+10, 200+i))
            start = None
    checks['stable_on_feedback'] = complete and all(
        all(row['status'] & 16 for row in rows[a:b]) for a, b in windows)
    return dict(checks=checks, all_protocol_checks_passed=all(checks.values()),
                actual_cycle_mean_us=mean_ns/1000 if mean_ns is not None else None,
                actual_cycle_min_us=min(deltas_ns)/1000 if deltas_ns else None,
                actual_cycle_max_us=max(deltas_ns)/1000 if deltas_ns else None,
                stable_feedback_windows=len(windows),
                short_gate_feedback_note='Short gate feedback is delayed; no per-point electrical assertion',
                requested_gate_points=sum(gates), reported_on_samples=sum(bool(r['status'] & 16) for r in rows),
                expected_count=300+count)


class _Cancelled(Exception):
    pass


class IsolatedSignalController:
    def __init__(self, transport_factory=None, run_timeout=7.0, poll_interval=.025,
                 profile_validator=None, snapshot_validator=None):
        if not 0 < run_timeout <= 7 or not 0 < poll_interval <= .075:
            raise ValueError('信号测试超时上限为 7 秒，轮询间隔上限为 75 ms')
        self._factory = transport_factory or _SignalAdsTransport
        self._verify_profile = profile_validator or verify_profile
        self._validate_snapshot = snapshot_validator or validate_snapshot
        self.run_timeout, self.poll_interval = run_timeout, poll_interval
        self.events = queue.Queue()
        self.connected = self.busy = False
        self.state = 'idle'
        self.last_snapshot = {}
        self.last_result = None
        self.thread = None
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._end = threading.Event()
        self._cancel = threading.Event()
        self._pending = None
        self._heartbeat = 0
        self._last_heartbeat = 0.0
        self._connection_generation = 0
        self._connection_loaded_at = None
        self._active_intent = None

    def _state(self, phase):
        self.state = phase
        self.events.put(('state', dict(phase=phase, snapshot=dict(self.last_snapshot))))

    def connect(self, netid='', port=851):
        with self._lock:
            if self.thread and self.thread.is_alive():
                raise RuntimeError('请先断开当前信号测试连接')
            self._end.clear(); self._cancel.clear(); self._wake.clear()
            self._pending = None
            self._connection_generation += 1
            self._connection_loaded_at = None
            self._active_intent = None
            self.last_snapshot, self.last_result = {}, None
            self.connected = self.busy = False
            self._state('connecting')
            self.thread = threading.Thread(target=self._run, args=(netid, int(port)),
                                           daemon=True, name='IFOV-Isolated-Signals')
            self.thread.start()

    def start_pulse(self, power_permille=100):
        power_permille = validate_power(power_permille)
        return self._start(dict(kind='pulse', gates=(1,)*PULSE_POINTS, segments=(1,)*PULSE_POINTS,
                                power_permille=power_permille, preview=None))

    def start_trajectory(self, job, power_permille=100):
        power_permille = validate_power(power_permille)
        job = validate_signal_job(job)
        return self._start(dict(kind='trajectory', gates=tuple(p.laser for p in job.points),
                                segments=tuple(p.segment for p in job.points), power_permille=power_permille,
                                preview=dict(job_id=job.job_id, cycle_us=job.cycle_us,
                                             xy=[(p.galvo_x, p.galvo_y) for p in job.points],
                                             axis=[p.axis_pos for p in job.points], motion_sent=False)))

    def _start(self, command):
        with self._lock:
            if not self.connected or self.busy or self.state not in ('ready', 'completed', 'cancelled', 'failed') or self._end.is_set():
                raise RuntimeError('当前不能启动新的隔离信号测试')
            self._cancel.clear()
            now = time.monotonic()
            self._pending = dict(command, intent=ActionIntent(now, now+SIGNAL_QUEUE_SECONDS,
                                                              self.intent_context()))
            self.busy = True
            self.last_result = None
            self._state('starting')
            self._wake.set()
            return True

    def intent_context(self):
        return (self._connection_generation, self._connection_loaded_at)

    def _check_commit(self):
        self._check_cancel()
        if self._active_intent is None:
            raise StaleActionError('测试提交缺少本次人工操作；旧请求已丢弃')
        self._active_intent.check(self.intent_context(), time.monotonic())

    def cancel(self):
        # Serialized with the commit: after return no new request is committed.
        with self._lock:
            self._cancel.set(); self._wake.set()

    def disconnect(self):
        with self._lock:
            self._end.set(); self._cancel.set(); self._wake.set()

    def _check_cancel(self):
        if self._cancel.is_set() or self._end.is_set():
            raise _Cancelled()

    def _write(self, t, name, data, *, cancelling=False):
        data = _validate_write(name, data)
        with self._lock:
            if not cancelling:
                self._check_cancel()
            self._verify_profile(t)
            if not cancelling:
                self._check_cancel()
            if name == 'MAIN.udiSignalRequestId':
                self._check_commit()
            t.write_signal(name, data)

    def _beat(self, t, *, force=False):
        if force or time.monotonic()-self._last_heartbeat >= .075:
            self._heartbeat = (self._heartbeat+1) & 0xffffffff
            self._write(t, 'MAIN.udiSignalHeartbeat', struct.pack('<I', self._heartbeat))
            self._last_heartbeat = time.monotonic()

    def _snapshot(self, t):
        self._verify_profile(t)
        self.last_snapshot = read_snapshot(t)
        self.events.put(('progress', dict(self.last_snapshot)))
        return self.last_snapshot

    def _cancel_and_confirm(self, t):
        self._write(t, 'MAIN.xSignalCancel', b'\x01', cancelling=True)
        deadline = time.monotonic() + .4
        while True:
            snapshot = self._snapshot(t)
            if zero_output(snapshot):
                return snapshot
            if time.monotonic() >= deadline:
                raise RuntimeError('取消已请求，但没有确认零输出；保持物理隔离')
            time.sleep(.01)

    def _capture(self, t, count):
        if not 0 <= count <= SAMPLE_CAPACITY:
            raise RuntimeError('采样计数超出容量')
        arrays = {}
        # PLC arrays are fixed-size ADS symbols; read full arrays and select only
        # the captured prefix. This is not truncating a requested trajectory.
        for name in ARRAY_NAMES:
            self._check_cancel()
            self._verify_profile(t)
            raw = t.read('MAIN.a'+name, SAMPLE_CAPACITY*2)
            arrays[name.lower()] = struct.unpack(f'<{SAMPLE_CAPACITY}H', raw)[:count]
        self._check_cancel()
        self._verify_profile(t)
        arrays['time_ns'] = struct.unpack(f'<{SAMPLE_CAPACITY}Q', t.read('MAIN.aTime', SAMPLE_CAPACITY*8))[:count]
        return [dict(cycle=i+1, **{key: values[i] for key, values in arrays.items()}) for i in range(count)]

    def _execute(self, t, command, profile):
        count = len(command['gates'])
        power_permille = command['power_permille']
        report = dict(time_local=datetime.now().astimezone().isoformat(), scope=SCOPE,
                      physical_shutdown_verified=False, actual_laser_emission_tested=False,
                      electrical_timing_verified=False, kind=command['kind'], points=count,
                      power_permille=power_permille, latched_power_permille=None,
                      request_id=None, profile=profile, before={},
                      preview=command['preview'], successful=False, final_zero_output=False,
                      all_protocol_checks_passed=False, checks={}, cancelled=False, error=None,
                      samples=[], count=0)
        fatal = False
        try:
            self._check_cancel()
            intent = command.get('intent')
            if not isinstance(intent, ActionIntent):
                raise StaleActionError('测试请求缺少创建时间或会话绑定；不会提交')
            started = time.monotonic()
            report.update(intent_created_at_monotonic=intent.created_at,
                          queue_wait_seconds=started-intent.created_at)
            self._active_intent = intent.prepare(self.intent_context(), started, SIGNAL_PREPARE_SECONDS)
            report['preparation_deadline_monotonic'] = self._active_intent.expires_at
            if isinstance(t, _SignalAdsTransport):
                t._intent_commit_check = self._check_commit
            before = self._snapshot(t)
            self._validate_snapshot(before, idle=True)
            if (self._connection_loaded_at is not None and
                    before['loaded_at_ns'] != self._connection_loaded_at):
                raise StaleActionError('PLC 已重新加载，旧信号操作已丢弃')
            self._check_commit()
            request_id = ((before['ordered_id']+1) & 0xffffffff) or 1
            report.update(request_id=request_id, before=dict(before))
            self._write(t, 'MAIN.xSignalCancel', b'\x00')
            self._write(t, 'MAIN.uiSignalCommand', struct.pack('<H', 1 if command['kind']=='pulse' else 2))
            self._write(t, 'MAIN.uiSignalPointCount', struct.pack('<H', count))
            self._write(t, 'MAIN.uiSignalPower', struct.pack('<H', power_permille))
            if command['kind'] == 'trajectory':
                for suffix, values in (('Gate', command['gates']), ('Segment', command['segments'])):
                    data = struct.pack('<1000H', *(tuple(values)+(0,)*(MAX_POINTS-count)))
                    self._write(t, 'MAIN.aSignal'+suffix, data)
            self._beat(t, force=True)
            current = self._snapshot(t)
            self._validate_snapshot(current, idle=True)
            if (current['request_id'], current['ordered_id']) != (before['request_id'], before['ordered_id']):
                raise RuntimeError('请求编号被其他客户端修改；不提交测试')
            # Commit last. Never retry this write, even if its outcome is unknown.
            self._write(t, 'MAIN.udiSignalRequestId', struct.pack('<I', request_id))
            report['committed_at_monotonic'] = time.monotonic()
            self._state('running')
            deadline = time.monotonic()+self.run_timeout
            while True:
                self._check_cancel()
                snapshot = self._snapshot(t)
                self._validate_snapshot(snapshot)
                if snapshot['request_id'] != request_id or snapshot['loaded_at_ns'] != before['loaded_at_ns']:
                    raise RuntimeError('运行中请求编号或临时工程实例改变；不会重放或排队')
                if snapshot['seen_id'] == request_id and snapshot['accepted_id'] == request_id:
                    report['latched_power_permille'] = snapshot['active_power']
                    report['checks']['latched_power'] = snapshot['active_power'] == power_permille
                    if not report['checks']['latched_power']:
                        raise RuntimeError('PLC 锁存功率与本次选择不一致；已请求取消')
                if (snapshot['seen_id'] == request_id and snapshot['state'] in (2, 3, 4) and
                        (snapshot['accepted_id'] != request_id or snapshot['completed_id'] != request_id)):
                    reason = ERRORS.get(snapshot['error'], '终态回执不属于本次请求')
                    raise RuntimeError('PLC 已消费但拒绝本次请求：'+reason)
                if snapshot['accepted_id'] == request_id and snapshot['completed_id'] == request_id and snapshot['state'] in (2, 3, 4):
                    if not zero_output(snapshot):
                        raise RuntimeError('PLC 已结束但输出未归零')
                    report['samples'] = self._capture(t, snapshot['cycles'])
                    after = self._snapshot(t)
                    self._validate_snapshot(after)
                    if (after['accepted_id'], after['completed_id'], after['request_id'], after['cycles'], after['state'], after['loaded_at_ns']) != (request_id, request_id, request_id, snapshot['cycles'], snapshot['state'], before['loaded_at_ns']):
                        raise RuntimeError('采样期间请求或状态改变，不能确认结果归属')
                    report.update(analyze_samples(report['samples'], command['gates'], command['segments'], power_permille))
                    report['latched_power_permille'] = after['active_power']
                    report['checks']['latched_power'] = after['active_power'] == snapshot['active_power'] == power_permille
                    report['all_protocol_checks_passed'] = all(report['checks'].values())
                    report['final_zero_output'] = zero_output(after)
                    report['successful'] = after['state'] == 2 and after['error'] == 0 and report['all_protocol_checks_passed'] and report['final_zero_output']
                    report['cancelled'] = after['state'] == 3
                    if after['state'] != 2:
                        report['error'] = ERRORS.get(after['error'], 'PLC 信号测试失败') + f" ({after['error']})"
                    elif not report['successful']:
                        report['error'] = '信号 PDO 回读检查未全部通过'
                    break
                if time.monotonic() >= deadline:
                    raise TimeoutError('信号测试未在客户端上限内完成；取消且不重试')
                self._beat(t)
                self._wake.wait(self.poll_interval); self._wake.clear()
        except _Cancelled:
            report['cancelled'] = True
            report['error'] = '人工取消或断开连接'
        except Exception as exc:
            report['error'] = str(exc)
        finally:
            if not report['successful'] and not report['final_zero_output']:
                try:
                    self._cancel_and_confirm(t)
                    report['final_zero_output'] = True
                except Exception as exc:
                    fatal = True
                    report['error'] = (report['error'] or '') + '；取消/零输出未确认：' + str(exc)
                    report['final_zero_output'] = False
            report['after'] = dict(self.last_snapshot)
            report['count'] = len(report['samples'])
            report['cycles'] = report['after'].get('cycles', 0)
            if report['cancelled'] or report['error']:
                report['successful'] = False
                report['all_protocol_checks_passed'] = False
            if not report['samples']:
                report['all_protocol_checks_passed'] = False
            self.last_result = report
            self.events.put(('result', report))
            if report['error'] and not report['cancelled']:
                self.events.put(('error', report['error']))
            with self._lock:
                self._active_intent = None
                if isinstance(t, _SignalAdsTransport):
                    t._intent_commit_check = None
                self.busy = False
                self._cancel.clear()
                self._state('error' if fatal else ('completed' if report['successful'] else 'cancelled' if report['cancelled'] else 'failed'))
        if fatal:
            raise RuntimeError(report['error'])

    def _run(self, netid, port):
        t = None
        terminal = 'disconnected'
        try:
            t = self._factory(netid, port)
            t.connect()
            profile = self._verify_profile(t)
            snapshot = self._snapshot(t)
            self._validate_snapshot(snapshot, idle=True)
            self._connection_loaded_at = snapshot['loaded_at_ns']
            self._heartbeat = snapshot['heartbeat']
            self._last_heartbeat = time.monotonic()
            self._check_cancel()
            with self._lock:
                self.connected = True
                self._state('ready')
            self.events.put(('connected', dict(profile=profile)))
            while not self._end.is_set():
                self._wake.clear()
                with self._lock:
                    command, self._pending = self._pending, None
                if command is not None:
                    self._execute(t, command, profile)
                elif self._cancel.is_set():
                    self._cancel.clear()
                    self._state('cancelled')
                if self._end.is_set():
                    break
                snapshot = self._snapshot(t)
                self._validate_snapshot(snapshot, idle=True)
                self._beat(t)
                self._wake.wait(self.poll_interval)
        except _Cancelled:
            pass
        except Exception as exc:
            terminal = 'error'
            self.events.put(('error', str(exc)))
        finally:
            if t is not None:
                try: t.close()
                except Exception: pass
            self.connected = self.busy = False
            self._pending = None
            self._state(terminal)
            self.events.put(('disconnected', None))
