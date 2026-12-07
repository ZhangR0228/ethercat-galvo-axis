"""Read-only EtherCAT process-image diagnostics for IFOV_4slave."""

from dataclasses import dataclass
import math


FIELDS = (
    ('GVL_IFOV.wMasterDevState', 2),
    ('GVL_IFOV.xAxisWcInvalid', 1),
    ('GVL_IFOV.xAxisYWcInvalid', 1),
    ('GVL_IFOV.xGalvoWcInvalid', 1),
    ('GVL_IFOV.xLaserWcInvalid', 1),
    ('GVL_IFOV.xTaskPhasingVerified', 1),
)
DC_NOT_SYNCHRONIZED = 0x1000
AL_STATES = {0: '无状态', 1: 'INIT', 2: 'PREOP', 3: 'BOOT', 4: 'SAFEOP', 8: 'OP'}


@dataclass(frozen=True)
class EthercatDiagnostics:
    dev_state: int
    x_wc_invalid: bool
    y_wc_invalid: bool
    galvo_wc_invalid: bool
    laser_wc_invalid: bool
    task_phasing_verified: bool

    @classmethod
    def from_ads(cls, buffers):
        master, *flags = (int.from_bytes(value, 'little') for value in buffers)
        return cls(master, *map(bool, flags))

    @property
    def dc_alarm(self):
        return bool(self.dev_state & DC_NOT_SYNCHRONIZED)


def al_state(value):
    state = AL_STATES.get(value & 0x0F, '未知')
    flags = value & ~0x0F
    return f'{state} · 0x{value:04X}' if flags else state


def drive_enable_label(word, state, wc_invalid):
    if word is None or state != 8 or wc_invalid is not False:
        return '驱动使能回读不可用'
    if word & 0x08:
        label = '驱动故障'
    elif (word & 0x006F) == 0x0027:
        label = '驱动已使能'
    else:
        label = '驱动未使能'
    return f'{label} · 0x6041 = 0x{word:04X}'


def isolated_station_problem(status):
    if status is None or status.ethercat is None or status.axis_y is None:
        return "等待四站和 X/Y 轴反馈"
    ec, y = status.ethercat, status.axis_y
    for label, state, invalid in (
        ("X", status.uiAxisEcState, ec.x_wc_invalid),
        ("Y", y.uiEcState, ec.y_wc_invalid),
        ("振镜", status.uiGalvoEcState, ec.galvo_wc_invalid),
        ("激光", status.uiLaserEcState, ec.laser_wc_invalid),
    ):
        if state != 8:
            return f"{label} 从站状态 {al_state(state)}，等待无报警的 OP"
        if invalid:
            return f"{label} 从站的周期数据无效（WcState）"
    if ec.dev_state:
        return f"主站 DevState = 0x{ec.dev_state:04X}，请查看总线诊断"
    words = status.drive_words
    if words is None:
        return "等待两轴驱动状态字"
    speeds = (status.lrAxisVel, y.lrVelocity)
    if (any(word & 4 for word in words) or status.has(5) or status.has(6) or status.has(7)
            or status.has(13) or y.has(1) or y.has(2)
            or not all(math.isfinite(v) and abs(v) <= 0.01 for v in speeds)):
        return "板端测试要求两轴停稳并禁能，振镜与联动空闲"
    return None
