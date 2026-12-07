"""One ADS worker and session for acknowledged real/isolated mode changes.

The PLC arbitrates modes and epochs. Mode changes never grant production
permissions or start a signal test. Legacy standalone clients remain separate.
"""
import ctypes as C
import queue
import struct
import time

from .ads import AdsError
from .protocol import RESULTS, validate_request
from .hold_to_fire import HoldToFire, StaleActionError
from .laser_diagnostics import read_checks, rejection_message
from .isolated_signals import (
    IsolatedSignalController, _TargetMutex, _values, _validate_write,
    PROFILE_MAGIC, SAMPLE_CAPACITY, zero_output,
)

MAGIC = 0x49464F56
VERSION = 1
SIGNAL_VERSION = 6
MODES = {'idle': 0, 'real': 1, 'isolated': 2}
MODE_ERRORS = {1:'会话或模式参数无效',2:'另一会话持有统一控制权',3:'正在切换模式',
               4:'请求编号重复或过旧',5:'未确认隔离声明',6:'统一心跳超过250ms',
               7:'停止状态未在2秒内确认，PLC保持空闲'}
PROFILE = (
    ('magic', 'MAIN.udiUnifiedMagic', 4), ('version', 'MAIN.uiUnifiedVersion', 2),
    ('signal_magic', 'MAIN.udiIsolatedBenchMagic', 4),
    ('signal_version', 'MAIN.uiIsolatedBenchVersion', 2),
    ('cycles', 'MAIN.uiIsolatedBenchCycles', 2),
)
MODE_FIELDS = (
    ('actual_mode', 'MAIN.uiUnifiedActualMode', 2),
    ('switching', 'MAIN.xUnifiedSwitching', 1),
    ('owner', 'MAIN.udiUnifiedOwnerSession', 4),
    ('ack_session', 'MAIN.udiUnifiedAckSession', 4), ('ack_id', 'MAIN.udiUnifiedAckId', 4),
    ('error', 'MAIN.uiUnifiedError', 2), ('epoch', 'MAIN.udiUnifiedEpoch', 4),
    ('last_ordered_id', 'MAIN.udiUnifiedLastOrderedId', 4),
    ('guard', 'MAIN.udiUnifiedRequestGuard', 4),
    ('confirmed', 'MAIN.xUnifiedIsolationConfirmed', 1),
    ('duty', 'GVL_IFOV.qLaserDuty', 2), ('flags', 'GVL_IFOV.qLaserFlags', 2),
    ('segment', 'GVL_IFOV.qLaserSegment', 2),
    ('axis_enabled', 'GVL_IFOV.xAxisEnable', 1), ('axis_powered', 'GVL_IFOV.xNcPowered', 1),
    ('loaded_at_ns', 'MAIN.ulLoadedAt', 8),
)
WRITABLE = {
    'MAIN.udiUnifiedRequestGuard': 4, 'MAIN.udiUnifiedRequestSession': 4,
    'MAIN.udiUnifiedHeartbeatSession': 4, 'MAIN.udiUnifiedHeartbeat': 4,
    'MAIN.udiUnifiedRequestId': 4, 'MAIN.uiUnifiedRequestedMode': 2,
    'MAIN.xUnifiedRequestIsolationConfirmed': 1,
    'MAIN.udiSignalSession': 4, 'MAIN.udiSignalEpoch': 4,
    'MAIN.udiProductionRequestEpoch': 4, 'MAIN.udiProductionRequestSession': 4,
    'MAIN.udiProductionRequestId': 4,
}


class _ModeCancelled(RuntimeError):
    pass


def verify_unified_profile(transport):
    profile = _values(transport, PROFILE)
    expected = dict(magic=MAGIC, version=VERSION, signal_magic=PROFILE_MAGIC,
                    signal_version=SIGNAL_VERSION, cycles=SAMPLE_CAPACITY)
    if profile != expected:
        raise RuntimeError('统一 PLC 工程身份或协议版本不匹配，停止写入')
    return profile


def try_unified_profile(transport):
    try:
        transport.read('MAIN.udiUnifiedMagic', 4)
    except AdsError as error:
        if error.code == 1808:
            return None
        raise
    return verify_unified_profile(transport)


