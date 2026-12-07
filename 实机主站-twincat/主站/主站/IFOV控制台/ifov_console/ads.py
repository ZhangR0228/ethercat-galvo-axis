"""Beckhoff's installed x64 TcAdsDll API. No driver or runtime is redistributed."""
import ctypes as C
import os
from pathlib import Path
import struct
from .protocol import Request,Status,STATUS_MAGIC,VERSION,validate_request

LONG=C.c_int32;ULONG=C.c_uint32;USHORT=C.c_uint16


class AmsAddr(C.Structure):
    _pack_=1
    _fields_=[('netId',C.c_ubyte*6),('port',USHORT)]


class AdsError(RuntimeError):
    def __init__(self,code,operation):
        self.code=code
        details={1861:'通信超时，请检查目标运行时和 ADS 路由',1808:'找不到符号，请下载控制台配套 PLC 工程',1797:'符号长度不匹配，请核对 PLC 接口版本',6:'目标端口不可用，请检查 PLC Runtime 851',7:'目标服务未就绪'}
        super().__init__(f'{operation}：ADS {code} / 0x{code:X}；{details.get(code,"请查看 TwinCAT ADS 诊断")}')


class AdsTransport:
    WRITABLE={'GVL_IFOV_HMI.udiRequestGuard','GVL_IFOV_HMI.stRequest'}
    def __init__(self,netid='',port=851,dll_path=None):
        if os.name!='nt':raise RuntimeError('真实 ADS 连接仅在 Windows 上提供')
        paths=[Path(dll_path)] if dll_path else [Path('C:/TwinCAT/AdsApi/TcAdsDll/x64/TcAdsDll.dll')]
        self.dll_path=next((p.resolve() for p in paths if p.is_file()),None)
        if not self.dll_path:raise FileNotFoundError('未找到已安装的 x64 TcAdsDll.dll；请安装适用的 TwinCAT ADS 组件')
        self.dll=C.WinDLL(str(self.dll_path));self._bind();self.local_port=0;self.handles={};self.guard=0
        self.addr=AmsAddr();self.netid=netid.strip();self.server_port=int(port)
        if not 1<=self.server_port<=65535:raise ValueError('ADS 端口范围为 1..65535')
        if self.netid:
            pieces=self.netid.split('.')
            if len(pieces)!=6 or any(not s.isdigit() or not 0<=int(s)<=255 for s in pieces):raise ValueError('AMS Net ID 必须包含六段 0..255 的数字')
            self.addr.netId[:]=[int(s) for s in pieces]

    def _bind(self):
        P=C.POINTER(AmsAddr);V=C.c_void_p;PU=C.POINTER(ULONG)
        specs={'AdsPortOpenEx':([],LONG),'AdsPortCloseEx':([LONG],LONG),
               'AdsGetLocalAddressEx':([LONG,P],LONG),'AdsSyncSetTimeoutEx':([LONG,LONG],LONG),
               'AdsSyncReadStateReqEx':([LONG,P,C.POINTER(USHORT),C.POINTER(USHORT)],LONG),
               'AdsSyncReadReqEx2':([LONG,P,ULONG,ULONG,ULONG,V,PU],LONG),
               'AdsSyncWriteReqEx':([LONG,P,ULONG,ULONG,ULONG,V],LONG),
               'AdsSyncReadWriteReqEx2':([LONG,P,ULONG,ULONG,ULONG,V,ULONG,V,PU],LONG)}
        for name,(args,result) in specs.items():fn=getattr(self.dll,name);fn.argtypes=args;fn.restype=result

    @staticmethod
    def check(code,operation):
        if code:raise AdsError(int(code),operation)

    def connect(self):
        self.local_port=int(self.dll.AdsPortOpenEx())
        if not self.local_port:raise RuntimeError('ADS Router 未能打开客户端端口')
        try:
            self.check(self.dll.AdsSyncSetTimeoutEx(self.local_port,180),'设置 ADS 超时')
            if not self.netid:
                self.check(self.dll.AdsGetLocalAddressEx(self.local_port,C.byref(self.addr)),'获取本机 AMS 地址')
            self.addr.port=self.server_port
            state=self.read_state()
            if state!=5:raise RuntimeError(f'目标 PLC 尚未处于 Run（ADS State={state}）；软件不会自动激活或启动运行时')
            status=self.read_status()
            return status
        except Exception:self.close();raise

    def read_state(self):
        state=USHORT();device=USHORT()
        self.check(self.dll.AdsSyncReadStateReqEx(self.local_port,C.byref(self.addr),C.byref(state),C.byref(device)),'读取 PLC 状态')
        return state.value

    def _handle(self,name):
        if name not in self.handles:
            data=name.encode('ascii')+b'\0';buffer=C.create_string_buffer(data);out=ULONG();actual=ULONG()
            self.check(self.dll.AdsSyncReadWriteReqEx2(self.local_port,C.byref(self.addr),0xF003,0,4,C.byref(out),len(data),buffer,C.byref(actual)),'查找 '+name)
            if actual.value!=4:raise RuntimeError('ADS 符号句柄返回长度异常')
            self.handles[name]=out.value
        return self.handles[name]

    def read(self,name,length):
        out=(C.c_ubyte*length)();actual=ULONG()
        self.check(self.dll.AdsSyncReadReqEx2(self.local_port,C.byref(self.addr),0xF005,self._handle(name),length,out,C.byref(actual)),'读取 '+name)
        if actual.value!=length:raise RuntimeError(f'PLC 接口长度不匹配：{name} 期望 {length}，返回 {actual.value}')
        return bytes(out)

    def write(self,name,data):
        if name not in self.WRITABLE:raise ValueError('仅允许写入控制台请求邮箱，禁止直接写 PDO 或工程验证标志')
        data=bytes(data);buffer=C.create_string_buffer(data,len(data))
        self.check(self.dll.AdsSyncWriteReqEx(self.local_port,C.byref(self.addr),0xF005,self._handle(name),len(data),buffer),'写入 '+name)

    def write_request(self,r):
        validate_request(r)
        self.guard=(self.guard+2)&0xfffffffe
        if not self.guard:self.guard=2
        self.write('GVL_IFOV_HMI.udiRequestGuard',struct.pack('<I',self.guard-1))
        self.write('GVL_IFOV_HMI.stRequest',bytes(r))
        self.write('GVL_IFOV_HMI.udiRequestGuard',struct.pack('<I',self.guard))

    def read_status(self):
        # Each ADS call may be handled in a different 1 ms PLC cycle. Submit
        # guard/status/guard together, while keeping the seqlock validation.
        fields=[('GVL_IFOV_HMI.udiStatusGuard',4),
                ('GVL_IFOV_HMI.stStatus',C.sizeof(Status)),
                ('GVL_IFOV_HMI.udiStatusGuard',4)]
        for _ in range(3):
            first,data,last=self._read_sum(fields)
            before=struct.unpack('<I',first)[0]
            after=struct.unpack('<I',last)[0]
            if before and not before&1 and before==after:
                status=Status.from_buffer_copy(data)
                if status.udiMagic!=STATUS_MAGIC or status.uiVersion!=VERSION:raise RuntimeError('控制台 PLC 协议版本不匹配')
                return status
        raise RuntimeError('PLC 状态快照持续变化，未取得一致快照')

    def _read_sum(self,fields):
        request=b''.join(struct.pack('<III',0xF005,self._handle(name),size) for name,size in fields)
        count=len(fields);length=4*count+sum(size for _,size in fields)
        source=C.create_string_buffer(request,len(request));out=(C.c_ubyte*length)();actual=ULONG()
        self.check(self.dll.AdsSyncReadWriteReqEx2(self.local_port,C.byref(self.addr),
            0xF080,count,length,out,len(request),source,C.byref(actual)),'批量读取 PLC 状态')
        if actual.value!=length:raise RuntimeError('ADS 批量状态响应长度不匹配')
        raw=bytes(out);offset=4*count;values=[]
        for index,(name,size) in enumerate(fields):
            self.check(struct.unpack_from('<I',raw,index*4)[0],'批量读取 '+name)
            values.append(raw[offset:offset+size]);offset+=size
        return values

    def close(self):
        if not self.local_port:return
        for handle in self.handles.values():
            value=ULONG(handle)
            try:self.dll.AdsSyncWriteReqEx(self.local_port,C.byref(self.addr),0xF006,0,4,C.byref(value))
            except Exception:pass
        self.handles.clear()
        self.dll.AdsPortCloseEx(self.local_port);self.local_port=0
