"""Small native desktop UI; computation runs on a cancellable worker thread."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from datetime import datetime
import json
import math
import os
from pathlib import Path
import queue
import threading
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import numpy as np

from .geometry import load_svg
from .planning import Settings
from .pipeline import DEFAULT_SVG, DEFAULT_OUTPUT, run_pipeline
from .runtime import PATHS

INK, TEAL, ORANGE, MUTED = '#173a60', '#07877f', '#d98234', '#64788c'
FONT = 'Microsoft YaHei UI'


class Chart(tk.Canvas):
    def __init__(self, master, **kwargs):
        super().__init__(master, background='white', highlightthickness=0, **kwargs)
        self.paint = None
        self.bind('<Configure>', lambda event: self.redraw())

    def redraw(self):
        self.delete('all')
        if self.paint:
            self.paint()

    def placeholder(self, text):
        self.create_text(max(200, self.winfo_width())/2, max(150, self.winfo_height())/2,
                         text=text, fill=MUTED, font=(FONT, 12), justify='center')

    def plot(self, box, title, curves, xlabel, ylabel, equal=False, rectangle=None):
        bx, by, bw, bh = box
        left, right, top, bottom = bx+62, bx+bw-20, by+52, by+bh-42
        if right-left < 50 or bottom-top < 45:
            return
        allx = np.concatenate([np.asarray(c[1]) for c in curves])
        ally = np.concatenate([np.asarray(c[2]) for c in curves])
        xmin, xmax, ymin, ymax = float(np.min(allx)), float(np.max(allx)), float(np.min(ally)), float(np.max(ally))
        if rectangle:
            xmin, xmax = min(xmin, rectangle[0]), max(xmax, rectangle[1])
            ymin, ymax = min(ymin, rectangle[2]), max(ymax, rectangle[3])
        dx, dy = max(xmax-xmin, 1e-3), max(ymax-ymin, 1e-3)
        if equal:
            scale = min((right-left)/dx, (bottom-top)/dy)*.9
            xmid, ymid = (xmin+xmax)/2, (ymin+ymax)/2
            dx, dy = (right-left)/scale, (bottom-top)/scale
            xmin, xmax, ymin, ymax = xmid-dx/2, xmid+dx/2, ymid-dy/2, ymid+dy/2
        else:
            xmin, xmax = xmin-dx*.025, xmax+dx*.025
            ymin, ymax = ymin-dy*.07, ymax+dy*.07
        def point(x, y):
            return left+(x-xmin)/(xmax-xmin)*(right-left), bottom-(y-ymin)/(ymax-ymin)*(bottom-top)
        self.create_text(bx+20, by+18, text=title, fill=INK, anchor='w', font=(FONT, 11, 'bold'))
        for f in np.linspace(0, 1, 5):
            x, y = xmin+f*(xmax-xmin), ymin+f*(ymax-ymin)
            px, _ = point(x, ymin)
            _, py = point(xmin, y)
            self.create_line(px, top, px, bottom, fill='#e8eef3')
            self.create_line(left, py, right, py, fill='#e8eef3')
            self.create_text(px, bottom+14, text=f'{x:.4g}', fill=MUTED, font=(FONT, 8))
            self.create_text(left-7, py, text=f'{y:.4g}', fill=MUTED, anchor='e', font=(FONT, 8))
        self.create_rectangle(left, top, right, bottom, outline='#d5e0e8')
        self.create_text((left+right)/2, bottom+32, text=xlabel, fill=MUTED, font=(FONT, 9))
        self.create_text(bx+8, by+36, text=ylabel, fill=MUTED, anchor='w', font=(FONT, 9))
        if rectangle:
            x0, y0 = point(rectangle[0], rectangle[2])
            x1, y1 = point(rectangle[1], rectangle[3])
            self.create_rectangle(x0, y0, x1, y1, outline='#b45d50', dash=(5, 3), width=1.4)
        legend_x = left
        for label, xs, ys, color in curves:
            xs, ys = np.asarray(xs), np.asarray(ys)
            indices = np.unique(np.linspace(0, len(xs)-1, min(10000, len(xs)), dtype=int))
            coords = []
            for x, y in zip(xs[indices], ys[indices]):
                coords.extend(point(float(x), float(y)))
            if len(coords) >= 4:
                self.create_line(*coords, fill=color, width=1.7)
            if label:
                self.create_line(legend_x, by+37, legend_x+18, by+37, fill=color, width=2)
                self.create_text(legend_x+23, by+37, text=label, fill=MUTED, anchor='w', font=(FONT, 8))
                legend_x += 105


class Studio:
    PAGE_SIZE = 150

    def __init__(self, root, svg_path=DEFAULT_SVG, output=DEFAULT_OUTPUT, settings=None):
        self.root = root
        self.root.title('IFOV 轨迹规划工作台')
        if PATHS.icon.is_file():
            self.root.iconbitmap(str(PATHS.icon))
        self.root.geometry('1260x820')
        self.root.minsize(1040, 790)
        self.root.configure(background='#eef3f7')
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.messages, self.cancel = queue.Queue(), threading.Event()
        self.worker, self.result, self.raw, self.preview_drawing = None, None, None, None
        self.preview_lines, self.page, self.closing = [], 0, False
        self.svg_path = Path(svg_path)
        self.path_text = tk.StringVar(value=str(self.svg_path))
        self.output_text = tk.StringVar(value=str(output))
        self.status = tk.StringVar(value='导入 SVG，设置参数后生成周期序列')
        self.summary = tk.StringVar(value='尚未生成周期点')
        self.geometry_info = tk.StringVar(value='')
        self.progress = tk.DoubleVar(value=0.)
        self.fields = {}
        self.settings = settings or Settings()
        self.flip_y = tk.BooleanVar(value=self.settings.flip_y)
        self._style()
        self._build()
        self._load_initial()
        self.root.after(60, self._poll)

    def _style(self):
        style = ttk.Style(self.root)
        style.theme_use('clam')
        style.configure('.', font=(FONT, 10))
        style.configure('TFrame', background='#eef3f7')
        style.configure('Panel.TFrame', background='white')
        style.configure('TLabel', background='#eef3f7', foreground=INK)
        style.configure('Panel.TLabel', background='white')
        style.configure('Muted.TLabel', foreground=MUTED)
        style.configure('TButton', padding=(12, 7), background='#e2eaf1', foreground=INK, borderwidth=0)
        style.map('TButton', background=[('active', '#d1e0eb')])
        style.configure('Accent.TButton', background=TEAL, foreground='white', font=(FONT, 11, 'bold'))
        style.map('Accent.TButton', background=[('active', '#066f69'), ('disabled', '#a7b8bc')])
        style.configure('TNotebook', background='white', borderwidth=0)
        style.configure('TNotebook.Tab', padding=(13, 8), background='#e5edf4')
        style.map('TNotebook.Tab', background=[('selected', 'white')], foreground=[('selected', TEAL)])
        style.configure('Treeview', rowheight=26, font=(FONT, 9), background='white', fieldbackground='white')
        style.configure('Treeview.Heading', font=(FONT, 9, 'bold'), padding=(5, 6))
        style.configure('TProgressbar', background=TEAL, troughcolor='#dce7ee', thickness=8)

    def _build(self):
        header = tk.Frame(self.root, background=INK, height=84)
        header.pack(fill='x')
        tk.Label(header, text='IFOV 轨迹规划工作台', background=INK, foreground='white',
                 font=(FONT, 21, 'bold')).pack(anchor='w', padx=24, pady=(12, 0))
        tk.Label(header, text='SVG 导入  →  速度规划  →  周期采样  →  长轴 / 振镜分解',
                 background=INK, foreground='#bcd3e4', font=(FONT, 10)).pack(anchor='w', padx=25, pady=(3, 12))
        toolbar = ttk.Frame(self.root, padding=(16, 10))
        toolbar.pack(fill='x')
        self.import_button = ttk.Button(toolbar, text='导入 SVG', command=self.choose_svg)
        self.import_button.pack(side='left')
        self.example_button = ttk.Button(toolbar, text='载入纯线示例', command=lambda: self.load_file(DEFAULT_SVG))
        self.example_button.pack(side='left', padx=8)
        ttk.Entry(toolbar, textvariable=self.path_text, state='readonly').pack(side='left', fill='x', expand=True, padx=(0, 8))
        ttk.Button(toolbar, text='更新预览', command=self.preview).pack(side='left')
        body = ttk.Frame(self.root, padding=(16, 0, 16, 8))
        body.pack(fill='both', expand=True)
        side = ttk.Frame(body, width=305)
        side.pack(side='left', fill='y', padx=(0, 14))
        side.pack_propagate(False)
        parameter_tabs = ttk.Notebook(side)
        parameter_tabs.pack(fill='x')
        basic, mpc = ttk.Frame(parameter_tabs, padding=12), ttk.Frame(parameter_tabs, padding=12)
        parameter_tabs.add(basic, text='加工与采样')
        parameter_tabs.add(mpc, text='分解参数')
        basic_fields = [('width_mm', '加工宽度', 'mm'), ('speed_mm_s', '加工速度上限', 'mm/s'),
                        ('travel_mm_s', '空移速度上限', 'mm/s'), ('acceleration_mm_s2', '目标合加速度上限', 'mm/s²'),
                        ('cycle_us', 'EtherCAT 周期', 'μs'), ('tolerance_mm', '曲线离散误差', 'mm'),
                        ('offset_x_mm', 'X 起点偏移', 'mm'), ('offset_y_mm', 'Y 中心偏移', 'mm'),
                        ('hold_ms', '首尾保持下限', 'ms')]
        advanced_fields = [('axis_vmax', '长轴速度上限', 'mm/s'), ('axis_amax', '长轴加速度上限', 'mm/s²'),
                           ('galvo_vmax', '振镜速度上限', 'mm/s'), ('field_half', '振镜半视场', 'mm'),
                           ('horizon_ms', 'MPC 预瞄时长', 'ms')]
        for frame, entries in ((basic, basic_fields), (mpc, advanced_fields)):
            for row, (key, label, unit) in enumerate(entries):
                value = getattr(self.settings, key)
                var = tk.StringVar(value=f'{value:g}')
                self.fields[key] = var
                ttk.Label(frame, text=label).grid(row=row, column=0, sticky='w', pady=1)
                entry = ttk.Entry(frame, width=9, textvariable=var)
                entry.grid(row=row, column=1, padx=(8, 5), sticky='ew')
                ttk.Label(frame, text=unit, style='Muted.TLabel').grid(row=row, column=2, sticky='w')
                var.trace_add('write', lambda *_: self._dirty())
            frame.columnconfigure(1, weight=1)
        ttk.Checkbutton(basic, text='翻转 SVG 的 Y 轴（向上为正）', variable=self.flip_y, command=self._dirty).grid(row=len(basic_fields), column=0, columnspan=3, sticky='w', pady=(8, 0))
        ttk.Label(mpc, text='按已标定的设备能力设置。\n主站周期需与导出周期一致。\n此界面只进行离线计算。',
                  style='Muted.TLabel', justify='left').grid(row=len(advanced_fields), column=0, columnspan=3, sticky='w', pady=18)
        config_bar = ttk.Frame(side)
        config_bar.pack(fill='x', pady=4)
        ttk.Button(config_bar, text='保存参数', command=self.save_settings).pack(side='left', fill='x', expand=True)
        ttk.Button(config_bar, text='载入参数', command=self.load_settings).pack(side='left', fill='x', expand=True, padx=(6, 0))
        ttk.Label(side, text='输出目录（覆盖同名计算结果）', style='Muted.TLabel').pack(anchor='w', pady=(3, 1))
        directory_bar = ttk.Frame(side)
        directory_bar.pack(fill='x')
        ttk.Entry(directory_bar, textvariable=self.output_text).pack(side='left', fill='x', expand=True)
        ttk.Button(directory_bar, text='…', width=3, command=self.choose_output).pack(side='left', padx=(5, 0))
        self.run_button = ttk.Button(side, text='生成周期序列', style='Accent.TButton', command=self.start)
        self.run_button.pack(fill='x', pady=(8, 5))
        action_bar = ttk.Frame(side)
        action_bar.pack(fill='x')
        self.cancel_button = ttk.Button(action_bar, text='取消', width=4, command=self.cancel.set, state='disabled')
        self.cancel_button.pack(side='left')
        ttk.Button(action_bar, text='打开报告', width=7, command=self.open_report).pack(side='left', padx=5)
        ttk.Button(action_bar, text='输出目录', width=7, command=self.open_output).pack(side='left')
        ttk.Progressbar(side, variable=self.progress, maximum=100).pack(fill='x', pady=(8, 4))
        ttk.Label(side, textvariable=self.summary, wraplength=295, justify='left', foreground=TEAL).pack(anchor='w')
        self.tabs = ttk.Notebook(body)
        self.tabs.pack(side='left', fill='both', expand=True)
        geometry_tab = ttk.Frame(self.tabs, style='Panel.TFrame')
        self.tabs.add(geometry_tab, text='几何轨迹')
        ttk.Label(geometry_tab, textvariable=self.geometry_info, style='Panel.TLabel', padding=(14, 10)).pack(fill='x')
        self.geometry_chart = Chart(geometry_tab)
        self.geometry_chart.pack(fill='both', expand=True)
        self.geometry_chart.paint = self._draw_geometry
        self.speed_chart = Chart(self.tabs)
        self.tabs.add(self.speed_chart, text='速度规划')
        self.speed_chart.paint = self._draw_speed
        self.split_chart = Chart(self.tabs)
        self.tabs.add(self.split_chart, text='分解结果')
        self.split_chart.paint = self._draw_split
        self._build_table()
        log_tab = ttk.Frame(self.tabs, style='Panel.TFrame')
        self.tabs.add(log_tab, text='运行日志')
        self.log_text = tk.Text(log_tab, wrap='word', background='white', foreground=INK,
                                font=(FONT, 10), borderwidth=0, padx=12, pady=12, state='disabled')
        self.log_text.pack(fill='both', expand=True)
        footer = ttk.Frame(self.root, padding=(18, 5, 18, 10))
        footer.pack(fill='x')
        ttk.Label(footer, textvariable=self.status, style='Muted.TLabel').pack(side='left')
        ttk.Label(footer, text='离线规划 · 未连接 EtherCAT', style='Muted.TLabel').pack(side='right')

    def _build_table(self):
        frame = ttk.Frame(self.tabs, style='Panel.TFrame')
        self.tabs.add(frame, text='周期点表')
        self.page_info = tk.StringVar(value='尚无数据')
        bar = ttk.Frame(frame, padding=8)
        bar.pack(fill='x')
        ttk.Button(bar, text='上一页', command=lambda: self.change_page(-1)).pack(side='left')
        ttk.Button(bar, text='下一页', command=lambda: self.change_page(1)).pack(side='left', padx=5)
        ttk.Label(bar, textvariable=self.page_info).pack(side='left', padx=10)
        self.jump_text = tk.StringVar(value='0')
        ttk.Entry(bar, textvariable=self.jump_text, width=9).pack(side='left')
        ttk.Button(bar, text='跳到周期', command=self.jump_to).pack(side='left', padx=5)
        area = ttk.Frame(frame)
        area.pack(fill='both', expand=True)
        columns = ('k', 'time', 'axis', 'gx', 'gy', 'vx', 'vy', 'laser', 'valid')
        self.table = ttk.Treeview(area, columns=columns, show='headings')
        for key, title, width in zip(columns,
                                     ('周期序号', '时间 / s', '长轴 X / mm', '振镜 X / mm', '振镜 Y / mm', '目标 VX', '目标 VY', '请求/出光', '约束'),
                                     (75, 85, 100, 100, 100, 85, 85, 85, 65)):
            self.table.heading(key, text=title)
            self.table.column(key, width=width, minwidth=60, anchor='center', stretch=False)
        scroll_y = ttk.Scrollbar(area, orient='vertical', command=self.table.yview)
        scroll_x = ttk.Scrollbar(area, orient='horizontal', command=self.table.xview)
        self.table.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        scroll_y.pack(side='right', fill='y')
        scroll_x.pack(side='bottom', fill='x')
        self.table.pack(fill='both', expand=True)
        self.table.tag_configure('failed', foreground='#a94132')

    def _load_initial(self):
        if self.svg_path.exists():
            self.load_file(self.svg_path)
        else:
            self.log('请选择一个纯线 SVG 文件。')

    def read_settings(self):
        values = asdict(self.settings)
        for key, var in self.fields.items():
            try:
                number = float(var.get())
            except ValueError:
                raise ValueError(f'参数 {key} 不是有效数字') from None
            values[key] = number
        if int(values['cycle_us']) != values['cycle_us']:
            raise ValueError('周期必须为整数微秒')
        values['cycle_us'] = int(values['cycle_us'])
        values['flip_y'] = self.flip_y.get()
        settings = Settings(**values)
        settings.validate()
        return settings

    def _dirty(self):
        if self.result is not None:
            self.status.set('参数已修改；当前结果仍对应上次计算，请重新生成')

    def log(self, text):
        self.log_text.configure(state='normal')
        self.log_text.insert('end', datetime.now().strftime('%H:%M:%S')+'  '+text+'\n')
        self.log_text.see('end')
        self.log_text.configure(state='disabled')

    def choose_svg(self):
        initial = PATHS.software_root if PATHS.frozen and self.svg_path == DEFAULT_SVG else self.svg_path.parent
        path = filedialog.askopenfilename(title='导入 SVG', initialdir=initial,
                                           filetypes=[('SVG 矢量图', '*.svg')])
        if path:
            self.load_file(Path(path))

    def load_file(self, path):
        if self.worker and self.worker.is_alive():
            return
        try:
            raw = load_svg(path)
            self.raw, self.svg_path = raw, Path(path).resolve()
            self.path_text.set('内置示例 · '+self.svg_path.name if PATHS.frozen and self.svg_path == DEFAULT_SVG else str(self.svg_path))
            self.result = None
            self.summary.set('SVG 已导入，等待生成周期序列')
            self.log(f'导入：{self.svg_path.name}')
            for note in raw.notes:
                self.log(note)
            self.preview()
            self.show_page()
            self.speed_chart.redraw()
            self.split_chart.redraw()
            self.tabs.select(0)
        except Exception as exc:
            self._error('SVG 导入失败', exc)

    def preview(self):
        if self.raw is None:
            return
        try:
            cfg = self.read_settings()
            drawing = self.raw.scaled(cfg.width_mm, cfg.flip_y, cfg.offset_x_mm, cfg.offset_y_mm)
            lines = []
            for path in drawing.paths:
                parts = []
                for seg in path:
                    u, _ = seg.lookup(max(cfg.tolerance_mm, .01), max_step=.7)
                    parts.append(seg.values(u)[0])
                lines.append(np.concatenate(parts))
            self.preview_drawing, self.preview_lines = drawing, lines
            lo, hi = drawing.bounds()
            kinds = Counter(s.kind for p in drawing.paths for s in p)
            self.geometry_info.set(f'{len(drawing.paths)} 个子路径   ·   {hi[0]-lo[0]:.3f} × {hi[1]-lo[1]:.3f} mm   ·   直线 {kinds["L"]} / 圆弧 {kinds["A"]} / 贝塞尔 {kinds["C"]+kinds["Q"]}')
            self.geometry_chart.redraw()
        except Exception as exc:
            self._error('无法预览', exc)

    def _draw_geometry(self):
        c = self.geometry_chart
        if not self.preview_lines:
            return c.placeholder('导入 SVG 后查看几何路径')
        curves = [('', xy[:, 0], xy[:, 1], INK) for xy in self.preview_lines]
        c.plot((0, 0, c.winfo_width(), c.winfo_height()), '加工坐标中的纯线轨迹', curves, 'X / mm', 'Y / mm', equal=True)

    def _draw_speed(self):
        c = self.speed_chart
        if self.result is None:
            return c.placeholder('生成周期序列后查看速度规划')
        d = self.result.data
        w, h = c.winfo_width(), c.winfo_height()
        c.plot((0, 0, w, h*.55), '目标速度与分解速度',
               [('目标', d['t'], d['target_speed'], INK), ('长轴 |VX|', d['t'], np.abs(d['axis_vx']), ORANGE),
                ('振镜', d['t'], d['galvo_speed'], TEAL)], '时间 / s', 'mm/s')
        acceleration = np.linalg.norm(np.column_stack((np.diff(d['target_vx']), np.diff(d['target_vy']))), axis=1)/self.result.settings.dt
        c.plot((0, h*.55, w, h*.45), '目标速度差分得到的合加速度',
               [('', d['t'][:-1], acceleration, TEAL)], '时间 / s', 'mm/s²')

    def _draw_split(self):
        c = self.split_chart
        if self.result is None:
            return c.placeholder('生成周期序列后查看长轴与振镜分解')
        d = self.result.data
        w, h = c.winfo_width(), c.winfo_height()
        c.plot((0, 0, w, h*.5), '目标与长轴 X 位置',
               [('目标 X', d['t'], d['target_x'], INK), ('长轴 X', d['t'], d['axis_x'], ORANGE)], '时间 / s', 'mm')
        half = self.result.settings.field_half
        c.plot((0, h*.5, w, h*.5), '振镜 XY 与设定视场',
               [('', d['galvo_x'], d['galvo_y'], TEAL)], '振镜 X / mm', '振镜 Y / mm', equal=True,
               rectangle=(-half, half, -half, half))

    def choose_output(self):
        path = filedialog.askdirectory(title='选择结果输出目录', initialdir=self.output_text.get())
        if path:
            self.output_text.set(path)

    def save_settings(self):
        try:
            settings = self.read_settings()
            path = filedialog.asksaveasfilename(title='保存参数', defaultextension='.json', initialfile='轨迹规划参数.json', filetypes=[('JSON 参数', '*.json')])
            if path:
                Path(path).write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
                self.log('参数已保存。')
        except Exception as exc:
            self._error('保存参数失败', exc)

    def load_settings(self):
        path = filedialog.askopenfilename(title='载入参数', filetypes=[('JSON 参数', '*.json')])
        if not path:
            return
        try:
            settings = Settings(**json.loads(Path(path).read_text(encoding='utf-8-sig')))
            settings.validate()
            self.settings = settings
            for key, var in self.fields.items():
                var.set(f'{getattr(settings, key):g}')
            self.flip_y.set(settings.flip_y)
            self.preview()
            self.log('参数已载入；需重新生成结果。')
        except Exception as exc:
            self._error('载入参数失败', exc)

    def start(self):
        if self.worker and self.worker.is_alive():
            return
        try:
            if self.raw is None:
                raise ValueError('请先导入 SVG')
            settings = self.read_settings()
            output_text = self.output_text.get().strip()
            if not output_text:
                raise ValueError('请设置输出目录')
            output = Path(output_text)
            self.preview()
        except Exception as exc:
            return self._error('参数检查失败', exc)
        self.cancel.clear()
        self.progress.set(0)
        self.summary.set('正在生成…')
        self.run_button.configure(state='disabled')
        self.import_button.configure(state='disabled')
        self.example_button.configure(state='disabled')
        self.cancel_button.configure(state='normal')
        self.log(f'开始：宽度 {settings.width_mm:g} mm，速度上限 {settings.speed_mm_s:g} mm/s，周期 {settings.cycle_us} μs。')
        source = self.svg_path
        def work():
            try:
                result = run_pipeline(source, settings, output,
                                      progress=lambda stage, fraction: self.messages.put(('progress', stage, fraction)),
                                      cancelled=self.cancel.is_set)
                self.messages.put(('done', result))
            except InterruptedError as exc:
                self.messages.put(('cancelled', str(exc)))
            except Exception as exc:
                self.messages.put(('error', str(exc), traceback.format_exc()))
        self.worker = threading.Thread(target=work, name='IFOV-planning', daemon=True)
        self.worker.start()

    def _poll(self):
        try:
            while True:
                message = self.messages.get_nowait()
                kind = message[0]
                if kind == 'progress':
                    stage, fraction = message[1:]
                    start, span = {'解析 SVG': (0, 5), '速度规划': (5, 20), 'MPC 分解': (25, 55),
                                   'MPC 末端收敛': (80, 10), '导出周期序列': (90, 9), '完成': (99, 1)}.get(stage, (0, 100))
                    self.progress.set(start+fraction*span)
                    self.status.set(f'{stage}  {fraction:.0%}')
                elif kind == 'done':
                    self.result, self.page = message[1], 0
                    m = self.result.metrics
                    state = '离线约束检查通过' if m['offline_constraints_passed'] else '存在约束不满足的周期'
                    short_state = '离线检查通过' if m['offline_constraints_passed'] else '存在超限或未收敛'
                    self.summary.set(f"{m['samples']:,} 点 · {m['duration_s']:.3f} s\n{short_state}，抑制 {m['suppressed_laser_cycles']} 周期")
                    self.status.set('计算完成，周期序列已导出')
                    try:
                        if asdict(self.read_settings()) != asdict(self.result.settings):
                            self.status.set('计算完成；输入参数已修改，当前结果对应本次开始计算时的参数')
                    except ValueError:
                        self.status.set('计算完成；输入参数已修改，请重新生成以应用修改')
                    self.log(f"完成：{m['samples']:,} 点，{state}。输出：{self.result.output}")
                    self.show_page()
                    self.speed_chart.redraw()
                    self.split_chart.redraw()
                    self.tabs.select(1)
                    self._finished()
                elif kind == 'cancelled':
                    self.status.set('已取消计算')
                    self.summary.set('已取消；本次未发布新的结果')
                    self.log(message[1])
                    self._finished()
                elif kind == 'error':
                    self.log(message[2])
                    self.summary.set('计算失败，请查看运行日志')
                    self.status.set('计算失败')
                    self._finished()
                    if not self.closing:
                        messagebox.showerror('计算失败', message[1], parent=self.root)
        except queue.Empty:
            pass
        if self.closing and not (self.worker and self.worker.is_alive()):
            self.root.destroy()
        else:
            self.root.after(60, self._poll)

    def _finished(self):
        self.run_button.configure(state='normal')
        self.import_button.configure(state='normal')
        self.example_button.configure(state='normal')
        self.cancel_button.configure(state='disabled')

    def show_page(self):
        self.table.delete(*self.table.get_children())
        if self.result is None:
            self.page_info.set('尚无数据')
            return
        d = self.result.data
        total = len(d['t'])
        self.page = min(max(self.page, 0), (total-1)//self.PAGE_SIZE)
        first, end = self.page*self.PAGE_SIZE, min((self.page+1)*self.PAGE_SIZE, total)
        self.page_info.set(f'{first}～{end-1} / {total:,} 点')
        for i in range(first, end):
            valid = bool(d['galvo_in_square'][i] and d['galvo_speed_ok'][i] and d['axis_ok'][i])
            values = [i, f"{d['t'][i]:.6f}"]+[f'{d[key][i]:.5f}' for key in ('axis_x', 'galvo_x', 'galvo_y', 'target_vx', 'target_vy')]
            values += [f"{d['laser_command'][i]}/{d['laser_on'][i]}", '通过' if valid else '超限']
            self.table.insert('', 'end', values=values, tags=() if valid else ('failed',))

    def change_page(self, delta):
        self.page += delta
        self.show_page()

    def jump_to(self):
        try:
            index = int(self.jump_text.get())
            if self.result is None or not 0 <= index < len(self.result.data['t']):
                raise ValueError('周期序号超出范围')
            self.page = index//self.PAGE_SIZE
            self.show_page()
            children = self.table.get_children()
            item = children[index % self.PAGE_SIZE]
            self.table.selection_set(item)
            self.table.see(item)
        except ValueError as exc:
            self._error('无法跳转', exc)

    def open_report(self):
        path = Path(self.output_text.get())/'规划报告.html'
        if path.is_file():
            os.startfile(path)
        else:
            messagebox.showinfo('暂无报告', '先生成周期序列，再打开报告。', parent=self.root)

    def open_output(self):
        path = Path(self.output_text.get())
        if path.is_dir():
            os.startfile(path)
        else:
            messagebox.showinfo('暂无输出', '先生成周期序列，软件会创建输出目录。', parent=self.root)

    def _error(self, title, exc):
        self.log(f'{title}：{exc}')
        messagebox.showerror(title, str(exc), parent=self.root)

    def close(self):
        if self.worker and self.worker.is_alive():
            self.closing = True
            self.cancel.set()
            self.status.set('正在取消计算并关闭…')
        else:
            self.root.destroy()


def launch(svg_path=DEFAULT_SVG, output=DEFAULT_OUTPUT, settings=None):
    if os.name == 'nt':
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    Studio(root, svg_path, output, settings)
    root.mainloop()
