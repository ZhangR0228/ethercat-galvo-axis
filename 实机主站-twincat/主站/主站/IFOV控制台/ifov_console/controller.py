"""One worker serializes ADS access. Commands are acknowledged once, never replayed."""
import queue
import threading
import time
from .protocol import Request,COMMANDS,RESULTS,validate_request,set_path
from .laser_diagnostics import read_checks,rejection_message
from .hold_to_fire import HoldToFire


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

    def connect(self,kind='demo',netid='',port=851):
        if self.thread and self.thread.is_alive():raise RuntimeError('请先断开当前连接')
        self.kind=kind;self.end.clear();self.stop_now.clear();self.wake.clear();self.status=None;self.request=Request.new()
        self.laser_hold=HoldToFire();self.command_pending=False
        while not self.commands.empty():self.commands.get_nowait()
        self.thread=threading.Thread(target=self._run,args=(kind,netid,int(port)),daemon=True,name='IFOV-ADS')
        self.thread.start()

    def submit(self,command,mode,**values):
        if not self.connected:raise RuntimeError('请先连接')
        if command not in COMMANDS:raise ValueError('未知命令')
        test=self.request.copy();test.uiMode=mode;test.uiCommand=command;apply_values(test,values)
        if command==3:self.stop_all();return
        with self.hold_lock:
            if self.laser_hold.busy or self.laser_hold.pressed:
                raise RuntimeError('请先松开出光按钮并等待关光，再操作其他命令')
            self.commands.put_nowait((command,mode,values))
        self.wake.set()

    def begin_laser_hold(self,power):
        if not self.connected:raise RuntimeError('请先连接')
        with self.hold_lock:
            if self.laser_hold.pressed:return
            if self.command_pending or not self.commands.empty() or self.stop_now.is_set():
                raise RuntimeError('请等待上一条命令完成后再按下')
            self.laser_hold.press(int(power),self.status,self.request.udiSession,time.monotonic())
        self.wake.set()

    def release_laser_hold(self):
        with self.hold_lock:self.laser_hold.release()
        self.wake.set()

    def laser_hold_state(self):
        with self.hold_lock:return self.laser_hold.phase,self.laser_hold.pressed

    def stop_all(self):
        with self.hold_lock:
            self.laser_hold.cancel('已请求停止并取消本次按压。');self.stop_now.set()
        self.wake.set()

    def disconnect(self):self.release_laser_hold();self.end.set();self.wake.set()

    def _run(self,kind,netid,port):
        transport=None;r=self.request;pending=None;pending_at=0.;scan=None;scan_at=time.monotonic();connected_at=scan_at
        automatic=False
        laser_checks=None;diagnostic_at=0.
        try:
            if kind=='demo':
                from .demo import DemoTransport
                transport=DemoTransport()
            elif kind=='ads':
                from .ads import AdsTransport
                transport=AdsTransport(netid,port)
            else:raise ValueError('未知连接方式')
            initial=transport.connect()
            if initial.has(1) and initial.udiOwnerSession!=r.udiSession:
                raise RuntimeError('另一控制台会话持有控制权；本次连接未写入请求，请释放后重连')
            self.connected=True;self.events.put(('connected',kind))
            while not self.end.is_set():
                self.wake.clear()
                now=time.monotonic()
                with self.hold_lock:
                    flow=self.laser_hold
                    flow.advance(self.status,r.udiSession,now)
                    action=None
                    if self.stop_now.is_set() or flow.stop_requested:
                        self.stop_now.clear();pending=None
                        while not self.commands.empty():self.commands.get_nowait()
                        r.uiFlags=0;action=(3,r.uiMode,{})
                        automatic=flow.phase=='stopping';flow.stop_sent()
                    elif pending is None and now-connected_at>.2:
                        action=flow.next_command(self.status,r.udiSession,now)
                        automatic=action is not None
                        if action is None and not flow.busy:
                            try:action=self.commands.get_nowait()
                            except queue.Empty:pass
                    if action is not None:
                        cmd,mode,values=action
                        r.uiMode=mode;apply_values(r,values);r.uiCommand=cmd
                        r.udiCommandId=(r.udiCommandId+1)&0xffffffff or 1
                        pending=(r.udiCommandId,cmd);pending_at=now
                    self.command_pending=pending is not None
                    r.uiFlags=(r.uiFlags&~1)|(1 if flow.firing else 0)
                    for message in flow.messages:self.events.put(('laser_hold',message))
                    flow.messages.clear()
                r.udiHeartbeat=(r.udiHeartbeat+1)&0xffffffff
                transport.write_request(r)
                s=transport.read_status();self.status=s
                self.events.put(('status',s))
                if kind=='ads' and now>=diagnostic_at:
                    try:
                        laser_checks=read_checks(transport)
                        self.events.put(('laser_checks',dict(values=laser_checks,error=None)))
                    except Exception as error:
                        laser_checks=None
                        self.events.put(('laser_checks',dict(values=None,error=str(error))))
                    diagnostic_at=now+.5
                if s.has(1) and s.udiOwnerSession!=r.udiSession:
                    raise RuntimeError('检测到其他会话取得控制权，已停止本客户端写入')
                if pending and s.udiAckSession==r.udiSession and s.udiAckCommand==pending[0]:
                    completed_command=pending[1]
                    message=RESULTS.get(s.uiResult,'PLC 返回错误 '+str(s.uiResult))
                    if s.uiResult==300 and kind=='ads':message=rejection_message(laser_checks)
                    self.events.put(('ack',dict(command=pending[1],id=pending[0],result=s.uiResult,message=message)))
                    with self.hold_lock:
                        if automatic:flow.acknowledge(pending[1],s.uiResult,message)
                        pending=None;r.uiCommand=0;self.command_pending=False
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
                        r.udiHeartbeat=(r.udiHeartbeat+1)&0xffffffff;transport.write_request(r)
                    except Exception:pass
                try:transport.close()
                except Exception:pass
            self.connected=False;self.events.put(('disconnected',None))
