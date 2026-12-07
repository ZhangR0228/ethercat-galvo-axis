"""One worker serializes ADS access. Commands are acknowledged once, never replayed."""
from collections import deque
import queue
import threading
import time
from .protocol import Request,COMMANDS,RESULTS,validate_request,set_path


def apply_values(request,values):
    allowed={'lrPosition','lrVelocity','lrStep','lrGalvoX','lrGalvoY','uiPower','uiFlags','udiLaserOnMs','sJobFile','uiCoordinateFrame','lrWorkXMin','lrWorkYMin','lrWorkXMax','lrWorkYMax','iAxisDirection','iGalvoDirectionX','iGalvoDirectionY'}
    for key,value in values.items():
        if key not in allowed:raise ValueError('不能修改 '+key)
        if key=='sJobFile':set_path(request,value)
        elif key in ('iAxisDirection','iGalvoDirectionX','iGalvoDirectionY'):
            value=int(value)
            if value not in (-1,1):raise ValueError('坐标方向只允许 +1 或 −1')
            setattr(request,key,value)
        elif key in ('uiPower','uiFlags','udiLaserOnMs','uiCoordinateFrame'):
            value=int(value)
            limit={'uiPower':1000,'uiFlags':7,'udiLaserOnMs':60000,'uiCoordinateFrame':1}[key]
            if not 0<=value<=limit:raise ValueError('功率、时长或标志超出允许范围')
            setattr(request,key,value)
        else:setattr(request,key,float(value))
    validate_request(request)


class Controller:
    def __init__(self):
        self.events=queue.Queue();self.commands=queue.Queue(maxsize=16);self.thread=None
        self.end=threading.Event();self.stop_now=threading.Event();self.laser_off_now=threading.Event();self.hold_lock=threading.Lock();self.held=False
        self.status=None;self.request=None;self.connected=False;self.kind='demo'

    def connect(self,kind='demo',netid='',port=851):
        if self.thread and self.thread.is_alive():raise RuntimeError('请先断开当前连接')
        self.kind=kind;self.end.clear();self.stop_now.clear();self.laser_off_now.clear();self.held=False;self.status=None;self.request=Request.new()
        while not self.commands.empty():self.commands.get_nowait()
        self.thread=threading.Thread(target=self._run,args=(kind,netid,int(port)),daemon=True,name='IFOV-ADS')
        self.thread.start()

    def submit(self,command,mode,**values):
        if not self.connected:raise RuntimeError('请先连接')
        if command not in COMMANDS:raise ValueError('未知命令')
        test=self.request.copy();test.uiMode=mode;test.uiCommand=command;apply_values(test,values)
        if command==3:self.stop_all();return
        if command==32:
            self.hold(False);self.laser_off_now.set();return
        self.commands.put_nowait((command,mode,values))

    def hold(self,value):
        with self.hold_lock:self.held=bool(value)

    def stop_all(self):
        self.hold(False);self.stop_now.set()

    def disconnect(self):self.hold(False);self.end.set()

    def _run(self,kind,netid,port):
        transport=None;r=self.request;pending=None;pending_at=0.;scan=None;scan_at=time.monotonic();connected_at=scan_at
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
            self.connected=True;self.events.put(('connected',kind));tick=time.monotonic()
            while not self.end.is_set():
                now=time.monotonic()
                if self.stop_now.is_set():
                    self.stop_now.clear();pending=None
                    self.laser_off_now.clear()
                    while not self.commands.empty():self.commands.get_nowait()
                    r.uiFlags=0;r.uiCommand=3;r.udiCommandId=(r.udiCommandId+1)&0xffffffff or 1
                    pending=(r.udiCommandId,3);pending_at=now
                elif self.laser_off_now.is_set():
                    self.laser_off_now.clear();pending=None
                    while not self.commands.empty():self.commands.get_nowait()
                    r.uiFlags&=~1;r.uiMode=30;r.uiCommand=32;r.udiCommandId=(r.udiCommandId+1)&0xffffffff or 1
                    pending=(r.udiCommandId,32);pending_at=now
                elif pending is None and now-connected_at>.2:
                    try:cmd,mode,values=self.commands.get_nowait()
                    except queue.Empty:pass
                    else:
                        r.uiMode=mode;apply_values(r,values);r.uiCommand=cmd
                        r.udiCommandId=(r.udiCommandId+1)&0xffffffff or 1
                        pending=(r.udiCommandId,cmd);pending_at=now
                with self.hold_lock:held=self.held
                r.uiFlags=(r.uiFlags&~1)|(1 if held else 0)
                r.udiHeartbeat=(r.udiHeartbeat+1)&0xffffffff
                transport.write_request(r)
                s=transport.read_status();self.status=s
                self.events.put(('status',s))
                if s.has(1) and s.udiOwnerSession!=r.udiSession:
                    raise RuntimeError('检测到其他会话取得控制权，已停止本客户端写入')
                if pending and s.udiAckSession==r.udiSession and s.udiAckCommand==pending[0]:
                    self.events.put(('ack',dict(command=pending[1],id=pending[0],result=s.uiResult,message=RESULTS.get(s.uiResult,'PLC 返回错误 '+str(s.uiResult)))))
                    if s.uiResult or pending[1] in (2,3,32):self.hold(False)
                    pending=None;r.uiCommand=0
                if pending and now-pending_at>2:raise RuntimeError('命令回执超时；本次命令不会重发，需重新连接后人工操作')
                if scan!=s.udiScan:scan=s.udiScan;scan_at=now
                elif now-scan_at>.5:raise RuntimeError('PLC 扫描计数停止更新，已撤销界面操作')
                tick+=.1
                delay=tick-time.monotonic()
                if delay<-.1:tick=time.monotonic();delay=0
                self.end.wait(max(0,delay))
        except Exception as error:self.events.put(('error',str(error)))
        finally:
            self.hold(False)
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
