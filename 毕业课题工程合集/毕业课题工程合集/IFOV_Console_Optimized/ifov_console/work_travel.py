"""Work coordinates and machine travel for the guarded XY workspace."""

import math

from .protocol import HAS_XY_WORK_TRAVEL


def work_motion_problem(status):
    if status is None:
        return "等待 PLC 幅面和行程反馈"
    if not status.udiCapabilities & HAS_XY_WORK_TRAVEL:
        return "当前 PLC 缺少 XY 幅面行程限制，请更新配套工程后再运动"
    if status.work_origin is None or status.work_origin_y is None or status.axis_y is None:
        return "正在等待 X/Y 停稳并锁存上电原点"
    if status.work_area is None:
        return "请先保存并应用 X/Y 加工幅面"
    if status.axis_limits is None:
        return "等待 PLC 回读有效机床行程"
    xmin, xmax, ymin, ymax = status.axis_limits
    if not all(math.isfinite(value) for value in status.axis_limits) or not (xmin < xmax and ymin < ymax):
        return "加工幅面与启用的轴软限位没有有效交集"
    if not (xmin <= status.lrAxisPos <= xmax and ymin <= status.axis_y.lrPosition <= ymax):
        return "当前位置超出 PLC 有效行程，请核对设备位置和加工幅面"
    return None


def command_target(status, mode, command, position, step):
    """Validate the HMI target and convert absolute work coordinates to NC coordinates."""
    problem = work_motion_problem(status)
    if problem:
        raise RuntimeError(problem)
    if mode == 11:
        origin = status.work_origin_y
        current = status.axis_y.lrPosition
        lower, upper = status.axis_limits[2:4]
    else:
        origin, current = status.work_origin, status.lrAxisPos
        lower, upper = status.axis_limits[:2]
    if command == 13:
        target = origin + position
    else:
        if step <= 0 or not math.isfinite(step):
            raise ValueError("步距必须为有效的正数")
        target = current + (step if command == 14 else -step)
    if not lower <= target <= upper:
        axis = "Y" if mode == 11 else "X"
        raise ValueError(f"{axis} 目标超出有效行程（相对上电原点 {lower - origin:+.4f} 至 {upper - origin:+.4f} mm）")
    return target
