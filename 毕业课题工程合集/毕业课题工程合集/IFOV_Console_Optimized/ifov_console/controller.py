"""One worker serializes ADS access. Commands are acknowledged once, never replayed."""
import queue
import threading
import time
from .protocol import HAS_INDEPENDENT_AXIS_POWER,GALVO_CODE_TEST,HAS_GALVO_CODE_TEST,Request,COMMANDS,RESULTS,validate_request,set_path
from .laser_diagnostics import read_checks,rejection_message
from .hold_to_fire import HoldToFire, ActionIntent, StaleActionError

ACTION_QUEUE_SECONDS = HoldToFire.PREPARE_SECONDS
STOP_COMMANDS = frozenset({2, 3, 11, 22, 32, 51, 53})


class DedicatedProfileError(RuntimeError):
    pass


def verify_production_profile(transport):
    """Read-only exclusion of the temporary bench, immediately before a write.

    Only ADS symbol-not-found (1808) means the bench marker is absent. A zero
    marker, other read failure or newly loaded test profile must fail closed.
    The temporary PLC also rejects the normal mailbox inside its own cycle.
    """
    from .ads import AdsError
    try:
        transport.read('MAIN.udiIsolatedBenchMagic',4)
    except AdsError as error:
        if error.code != 1808:
            raise
    else:
        raise DedicatedProfileError('当前为专用隔离测试工程；请使用隔离测试模式，或恢复正式 PLC 工程。')


def apply_values(request,values):
    allowed={'lrPosition','lrVelocity','lrStep','lrGalvoX','lrGalvoY','uiPower','uiFlags','sJobFile'}
    for key,value in values.items():
        if key not in allowed:raise ValueError('不能修改 '+key)
        if key=='sJobFile':set_path(request,value)
        elif key in ('uiPower','uiFlags'):
            value=int(value)
            if not 0<=value<=(1000 if key=='uiPower' else 7):raise ValueError('功率或标志超出允许范围')
            setattr(request,key,value)
        else:setattr(request,key,float(value))
    validate_request(request)


