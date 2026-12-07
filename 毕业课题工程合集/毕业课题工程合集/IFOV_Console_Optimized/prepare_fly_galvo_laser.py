"""编排 EC507 飞行轴、随轴振镜和激光门控的一轮 IFOV 作业。

直接给三个通道指定时序。默认只预览，传入 --output 才写 .ifov 文件。
位置单位为 mm。飞行轴坐标相对工作原点，振镜坐标相对随轴移动的基座。
IFOV v1 文件只记录激光请求及段号，功率和许可由现有 PLC 管理。
"""

import argparse
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

from ifov_console.job_format import Job, JobPoint
from ifov_console.protocol import Request, set_path


CYCLE_US = 1000
CYCLES_PER_STEP = 100
GALVO_MOVE_CYCLES = 80
STEPS_PER_LEG = 25

# (步号, 飞行轴 X 相对工作原点的毫米数)。第 25、75 步换向，第 100 步回到原点。
FLY_WAYPOINTS_MM = ((0, 0.0), (25, -100.0), (75, 100.0), (100, 0.0))

# 步号 0、25、50、75、100 的振镜局部 (X, Y) 目标，单位 mm。
GALVO_WAYPOINTS_MM = (
    (0.0, 0.0),
    (0.20, 0.10),
    (0.0, 0.0),
    (-0.20, -0.10),
    (0.0, 0.0),
)
STEP_COUNT = (len(GALVO_WAYPOINTS_MM) - 1) * STEPS_PER_LEG
MOVE_CYCLES = STEP_COUNT * CYCLES_PER_STEP
HOME_HOLD_CYCLES = 100

# 步号 → 加工段号。只在该步的 [20, 80) ms 内请求激光。
MARK_SEGMENTS = {10: 1, 35: 2, 60: 3, 85: 4}
MARK_BEGIN_CYCLE = 20
MARK_END_CYCLE = 80


def fly_setpoint(cycle):
    """分段五次曲线，在两端换向和回到原点时速度、加速度均为零。"""
    for (start_step, start_mm), (end_step, end_mm) in pairwise(FLY_WAYPOINTS_MM):
        if cycle < end_step * CYCLES_PER_STEP:
            leg_cycles = (end_step - start_step) * CYCLES_PER_STEP
            seconds = leg_cycles * CYCLE_US / 1_000_000
            u = (cycle - start_step * CYCLES_PER_STEP) / leg_cycles
            travel = end_mm - start_mm
            pos = start_mm + travel * u**3 * (10 - 15 * u + 6 * u**2)
            vel = travel * 30 * u**2 * (1 - u)**2 / seconds
            acc = travel * 60 * u * (1 - u) * (1 - 2 * u) / seconds**2
            return pos, vel, acc
    return FLY_WAYPOINTS_MM[-1][1], 0.0, 0.0


def galvo_setpoint(step, tick_in_step):
    """每步用前 80 ms 平滑移向下一目标，后 20 ms 保持。"""
    if step >= STEP_COUNT:
        return GALVO_WAYPOINTS_MM[-1]
    leg, offset = divmod(step, STEPS_PER_LEG)
    x0, y0 = GALVO_WAYPOINTS_MM[leg]
    x1, y1 = GALVO_WAYPOINTS_MM[leg + 1]
    u = min(tick_in_step / GALVO_MOVE_CYCLES, 1.0)
    step_progress = u**2 * (3 - 2 * u)
    fraction = (offset + step_progress) / STEPS_PER_LEG
    return x0 + (x1 - x0) * fraction, y0 + (y1 - y0) * fraction


def build_job():
    points = []
    for cycle in range(MOVE_CYCLES + HOME_HOLD_CYCLES + 1):
        step, tick_in_step = divmod(cycle, CYCLES_PER_STEP)
        pos, vel, acc = fly_setpoint(cycle)
        gx, gy = galvo_setpoint(step, tick_in_step)
        segment = 0
        if MARK_BEGIN_CYCLE <= tick_in_step < MARK_END_CYCLE:
            segment = MARK_SEGMENTS.get(step, 0)
        points.append(JobPoint(
            axis_pos=pos, axis_vel=vel, axis_acc=acc,
            galvo_x=gx, galvo_y=gy, segment=segment,
            laser=int(segment != 0), valid=1, source_index=cycle,
        ))
    return Job(CYCLE_US, points)


def write_job(path, payload):
    path = path.expanduser().resolve()
    if path.suffix.lower() != '.ifov':
        raise ValueError('输出文件的扩展名须为 .ifov')
    set_path(Request(), str(path))  # 与控制台共用 PLC 路径校验。
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as folder:
        staged = Path(folder) / path.name
        staged.write_bytes(payload)
        staged.replace(path)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='要保存的 .ifov 文件，使用 PLC 可读的英文路径')
    args = parser.parse_args()
    payload = build_job().pack()
    job = Job.unpack(payload)
    duration_s = (len(job.points) - 1) * job.cycle_us / 1_000_000
    print(f'{STEP_COUNT} 步，采样周期 {job.cycle_us} 微秒，{len(job.points)} 点，时长 {duration_s:.3f} s')
    fly_path = ' → '.join(f'{pos:+g}' if pos else '0' for _, pos in FLY_WAYPOINTS_MM)
    peak_speed = max(abs(p.axis_vel) for p in job.points)
    peak_acc = max(abs(p.axis_acc) for p in job.points)
    print(f'飞行轴 X {fly_path} mm，给定峰值速度 {peak_speed:.2f} mm/s，加速度 {peak_acc:.2f} mm/s²')
    print(f'振镜局部目标（mm）依次为 {GALVO_WAYPOINTS_MM}')
    for step, segment in MARK_SEGMENTS.items():
        start = (step * CYCLES_PER_STEP + MARK_BEGIN_CYCLE) * CYCLE_US / 1_000_000
        end = (step * CYCLES_PER_STEP + MARK_END_CYCLE) * CYCLE_US / 1_000_000
        print(f'计划门控段 {segment}  [{start:.3f}, {end:.3f}) s')
    if args.output:
        try:
            output = write_job(args.output, payload)
        except (OSError, ValueError) as error:
            parser.exit(1, f'保存失败：{error}\n')
        print(f'已保存 {output}')


if __name__ == '__main__':
    main()
