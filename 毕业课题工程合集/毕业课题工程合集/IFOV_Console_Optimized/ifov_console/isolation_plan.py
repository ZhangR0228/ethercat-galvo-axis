"""Common time base for the local axis and laser preview."""

from dataclasses import dataclass
import math

from .isolated_signals import validate_power


@dataclass(frozen=True)
class AxisStroke:
    name: str
    start: float
    end: float

    def __post_init__(self):
        if not all(math.isfinite(pos) and abs(pos) <= 1e6 for pos in (self.start, self.end)):
            raise ValueError(f"{self.name} 轴的位置须为 ±1000000 mm 内的有限数值")
        if self.start == self.end:
            raise ValueError(f"{self.name} 轴的去程起点与终点须不同")


@dataclass(frozen=True)
class PreviewSample:
    round_number: int
    phase: str
    positions: dict
    power_permille: int


@dataclass(frozen=True)
class IsolationPlan:
    axes: tuple[AxisStroke, ...]
    travel_ms: int
    dwell_ms: int
    rounds: int
    delay_ms: int
    lead_ms: int
    power_permille: int

    def __post_init__(self):
        names = [axis.name for axis in self.axes]
        if not names or len(set(names)) != len(names):
            raise ValueError("请选择至少一根轴，每根轴只选一次")
        if not 2 <= self.travel_ms <= 3_600_000:
            raise ValueError("单程时长须为 2 ms 至 3600 秒")
        if not 0 <= self.dwell_ms <= 3_600_000:
            raise ValueError("端点停留时长须为 0 至 3600 秒")
        if not 1 <= self.rounds <= 10000:
            raise ValueError("往复轮数须为 1 至 10000")
        if not (self.delay_ms > 0 and self.lead_ms > 0 and self.delay_ms + self.lead_ms < self.travel_ms):
            raise ValueError("激光延后与提前须各大于 0 ms，合计须小于单程时长")
        if self.power_permille != 0:
            validate_power(self.power_permille)

    @property
    def cycle_ms(self):
        return 2 * (self.travel_ms + self.dwell_ms)

    @property
    def total_ms(self):
        return self.rounds * self.cycle_ms

    @property
    def gate_ms(self):
        return self.travel_ms - self.lead_ms - self.delay_ms if self.power_permille else 0

    @property
    def ramp_ms(self):
        return min(200, self.travel_ms // 2)

    def peak_speed(self, axis):
        return abs(axis.end - axis.start) * 1000 / (self.travel_ms - self.ramp_ms)

    def _fraction(self, tick):
        ramp = self.ramp_ms
        remaining = self.travel_ms - tick
        cruise_time = self.travel_ms - ramp
        if min(tick, remaining) >= ramp:
            return (tick - ramp / 2) / cruise_time
        # Integrate the cubic velocity ramp, mirrored at the end of the move.
        u = min(tick, remaining) / ramp
        fraction = ramp * (u**3 - u**4 / 2) / cruise_time
        return fraction if tick < remaining else 1 - fraction

    def sample_at(self, elapsed_ms):
        elapsed_ms = max(0, elapsed_ms)
        if elapsed_ms >= self.total_ms:
            return PreviewSample(self.rounds, "finished", {axis.name: axis.start for axis in self.axes}, 0)

        cycle, tick = divmod(elapsed_ms, self.cycle_ms)
        turnaround = self.travel_ms + self.dwell_ms
        power = 0
        if tick < self.travel_ms:
            phase, fraction = "outbound", self._fraction(tick)
            if self.delay_ms <= tick < self.travel_ms - self.lead_ms:
                power = self.power_permille
        elif tick < turnaround:
            phase, fraction = "far_end", 1.0
        elif tick < turnaround + self.travel_ms:
            phase, fraction = "return", 1 - self._fraction(tick - turnaround)
        else:
            phase, fraction = "near_end", 0.0
        positions = {axis.name: axis.start + fraction * (axis.end - axis.start) for axis in self.axes}
        return PreviewSample(int(cycle) + 1, phase, positions, power)

    def settings(self):
        return {
            "axes": {axis.name: [axis.start, axis.end] for axis in self.axes},
            "travel_ms": self.travel_ms, "dwell_ms": self.dwell_ms, "rounds": self.rounds,
            "delay_ms": self.delay_ms, "lead_ms": self.lead_ms, "power_permille": self.power_permille,
        }

    @classmethod
    def from_settings(cls, settings):
        axes = tuple(AxisStroke(name, *bounds) for name, bounds in settings["axes"].items())
        values = {key: settings[key] for key in
                  ("travel_ms", "dwell_ms", "rounds", "delay_ms", "lead_ms", "power_permille")}
        if not all(type(value) is int for value in values.values()):
            raise ValueError("方案的时长、轮数和功率须为整数")
        return cls(axes, **values)