def validate_signal_snapshot(snapshot, *, idle=False):
    # Commissioning metadata and real hardware feedback are read-only. They
    # need not be FALSE in the unified project; only action paths must be off.
    if snapshot['owner'] or snapshot['mode']:
        raise RuntimeError('生产控制会话尚未释放')
    if snapshot['axis_enabled'] or snapshot['axis_powered']:
        raise RuntimeError('隔离测试要求运动轴保持禁能')
    if any(snapshot[key] for key in ('permission_motion', 'permission_request', 'permission_effective')):
        raise RuntimeError('生产动作通路尚未关闭')
    if snapshot['master'] != 0 or snapshot['op'] != 8 or snapshot['wc'] != 0:
        raise RuntimeError('隔离信号测试 EtherCAT 通信条件不满足')
    if snapshot['state'] not in range(5) or not 0 <= snapshot['cycles'] <= SAMPLE_CAPACITY:
        raise RuntimeError('隔离信号状态或采样计数无效')
    if idle and not zero_output(snapshot):
        raise RuntimeError('隔离测试必须空闲且输出为零')


class SignalFacade(IsolatedSignalController):
    """UI-compatible signal API; transport and worker belong to Controller."""
    def __init__(self, owner):
        super().__init__(profile_validator=lambda t: t.verify_signal(),
                         snapshot_validator=validate_signal_snapshot)
        self.owner = owner
        self._lock = owner.hold_lock
        self._end = owner.end
        self._wake = owner.wake

    def reset_connection(self):
        self.connected = self.busy = False
        self._pending = None
        self._cancel.clear()
        self.last_snapshot = {}
        self.last_result = None
        self.state = 'idle'
        while not self.events.empty():
            self.events.get_nowait()

    def connect(self, *args, **kwargs):
        raise RuntimeError('隔离测试复用主控制台连接；请通过统一模式选择进入')

    def disconnect(self):
        self.cancel()
        if self.owner.connected and self.owner.unified:
            return self.owner.request_runtime_mode('idle')

    def _start(self, command):
        with self._lock:
            if self.owner.runtime_mode != 'isolated' or self.owner.mode_switching:
                raise RuntimeError('PLC 尚未确认隔离模式；不能启动信号测试')
            return super()._start(command)

    def intent_context(self):
        return self.owner.intent_context()

    def enter(self, transport):
        self.thread = self.owner.thread
        self._cancel.clear()
        self._pending = None
        self.last_result = None
        snapshot = self._snapshot(transport)
        validate_signal_snapshot(snapshot, idle=True)
        self._heartbeat = snapshot['heartbeat']
        self._last_heartbeat = time.monotonic()
        if self.owner.end.is_set():
            raise _ModeCancelled('断开请求已取消进入隔离模式')
        self.connected = True
        self._state('ready')
        self.events.put(('connected', dict(profile=dict(magic=PROFILE_MAGIC,
                        version=SIGNAL_VERSION, cycles=SAMPLE_CAPACITY))))

    def leave(self):
        was_active = self.connected or self.busy
        self.connected = self.busy = False
        self._pending = None
        self._cancel.clear()
        self._state('disconnected')
        if was_active:
            self.events.put(('disconnected', None))


class _SignalTransport:
    def __init__(self, runtime):
        self.runtime = runtime

    def verify_signal(self):
        self.runtime.heartbeat()
        self.runtime.require_mode('isolated')
        return dict(magic=PROFILE_MAGIC, version=SIGNAL_VERSION, cycles=SAMPLE_CAPACITY)

    def _read_sum(self, fields):
        self.runtime.heartbeat()
        return self.runtime.transport._read_sum(fields)

    def read(self, name, size):
        self.runtime.heartbeat()
        result = self.runtime.transport.read(name, size)
        self.runtime.heartbeat()
        return result

    def read_status(self):
        self.runtime.heartbeat()
        return self.runtime.publish_status(self.runtime.transport.read_status())

    def write_signal(self, name, data):
        data = _validate_write(name, data)
        self.verify_signal()
        if name in ('MAIN.udiSignalHeartbeat', 'MAIN.udiSignalRequestId'):
            self.runtime.write_aux('MAIN.udiSignalSession', self.runtime.session, 4)
            self.runtime.write_aux('MAIN.udiSignalEpoch', self.runtime.epoch, 4)
        self.runtime.write_signal_field(name, data)


