"""One physical press, one bounded request. Only the ADS worker advances this flow.

The controller lock also protects press/release. PLC permissions and the PLC's
5 s pulse limit remain authoritative; this module never writes those flags.
"""
from dataclasses import dataclass
from .protocol import HAS_INDEPENDENT_AXIS_POWER


class StaleActionError(RuntimeError):
    """An old operator intent must be discarded, never renewed or replayed."""


@dataclass(frozen=True)
class ActionIntent:
    created_at: float
    expires_at: float | None
    context: tuple

    def check(self, context, now):
        if self.context != context:
            raise StaleActionError('操作所属会话或模式已改变；旧请求已丢弃，请重新操作')
        if now < self.created_at or self.expires_at is not None and now >= self.expires_at:
            raise StaleActionError('操作等待时间已过期；旧请求已丢弃，请重新操作')

    def prepare(self, context, now, seconds):
        self.check(context, now)
        return ActionIntent(self.created_at, now + seconds, self.context)


class HoldToFire:
    LIMIT_SECONDS = 5.0
    PREPARE_SECONDS = 3.0

    def __init__(self):
        self.phase = 'idle'
        self.pressed = False
        self.power = 0
        self.deadline = 0.
        self.arm_scan = None
        self.expected = None
        self.stop_requested = False
        self.normal_release = False
        self.messages = []
        self.context = None
        self.prepare_deadline = 0.
        self.gate_committed = False

    @property
    def busy(self):
        return self.phase not in ('idle', 'spent')

    @property
    def firing(self):
        return self.pressed and self.phase == 'firing'

    @staticmethod
    def owns(status, session):
        return status.has(1) and status.uiMode == 30 and status.udiOwnerSession == session

    def press(self, power, status, session, now, *, context=None):
        if self.pressed:
            return False
        if self.busy:
            raise RuntimeError('正在等待停止回执，请松开后重新按下')
        if not 2 <= power <= 1000:
            raise ValueError('测试功率须为 2..1000 的整数')
        if status is None or not status.has(0):
            raise RuntimeError('请等待连接和 PLC 心跳正常后再按下')
        if status.has(1) and not self.owns(status, session):
            raise RuntimeError('请先停止并释放其他页面或会话的控制权')
        if status.has(6) or status.has(13):
            raise RuntimeError('请先停止运动和轨迹作业')
        if status.uiLaserFault or status.uiLaserStatus & 0x0300:
            raise RuntimeError('激光有故障；排除原因并手动复位后再按下')
        self.power = power
        self.context = context
        self.pressed = True
        self.normal_release = False
        self.phase = 'starting'
        self.expected = None
        self.deadline = now + self.PREPARE_SECONDS
        self.prepare_deadline = self.deadline
        self.gate_committed = False
        self.messages.append('正在准备；保持按住。松开会取消本次请求。')
        return True

    def release(self):
        self.pressed = False
        if self.phase == 'spent':
            self.phase = 'idle'
        else:
            if self.busy and self.phase != 'stopping':
                self.normal_release = True
            self.cancel('已松开：取消准备并请求关光。')

    def cancel(self, message):
        if self.busy and self.phase != 'stopping':
            self.phase = 'stopping'
            self.expected = None
            self.stop_requested = True
            self.messages.append(message)

    def advance(self, status, session, now):
        if not self.busy or self.phase == 'stopping':
            return
        if not self.pressed:
            self.cancel('本次按压已取消。')
        elif now >= self.deadline:
            self.normal_release = self.phase == 'firing'
            self.cancel('已到 5 秒上限；请求关光，松开后才能再次出光。'
                        if self.phase == 'firing' else '准备超时，已取消；不会自动重试。')
        elif status is None or not status.has(0) or status.uiLaserEcState != 8:
            self.cancel('通信或从站状态异常，已取消本次出光。')
        elif self.phase not in ('starting', 'claiming') and not self.owns(status, session):
            self.cancel('激光控制权已失效，已取消本次出光。')
        elif status.uiLaserFault or status.uiLaserStatus & 0x0300:
            self.cancel('激光故障，已取消；需排查后手动复位。')
        elif self.phase in ('arming', 'firing') and not self.ready(status):
            self.cancel('MO 就绪状态已撤销，已取消本次出光。')

    def check_commit(self, context, now):
        """Recheck after blocking I/O, immediately before closing the guard."""
        if (self.context is not None and self.context != context or
                not self.pressed or self.phase in ('idle', 'spent', 'stopping') or
                now >= self.deadline or not self.gate_committed and now >= self.prepare_deadline):
            self.cancel('本次按压已失效或超时；丢弃旧请求，请松开后重新按下。')
            raise StaleActionError('本次按压已失效或超时；未提交旧出光请求')

    def mark_gate_committed(self):
        self.gate_committed = True

    @staticmethod
    def ready(status):
        return status.has(9) and status.udiCapabilities & 12 == 12

    def command(self, code, phase):
        self.phase = phase
        self.expected = code
        return code, 30, {'uiPower': self.power} if code == 31 else {}

    def next_command(self, status, session, now):
        """Called only when the previous command has been acknowledged."""
        if self.phase == 'starting':
            if not self.owns(status, session):
                return self.command(1, 'claiming')
            self.phase = 'check_off'
        if self.phase == 'check_off':
            # Let the PLC report its actual rejection, without resetting or
            # changing any commissioning flag when permissions are absent.
            if status.udiCapabilities & 12 != 12:
                return self.command(31, 'preparing')
            if status.has(9):
                return self.command(32, 'blanking')
            if status.has(8):
                return self.command(31, 'preparing')
            return self.command(30, 'resetting')
        if self.phase == 'wait_off' and status.has(8):
            return self.command(31, 'preparing')
        if self.phase == 'wait_ready' and self.ready(status):
            # Send at least one more released frame after observing ready.
            self.arm_scan = status.udiScan
            self.phase = 'arming'
        elif self.phase == 'arming' and status.udiScan != self.arm_scan:
            self.phase = 'firing'
            self.deadline = now + self.LIMIT_SECONDS
            self.messages.append('已请求单次出光；PLC 上限 5 秒，松开提前停止。')
        return None

    def stop_code(self, status, session, global_stop):
        if (not global_stop and self.normal_release and status is not None
                and self.owns(status, session) and status.has(0)
                and status.udiCapabilities & HAS_INDEPENDENT_AXIS_POWER):
            return 32
        return 3

    def stop_sent(self, code=3):
        self.stop_requested = False
        if self.phase == 'stopping':
            self.expected = code

    def acknowledge(self, command, result, message):
        if command != self.expected:
            return  # A cancelled prepare/claim acknowledgement cannot re-arm.
        self.expected = None
        if command == 32 and self.phase == 'stopping' and result:
            self.normal_release = False
            self.stop_requested = True
            return
        if command == 3 or (command == 32 and self.phase == 'stopping'):
            self.phase = 'spent' if self.pressed else 'idle'
        elif result:
            self.cancel('本次未出光：' + message)
        else:
            self.phase = {1: 'check_off', 30: 'wait_off', 31: 'wait_ready', 32: 'wait_off'}[command]
