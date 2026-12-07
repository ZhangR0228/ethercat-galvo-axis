"""Local preview and playback for a selectable set of NC axes."""

import json
import time
import tkinter as tk
from tkinter import ttk

from .isolation_plan import AxisStroke, IsolationPlan
from .startup_settings import save_settings


PHASE_LABELS = {
    "outbound": "去程", "far_end": "换向停留", "return": "回程",
    "near_end": "起点停留", "finished": "完成",
}


class IsolationPlanPanel(ttk.Frame):
    def __init__(self, parent, path, axes):
        super().__init__(parent)
        self.path = path
        self.plan = None
        self.work_area = None
        self.timer = None
        self.started_at = None
        self.cursor = None
        self.overview = tk.StringVar(self)
        self.readout = tk.StringVar(self)
        self.fields = []
        self.axes = {}
        ttk.Label(self, text="轴与激光同步仿真", style="Head.TLabel").pack(anchor="w")
        ttk.Label(self, text="选任意一根或多根已配置轴。同一周期计算位置和激光窗口，播放只在本地运行。",
                  wraplength=940).pack(anchor="w", pady=(3, 8))

        strokes = ttk.Frame(self)
        strokes.pack(fill="x")
        for column, text in enumerate(("参与轴", "去程起点 / mm", "去程终点 / mm")):
            ttk.Label(strokes, text=text).grid(row=0, column=column, sticky="w", padx=(0, 16))
        for index, (name, title, low, high) in enumerate(axes, 1):
            selected = tk.BooleanVar(self, value=index == 1)
            start = tk.StringVar(self, value=str(low))
            end = tk.StringVar(self, value=str(high))
            self.axes[name] = (selected, start, end)
            check = ttk.Checkbutton(strokes, text=title, variable=selected)
            check.grid(row=index, column=0, sticky="w", padx=(0, 16), pady=2)
            self.fields.append(check)
            for column, variable in enumerate((start, end), 1):
                field = ttk.Entry(strokes, textvariable=variable, width=13)
                field.grid(row=index, column=column, sticky="w", padx=(0, 16), pady=2)
                self.fields.append(field)

        settings = ttk.Frame(self)
        settings.pack(fill="x", pady=(7, 4))
        self.values = {}
        for index, (key, title, default) in enumerate((
            ("travel_ms", "单程时间 / s", "5.2"), ("dwell_ms", "端点停留 / s", "0.1"),
            ("rounds", "往复轮数", "100"), ("delay_ms", "去程延后开 / ms", "100"),
            ("lead_ms", "到端提前关 / ms", "100"), ("power_permille", "仿真给定 / ‰", "200"),
        )):
            variable = self.values[key] = tk.StringVar(self, value=default)
            row, column = divmod(index, 3)
            ttk.Label(settings, text=title).grid(row=row, column=2 * column, sticky="w", padx=(0, 6), pady=3)
            field = ttk.Entry(settings, textvariable=variable, width=10)
            field.grid(row=row, column=2 * column + 1, sticky="w", padx=(0, 15), pady=3)
            self.fields.append(field)

        row = ttk.Frame(self)
        row.pack(fill="x", pady=(6, 4))
        self.preview_button = ttk.Button(row, text="更新预览", command=self.preview)
        self.preview_button.pack(side="left", padx=(0, 7))
        self.start_button = ttk.Button(row, text="播放仿真", command=self.start)
        self.start_button.pack(side="left", padx=(0, 7))
        self.stop_button = ttk.Button(row, text="停止仿真", command=self.stop, state="disabled")
        self.stop_button.pack(side="left", padx=(0, 14))
        self.save_button = ttk.Button(row, text="保存方案", command=self.save)
        self.save_button.pack(side="left", padx=(0, 16))
        ttk.Label(row, text="播放倍率").pack(side="left", padx=(0, 6))
        self.rate = ttk.Combobox(row, values=("1", "10", "50"), state="readonly", width=5)
        self.rate.set("10")
        self.rate.pack(side="left")

        ttk.Label(self, textvariable=self.overview, wraplength=940).pack(anchor="w", pady=5)
        self.chart = tk.Canvas(self, height=86 + 48 * len(self.axes), background="#FFFFFF",
                               highlightthickness=1, highlightbackground="#CBD5DF")
        self.chart.pack(fill="x", pady=(0, 6))
        self.chart.bind("<Configure>", self.draw)
        ttk.Label(self, textvariable=self.readout, wraplength=940).pack(anchor="w", pady=(0, 4))

        try:
            with path.open(encoding="utf-8") as stream:
                self._populate(json.load(stream))
        except FileNotFoundError:
            self.preview()
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            self.overview.set(f"载入联动方案失败。{error}")
        else:
            self.preview()
        for selection in self.axes.values():
            for variable in selection:
                variable.trace_add("write", self._changed)
        for variable in self.values.values():
            variable.trace_add("write", self._changed)

    def _populate(self, settings):
        plan = IsolationPlan.from_settings(settings)
        if any(axis.name not in self.axes for axis in plan.axes):
            raise ValueError("方案含本机未配置的轴")
        for chosen, _, _ in self.axes.values():
            chosen.set(False)
        for axis in plan.axes:
            chosen, start, end = self.axes[axis.name]
            chosen.set(True)
            start.set(f"{axis.start:g}")
            end.set(f"{axis.end:g}")
        for name, variable in self.values.items():
            value = getattr(plan, name)
            variable.set(f"{value / 1000:g}" if name in ("travel_ms", "dwell_ms") else str(value))

    def _read_plan(self):
        strokes = []
        for name, (chosen, start, end) in self.axes.items():
            if chosen.get():
                try:
                    axis = AxisStroke(name, float(start.get()), float(end.get()))
                except (ValueError, OverflowError) as error:
                    raise ValueError(f"{name} 轴起止位置无效。{error}") from error
                if self.work_area is not None and name in ("X", "Y"):
                    lower, upper = self.work_area[2:4] if name == "Y" else self.work_area[:2]
                    if not all(lower <= pos <= upper for pos in (axis.start, axis.end)):
                        raise ValueError(f"{name} 轴起止位置须在加工幅面 {lower:g} 至 {upper:g} mm 内")
                strokes.append(axis)
        try:
            settings = {name: round(float(value.get()) * 1000) if name in ("travel_ms", "dwell_ms")
                        else int(value.get()) for name, value in self.values.items()}
        except (ValueError, OverflowError) as error:
            raise ValueError("请输入有效的时长、轮数和功率，毫秒、轮数和功率使用整数") from error
        return IsolationPlan(tuple(strokes), **settings)

    def use_work_area(self, area):
        if area != self.work_area:
            self.stop()
            self.work_area = area
            self.preview()

    def _changed(self, *_):
        self.plan = None
        self.overview.set("方案已修改，更新预览或播放以应用本次参数。")
        self.readout.set("")
        self.draw()

    def preview(self):
        try:
            self.plan = self._read_plan()
        except ValueError as error:
            self.plan = None
            self.overview.set(str(error))
            self.readout.set("")
            self.draw()
            return False
        plan = self.plan
        speeds = "，".join(f"{axis.name} 峰值 {plan.peak_speed(axis):.3g} mm/s" for axis in plan.axes)
        self.overview.set(f"{plan.rounds} 轮 · {speeds} · 去程激光窗口 {plan.gate_ms / 1000:.3f} s · "
                          f"给定 {plan.power_permille / 10:g}% · 回程为 0")
        self.draw()
        self.show_sample(0)
        return True

    def save(self):
        if self.preview():
            try:
                save_settings(self.path, self.plan.settings())
            except OSError as error:
                self.readout.set(f"保存方案失败。{error}")
            else:
                self.readout.set("已保存方案，下次打开控制台时自动载入。")

    def draw(self, event=None):
        self.chart.delete("all")
        self.cursor = None
        if self.plan is None or self.chart.winfo_width() < 180:
            return
        plan = self.plan
        self.left, self.right = 104, self.chart.winfo_width() - 24
        self.bottom = 48 * len(plan.axes) + 54
        scale = (self.right - self.left) / plan.cycle_ms
        for tick, color in ((plan.travel_ms, "#CCD6DD"), (plan.travel_ms + plan.dwell_ms, "#BFCBD4")):
            x = self.left + tick * scale
            self.chart.create_line(x, 13, x, self.bottom, fill=color, dash=(3, 4))

        samples = [plan.sample_at(n * plan.cycle_ms // 100) for n in range(101)]
        colors = ("#167C80", "#3C64A7", "#6B52A1")
        for index, axis in enumerate(plan.axes):
            y = 21 + 48 * index
            self.chart.create_text(12, y + 14, text=f"{axis.name} 位置", anchor="w", fill="#203344")
            low, high = sorted((axis.start, axis.end))
            coords = []
            for n, sample in enumerate(samples):
                height = (sample.positions[axis.name] - low) / (high - low)
                coords.extend((self.left + n * (self.right - self.left) / 100, y + 29 - height * 27))
            self.chart.create_line(*coords, width=2, fill=colors[index % len(colors)])

        y = 26 + 48 * len(plan.axes)
        self.chart.create_text(12, y + 9, text="激光窗口", anchor="w", fill="#203344")
        self.chart.create_rectangle(self.left, y, self.right, y + 18, fill="#E9EEF2", outline="")
        if plan.gate_ms:
            gate_start = self.left + plan.delay_ms * scale
            self.chart.create_rectangle(gate_start, y, gate_start + plan.gate_ms * scale,
                                        y + 18, fill="#D38C2F", outline="")
        self.chart.create_text(self.left, self.bottom + 7, text="0 s", anchor="nw", fill="#41586A")
        self.chart.create_text(self.right, self.bottom + 7, text=f"{plan.cycle_ms / 1000:g} s",
                               anchor="ne", fill="#41586A")
        self.cursor = self.chart.create_line(self.left, 12, self.left, self.bottom, fill="#253849")
        if self.started_at is not None:
            self.show_sample(self.elapsed())

    def show_sample(self, elapsed):
        plan = self.plan
        sample = plan.sample_at(elapsed)
        positions = "   ".join(f"{name} {value:+.3f} mm" for name, value in sample.positions.items())
        self.readout.set(f"仿真  {sample.round_number}/{plan.rounds} 轮   {PHASE_LABELS[sample.phase]}   "
                         f"{positions}   激光给定 {sample.power_permille}‰")
        if self.cursor is not None:
            fraction = 1 if elapsed >= plan.total_ms else (elapsed % plan.cycle_ms) / plan.cycle_ms
            x = self.left + (self.right - self.left) * fraction
            self.chart.coords(self.cursor, x, 12, x, self.bottom)

    def elapsed(self):
        return int((time.monotonic() - self.started_at) * self.play_rate * 1000)

    def _editing(self, enabled):
        for widget in (*self.fields, self.start_button, self.preview_button, self.save_button):
            widget.configure(state="normal" if enabled else "disabled")
        self.rate.configure(state="readonly" if enabled else "disabled")
        self.stop_button.configure(state="disabled" if enabled else "normal")

    def start(self):
        if self.started_at is None and self.preview():
            self.play_rate = int(self.rate.get())
            self.started_at = time.monotonic()
            self._editing(False)
            self.tick()

    def tick(self):
        self.timer = None
        elapsed = self.elapsed()
        self.show_sample(elapsed)
        if elapsed >= self.plan.total_ms:
            self.started_at = None
            self._editing(True)
        else:
            self.timer = self.after(50, self.tick)

    def stop(self):
        if self.started_at is not None:
            if self.timer is not None:
                self.after_cancel(self.timer)
                self.timer = None
            self.started_at = None
            self._editing(True)
            self.readout.set("仿真已停止，激光给定 0‰。")