class Controller:
    def __init__(self):
        self.events=queue.Queue();self.commands=queue.Queue(maxsize=16);self.thread=None
        self.end=threading.Event();self.stop_now=threading.Event();self.wake=threading.Event()
        self.hold_lock=threading.RLock();self.laser_hold=HoldToFire();self.command_pending=False
        self.status=None;self.request=None;self.connected=False;self.kind='demo'
        self.status_received_at=0.;self.target=None;self.reference=None;self.target_is_local=False
        self.unified=False;self.runtime_mode='idle';self.mode_switching=False;self._mode_request=None
        self._unified_runtime=None
        self._command_intent=None
        from .unified_runtime import SignalFacade
        self.signals=SignalFacade(self)

    def connect(self,kind='demo',netid='',port=851):
        if self.thread and self.thread.is_alive():raise RuntimeError('请先断开当前连接')
        self.kind=kind;self.end.clear();self.stop_now.clear();self.wake.clear();self.status=None;self.request=Request.new()
        self.laser_hold=HoldToFire();self.command_pending=False
        self.status_received_at=0.;self.target=None;self.reference=None;self.target_is_local=False
        self.unified=False;self.runtime_mode='idle';self.mode_switching=False;self._mode_request=None
        self._command_intent=None
        self.signals.reset_connection()
        while not self.commands.empty():self.commands.get_nowait()
        self.thread=threading.Thread(target=self._run,args=(kind,netid,int(port)),daemon=True,name='IFOV-ADS')
        self.thread.start()

    def submit(self,command,mode,**values):
        if not self.connected:raise RuntimeError('请先连接')
        if self.unified and (self.runtime_mode!='real' or self.mode_switching):
            raise RuntimeError('请等待 PLC 确认真实模式后再发送生产命令')
        if command not in COMMANDS:raise ValueError('未知命令')
        if 50 <= command <= 53 and (mode != 30 or self.status is None or
                not self.status.udiCapabilities & HAS_INDEPENDENT_AXIS_POWER):
            raise RuntimeError('此会话或 PLC 不支持独立轴使能')
        if command == GALVO_CODE_TEST:
            if self.status is None or not self.status.udiCapabilities & HAS_GALVO_CODE_TEST:
                raise RuntimeError('当前 PLC 未提供振镜原码测试入口')
            if values:
                raise ValueError('原码测试使用 PLC 固定的 100 步轨迹，无需传入目标参数')
            if self.status.galvo_code_running:
                raise RuntimeError('已有一轮振镜原码测试在运行')
        test=self.request.copy();test.uiMode=mode;test.uiCommand=command;apply_values(test,values)
        if command==3:self.stop_all();return
        with self.hold_lock:
            if self.unified and (self.runtime_mode!='real' or self.mode_switching):
                raise RuntimeError('模式切换期间不接受生产命令')
            if command == GALVO_CODE_TEST and (self.command_pending or not self.commands.empty()):
                raise RuntimeError('请等待上一条控制命令完成')
            if self.laser_hold.busy or self.laser_hold.pressed:
                raise RuntimeError('请先松开出光按钮并等待关光，再操作其他命令')
            now=time.monotonic()
            intent=ActionIntent(now,None if command in STOP_COMMANDS else now+ACTION_QUEUE_SECONDS,
                                self.intent_context())
            self.commands.put_nowait((command,mode,values,intent))
        self.wake.set()

    def begin_laser_hold(self,power):
        if not self.connected:raise RuntimeError('请先连接')
        if self.unified and (self.runtime_mode!='real' or self.mode_switching):
            raise RuntimeError('当前尚未确认真实模式，不能准备或请求出光')
        with self.hold_lock:
            if self.unified and (self.runtime_mode!='real' or self.mode_switching):
                raise RuntimeError('模式切换期间不能开始出光按压')
            if self.laser_hold.pressed:return
            if self.command_pending or not self.commands.empty() or self.stop_now.is_set():
                raise RuntimeError('请等待上一条命令完成后再按下')
            self.laser_hold.press(int(power),self.status,self.request.udiSession,time.monotonic(),
                                  context=self.intent_context())
        self.wake.set()

    def release_laser_hold(self):
        with self.hold_lock:self.laser_hold.release()
        self.wake.set()

    def laser_hold_state(self):
        with self.hold_lock:return self.laser_hold.phase,self.laser_hold.pressed

    def stop_all(self):
        if self.unified and self.runtime_mode!='real':
            self.signals.cancel();return
        with self.hold_lock:
            self.laser_hold.cancel('已请求停止并取消本次按压。');self.stop_now.set()
        self.wake.set()

    def disconnect(self):
        self.release_laser_hold();self.signals.cancel();self.end.set();self.wake.set()

    def intent_context(self):
        runtime=self._unified_runtime
        return (self.request.udiSession if self.request else None, self.kind, self.runtime_mode,
                runtime.epoch if runtime else None, runtime.loaded_at if runtime else None)

    def check_production_commit(self, request, *, automatic=False):
        if request.uiCommand in STOP_COMMANDS:
            return  # Stop/release/disable must remain available after expiry.
        now=time.monotonic()
        if request.uiCommand and self._command_intent is not None:
            self._command_intent.check(self.intent_context(),now)
        if automatic and request.uiCommand or request.uiFlags & 1:
            self.laser_hold.check_commit(self.intent_context(),now)

    def discard_expired_write(self, error):
        """Drop an unsealed frame, then obtain a normal stop acknowledgement."""
        with self.hold_lock:
            self.request.uiFlags=0;self.request.uiCommand=0
            self._command_intent=None;self.command_pending=False
            while not self.commands.empty():self.commands.get_nowait()
            self.laser_hold.cancel(str(error))
            self.stop_now.set()
            self.events.put(('laser_hold','旧请求已丢弃；正在确认停止。'+str(error)))
            self.wake.set()

    def request_runtime_mode(self,mode,*,isolation_confirmed=False):
        if mode not in ('idle','real','isolated'):raise ValueError('未知统一运行模式')
        if self.connected and self.kind=='demo' and mode=='real':
            self.events.put(('runtime_mode',dict(mode='real',switching=False,requested='real',
                            error=None,unified=False,confirmed=True)))
            return True
        if not self.connected or not self.unified:raise RuntimeError('请先连接统一 PLC 工程')
        if mode=='isolated' and isolation_confirmed is not True:
            raise RuntimeError('进入隔离测试前请确认激光器断电、DB25 断开且轴禁能')
        with self.hold_lock:
            if self.mode_switching or self._mode_request is not None:
                raise RuntimeError('正在等待 PLC 模式切换回执；不会排队')
            if mode==self.runtime_mode:return True
            self.mode_switching=True
            now=time.monotonic()
            intent=ActionIntent(now,None if mode=='idle' else now+ACTION_QUEUE_SECONDS,
                                self.intent_context())
            self._mode_request=(mode,bool(isolation_confirmed),intent)
            self.laser_hold.cancel('正在切换模式，取消本次按压并关光。')
            self.laser_hold.release()
            while not self.commands.empty():self.commands.get_nowait()
            self.signals.cancel()
            self.events.put(('runtime_mode',dict(mode=self.runtime_mode,switching=True,
                            requested=mode,error=None,unified=True,confirmed=False)))
            self.wake.set()
        return True

    def _run(self,kind,netid,port):
        transport=None;r=self.request;pending=None;pending_at=0.;scan=None;scan_at=time.monotonic();connected_at=scan_at
        automatic=False
        laser_checks=None;diagnostic_at=0.;reference_at=None
        try:
            if kind=='demo':
                from .demo import DemoTransport
                transport=DemoTransport()
            elif kind=='ads':
                from .ads import AdsTransport
                transport=AdsTransport(netid,port)
            else:raise ValueError('未知连接方式')
            initial=transport.connect()
            if kind=='ads':
                try:verify_production_profile(transport)
                except DedicatedProfileError:
                    from .unified_runtime import try_unified_profile,UnifiedRuntime
                    profile=try_unified_profile(transport)
                    if profile is None:raise
                    runtime=UnifiedRuntime(self,transport,profile)
                    self._unified_runtime=runtime
                    try:runtime.run(initial)
                    finally:
                        transport=None;self._unified_runtime=None
                    return
            if initial.has(1) and initial.udiOwnerSession!=r.udiSession:
                raise RuntimeError('另一控制台会话持有控制权；本次连接未写入请求，请释放后重连')
            if kind=='demo':
                self.target='demo'
                self.target_is_local=True
                self.reference=(0.,0.,True)
            else:
                self.target=f'{transport.resolved_net_id}:{port}'
                self.target_is_local=transport.is_local
            self.runtime_mode='real'
            self.connected=True;self.events.put(('connected',kind))
            self.events.put(('runtime_mode',dict(mode='real',switching=False,requested=None,
                            error=None,unified=False,confirmed=True)))
            while not self.end.is_set():
                self.wake.clear()
                now=time.monotonic()
                with self.hold_lock:
                    flow=self.laser_hold
                    flow.advance(self.status,r.udiSession,now)
                    action=None
                    if self.stop_now.is_set() or flow.stop_requested:
                        code=flow.stop_code(self.status,r.udiSession,self.stop_now.is_set())
                        self.stop_now.clear();pending=None
                        while not self.commands.empty():self.commands.get_nowait()
                        r.uiFlags=0;action=(code,r.uiMode,{})
                        automatic=flow.phase=='stopping';flow.stop_sent(code)
                    elif pending is None and now-connected_at>.2:
                        action=flow.next_command(self.status,r.udiSession,now)
                        automatic=action is not None
                        if action is None and not flow.busy:
                            try:
                                cmd,mode,values,intent=self.commands.get_nowait()
                                intent.check(self.intent_context(),time.monotonic())
                                self._command_intent=intent
                                action=(cmd,mode,values)
                            except queue.Empty:pass
                    if action is not None:
                        cmd,mode,values=action
                        if automatic or cmd in STOP_COMMANDS:self._command_intent=None
                        r.uiMode=mode;apply_values(r,values);r.uiCommand=cmd
                        r.udiCommandId=(r.udiCommandId+1)&0xffffffff or 1
                        pending=(r.udiCommandId,cmd);pending_at=now
                    self.command_pending=pending is not None
                    r.uiFlags=(r.uiFlags&~1)|(1 if flow.firing else 0)
                    for message in flow.messages:self.events.put(('laser_hold',message))
                    flow.messages.clear()
                r.udiHeartbeat=(r.udiHeartbeat+1)&0xffffffff
                if kind=='ads':verify_production_profile(transport)
                try:
                    self.check_production_commit(r,automatic=automatic)
                    transport.write_request(r)
                except StaleActionError as error:
                    pending=None
                    self.discard_expired_write(error)
                    continue
                if r.uiFlags & 1:self.laser_hold.mark_gate_committed()
                s=transport.read_status();self.status=s
                self.status_received_at=time.monotonic()
                self.events.put(('status',s))
                command_acknowledged = (pending is not None and s.udiAckSession == r.udiSession
                                        and s.udiAckCommand == pending[0])
                if kind=='ads' and (now>=diagnostic_at or (command_acknowledged and s.uiResult==300)):
                    try:
                        laser_checks=read_checks(transport, s.udiCapabilities)
                        self.events.put(('laser_checks',dict(values=laser_checks,error=None)))
                    except Exception as error:
                        laser_checks=None
                        self.events.put(('laser_checks',dict(values=None,error=str(error))))
                    diagnostic_at=now+.5
                if kind=='ads' and s.uiMode in (10,40) and (reference_at is None or now>=reference_at):
                    try:self.reference=transport.axis_reference()
                    except Exception:self.reference=None
                    reference_at=now+.5
                if s.has(1) and s.udiOwnerSession!=r.udiSession:
                    raise RuntimeError('检测到其他会话取得控制权，已停止本客户端写入')
                if command_acknowledged:
                    completed_command=pending[1]
                    message=RESULTS.get(s.uiResult,'PLC 返回错误 '+str(s.uiResult))
                    if s.uiResult==300 and kind=='ads':message=rejection_message(laser_checks)
                    acknowledgement=dict(command=completed_command,id=pending[0],result=s.uiResult,message=message)
                    if completed_command==40:acknowledgement['job']=(r.sJobFile.decode('ascii'),r.udiSession)
                    self.events.put(('ack',acknowledgement))
                    with self.hold_lock:
                        if automatic:flow.acknowledge(pending[1],s.uiResult,message)
                        pending=None;r.uiCommand=0;self.command_pending=False;self._command_intent=None
                    if s.uiResult and completed_command==3:raise RuntimeError('PLC 拒绝停止请求，连接将断开')
                if pending and now-pending_at>2:raise RuntimeError('命令回执超时；本次命令不会重发，需重新连接后人工操作')
                if scan!=s.udiScan:scan=s.udiScan;scan_at=now
                elif now-scan_at>.5:raise RuntimeError('PLC 扫描计数停止更新，已撤销界面操作')
                with self.hold_lock:
                    delay=.02 if flow.busy else .1
                    if flow.phase=='firing':delay=min(delay,max(0,flow.deadline-time.monotonic()))
                self.wake.wait(delay)
        except Exception as error:self.events.put(('error',str(error)))
        finally:
            with self.hold_lock:self.laser_hold.release();self.command_pending=False
            # Closing a read-only monitor must not stop someone else's machine.
            if transport:
                if self.status is not None and self.status.udiOwnerSession==r.udiSession:
                    try:
                        r.uiFlags=0;r.uiCommand=3;r.udiCommandId=(r.udiCommandId+1)&0xffffffff or 1
                        r.udiHeartbeat=(r.udiHeartbeat+1)&0xffffffff
                        if kind=='ads':verify_production_profile(transport)
                        transport.write_request(r)
                    except Exception as error:
                        self.events.put(('error','退出时未写入停止邮箱：'+str(error)))
                try:transport.close()
                except Exception:pass
            self.connected=False;self.events.put(('disconnected',None))
