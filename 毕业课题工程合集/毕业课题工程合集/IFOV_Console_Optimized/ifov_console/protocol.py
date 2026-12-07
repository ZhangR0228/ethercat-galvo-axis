"""The only ADS-writable interface. Layout is verified against the compiled TMC."""
import ctypes as C
import math
import secrets

REQUEST_MAGIC=0x514F5649
STATUS_MAGIC=0x534F5649
VERSION=1
LASER_RUNTIME_GATES=1 << 4
HAS_Y_AXIS=1 << 5
HAS_DRIVE_FEEDBACK=1 << 6
HAS_WORK_AREA=1 << 7
HAS_NUMERIC_CONFIG_STATUS=1 << 8
HAS_OPERATOR_AXIS_LIMITS=1 << 10
HAS_GALVO_CODE_TEST=1 << 11
HAS_XY_WORK_TRAVEL=1 << 12
HAS_INDEPENDENT_AXIS_POWER=8192
GALVO_CODE_TEST=23
MODES={0:'未取得控制权',10:'X 飞行轴单站',11:'Y 普通轴单站',20:'振镜单站',30:'激光单站',40:'联动轨迹'}
COMMANDS={1:'取得控制权',2:'释放控制权',3:'停止全部',10:'轴使能',11:'轴停止并禁用',12:'轴复位',13:'绝对定位',14:'正向步进',15:'反向步进',20:'写入振镜目标',21:'启用振镜输出',22:'禁用振镜输出',GALVO_CODE_TEST:'原码摆动 · 100 步',30:'激光复位',31:'准备 MO',32:'关光',40:'装载作业',41:'整轨预检',42:'开始轨迹',43:'联动复位',44:'设置加工幅面',45:'应用轴行程限位',50:'使能 X',51:'禁能 X',52:'使能 Y',53:'禁能 Y'}
RESULTS={
    0:'命令已接受',
    2:'心跳未建立或已过期',
    3:'设备仍在运行或装载，不能切换控制权',
    4:'控制权或调试模式不匹配',
    5:'未知调试模式',
    6:'命令不属于当前调试模式',
    7:'HMI 心跳超过 500 ms，已撤销控制权',
    100:'轴控制条件未满足。请查看 EtherCAT 状态、WcState 和 PLC 版本。',
    101:'请先使能轴',
    102:'目标、步距或速度超出设备限值',
    103:'轴未停稳或上条运动尚未结束',
    104:'轴运动参数缺失或无效。请查看有效行程限位及 TwinCAT 轴参数。',
    200:'振镜控制条件未满足。请查看 EtherCAT 状态、振镜回执和 PLC 版本。',
    201:'振镜目标超出输出码值限幅',
    202:'请先写入有效的振镜目标，再启用输出',
    203:'振镜的换算比例、零位或输出限幅参数缺失或无效',
    204:'原码测试条件未满足，或本轮因停止、控制权变化或命令冲突而中止。',
    205:'振镜未在限定时间内确认目标和后续发帧。',
    300:'激光 OP、硬件允许、时序或独立心跳验证条件不足',
    301:'测试功率须为 2..1000',
    302:'请先关光并确认，再准备 MO',
    400:'当前不允许覆盖轨迹缓冲区',
    401:'请先完成作业装载并停止播放',
    402:'请等待自动原点，应用加工幅面，再通过整轨预检',
    403:'应用幅面或轴限位前，两轴须反馈有效、停稳并关闭使能，联动须处于空闲',
    404:'两轴当前位置须在新设的幅面或轴行程范围内，且下限须小于上限',
}


class Request(C.LittleEndianStructure):
    _pack_=1
    _fields_=[('udiMagic',C.c_uint32),('uiVersion',C.c_uint16),('uiMode',C.c_uint16),
        ('udiSession',C.c_uint32),('udiHeartbeat',C.c_uint32),('udiCommandId',C.c_uint32),
        ('uiCommand',C.c_uint16),('uiFlags',C.c_uint16),('lrPosition',C.c_double),('lrVelocity',C.c_double),
        ('lrStep',C.c_double),('lrGalvoX',C.c_double),('lrGalvoY',C.c_double),
        ('uiPower',C.c_uint16),('uiSegment',C.c_uint16),('sJobFile',C.c_char*256)]

    @classmethod
    def new(cls):
        r=cls();r.udiMagic=REQUEST_MAGIC;r.uiVersion=VERSION;r.udiSession=secrets.randbelow(0xffffffff)+1
        r.lrVelocity=1;r.lrStep=.1;r.uiSegment=1
        return r

    def copy(self):return type(self).from_buffer_copy(bytes(self))


