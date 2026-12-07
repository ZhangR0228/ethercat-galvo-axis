"""Read-only explanations of the existing PLC MO preparation interlocks.

These readings are for display only. The PLC remains the command authority.
"""
CHECKS = (
    ('master', 'GVL_IFOV.wMasterDevState', 2, 0, '主站通信'),
    ('op', 'GVL_IFOV.uiLaserEcState', 2, 8, '激光从站 OP'),
    ('wc', 'GVL_IFOV.xLaserWcInvalid', 1, 0, '工作计数器'),
    ('commissioned', 'GVL_IFOV_HMI.xLaserDebugCommissioned', 1, 1, '激光工程确认'),
    ('interlock', 'GVL_IFOV.xLaserInterlockLinked', 1, 1, '独立联锁反馈映射'),
    ('permit', 'GVL_IFOV.xLaserHardwarePermit', 1, 1, '硬件允许输入'),
    ('timing', 'GVL_IFOV.xLaserTimingVerified', 1, 1, 'MO/PA 时序验证'),
    ('heartbeat', 'GVL_IFOV.xLaserHeartbeatProtectionVerified', 1, 1, '失联关断验证'),
)


def read_checks(transport):
    values = transport._read_sum([(symbol, size) for _, symbol, size, _, _ in CHECKS])
    return {spec[0]: int.from_bytes(raw, 'little') for spec, raw in zip(CHECKS, values)}


def blockers(values):
    return [label for key, _, _, expected, label in CHECKS
            if values is None or values.get(key) != expected]


def summary(values):
    if values is None:
        return '激光准备条件：尚未取得有效读数'
    lines = []
    for offset in range(0, len(CHECKS), 2):
        cells = []
        for key, _, _, expected, label in CHECKS[offset:offset+2]:
            value = values.get(key)
            state = '未知' if value is None else ('通过' if value == expected else f'未通过（当前 {value}）')
            cells.append(f'{label}：{state}')
        lines.append('    ｜    '.join(cells))
    return '\n'.join(lines)


def rejection_message(values):
    if values is None:
        return 'PLC 拒绝准备 MO（300）；逐项诊断尚未取得，请查看激光页。'
    missing = blockers(values)
    if missing:
        return 'PLC 拒绝准备 MO（300）；当前未通过：' + '、'.join(missing)
    return 'PLC 拒绝准备 MO（300）；当前读数已变化，请查看激光页并核对拒绝时的现场状态。'
