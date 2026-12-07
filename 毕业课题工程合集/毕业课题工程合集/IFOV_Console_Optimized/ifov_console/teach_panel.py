"""Work zero, positive direction, and machining size in the Axis_X page."""
import math
import os
from pathlib import Path
import time
import tkinter as tk
from tkinter import ttk

from .work_frame import MIN_TEACH_DISTANCE, WorkFrame, load_frame, save_frame


class TeachPanel:
    def __init__(self, parent, app):
        self.app = app
        self.frame = None
        self.origin = None
        self.positive_point = None
        self.dirty = False
        self.use_frame = tk.BooleanVar(master=parent, value=False)
        self.width = tk.StringVar(master=parent)
        self.height = tk.StringVar(master=parent)
        self.points_text = tk.StringVar(master=parent)
        self.feedback_text = tk.StringVar(master=parent)

        section = ttk.LabelFrame(parent, text='X 飞行轴反馈示教与加工幅面', padding=(12, 8))
        section.pack(fill='x', pady=(10, 0))
        ttk.Label(section, textvariable=self.feedback_text).pack(anchor='w')
        row = ttk.Frame(section)
        row.pack(anchor='w', pady=(6, 3))
        self.origin_button = ttk.Button(row, text='记录当前位置为原点', command=lambda:self.capture(True))
        self.origin_button.pack(side='left', padx=(0, 8))
        self.positive_button = ttk.Button(row, text='记录 X 正向点', command=lambda:self.capture(False))
        self.positive_button.pack(side='left')
        ttk.Label(section, textvariable=self.points_text).pack(anchor='w', pady=(4, 2))

        dimensions = ttk.Frame(section)
        dimensions.pack(anchor='w')
        app.field(dimensions, 'X 长度 / mm', self.width, 0, 0)
        app.field(dimensions, 'Y 宽度 / mm', self.height, 0, 2)
        self.save_button = ttk.Button(dimensions, text='保存示教与幅面', command=self.save)
        self.save_button.grid(row=0, column=4, padx=(10, 0))
        ttk.Label(section, text='取 X 飞行轴控制权并使能 → 停稳记录原点 → 向工件 +X 移动并停稳记录 → 保存幅面。'
                  '\n示教位置来自 EC507 位置 PDO，经 NC Axis_X 转成毫米。比较两次反馈确定工件 X 正向。'
                  '\n加工范围为 X 从 0 到设定长度，Y 以振镜标定零位为中心。', justify='left').pack(anchor='w')
        for value in (self.width, self.height):
            value.trace_add('write', self.dimensions_changed)
        self.refresh()

    def profile_path(self):
        folder = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'IFOV'
        target_name = self.app.controller.target.replace('.', '_').replace(':', '_')
        return folder / f'work_frame_{target_name}.json'

    def restore(self):
        self.frame = None
        if self.app.controller.kind == 'ads':
            try:
                self.frame = load_frame(self.profile_path(), self.app.controller.target)
            except (OSError, TypeError, ValueError) as error:
                self.app.error(f'读取示教配置失败：{error}')
        self.origin = self.frame.origin if self.frame else None
        self.positive_point = self.frame.positive_point if self.frame else None
        self.width.set(f'{self.frame.width:g}' if self.frame else '')
        self.height.set(f'{self.frame.height:g}' if self.frame else '')
        self.dirty = False
        self.use_frame.set(self.frame is not None)
        self.refresh()

    def dimensions_changed(self, *_):
        self.dirty = True
        self.refresh()

    def capture_status(self):
        controller = self.app.controller
        status = controller.status
        request = controller.request
        reference = controller.reference
        if not controller.connected or status is None or time.monotonic() - controller.status_received_at > .35:
            raise RuntimeError('请等待新鲜的 PLC 位置反馈')
        if not (status.has(0) and status.has(1) and status.uiMode == 10 and
                status.udiOwnerSession == request.udiSession):
            raise RuntimeError('请先取得本页长轴控制权')
        if not (reference and reference[2] and status.has(2) and status.uiAxisEcState == 8):
            raise RuntimeError('长轴反馈未就绪，请检查驱动器 OP、NC 反馈映射和毫米标定')
        if not status.has(5) or status.udiNcError:
            raise RuntimeError('请先使能长轴并排除轴故障')
        if (status.has(6) or status.has(13) or not math.isfinite(status.lrAxisVel) or
                abs(status.lrAxisVel) > .01 or controller.command_pending or not controller.commands.empty()):
            raise RuntimeError('请等待轴停稳和命令完成')
        if not status.lrAxisMin <= status.lrAxisPos <= status.lrAxisMax:
            raise RuntimeError('轴反馈已超出标定行程')
        return status

    def capture(self, is_origin):
        try:
            position = self.capture_status().lrAxisPos
            if is_origin:
                self.origin = position
                self.positive_point = None
            else:
                if self.origin is None:
                    raise ValueError('请先记录原点')
                if abs(position - self.origin) < MIN_TEACH_DISTANCE - 1e-9:
                    raise ValueError('正向点与原点至少相隔 0.05 mm')
                self.positive_point = position
            self.dirty = True
            self.app.notice.set(f'已记录{"原点" if is_origin else "正向点"}的轴反馈 {position:.4f} mm')
        except (ValueError, RuntimeError) as error:
            self.app.error(error)
        self.refresh()

    def save(self):
        try:
            controller = self.app.controller
            status = controller.status
            if not controller.connected or not status or time.monotonic() - controller.status_received_at > .35:
                raise RuntimeError('请先连接并等待 PLC 状态更新')
            if status.has(13):
                raise RuntimeError('请先停止轨迹再修改幅面')
            if self.origin is None or self.positive_point is None:
                raise ValueError('请先记录原点和正向点')
            try:
                width, height = float(self.width.get()), float(self.height.get())
            except ValueError as error:
                raise ValueError('X 长度和 Y 宽度须填写毫米数') from error
            frame = WorkFrame(controller.target, self.origin, self.positive_point, width, height)
            frame.check_travel(status.lrAxisMin, status.lrAxisMax)
            if controller.kind == 'ads':
                save_frame(self.profile_path(), frame)
            self.frame = frame
            self.dirty = False
            self.use_frame.set(True)
            self.app.notice.set('示教与幅面已保存。下一次装载作业时生效。')
        except (ValueError, RuntimeError, OSError) as error:
            self.app.error(error)
        self.refresh()

    def refresh(self):
        self.origin_button.configure(state='disabled')
        self.positive_button.configure(state='disabled')
        try:
            status = self.capture_status()
            self.origin_button.configure(state='normal')
            if self.origin is not None:
                self.positive_button.configure(state='normal')
            work_x = ''
            if self.origin is not None and self.positive_point is not None:
                sign = 1 if self.positive_point > self.origin else -1
                work_x = f'    工件 X {sign * (status.lrAxisPos - self.origin):.4f} mm'
            self.feedback_text.set(f'X 飞行轴 PDO 反馈 {status.lrAxisPos:.4f} mm{work_x}')
        except RuntimeError as error:
            self.feedback_text.set(str(error))
        origin = '未记录' if self.origin is None else f'{self.origin:.4f} mm'
        direction = '未记录'
        if self.positive_point is not None:
            machine_sign = '+' if self.positive_point > self.origin else '−'
            direction = f'{self.positive_point:.4f} mm（机床 {machine_sign}X 为工件 +X）'
        state = '待保存' if self.dirty else ('已保存' if self.frame else '')
        self.points_text.set(f'原点 {origin}    正向点 {direction}    {state}')
        can_save = (self.app.controller.connected and self.dirty and self.origin is not None and
                    self.positive_point is not None)
        self.save_button.configure(state='normal' if can_save else 'disabled')