class YAxisStatus(C.LittleEndianStructure):
    _pack_=1
    _fields_=[('uiEcState',C.c_uint16),('uiFlags',C.c_uint16),('udiNcError',C.c_uint32),
              ('lrPosition',C.c_double),('lrVelocity',C.c_double)]

    def has(self,bit):return bool(self.uiFlags & (1<<bit))


class Status(C.LittleEndianStructure):
    _pack_=1
    _fields_=[('udiMagic',C.c_uint32),('uiVersion',C.c_uint16),('uiMode',C.c_uint16),
        ('udiOwnerSession',C.c_uint32),('udiAckSession',C.c_uint32),('udiAckCommand',C.c_uint32),
        ('uiResult',C.c_uint16),('uiGateReject',C.c_uint16),('udiFlags',C.c_uint32),('udiScan',C.c_uint32),
        ('uiCoordinatorState',C.c_uint16),('uiCoordinatorFault',C.c_uint16),('uiLaserState',C.c_uint16),('uiLaserFault',C.c_uint16),
        ('udiNcError',C.c_uint32),('udiPointCount',C.c_uint32),('udiPointIndex',C.c_uint32),('udiLoadError',C.c_uint32),
        ('uiPreflightError',C.c_uint16),('uiAxisEcState',C.c_uint16),('uiGalvoEcState',C.c_uint16),('uiLaserEcState',C.c_uint16),
        ('uiGalvoStatus',C.c_uint16),('uiGalvoAck',C.c_uint16),('uiGalvoFrames',C.c_uint16),
        ('uiLaserStatus',C.c_uint16),('uiLaserAck',C.c_uint16),('uiLaserFrames',C.c_uint16),
        ('lrAxisPos',C.c_double),('lrAxisVel',C.c_double),('lrGalvoX',C.c_double),('lrGalvoY',C.c_double),
        ('lrAxisMin',C.c_double),('lrAxisMax',C.c_double),('lrAxisVmax',C.c_double),
        ('uiPower',C.c_uint16),('uiPulseRemainingMs',C.c_uint16),('udiLaserPointCount',C.c_uint32),('udiCapabilities',C.c_uint32)]

    def has(self,bit):return bool(self.udiFlags & (1<<bit))
    def copy(self):return type(self).from_buffer_copy(bytes(self))
    def as_dict(self):return {name:getattr(self,name) for name,_ in self._fields_}
    axis_y=None
    ethercat=None
    drive_words=None
    work_origin=None
    work_origin_y=None
    work_area=None
    axis_limits=None

    @property
    def galvo_code_running(self):
        return bool(self.udiCapabilities & HAS_GALVO_CODE_TEST and self.has(16))

    @property
    def galvo_code_step(self):
        return (self.udiFlags >> 24) & 0x7f

    @property
    def galvo_code_target_x(self):
        # PLC publishes the commanded step, including the initial center at 0.
        step = self.galvo_code_step
        if step <= 25:
            return 2 * step
        if step <= 75:
            return 100 - 2 * step
        return 2 * step - 200


def validate_request(r):
    if r.udiMagic!=REQUEST_MAGIC or r.uiVersion!=VERSION or not r.udiSession:raise ValueError('控制协议或会话无效')
    if r.uiMode not in MODES or r.uiFlags>7 or r.uiPower>1000:raise ValueError('模式、标志或功率范围无效')
    if r.uiCommand == GALVO_CODE_TEST and r.uiMode != 20:
        raise ValueError('原码测试仅支持振镜单站模式')
    for name in ('lrPosition','lrVelocity','lrStep','lrGalvoX','lrGalvoY'):
        value=getattr(r,name)
        if not math.isfinite(value) or abs(value)>1e6:raise ValueError('参数必须是有限数值，绝对值不超过 1e6')
    if len(r.sJobFile)>255:raise ValueError('目标路径超过 255 字节')


def set_path(r,path):
    try:data=str(path).encode('ascii')
    except UnicodeEncodeError as error:raise ValueError('PLC 作业路径请使用英文路径') from error
    if not data or len(data)>255 or b'\x00' in data:raise ValueError('PLC 作业路径须为 1..255 个 ASCII 字节')
    r.sJobFile=data
