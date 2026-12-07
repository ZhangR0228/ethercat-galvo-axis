"""Arc-length speed planning, exact-stop corners and fixed-cycle sampling.

Trapezoidal tangential profiles are constrained by curvature and acceleration.
There is no jerk bound. Generated samples are checked again in Cartesian space;
the whole trajectory is slowed down if the discrete acceleration is too large.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

from .geometry import Drawing, Segment, EPS


@dataclass
class Settings:
    width_mm: float = 112.
    speed_mm_s: float = 40.
    travel_mm_s: float = 60.
    acceleration_mm_s2: float = 500.
    tolerance_mm: float = .01
    cycle_us: int = 1000
    offset_x_mm: float = 0.
    offset_y_mm: float = 0.
    flip_y: bool = True
    axis_vmax: float = 110.
    axis_amax: float = 1800.
    galvo_vmax: float = 4500.
    field_half: float = 11.
    horizon_ms: float = 60.
    corner_angle_deg: float = .05
    hold_ms: float = 250.
    end_velocity_tolerance: float = .01
    end_x_tolerance: float = .01
    max_end_hold_ms: float = 5000.
    max_samples: int = 250000

    @property
    def dt(self):
        return self.cycle_us/1_000_000

    def validate(self):
        for name in ("width_mm", "speed_mm_s", "travel_mm_s", "acceleration_mm_s2",
                     "tolerance_mm", "axis_vmax", "axis_amax", "galvo_vmax", "field_half", "horizon_ms",
                     "end_velocity_tolerance", "end_x_tolerance", "max_end_hold_ms"):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"参数 {name} 必须是正数")
        if not 250 <= self.cycle_us <= 10000 or int(self.cycle_us) != self.cycle_us:
            raise ValueError("采样周期须为 250～10000 μs 的整数；主站周期需另行匹配")
        if not all(math.isfinite(v) for v in (self.offset_x_mm, self.offset_y_mm, self.corner_angle_deg, self.hold_ms)):
            raise ValueError("坐标、转角和保持时间必须是有限数值")
        if not 0 <= self.corner_angle_deg < 1 or not 0 <= self.hold_ms <= 5000:
            raise ValueError("转角阈值须小于 1 度，保持时间须为 0～5000 ms")
        if not 2 <= math.ceil(self.horizon_ms/1000/self.dt) <= 300:
            raise ValueError("MPC 预瞄长度须为 2～300 个周期，请调整预瞄时长或周期")
        if not 2 <= self.max_samples <= 2_000_000:
            raise ValueError("最大采样点数须为 2～2000000")
        if self.max_end_hold_ms > 30000:
            raise ValueError("末端额外保持时间上限不得超过 30000 ms")


@dataclass
class Run:
    segments: list[Segment]
    laser: int
    tables: list | None = None

    def prepare(self, settings):
        self.tables = []
        grids, curvatures, total = [], [], 0.
        for seg in self.segments:
            u, s = seg.lookup(settings.tolerance_mm)
            if len(u) == 2:
                u = np.array([0., .5, 1.])
                s = seg.arc_lengths(u)
            if len(u) < 2 or s[-1] < EPS:
                continue
            derivative = np.linalg.norm(seg.values(u)[1], axis=1)
            if np.any(derivative[1:-1] < EPS):
                raise ValueError("曲线内部存在退化尖点，请先将该曲线在尖点处分开")
            curvature = seg.curvature(u)
            if grids:
                curvatures[-1][-1] = max(curvatures[-1][-1], curvature[0])
                grids.append(total+s[1:])
                curvatures.append(curvature[1:])
            else:
                grids.append(s)
                curvatures.append(curvature)
            self.tables.append((seg, u, s, total))
            total += s[-1]
        if total < EPS:
            raise ValueError("存在零长度加工段")
        self.s = np.concatenate(grids)
        curvature = np.concatenate(curvatures)
        tangential = settings.acceleration_mm_s2/math.sqrt(2)
        normal = settings.acceleration_mm_s2/math.sqrt(2)
        limit = settings.speed_mm_s if self.laser else settings.travel_mm_s
        speed = np.minimum(limit, np.sqrt(.95*normal/np.maximum(curvature, 1e-30)))
        speed[0] = speed[-1] = 0.
        ds = np.diff(self.s)
        for i in range(1, len(speed)):
            speed[i] = min(speed[i], math.sqrt(speed[i-1]**2+2*tangential*ds[i-1]))
        for i in range(len(speed)-2, -1, -1):
            speed[i] = min(speed[i], math.sqrt(speed[i+1]**2+2*tangential*ds[i]))
        if np.any(speed[:-1]+speed[1:] < EPS):
            raise ValueError("路径的可运动长度过小，请检查重复点或提高几何清理精度")
        durations = 2*ds/(speed[:-1]+speed[1:])
        self.v = speed
        self.a = np.diff(speed)/durations
        self.times = np.r_[0., np.cumsum(durations)]
        self.duration = self.times[-1]
        self.ends = np.array([offset+s[-1] for _, _, s, offset in self.tables])

    def evaluate(self, times):
        edge = np.clip(np.searchsorted(self.times, times, side="right")-1, 0, len(self.a)-1)
        tau = np.clip(times-self.times[edge], 0, self.times[edge+1]-self.times[edge])
        q = np.clip(self.s[edge]+self.v[edge]*tau+.5*self.a[edge]*tau**2, 0, self.s[-1])
        speed = np.maximum(0, self.v[edge]+self.a[edge]*tau)
        indices = np.minimum(np.searchsorted(self.ends, q, side="right"), len(self.tables)-1)
        xy, tangent = np.zeros((len(q), 2)), np.zeros((len(q), 2))
        for i in np.unique(indices):
            selected = indices == i
            seg, us, ss, offset = self.tables[i]
            local_s = np.clip(q[selected]-offset, 0, ss[-1])
            j = np.clip(np.searchsorted(ss, local_s, side="right")-1, 0, len(ss)-2)
            span = ss[j+1]-ss[j]
            w = np.clip((local_s-ss[j])/span, 0, 1)
            endpoints = seg.values(us)[1]
            norm_endpoints = np.linalg.norm(endpoints, axis=1)
            slopes = np.divide(1., norm_endpoints, out=np.zeros_like(norm_endpoints), where=norm_endpoints > EPS)
            # Monotone cubic Hermite interpolation of u(s); endpoint slopes
            # are the reciprocal analytic parameter speeds.
            secant = (us[j+1]-us[j])/span
            m0, m1 = np.minimum(slopes[j], 3*secant), np.minimum(slopes[j+1], 3*secant)
            radius = np.hypot(m0/secant, m1/secant)
            scale = np.minimum(1., 3/np.maximum(radius, EPS))
            m0, m1 = m0*scale, m1*scale
            u = ((2*w**3-3*w**2+1)*us[j] + (w**3-2*w**2+w)*span*m0
                 + (-2*w**3+3*w**2)*us[j+1] + (w**3-w**2)*span*m1)
            p, d, _ = seg.values(u)
            norm = np.linalg.norm(d, axis=1)
            xy[selected] = p
            tangent[selected] = np.divide(d, norm[:, None], out=np.zeros_like(d), where=norm[:, None] > EPS)
        xy[0] = self.segments[0].point(0)
        xy[-1] = self.segments[-1].point(1)
        speed[0] = speed[-1] = 0.
        return xy, tangent*speed[:, None]


def make_runs(drawing, settings):
    runs, previous_end = [], None
    for path in drawing.paths:
        useful = [seg for seg in path if np.linalg.norm(seg.bounds()[1]-seg.bounds()[0]) > EPS]
        if not useful:
            continue
        first = useful[0].point(0)
        if previous_end is not None and np.linalg.norm(first-previous_end) > EPS:
            travel = Segment("L", (complex(*previous_end), complex(*first)))
            runs.append(Run([travel], 0))
        current = []
        for seg in useful:
            if current:
                angle = math.degrees(math.acos(float(np.clip(current[-1].tangent(1) @ seg.tangent(0), -1, 1))))
                if angle > settings.corner_angle_deg:
                    runs.append(Run(current, 1))
                    current = []
            current.append(seg)
        if current:
            runs.append(Run(current, 1))
        previous_end = useful[-1].point(1)
    if not runs:
        raise ValueError("没有非零长度轨迹")
    return runs


@dataclass
class Plan:
    drawing: Drawing
    arrays: tuple
    runs: list[Run]
    metrics: dict


def plan_drawing(raw, settings, progress=None, cancelled=None):
    settings.validate()
    drawing = raw.scaled(settings.width_mm, settings.flip_y, settings.offset_x_mm, settings.offset_y_mm)
    runs = make_runs(drawing, settings)
    for i, run in enumerate(runs):
        if cancelled and cancelled():
            raise InterruptedError("已取消速度规划")
        run.prepare(settings)
        if progress:
            progress("速度规划", (i+1)/len(runs))
    factor = 1.
    hold = math.ceil(settings.hold_ms/1000/settings.dt)
    for attempt in range(10):
        if cancelled and cancelled():
            raise InterruptedError("已取消采样")
        counts = [max(1, math.ceil(r.duration*factor/settings.dt-1e-10)) for r in runs]
        count = 1+sum(counts)+2*hold
        if count > settings.max_samples:
            raise ValueError(f"预计 {count:,} 个周期点，超过上限 {settings.max_samples:,}；请调整速度、尺寸或周期")
        positions, velocities, flags = [], [], []
        for i, (run, steps) in enumerate(zip(runs, counts)):
            if cancelled and cancelled():
                raise InterruptedError("已取消采样")
            stretch = steps*settings.dt/run.duration
            local = np.arange(steps+1)*settings.dt/stretch
            xy, velocity = run.evaluate(local)
            velocity /= stretch
            laser = np.full(len(xy), run.laser, dtype=int)
            laser[np.linalg.norm(velocity, axis=1) < 1e-7] = 0
            # Keep one common zero-speed point at a run boundary, on the grid.
            begin = 0 if i == 0 else 1
            positions.append(xy[begin:])
            velocities.append(velocity[begin:])
            flags.append(laser[begin:])
        xy = np.concatenate(positions)
        velocity = np.concatenate(velocities)
        laser = np.concatenate(flags)
        if hold:
            xy = np.vstack((np.repeat(xy[:1], hold, axis=0), xy, np.repeat(xy[-1:], hold, axis=0)))
            velocity = np.vstack((np.zeros((hold, 2)), velocity, np.zeros((hold, 2))))
            laser = np.r_[np.zeros(hold, dtype=int), laser, np.zeros(hold, dtype=int)]
        interval_velocity = np.diff(xy, axis=0)/settings.dt
        extended = np.vstack((xy[0], xy, xy[-1]))
        discrete_accel = np.linalg.norm(np.diff(extended, n=2, axis=0)/settings.dt**2, axis=1)
        velocity_accel = np.linalg.norm(np.diff(velocity, axis=0)/settings.dt, axis=1)
        max_accel = max(float(np.max(discrete_accel)), float(np.max(velocity_accel)))
        max_speed = max(float(np.max(np.linalg.norm(velocity, axis=1))), float(np.max(np.linalg.norm(interval_velocity, axis=1))))
        ratio = max(math.sqrt(max_accel/settings.acceleration_mm_s2), max_speed/max(settings.speed_mm_s, settings.travel_mm_s))
        if ratio <= 1.00001:
            break
        factor *= max(1.08, ratio*1.04)
    else:
        raise ValueError("离散加速度校验未通过，请降低速度或放宽轮廓离散误差")
    t = np.arange(len(xy), dtype=float)*settings.dt
    arrays = (t, xy[:, 0], xy[:, 1], velocity[:, 0], velocity[:, 1], laser)
    lo, hi = drawing.bounds()
    metrics = dict(samples=len(t), duration_s=float(t[-1]), max_target_speed_mm_s=max_speed,
                   max_discrete_acceleration_mm_s2=max_accel, slowdown_factor=factor,
                   path_length_mm=float(sum(r.s[-1] for r in runs)),
                   exact_stop_runs=len(runs), subpaths=len(drawing.paths),
                   bounds_min_mm=lo.tolist(), bounds_max_mm=hi.tolist(),
                   target_acceleration_passed=max_accel <= settings.acceleration_mm_s2*1.00001,
                   jerk_limited=False, hold_cycles_each_end=hold)
    return Plan(drawing, arrays, runs, metrics)
