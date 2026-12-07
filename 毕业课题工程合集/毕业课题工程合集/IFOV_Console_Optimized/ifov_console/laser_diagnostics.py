"""Read-only explanations of the existing PLC MO preparation interlocks.

These readings are for display only. The PLC remains the command authority.
"""
from .protocol import LASER_RUNTIME_GATES

CHECKS = (
    ('master', 'GVL_IFOV.wMasterDevState', 2, 0, '主站通信'),
    ('op', 'GVL_IFOV.uiLaserEcState', 2, 8, '激光从站 OP'),
    ('wc', 'GVL_IFOV.xLaserWcInvalid', 1, 0, '工作计数器'),
    ('commissioned', 'GVL_IFOV_HMI.xLaserDebugCommissioned', 1, 1, '激光工程确认'),
    ('interlock', 'GVL_IFOV.xLaserInterlockLinked', 1, 1, '独立联锁反馈映射'),
    ('permit', 'GVL_IFOV.xLaserHardwarePermit', 1, 1, '硬件允许输入'),
    ('timing', 'GVL_IFOV.xLaserTimingVerified', 1, 1, 'MO/PA 时序验证'),
    ('heartbeat', 'GVL_IFOV.xLaserHeartbeatProtectionVerified', 1, 1, '失联关断验证'),
    ('fault', 'GVL_IFOV.uiLaserFault', 2, 0, 'PLC 激光故障码'),
    ('alarms', 'GVL_IFOV.iLaserStatus', 2, 0, '激光从站报警位'),
)


def read_checks(transport, capabilities=None):
    if capabilities is None:
        raw, = transport._read_sum([('GVL_IFOV_HMI.stStatus.udiCapabilities', 4)])
        capabilities = int.from_bytes(raw, 'little')
    result = {'runtime_gates': bool(capabilities & LASER_RUNTIME_GATES)}
    checks = applicable_checks(result)
    fields = [(symbol, size) for _, symbol, size, _, _ in checks]
    for (key, *_), raw in zip(checks, transport._read_sum(fields), strict=True):
        value = int.from_bytes(raw, 'little')
        result[key] = value & 0x0300 if key == 'alarms' else value
    return result


def applicable_checks(values):
    excluded = ('commissioned', 'interlock') if values and values.get('runtime_gates') else ('fault', 'alarms')
    return tuple(check for check in CHECKS if check[0] not in excluded)


def blockers(values):
    return [label for key, _, _, expected, label in applicable_checks(values)
            if values and values.get(key) is not None and values[key] != expected]


def summary(values):
    if values is None:
        return '激光准备条件：尚未取得有效读数'
    lines = []
    checks = applicable_checks(values)
    for offset in range(0, len(checks), 2):
        cells = []
        for key, _, _, expected, label in checks[offset:offset+2]:
            value = values.get(key)
            state = '未知' if value is None else ('通过' if value == expected else f'未通过（当前 {value}）')
            cells.append(f'{label}：{state}')
        lines.append('    ｜    '.join(cells))
    return '\n'.join(lines)


def rejection_message(values):
    if values is None:
        return 'PLC 拒绝准备 MO（300）。逐项诊断尚未取得，请查看激光区。'
    failed = blockers(values)
    unknown = [label for key, _, _, _, label in applicable_checks(values) if values.get(key) is None]
    message = ['PLC 拒绝准备 MO（300）。']
    if failed:
        if values.get('master') == 0 and values.get('op') == 8 and values.get('wc') == 0:
            message.append('最近回读中，主站正常、激光站处于 OP、工作计数有效。')
        message.append('最近回读未通过的条件为' + '、'.join(failed) + '。')
    if unknown:
        message.append('尚缺' + '、'.join(unknown) + '的读数。')
    if not failed and not unknown:
        message.append('最近回读均通过，请核对拒绝时刻的 PLC 状态。')
    return ''.join(message)