class UnifiedRuntime:
    def __init__(self, controller, transport, profile):
        self.c, self.transport, self.profile = controller, transport, profile
        self.session = controller.request.udiSession
        self.mode = 'idle'
        self.epoch = None
        self.loaded_at = None
        self.lease = False
        self._heartbeat = 0
        self._last_heartbeat = 0.0
        self._mutex = None
        self._guard = 0
        self.pending = None
        self.pending_at = 0.0
        self.automatic = False
        self.scan = None
        self.scan_at = time.monotonic()
        self.diagnostic_at = 0.0
        self.laser_checks = None
        self.signal_transport = _SignalTransport(self)
        self._writing_request = None
        self._mode_intent = None

    def _check_native_commit(self, name, data):
        if name == 'GVL_IFOV_HMI.udiRequestGuard' and int.from_bytes(data,'little') % 2 == 0:
            if self._writing_request is None:
                raise RuntimeError('生产提交缺少本次操作上下文')
            self.c.check_production_commit(self._writing_request,automatic=self.automatic)
        elif name == 'MAIN.udiUnifiedRequestGuard' and int.from_bytes(data,'little') % 2 == 0:
            if self._mode_intent is not None:
                self._mode_intent.check(self.c.intent_context(),time.monotonic())
        elif name == 'MAIN.udiSignalRequestId':
            self.c.signals._check_commit()

    def _write_native(self, name, data):
        verify_unified_profile(self.transport)
        if self._mutex is None:
            raise RuntimeError('未持有统一目标独占锁')
        t = self.transport
        if hasattr(t, 'write_unified'):  # Injected test transport, never native ADS.
            self._check_native_commit(name,data)
            t.write_unified(name, bytes(data))
            return
        buffer = C.create_string_buffer(data, len(data))
        handle = t._handle(name)
        self._check_native_commit(name,data)
        t.check(t.dll.AdsSyncWriteReqEx(t.local_port, C.byref(t.addr), 0xF005,
                handle, len(data), buffer), '统一运行接口 '+name)

    def write_aux(self, name, value, size):
        if WRITABLE.get(name) != size:
            raise ValueError('不能写入未定义的统一接口')
        self._write_native(name, int(value).to_bytes(size, 'little'))

    def write_signal_field(self, name, data):
        _validate_write(name, data)
        self._write_native(name, data)

    def heartbeat(self, *, force=False):
        if not self.lease:
            return
        if force or time.monotonic()-self._last_heartbeat >= .05:
            self._heartbeat = (self._heartbeat+1) & 0xffffffff
            self.write_aux('MAIN.udiUnifiedHeartbeatSession', self.session, 4)
            self.write_aux('MAIN.udiUnifiedHeartbeat', self._heartbeat, 4)
            self._last_heartbeat = time.monotonic()

    def read_mode(self):
        verify_unified_profile(self.transport)
        snapshot = _values(self.transport, MODE_FIELDS)
        if snapshot['actual_mode'] not in MODES.values():
            raise RuntimeError('统一 PLC 模式值无效')
        if self.loaded_at is not None and snapshot['loaded_at_ns'] != self.loaded_at:
            raise RuntimeError('统一 PLC 工程已重新加载；本次连接不再发送命令')
        return snapshot

    def require_mode(self, expected):
        snapshot = self.read_mode()
        if (snapshot['actual_mode'] != MODES[expected] or snapshot['switching'] or
                snapshot['owner'] != self.session or snapshot['epoch'] != self.epoch):
            raise RuntimeError('PLC 模式、会话或切换代次已变化；停止本次命令')
        if expected == 'isolated' and not snapshot['confirmed']:
            raise RuntimeError('PLC 未锁存本次隔离声明')
        return snapshot

    def publish_status(self, status):
        self.c.status = status
        self.c.status_received_at = time.monotonic()
        self.c.events.put(('status', status))
        return status

    def _mode_event(self, *, requested=None, error=None, confirmed=True):
        self.c.events.put(('runtime_mode', dict(mode=self.c.runtime_mode,
            switching=self.c.mode_switching, requested=requested, error=error,
            unified=True, confirmed=confirmed)))

    @staticmethod
    def stopped(snapshot, status):
        return (all(snapshot[key] == 0 for key in ('duty','flags','segment','axis_enabled','axis_powered'))
                and status.udiOwnerSession == 0 and status.uiMode == 0
                and not status.has(6) and not status.has(13) and abs(status.lrAxisVel) <= .01)

    def write_production(self, request, *, quiescing=False):
        validate_request(request)
        self.heartbeat()
        self.require_mode('real')
        if request.udiSession != self.session:
            raise RuntimeError('生产请求会话与统一会话不一致')
        self.c.check_production_commit(request,automatic=self.automatic)
        self._writing_request = request
        try:
            self._guard = (self._guard+2) & 0xfffffffe or 2
            # Epoch/session/id travel inside the same existing HMI seqlock.
            self._write_native('GVL_IFOV_HMI.udiRequestGuard', struct.pack('<I', self._guard-1))
            self._write_native('GVL_IFOV_HMI.stRequest', bytes(request))
            self.write_aux('MAIN.udiProductionRequestEpoch', self.epoch, 4)
            self.write_aux('MAIN.udiProductionRequestSession', self.session, 4)
            self.write_aux('MAIN.udiProductionRequestId', request.udiCommandId, 4)
            with self.c.hold_lock:
                if not quiescing and (self.c.mode_switching or self.c.end.is_set()):
                    return False  # Leave the seqlock odd; PLC must ignore this frame.
                if request.uiFlags & 1 and not self.c.laser_hold.firing:
                    request.uiFlags &= ~1
                    self._write_native('GVL_IFOV_HMI.stRequest', bytes(request))
                self._write_native('GVL_IFOV_HMI.udiRequestGuard', struct.pack('<I', self._guard))
                if request.uiFlags & 1:self.c.laser_hold.mark_gate_committed()
            return True
        finally:
            self._writing_request = None

    def quiesce(self):
        c, r = self.c, self.c.request
        self.pending = None
        c.command_pending = False
        with c.hold_lock:
            c.laser_hold.release()
            while not c.commands.empty():
                c.commands.get_nowait()
        snapshot = self.read_mode()
        status = self.publish_status(self.transport.read_status())
        if self.stopped(snapshot, status):
            return
        if self.mode == 'isolated':
            c.signals._cancel_and_confirm(self.signal_transport)
            return
        if self.mode != 'real' or status.udiOwnerSession not in (0, self.session):
            raise RuntimeError('不能替其他会话停止或释放生产控制')
        r.uiFlags=0; r.uiCommand=3
        r.udiCommandId=(r.udiCommandId+1)&0xffffffff or 1
        stop_id = r.udiCommandId
        deadline = time.monotonic()+2
        while True:
            r.udiHeartbeat=(r.udiHeartbeat+1)&0xffffffff
            self.write_production(r,quiescing=True)
            status = self.publish_status(self.transport.read_status())
            snapshot = self.read_mode()
            if (status.udiAckSession == self.session and status.udiAckCommand == stop_id):
                if status.uiResult:
                    raise RuntimeError('PLC 拒绝切换前停止请求')
                if self.stopped(snapshot, status):
                    r.uiCommand = 0
                    return
            if time.monotonic() >= deadline:
                raise TimeoutError('切换前停止、零输出或控制权释放未确认')
            time.sleep(.02)

    def switch(self, target, isolation_confirmed=False, intent=None, *, shutdown=False):
        c = self.c
        self._mode_intent = None if shutdown else intent
        if self._mode_intent is not None:
            self._mode_intent.check(c.intent_context(),time.monotonic())
        # A shutdown may supersede an in-flight transition with safe mode 0.
        # The PLC keeps stopping and only acknowledges once its checks pass.
        snapshot = self.read_mode() if shutdown else None
        supersede = (shutdown and snapshot['owner'] == self.session and
                     (snapshot['switching'] or snapshot['actual_mode'] != MODES[self.mode]
                      or snapshot['epoch'] != self.epoch))
        if not supersede:
            self.quiesce()
        if not shutdown and c.end.is_set():
            raise _ModeCancelled('断开请求已取消尚未提交的模式切换')
        before = self.read_mode()
        request_id = ((before['last_ordered_id']+1)&0xffffffff) or 1
        guard = ((before['guard']+2)&0xfffffffe) or 2
        self.lease = True
        self.write_aux('MAIN.udiUnifiedRequestGuard', guard-1, 4)
        self.write_aux('MAIN.udiUnifiedRequestSession', self.session, 4)
        self.write_aux('MAIN.udiUnifiedRequestId', request_id, 4)
        self.write_aux('MAIN.uiUnifiedRequestedMode', MODES[target], 2)
        self.write_aux('MAIN.xUnifiedRequestIsolationConfirmed', bool(isolation_confirmed), 1)
        with c.hold_lock:
            if not shutdown and c.end.is_set():
                raise _ModeCancelled('断开请求已取消尚未提交的模式切换')
            self.write_aux('MAIN.udiUnifiedRequestGuard', guard, 4)
        self.heartbeat(force=True)
        deadline = time.monotonic()+2.5
        while True:
            self.heartbeat()
            snapshot = self.read_mode()
            self.publish_status(self.transport.read_status())
            if not shutdown and c.end.is_set():
                raise _ModeCancelled('断开请求已取消模式切换；转为空闲')
            if snapshot['ack_session'] == self.session and snapshot['ack_id'] == request_id:
                if snapshot['error']:
                    reason=MODE_ERRORS.get(snapshot['error'],'未知模式错误')
                    raise RuntimeError(f"PLC 拒绝模式切换：{reason} ({snapshot['error']})")
                expected_owner = 0 if target == 'idle' else self.session
                if snapshot['actual_mode'] != MODES[target] or snapshot['switching'] or snapshot['owner'] != expected_owner:
                    raise RuntimeError('PLC 模式回执与实际状态不一致')
                if target == 'isolated' and not snapshot['confirmed']:
                    raise RuntimeError('PLC 未确认隔离声明')
                if not self.stopped(snapshot, c.status):
                    raise RuntimeError('模式切换回执后输出或生产会话未清零')
                break
            if time.monotonic() >= deadline:
                raise TimeoutError('PLC 模式切换回执超时；不会重试')
            time.sleep(.02)
        if not shutdown and c.end.is_set():
            raise _ModeCancelled('断开请求已取消进入目标模式')
        c.signals.leave()
        self.mode = c.runtime_mode = target
        self.epoch = snapshot['epoch']
        self.lease = target != 'idle'
        c.laser_hold = HoldToFire()
        c.stop_now.clear()
        c.request.uiFlags = 0
        c.request.uiCommand = 0
        c.request.uiMode = 0
        c._command_intent = None
        self._mode_intent = None
        self.scan = None
        self.scan_at = time.monotonic()
        if target == 'isolated' and not shutdown:
            c.signals.enter(self.signal_transport)
        c.mode_switching = False
        self._mode_event(requested=target)

    def real_tick(self):
        from .controller import apply_values
        c, r = self.c, self.c.request
        self.require_mode('real')
        now = time.monotonic()
        with c.hold_lock:
            flow = c.laser_hold
            flow.advance(c.status, self.session, now)
            action = None
            if c.stop_now.is_set() or flow.stop_requested:
                code=flow.stop_code(c.status,self.session,c.stop_now.is_set())
                c.stop_now.clear(); self.pending=None
                while not c.commands.empty():c.commands.get_nowait()
                r.uiFlags=0; action=(code,r.uiMode,{})
                self.automatic=flow.phase=='stopping'; flow.stop_sent(code)
            elif self.pending is None:
                action=flow.next_command(c.status,self.session,now)
                self.automatic=action is not None
                if action is None and not flow.busy:
                    try:
                        cmd,mode,values,intent=c.commands.get_nowait()
                        intent.check(c.intent_context(),time.monotonic())
                        c._command_intent=intent
                        action=(cmd,mode,values)
                    except queue.Empty:pass
            if action is not None:
                cmd,mode,values=action
                if self.automatic or cmd in (2,3,11,22,32,51,53):c._command_intent=None
                r.uiMode=mode; apply_values(r,values); r.uiCommand=cmd
                r.udiCommandId=(r.udiCommandId+1)&0xffffffff or 1
                self.pending=(r.udiCommandId,cmd);self.pending_at=now
            c.command_pending=self.pending is not None
            r.uiFlags=(r.uiFlags&~1)|(1 if flow.firing else 0)
            for message in flow.messages:c.events.put(('laser_hold',message))
            flow.messages.clear()
        r.udiHeartbeat=(r.udiHeartbeat+1)&0xffffffff
        try:
            if not self.write_production(r):
                return
        except StaleActionError as error:
            self.pending=None
            c.discard_expired_write(error)
            return
        status=self.publish_status(self.transport.read_status())
        if status.has(1) and status.udiOwnerSession != self.session:
            raise RuntimeError('其他会话取得了生产控制权')
        command_acknowledged = (self.pending is not None and status.udiAckSession == self.session
                                and status.udiAckCommand == self.pending[0])
        if now >= self.diagnostic_at or (command_acknowledged and status.uiResult == 300):
            self.heartbeat()
            try:
                self.laser_checks=read_checks(self.transport, status.udiCapabilities)
                c.events.put(('laser_checks',dict(values=self.laser_checks,error=None)))
            except Exception as error:
                self.laser_checks=None
                c.events.put(('laser_checks',dict(values=None,error=str(error))))
            self.diagnostic_at=now+.5
            self.heartbeat()
            if status.uiMode in (10,40):
                try:c.reference=self.transport.axis_reference()
                except Exception:c.reference=None
                self.heartbeat()
        if command_acknowledged:
            command=self.pending[1]
            message=RESULTS.get(status.uiResult,'PLC 返回错误 '+str(status.uiResult))
            if status.uiResult==300:message=rejection_message(self.laser_checks)
            acknowledgement=dict(command=command,id=self.pending[0],result=status.uiResult,message=message)
            if command==40:acknowledgement['job']=(r.sJobFile.decode('ascii'),r.udiSession)
            c.events.put(('ack',acknowledgement))
            with c.hold_lock:
                if self.automatic:flow.acknowledge(command,status.uiResult,message)
                self.pending=None;r.uiCommand=0;c.command_pending=False;c._command_intent=None
            if status.uiResult and command==3:raise RuntimeError('PLC 拒绝停止请求')
        if self.pending and now-self.pending_at>2:
            raise TimeoutError('生产命令回执超时；不会重放')
        if self.scan!=status.udiScan:self.scan=status.udiScan;self.scan_at=now
        elif now-self.scan_at>.5:raise RuntimeError('PLC 扫描计数停止更新')

    def run(self, initial):
        c = self.c
        try:
            if not self.transport.is_local:
                raise RuntimeError('统一控制只支持本机 ADS Runtime')
            self._mutex = _TargetMutex(self.transport.resolved_net_id, self.transport.server_port)
            snapshot = self.read_mode()
            self.loaded_at = snapshot['loaded_at_ns']
            self.publish_status(initial)
            if snapshot['actual_mode'] or snapshot['owner'] or snapshot['switching'] or not self.stopped(snapshot, initial):
                raise RuntimeError('统一工程不是已释放的空闲零输出状态；本次连接不写入')
            self.epoch = snapshot['epoch']
            c.unified=True;c.runtime_mode='idle';c.mode_switching=False
            c.target=f'{self.transport.resolved_net_id}:{self.transport.server_port}'
            c.target_is_local=True;c.connected=True
            c.signals.thread=c.thread
            c.events.put(('connected','ads'))
            self._mode_event()
            diagnostic_refresh_at=0.
            while not c.end.is_set():
                c.wake.clear()
                with c.hold_lock:
                    requested,c._mode_request=c._mode_request,None
                if requested is not None:
                    self.switch(*requested)
                elif self.mode=='real':
                    self.real_tick()
                elif self.mode=='isolated':
                    with c.hold_lock:
                        command,c.signals._pending=c.signals._pending,None
                    if command is not None:
                        c.signals._execute(self.signal_transport,command,
                            dict(magic=PROFILE_MAGIC,version=SIGNAL_VERSION,cycles=SAMPLE_CAPACITY))
                    elif c.signals._cancel.is_set():
                        c.signals._cancel_and_confirm(self.signal_transport)
                        c.signals._cancel.clear();c.signals._state('cancelled')
                    if not c.end.is_set() and not c.mode_switching:
                        snapshot=c.signals._snapshot(self.signal_transport)
                        validate_signal_snapshot(snapshot,idle=True)
                        c.signals._beat(self.signal_transport)
                        now=time.monotonic()
                        if now>=diagnostic_refresh_at:
                            self.publish_status(self.transport.read_status())
                            diagnostic_refresh_at=now+.5
                else:
                    snapshot=self.read_mode()
                    status=self.publish_status(self.transport.read_status())
                    if snapshot['owner'] or snapshot['actual_mode'] or not self.stopped(snapshot,status):
                        raise RuntimeError('空闲模式状态被其他控制源改变')
                self.heartbeat()
                c.wake.wait(.02)
        except _ModeCancelled:
            pass
        except Exception as error:
            c.events.put(('error',str(error)))
            c.mode_switching=False
            self._mode_event(error=str(error),confirmed=False)
        finally:
            if self.lease:
                try:self.switch('idle',shutdown=True)
                except Exception as error:c.events.put(('error','退出时未确认空闲零输出：'+str(error)))
            c.signals.leave()
            c.connected=False;c.mode_switching=False
            try:self.transport.close()
            finally:
                if self._mutex is not None:
                    self._mutex.close();self._mutex=None
