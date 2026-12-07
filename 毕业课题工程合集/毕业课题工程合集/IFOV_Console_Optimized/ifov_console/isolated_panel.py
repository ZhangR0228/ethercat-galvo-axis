"""UI for bounded signal tests in the unified PLC's isolated runtime mode.

The local job preview never commands an axis or galvo. This panel does not
load PLC programs, modify production permissions, or automatically repeat.
"""
import hashlib
import json
import queue
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import ttk, filedialog

from .isolated_signals import validate_signal_job
from .job_format import Job


class IsolatedBenchPanel(ttk.Frame):
    def __init__(self, parent, app, controller=None, confirmation_parent=None, station_problem=None):
        super().__init__(parent)
        self.app = app
        self.controller = controller if controller is not None else app.controller.signals
        self.confirmed = tk.BooleanVar(value=False)
        self.station_problem = station_problem
        self.power_permille = tk.StringVar(value='200')
        self.power_percent = tk.StringVar(value='20%')
        self.identity = tk.StringVar(value='尚未进入统一工程的隔离模式')
        self.communication = tk.StringVar(value='主站 / 激光 OP / 工作计数器：尚未读取')
        self.outputs = tk.StringVar(value='功率、控制字与生产动作通路：尚未读取')
        self.progress_text = tk.StringVar(value='尚未启动测试')
        self.result_text = tk.StringVar(value='选择点射或轨迹信号测试；每次归零后可再次人工启动。')
        self.job_text = tk.StringVar(value='尚未选择本地 .ifov 轨迹（最多 1000 点，周期 1 ms）')
        self.last_result = None
        self.job = None
        self.job_info = None
        self._confirmation_time = None
        self._run_confirmation = None
        self._test_requested = False
        self._station_abort = False
        self._run_kind = None
        self._run_job_info = None
        self._run_power_permille = None
        self.sample_capacity = 6000

        ttk.Label(self, text='激光板实测', style='Head.TLabel').pack(anchor='w', pady=(0, 6))
        ttk.Label(self, text='与真实模式共用统一工程和 ADS 连接，切换经 PLC 确认后生效。\n'
                  '激光器保持断电、激光器端 DB25 拔下、运动轴禁能；本页检查激光 gate / segment 的 PDO 指令与回读。',
                  wraplength=980, justify='left').pack(anchor='w', pady=3)
        ttk.Label(self, text='点射信号最长 5 秒；轨迹最多 1000 点 × 1 ms。\n'
                  '工程持续可用，每次测试须人工启动；单次含准备/关断最长 6 秒，心跳失联 250 ms 终止。\n'
                  'XY 仅预览，不输出轴或振镜指令。',
                  wraplength=980, justify='left').pack(anchor='w', pady=3)
        ttk.Label(self, textvariable=self.identity, wraplength=980).pack(anchor='w', pady=(8, 2))
        ttk.Label(self, textvariable=self.communication, wraplength=980).pack(anchor='w', pady=2)
        ttk.Label(self, textvariable=self.outputs, wraplength=980).pack(anchor='w', pady=2)
        power_row = ttk.Frame(self); power_row.pack(fill='x', pady=(8, 3))
        ttk.Label(power_row, text='功率控制给定 / ‰').pack(side='left', padx=(0, 8))
        self.power_box = ttk.Spinbox(power_row, from_=2, to=1000, increment=1,
                                    textvariable=self.power_permille, width=9)
        self.power_box.pack(side='left', padx=(0, 10))
        ttk.Label(power_row, textvariable=self.power_percent).pack(side='left')
        self.power_permille.trace_add('write', self._power_changed)
        ttk.Label(self, text='整数 2..1000‰（0.2%..100%）。启动时锁存板端功率给定。',
                  wraplength=980).pack(anchor='w', pady=(0, 4))
        declaration_parent = confirmation_parent if confirmation_parent is not None else self
        self.confirm_button = ttk.Checkbutton(declaration_parent,
            text='我确认：激光器已断电且激光器端 DB25 已拔下，运动轴禁能；仅从站供电',
            variable=self.confirmed, command=self.confirm_changed)
        self.confirm_button.pack(anchor='w', pady=(8, 2))
        ttk.Label(declaration_parent, text='声明在本次隔离模式内有效，离开模式、失败或断开后清除；随记录保存，不触发输出或更改真实出光许可。',
                  wraplength=980).pack(anchor='w', pady=(0, 4))

        row = ttk.Frame(self); row.pack(fill='x', pady=5)
        self.start_button = ttk.Button(row, text='点射信号 · 5 秒', command=self.start)
        self.start_button.pack(side='left', padx=(0, 10))
        self.cancel_button = ttk.Button(row, text='取消信号测试', style='Stop.TButton', command=self.cancel)
        self.cancel_button.pack(side='left', padx=(0, 10))
        self.export_button = ttk.Button(row, text='导出本次记录', command=self.export_result)
        self.export_button.pack(side='left')
        row = ttk.Frame(self); row.pack(fill='x', pady=(7, 3))
        self.choose_button = ttk.Button(row, text='选择本地 .ifov 轨迹', command=self.choose_job)
        self.choose_button.pack(side='left', padx=(0, 10))
        self.trajectory_button = ttk.Button(row, text='测试轨迹激光信号', command=self.start_trajectory)
        self.trajectory_button.pack(side='left')
        ttk.Label(self, textvariable=self.job_text, wraplength=980, justify='left').pack(anchor='w', pady=4)
        self.preview = tk.Canvas(self, height=180, background='white', highlightthickness=1,
                                 highlightbackground='#CBD5DF')
        self.preview.pack(fill='x', pady=(3, 6))
        self.preview.bind('<Configure>', lambda event: self.draw_preview())
        self.progress = ttk.Progressbar(self, maximum=self.sample_capacity); self.progress.pack(fill='x', pady=(5, 3))
        ttk.Label(self, textvariable=self.progress_text).pack(anchor='w')
        ttk.Label(self, textvariable=self.result_text, wraplength=980, justify='left').pack(anchor='w', pady=7)
        self.results = ttk.Treeview(self, columns=('result',), show='tree headings', height=5)
        self.results.heading('#0', text='信号检查项'); self.results.heading('result', text='结果')
        self.results.column('#0', width=690); self.results.column('result', width=100)
        self.results.pack(fill='x', pady=4)
        self.draw_preview()
        self.refresh()

    @property
    def active(self):
        return bool(self.controller.connected or self.controller.busy)

    @property
    def ready(self):
        return (self.app.isolation_selected() and not self.app.runtime_switching() and not self.app.closing
                and self.app.controller.runtime_mode == 'isolated'
                and self.controller.connected and not self.controller.busy and not self._test_requested
                and self.controller.state in ('ready', 'completed', 'cancelled', 'failed')
                and not (self.station_problem and self.station_problem())
                and (self.last_result is None or self.last_result.get('final_zero_output') is True))

    def confirm_changed(self):
        self._confirmation_time = datetime.now().astimezone().isoformat() if self.confirmed.get() else None
        self.refresh()

    def selected_power(self):
        text = self.power_permille.get().strip()
        if not text or not text.isascii() or not text.isdecimal():
            raise ValueError('隔离信号测试功率须为 2..1000 ‰ 的整数')
        power = int(text)
        if not 2 <= power <= 1000:
            raise ValueError('隔离信号测试功率须为 2..1000 ‰ 的整数')
        return power

    def _power_changed(self, *_):
        try:
            self.power_percent.set(f'{self.selected_power() / 10:g}%')
        except ValueError:
            self.power_percent.set('请输入 2..1000 的整数')

    def clear_confirmation(self):
        self.confirmed.set(False)
        self._confirmation_time = None

    def accept_mode_confirmation(self, confirmed_at):
        self.confirmed.set(True)
        self._confirmation_time = confirmed_at

    def _entered_mode(self, profile):
        self.last_result = None
        self._run_confirmation = None
        self._run_kind = None
        self._run_job_info = None
        self._run_power_permille = None
        self._test_requested = False
        self.results.delete(*self.results.get_children())
        self.progress['value'] = 0
        self.progress_text.set('尚未启动测试')
        self.identity.set(f"统一工程已识别 · 隔离接口版本 {profile.get('version', '未知')} · PLC 已确认隔离模式")
        self.communication.set('主站 / 激光 OP / 工作计数器：正在读取')
        self.outputs.set('功率、控制字与生产动作通路：正在读取')
        self.result_text.set('隔离模式持续可用；尚未发送测试请求。每次须人工点击，不会自动触发。')

    def _start(self, kind):
        try:
            if not self.confirmed.get():
                raise RuntimeError('请先确认本次隔离模式的物理隔离状态')
            issue = self.station_problem() if self.station_problem else None
            if issue:
                raise RuntimeError(issue)
            if not self.ready:
                raise RuntimeError('请等待隔离工程就绪和上一测试输出归零；不排队或自动重试')
            if kind == 'trajectory' and self.job is None:
                raise RuntimeError('请先选择并校验本地 .ifov 轨迹')
            power = self.selected_power()
            accepted = (self.controller.start_pulse(power_permille=power) if kind == 'pulse'
                        else self.controller.start_trajectory(self.job, power_permille=power))
            if accepted is False:
                raise RuntimeError('本次请求未被接受；请查看状态，不会自动重试')
            if self._confirmation_time is None:
                self._confirmation_time = datetime.now().astimezone().isoformat()
            self._run_confirmation = self._confirmation_time
            self._run_kind = kind
            self._run_power_permille = power
            self._run_job_info = dict(self.job_info) if kind == 'trajectory' else None
            self._test_requested = True
            self._station_abort = False
            self.last_result = None
            self.results.delete(*self.results.get_children())
            self.progress['value'] = 0
            self.progress_text.set('等待 PLC 开始本次信号测试')
            self.result_text.set(f'已提交本次信号测试，功率控制给定 {power} ‰（{power / 10:g}%）；等待采样与最终零输出回读。不会自动重复。')
            self.app.notice.set('隔离信号测试已提交；可随时取消。')
        except Exception as error:
            self.app.error(error)
        self.refresh()

    def start(self):
        self._start('pulse')

    def start_trajectory(self):
        self._start('trajectory')

    def choose_job(self):
        if self.controller.busy or self.app.runtime_switching():
            self.app.error('测试进行中，不能更换轨迹')
            return
        path = filedialog.askopenfilename(title='选择本地隔离信号轨迹（不运动）',
                                          filetypes=[('IFOV 轨迹', '*.ifov')])
        if path:
            self.load_preview(path)

    def load_preview(self, path):
        if self.controller.busy or self.app.runtime_switching():
            self.app.error('测试进行中，不能更换轨迹')
            return
        try:
            raw = Path(path).read_bytes()
            job = validate_signal_job(Job.unpack(raw))
            self.job = job
            self.job_info = dict(path=str(Path(path).resolve()), sha256=hashlib.sha256(raw).hexdigest(),
                                 points=len(job.points), cycle_us=job.cycle_us,
                                 axis_and_galvo_outputs=False)
            marked = sum(point.laser for point in job.points)
            axes = [point.axis_pos for point in job.points]
            self.job_text.set(f'{Path(path).name} · {len(job.points)} 点 / {len(job.points)} ms · gate 有效 {marked} 点\n'
                              f'文件长轴范围 {min(axes):g}～{max(axes):g} mm（不运动）；下图为文件振镜 X/Y（不输出）')
            self.app.notice.set('轨迹文件已校验并预览；没有发送控制请求。')
        except Exception as error:
            self.job = None
            self.job_info = None
            self.job_text.set('轨迹未通过校验，请重新选择 .ifov 文件')
            self.app.error(error)
        self.draw_preview()
        self.refresh()

    def draw_preview(self):
        canvas = self.preview
        canvas.delete('all')
        width, height = max(canvas.winfo_width(), 350), max(canvas.winfo_height(), 180)
        canvas.create_text(12, 12, anchor='nw', text='文件 X/Y 预览 · 橙色 = gate 有效，灰色 = gate 关闭 · 无运动输出',
                           fill='#203344', font=('Microsoft YaHei UI', 9))
        if self.job is None:
            canvas.create_text(width / 2, height / 2, text='选择轨迹后显示指令路径', fill='#64778A')
            return
        xs = [p.galvo_x for p in self.job.points]; ys = [p.galvo_y for p in self.job.points]
        xmin, xmax, ymin, ymax = min(xs), max(xs), min(ys), max(ys)
        scale = min((width - 80) / max(xmax - xmin, 1e-9), (height - 75) / max(ymax - ymin, 1e-9))
        centerx, centery = (xmin + xmax) / 2, (ymin + ymax) / 2
        coordinates = [(width / 2 + (x - centerx) * scale, (height + 20) / 2 - (y - centery) * scale)
                       for x, y in zip(xs, ys)]
        for index in range(1, len(coordinates)):
            color = '#C26C1B' if self.job.points[index].laser else '#A6B4C0'
            canvas.create_line(*coordinates[index - 1], *coordinates[index], fill=color, width=2)
        x, y = coordinates[0]
        canvas.create_oval(x - 4, y - 4, x + 4, y + 4, fill='#157A87', outline='')
        canvas.create_text(12, height - 9, anchor='sw', text=f'X {xmin:g}～{xmax:g} mm    Y {ymin:g}～{ymax:g} mm',
                           fill='#52687B', font=('Microsoft YaHei UI', 9))

    def cancel(self):
        self.controller.cancel()
        self.app.notice.set('已请求取消隔离信号测试；等待零输出回读或错误报告。')
        self.refresh()

    def leave_page(self):
        if self.controller.busy or self._test_requested:
            self.controller.cancel()
            self.app.notice.set('已离开隔离测试页，正在取消当前测试；统一连接保持。')

    def refresh(self):
        if self.controller.busy and self.station_problem and not self._station_abort:
            issue = self.station_problem()
            if issue:
                self._station_abort = True
                self.controller.cancel()
                self.app.notice.set(f'板端测试正在取消。{issue}')
        ready = self.ready
        switching = self.app.runtime_switching()
        confirming = (self.app.controller.connected and self.app.controller.unified
                      and not switching and not self.controller.busy and not self.app.closing)
        self.confirm_button.configure(state='normal' if confirming else 'disabled')
        enabled = ready and self.confirmed.get()
        self.start_button.configure(state='normal' if enabled else 'disabled')
        self.trajectory_button.configure(state='normal' if enabled and self.job is not None else 'disabled')
        self.choose_button.configure(state='disabled' if self.controller.busy or switching or self.app.closing else 'normal')
        self.power_box.configure(state='disabled' if self.controller.busy or self._test_requested or switching or self.app.closing else 'normal')
        self.cancel_button.configure(state='normal' if self.active and not self.app.closing else 'disabled')
        self.export_button.configure(state='normal' if self.last_result is not None else 'disabled')

    def _snapshot(self, snapshot):
        if not snapshot:
            return
        cycles = int(snapshot.get('cycles', 0))
        self.progress['value'] = min(self.sample_capacity, max(0, cycles))
        self.progress_text.set(f"本次采样 {cycles} / {self.sample_capacity} 周期上限    PLC 状态 {snapshot.get('state', '未知')} / 错误 {snapshot.get('error', '未知')}")
        self.communication.set('主站状态 {master}    激光 EtherCAT {op}（8 = OP）    WC {wc}（0 = 有效）'.format(
            master=snapshot.get('master', '未知'), op=snapshot.get('op', '未知'), wc=snapshot.get('wc', '未知')))
        flags = snapshot.get('flags')
        flags_text = f'0x{flags:04X}' if isinstance(flags, int) else '未知'
        permissions = {key: snapshot.get(key) for key in
                       ('permission_motion', 'permission_request', 'permission_effective')}
        permission_text = '未取得完整读数'
        if all(value is not None for value in permissions.values()):
            permission_text = '读数均为 0' if all(value == 0 for value in permissions.values()) else '发现非零读数'
        active_power = snapshot.get('active_power')
        active_text = f'{active_power} ‰' if type(active_power) is int else '未知'
        self.outputs.set(f"功率给定 {snapshot.get('duty', '未知')} ‰    本次锁存 {active_text}    控制字 {flags_text}    生产动作通路：{permission_text}")

    def pump(self, *, refresh=True):
        import time
        latest_snapshot = None
        deadline = time.monotonic() + .008
        try:
            for _ in range(128):
                if time.monotonic() >= deadline:
                    break
                try:
                    kind, data = self.controller.events.get_nowait()
                except queue.Empty:
                    break
                if kind == 'connected':
                    latest_snapshot = None
                    profile = data.get('profile', {})
                    capacity = profile.get('cycles')
                    if type(capacity) is int and capacity > 0:
                        self.sample_capacity = capacity
                        self.progress['maximum'] = capacity
                    self._entered_mode(profile)
                    self.app.notice.set('PLC 已确认隔离模式；可人工启动点射或轨迹信号测试，不会自动触发。')
                    self.app.log('统一工程隔离模式已确认；共用原连接，尚未触发输出测试')
                elif kind in ('state', 'progress'):
                    latest_snapshot = data.get('snapshot', {}) if kind == 'state' else data
                    if kind == 'state' and data.get('phase') in ('cancelled', 'disconnected'):
                        if self._test_requested and self.last_result is None:
                            self.result_text.set('测试已取消或断开；未取得完整通过结果。保留最后回读，不会自动重试。')
                elif kind == 'result':
                    self.last_result = dict(data, operator_isolation_confirmation={
                        'confirmed_at': self._run_confirmation,
                        'confirmed_for_this_run': self._test_requested and self._run_confirmation is not None,
                        'statement': 'Laser body powered off, DB25 disconnected at the laser after power off, '
                                     'motion axes disabled; only the EtherCAT slave remains powered.',
                        'source': 'Operator declaration for this isolated mode entry; not independently measured',
                    }, ui_test_kind=self._run_kind, local_job=self._run_job_info,
                        ui_selected_power_permille=self._run_power_permille)
                    self._test_requested = False
                    latest_snapshot = data.get('after', {})
                    self.results.delete(*self.results.get_children())
                    checks = data.get('checks', {})
                    for name, passed in checks.items():
                        self.results.insert('', 'end', text=CHECK_LABELS.get(name, name), values=('通过' if passed else '未通过',))
                    passed = sum(bool(value) for value in checks.values())
                    zero = data.get('final_zero_output') is True
                    outcome = 'PDO 信号检查通过' if data.get('successful') and zero else '测试未通过或已取消'
                    if not data.get('successful') or not zero:
                        self.clear_confirmation()
                    zero_text = '已确认' if zero else '未确认，不能判定输出已经归零'
                    detail = ('\n原因：' + str(data['error'])) if data.get('error') else ''
                    selected = f'{self._run_power_permille} ‰' if self._run_power_permille is not None else '未知'
                    latched = data.get('latched_power_permille')
                    latched_text = f'{latched} ‰' if type(latched) is int else '未知'
                    self.result_text.set(f'{outcome}：{passed}/{len(checks)} 项。选定功率 {selected}，PLC 锁存 {latched_text}；结束后零输出回读：{zero_text}。\n'
                        '仅检查指令与从站 PDO；未测量引脚波形、实际出光或电气关断，无轴/振镜运动。\n'
                        '工程仍就绪且归零后，可再次人工点击；不会自动连续测试。' + detail)
                    self.app.notice.set(outcome + '；请查看本次隔离记录。')
                    self.app.log(f'隔离信号测试：{outcome}，{passed}/{len(checks)} 项')
                elif kind == 'error':
                    self.clear_confirmation()
                    self.result_text.set('测试/连接失败：' + str(data) + '\n不会自动重试；可导出已取得的本次记录。')
                    self.app.error(data)
                elif kind == 'disconnected':
                    self.clear_confirmation()
                    if self._test_requested and self.last_result is None:
                        self.result_text.set('连接已断开，未取得本次请求的完整测试结果；不会自动重新执行。')
                    self._test_requested = False
                    self.identity.set('已退出隔离模式 · 以下为最后一次 PDO 回读')
                    self.app.log('已退出隔离模式；连接状态以顶部统一连接为准')
            if latest_snapshot is not None:
                self._snapshot(latest_snapshot)
        finally:
            if refresh:
                self.refresh()

    def export_result(self):
        if self.last_result is None:
            return
        path = filedialog.asksaveasfilename(title='导出本次隔离信号测试记录', defaultextension='.json',
                                          filetypes=[('JSON 记录', '*.json')])
        if path:
            try:
                Path(path).write_text(json.dumps(self.last_result, ensure_ascii=False, indent=2), encoding='utf-8')
            except OSError as error:
                self.app.error(error)


CHECK_LABELS = {
    'cycle_1ms': '1 ms 实际采样周期',
    'capture_count': '本次采样数量符合预期',
    'time_monotonic': '采样时间单调递增',
    'scan_gap_bounded': '周期时间间隔在范围内',
    'communication_ok': '采样中主站、激光 OP 与工作计数器正常',
    'sequence_contiguous': '发送序号连续',
    'command_pattern': 'gate 与 segment 指令符合本次计划',
    'selected_duty': '有效区间功率给定符合本次选定值',
    'latched_power': 'PLC 锁存功率符合本次选定值',
    'ready_before_gate': 'gate 请求前从站已就绪',
    'no_firmware_fault': '从站未报告固件故障',
    'final_tail_zero': '结束采样的控制输出归零',
    'final_feedback_off': '结束时从站反馈已关闭',
    'ack_progress': '从站回执推进',
    'stable_on_feedback': '较长 gate 区间收到稳定输出状态反馈',
}
