"""EC507 X 轴往复 100 轮。直接运行仅预览；--output-dir 导出 PLC 作业。

--check-plc 只读检查本机 PLC。--run 从终端启动一批，Ctrl+C 请求停止。
--panel 打开现场面板。两个启动入口共用现有 PLC 联动接口和上电工作原点。
每轮从 -100 mm 正向到 +100 mm，再关光返回 -100 mm。单位为 mm、ms、‰。
"""

import argparse
import math
import queue
import signal
import struct
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from tempfile import gettempdir

from ifov_console.job_format import Job, JobPoint
from prepare_fly_galvo_laser import write_job


ROUNDS = 100
HALF_TRAVEL = 100.0
SPEED = 40.0
RAMP_MS = 200
DWELL_MS = 100
MARK_MARGIN_MS = 100
POWER_PERMILLE = 200
POSITION_TOL_MM = 0.02
JOB_MODE = 40


@dataclass(frozen=True)
class Leg:
    name: str
    start: float
    end: float

    @property
    def forward(self):
        return self.end > self.start

    @property
    def motion_ms(self):
        # 两段对称的速度斜坡合计比匀速运行多占用一个斜坡时间。
        return round(1000 * abs(self.end - self.start) / SPEED) + RAMP_MS

    def setpoint(self, tick):
        direction = 1 if self.forward else -1
        if tick <= 0:
            return self.start, 0.0, 0.0
        if tick >= self.motion_ms:
            return self.end, 0.0, 0.0
        remaining = self.motion_ms - tick
        if min(tick, remaining) >= RAMP_MS:
            travel = SPEED * (tick - RAMP_MS / 2) / 1000
            return self.start + direction * travel, direction * SPEED, 0.0
        # 三次平滑速度斜坡及其解析积分。到达端点时速度、加速度均为零。
        u = min(tick, remaining) / RAMP_MS
        travel = SPEED * RAMP_MS / 1000 * (u**3 - u**4 / 2)
        velocity = direction * SPEED * u**2 * (3 - 2*u)
        acceleration = direction * SPEED * 1000 / RAMP_MS * 6*u*(1-u)
        if tick < remaining:
            return self.start + direction * travel, velocity, acceleration
        return self.end - direction * travel, velocity, -acceleration

    def build(self):
        points = []
        for index in range(self.motion_ms + 2 * DWELL_MS + 1):
            tick = index - DWELL_MS
            pos, vel, acc = self.setpoint(tick)
            mark = self.forward and MARK_MARGIN_MS <= tick < self.motion_ms - MARK_MARGIN_MS
            points.append(JobPoint(pos, vel, acc, 0.0, 0.0, int(mark), int(mark), 1, index))
        return Job(1000, points)


APPROACH = Leg("approach", 0.0, -HALF_TRAVEL)
FORWARD = Leg("forward", -HALF_TRAVEL, HALF_TRAVEL)
RETURN = Leg("return", HALF_TRAVEL, -HALF_TRAVEL)


def schedule():
    yield 0, APPROACH
    for number in range(1, ROUNDS + 1):
        yield number, FORWARD
        yield number, RETURN


@dataclass(frozen=True)
class Prepared:
    path: Path | None
    job_id: int
    count: int
    mark_count: int


def prepare(folder):
    result = {}
    for leg in (APPROACH, FORWARD, RETURN):
        payload = leg.build().pack()
        job = Job.unpack(payload)
        path = None
        if folder is not None:
            path = write_job(folder / f"x100_{leg.name}_{job.job_id:08x}.ifov", payload)
        result[leg] = Prepared(path, job.job_id, len(job.points), sum(p.laser for p in job.points))
    return result


def at_rest(status, position):
    return (not status.has(6) and abs(status.lrAxisVel) <= 0.01
            and abs(status.lrAxisPos - position) <= POSITION_TOL_MM)


def beam_off(status):
    return status.has(8) and not status.has(10) and not (status.uiLaserStatus & 0x10)


class PlcBatch:
    def __init__(self, files, report):
        from ifov_console.ads import AdsTransport
        from ifov_console.controller import Controller

        self.control = Controller()
        self.monitor = AdsTransport("", 851)
        self.files = files
        self.cancelled = threading.Event()
        self.command_lock = threading.Lock()
        self.report = report
        self.ack = None
        self.owned = False
        self.origin = None
        self.completed = 0

    def wait(self, label, predicate, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.cancelled.is_set():
                raise InterruptedError("现场已停止")
            while True:
                try:
                    kind, value = self.control.events.get_nowait()
                except queue.Empty:
                    break
                if kind == "error" or kind == "disconnected":
                    raise RuntimeError(value or "ADS 已断开")
                if kind == "runtime_mode" and value.get("error"):
                    raise RuntimeError(value["error"])
                if kind == "ack":
                    self.ack = value
            s = self.control.status
            if self.owned:
                if (not self.control.connected or time.monotonic() - self.control.status_received_at > 0.5
                        or s.uiMode != JOB_MODE or s.udiOwnerSession != self.control.request.udiSession):
                    raise RuntimeError("PLC 回读过期或联动控制权丢失")
                self.check_station_status(s)
                if s.work_origin != self.origin:
                    raise RuntimeError("上电工作原点已变化")
            if predicate(s):
                return
            self.cancelled.wait(0.03)
        raise TimeoutError(label + "超时")

    @staticmethod
    def check_station_status(s):
        ec = s.ethercat
        y = s.axis_y
        if (ec is None or y is None or ec.dev_state or ec.x_wc_invalid or ec.y_wc_invalid
                or ec.galvo_wc_invalid or ec.laser_wc_invalid
                or (s.uiAxisEcState, y.uiEcState, s.uiGalvoEcState, s.uiLaserEcState) != (8, 8, 8, 8)):
            raise RuntimeError("四站 OP 或工作计数器回读失效")
        if not all(map(math.isfinite, (s.lrAxisPos, s.lrAxisVel, y.lrVelocity))):
            raise RuntimeError("轴反馈包含无效数值")
        if s.udiNcError or s.uiCoordinatorFault or s.uiLaserFault or y.has(2) or abs(y.lrVelocity) > 0.01:
            raise RuntimeError(f"机构状态异常：NC={s.udiNcError}，联动={s.uiCoordinatorFault}，激光={s.uiLaserFault}，Y速度={y.lrVelocity}")

    def stop(self):
        with self.command_lock:
            self.cancelled.set()
            c = self.control
            if self.owned and c.connected and c.status.udiOwnerSession == c.request.udiSession:
                c.stop_all()

    def command(self, code, **values):
        with self.command_lock:
            if self.cancelled.is_set():
                raise InterruptedError("现场已停止")
            self.ack = None
            self.control.submit(code, JOB_MODE, **values)
        self.wait(f"命令 {code} 回执", lambda s: self.ack is not None, 4)
        if self.ack["command"] != code or self.ack["result"]:
            raise RuntimeError(f"命令 {code} 回执：{self.ack}")

    def check_recipe(self, *, show_status=False):
        from ifov_console.laser_diagnostics import blockers, read_checks
        from ifov_console.unified_runtime import verify_unified_profile
        from ifov_console.work_travel import work_motion_problem

        verify_unified_profile(self.monitor)
        s = self.monitor.read_status()
        checks = read_checks(self.monitor, s.udiCapabilities)
        if show_status:
            y = s.axis_y
            ec = s.ethercat
            self.report(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  本机 ADS 851  "
                        f"X/Y/振镜/激光 EtherCAT 状态 = {s.uiAxisEcState}/"
                        f"{y.uiEcState if y is not None else '?'}/{s.uiGalvoEcState}/{s.uiLaserEcState}（8 为 OP）")
            if ec is not None:
                self.report(f"主站 DevState=0x{ec.dev_state:04X}  四站 WcInvalid="
                            f"{tuple(map(int, (ec.x_wc_invalid, ec.y_wc_invalid, ec.galvo_wc_invalid, ec.laser_wc_invalid)))}")
            duty = int.from_bytes(self.monitor.read("GVL_IFOV.qLaserDuty", 2), "little")
            self.report(f"X 实际 {s.lrAxisPos:.4f} mm，速度 {s.lrAxisVel:.3f} mm/s，"
                        f"已使能={int(s.has(5))}，上电原点={s.work_origin} mm，加工幅面={s.work_area} mm")
            self.report(f"PLC 激光故障={s.uiLaserFault}，固件状态=0x{s.uiLaserStatus:04X}，"
                        f"功率给定={duty}‰，PLC 关光确认={int(s.has(8))}")
            fields = ("lrFollowingMax", "lrGalvoScaleX", "lrGalvoScaleY", "lrGalvoLimit")
            raw = self.monitor._read_sum([("GVL_IFOV.stConfig." + name, 8) for name in fields])
            values = [struct.unpack("<d", field)[0] for field in raw]
            self.report("整轨预检所用参数：" + "，".join(f"{name}={value:g}" for name, value in zip(fields, values)))
        issues = blockers(checks)
        travel_issue = work_motion_problem(s)
        if travel_issue:
            issues.append(travel_issue)
        if not int.from_bytes(self.monitor.read("GVL_IFOV.xTaskPhasingVerified", 1), "little"):
            issues.append("联动任务时序未验证")
        if issues:
            raise RuntimeError("带光联动未就绪：" + "、".join(issues))
        self.check_station_status(s)
        area, limits, origin = s.work_area, s.axis_limits, s.work_origin
        if area is None or limits is None or origin is None:
            raise RuntimeError("PLC 尚未确认工作原点、加工幅面或有效轴限位")
        if not (area[0] <= -HALF_TRAVEL and area[1] >= HALF_TRAVEL and area[2] <= 0 <= area[3]
                and limits[0] <= origin - HALF_TRAVEL and limits[1] >= origin + HALF_TRAVEL
                and SPEED <= s.lrAxisVmax):
            raise RuntimeError("往复范围或速度超过 PLC 当前配置")
        if s.has(5) or s.has(7) or s.has(13) or not at_rest(s, origin) or not beam_off(s):
            raise RuntimeError("起步要求 X 在工作原点停稳并禁能、振镜输出关闭、联动空闲、PLC 已确认关光")
        if self.origin is not None and origin != self.origin:
            raise RuntimeError("取得控制权时工作原点已变化")
        self.origin = origin

    def play(self, number, leg):
        record = self.files[leg]
        if not at_rest(self.control.status, self.origin + leg.start) or not beam_off(self.control.status):
            raise RuntimeError("上段端点位置、静止或关光反馈不满足")
        if leg == APPROACH:
            self.report("关光定位到 −100 mm")
        else:
            label = "正向，20%" if leg.forward else "反向，关光"
            self.report(f"第 {number}/{ROUNDS} 轮 · {label}")
        self.command(40, sJobFile=str(record.path))

        def loaded(s):
            if s.udiLoadError:
                raise RuntimeError(f"PLC 装载错误 {s.udiLoadError}")
            if not s.has(11) or s.udiPointCount != record.count or s.udiLaserPointCount != record.mark_count:
                return False
            raw = self.monitor.read("MAIN_IFOV.fbLoader.stHeader.udiJobId", 4)
            return int.from_bytes(raw, "little") == record.job_id

        self.wait("核对装载作业", loaded, 8)
        self.command(41)

        def validated(s):
            if s.uiPreflightError:
                raise RuntimeError(f"PLC 整轨预检错误 {s.uiPreflightError}")
            return s.has(12)

        self.wait("整轨预检", validated, 8)
        if leg == APPROACH:
            self.command(10)
            self.wait("X 轴使能", lambda s: s.has(5), 5)
        if not self.control.status.has(5):
            raise RuntimeError("X 轴使能丢失")
        # 操作员确认本批加工许可，实际激光联锁、准备和关断由 PLC 仲裁。
        self.command(42, uiPower=POWER_PERMILLE if leg.forward else 0,
                     uiFlags=6 if leg.forward else 0)
        saw_busy = saw_mark = False

        def completed(s):
            nonlocal saw_busy, saw_mark
            if not s.has(5):
                raise RuntimeError("作业期间 X 轴使能丢失")
            saw_busy |= s.has(13)
            emitting = bool(s.uiLaserStatus & 0x10)
            if (s.has(10) or emitting) and (not leg.forward or s.lrAxisVel <= 0):
                raise RuntimeError("在非正向运动期间观察到激光请求或固件出光反馈")
            if not saw_mark and s.has(13) and s.has(10) and emitting:
                flags, duty = self.monitor._read_sum([("GVL_IFOV.qLaserFlags", 2),
                                                     ("GVL_IFOV.qLaserDuty", 2)])
                if int.from_bytes(flags, "little") & 0x0100:
                    if int.from_bytes(duty, "little") != POWER_PERMILLE:
                        raise RuntimeError("激光功率给定回读与本批 200‰ 不符")
                    saw_mark = True
            if not (saw_busy and not s.has(13) and s.has(14) and s.uiCoordinatorState == 0
                    and s.udiPointIndex == record.count - 1):
                return False
            if leg.forward and not saw_mark:
                raise RuntimeError("本次正向行程未观察到激光请求与固件出光反馈")
            return at_rest(s, self.origin + leg.end) and beam_off(s)

        self.wait("行程完成、端点停稳及关光确认", completed, record.count / 1000 + 10)
        if leg == RETURN:
            self.completed = number

    def run(self):
        c = self.control
        problem = None
        try:
            self.monitor.connect()
            self.check_recipe()
            c.connect("ads", "", 851)
            self.wait("本机控制会话", lambda s: c.connected and c.unified and c.target_is_local, 6)
            c.request_runtime_mode("real")
            self.wait("PLC 真实模式", lambda s: c.runtime_mode == "real" and not c.mode_switching
                      and s is not None and s.has(0), 6)
            self.command(1)
            self.wait("联动控制权", lambda s: s.has(1) and s.uiMode == JOB_MODE
                      and s.udiOwnerSession == c.request.udiSession, 3)
            self.owned = True
            self.check_recipe()
            for number, leg in schedule():
                self.play(number, leg)
            self.command(11)
            self.wait("末端禁能及关光确认", lambda s: not s.has(5) and beam_off(s)
                      and at_rest(s, self.origin - HALF_TRAVEL), 5)
        except Exception as error:
            problem = error
            raise
        finally:
            try:
                self.stop()
                if c.thread is not None:
                    c.disconnect()
                    c.thread.join(8)
                    if c.thread.is_alive():
                        raise RuntimeError("控制会话仍在等待 PLC 停止回执")
                if self.owned:
                    final = self.monitor.read_status()
                    if (final.udiOwnerSession or final.uiMode or final.has(5) or final.has(6)
                            or final.has(7) or final.has(13) or abs(final.lrAxisVel) > 0.01
                            or not beam_off(final)):
                        raise RuntimeError("退出后未确认停稳、禁能、关光及控制权释放")
            except Exception as cleanup_error:
                if problem is not None:
                    raise RuntimeError(f"{problem}。退出检查：{cleanup_error}") from cleanup_error
                raise
            finally:
                self.monitor.close()


def open_panel(files):
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title("IFOV · 飞行轴往复")
    pane = ttk.Frame(root, padding=16)
    pane.pack(fill="both", expand=True)
    ttk.Label(pane, text="X −100 ↔ +100 mm   ·   40 mm/s   ·   100 轮").pack(anchor="w")
    permit = tk.BooleanVar(root, False)
    consent = ttk.Checkbutton(pane, variable=permit, text="允许本批正向行程 20% 激光加工")
    consent.pack(anchor="w", pady=8)
    status = tk.StringVar(root, "等待现场启动")
    ttk.Label(pane, textvariable=status, wraplength=560).pack(anchor="w", pady=6)
    controls = ttk.Frame(pane)
    controls.pack(anchor="w", pady=6)
    messages = queue.Queue()
    active = None

    def stop():
        if active is not None:
            active.stop()
            status.set("已请求停止，等待 PLC 关光和停轴回执")

    def start():
        nonlocal active
        if active is not None or not permit.get():
            status.set("请先确认本批加工许可")
            return
        try:
            active = PlcBatch(files, lambda text: messages.put((False, text)))
        except Exception as error:
            status.set(str(error))
            permit.set(False)
            return
        start_button.state(["disabled"])
        consent.state(["disabled"])
        status.set("核对 PLC 和加工条件")

        def worker():
            result = "已完成 100/100 轮，X 已禁能，PLC 已确认关光"
            try:
                active.run()
            except Exception as error:
                result = f"已完成 {active.completed}/100 轮。{error}"
            messages.put((True, result))

        threading.Thread(target=worker, name="IFOV-X-rounds", daemon=False).start()

    def refresh():
        nonlocal active
        while True:
            try:
                finished, message = messages.get_nowait()
            except queue.Empty:
                break
            status.set(message)
            print(message, flush=True)
            if finished:
                active = None
                permit.set(False)
                consent.state(["!disabled"])
                start_button.state(["!disabled"])
        root.after(75, refresh)

    start_button = ttk.Button(controls, text="启动本批往复", command=start)
    start_button.pack(side="left")
    ttk.Button(controls, text="停止加工", command=stop).pack(side="left", padx=10)
    root.protocol("WM_DELETE_WINDOW", lambda: stop() if active is not None else root.destroy())
    root.after(75, refresh)
    try:
        root.mainloop()
    finally:
        if active is not None:
            active.stop()


def run_with_terminal_stop(batch):
    finished = threading.Event()
    errors = []
    stop_requested = False

    def interrupt(signum, frame):
        nonlocal stop_requested
        stop_requested = True

    def execute():
        try:
            batch.run()
        except Exception as exc:
            errors.append(exc)
        finally:
            finished.set()

    worker = threading.Thread(target=execute, name="IFOV-X-rounds", daemon=False)
    previous = signal.signal(signal.SIGINT, interrupt)
    try:
        worker.start()
        while not finished.wait(0.05):
            if stop_requested and not batch.cancelled.is_set():
                batch.stop()
                batch.report("已请求停止，等待 PLC 确认停轴和关光")
        worker.join()
    finally:
        signal.signal(signal.SIGINT, previous)
    if errors:
        raise errors[0]


def terminal_mode(folder, *, run):
    def report(message):
        print(message, flush=True)

    batch = None
    try:
        batch = PlcBatch({}, report)
        try:
            batch.monitor.connect()
            batch.check_recipe(show_status=True)
        finally:
            batch.monitor.close()
        if not run:
            report("启动条件检查通过。装载作业后仍由 PLC 逐段执行整轨预检。")
            return 0
        if not sys.stdin.isatty():
            raise RuntimeError("启动需在可接收 Ctrl+C 的交互终端确认本批作业")
        report("本批 X 在工作坐标 ±100 mm 往复 100 轮，正向请求 20%，反向关光。")
        if input("输入 START 启动本批，直接回车取消：").strip() != "START":
            report("已取消，完成 0/100 轮")
            return 1
        batch.files = prepare(folder)
        report("Ctrl+C 可请求停止。本批控制权由 PLC 仲裁。")
        run_with_terminal_stop(batch)
        report(f"已完成 {batch.completed}/{ROUNDS} 轮，X 已禁能，PLC 已确认关光")
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        count = batch.completed if batch is not None else 0
        result = f"本批已完成 {count}/{ROUNDS} 轮" if run else "启动检查未通过"
        report(f"{result}。{str(exc) or '操作已取消'}")
        return 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, help="PLC 可读取的本机英文作业目录")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--panel", action="store_true", help="打开现场面板，等待操作员启动")
    mode.add_argument("--check-plc", action="store_true", help="只读检查本机 PLC，不申请控制权")
    mode.add_argument("--run", action="store_true", help="在终端确认并运行同一 PLC 联动作业，Ctrl+C 停止")
    args = parser.parse_args()
    folder = args.output_dir
    if (args.panel or args.run) and folder is None:
        folder = Path(gettempdir()) / "IFOV_X100_jobs"
    if args.check_plc or args.run:
        return terminal_mode(folder, run=args.run)
    files = prepare(folder)
    for leg, record in files.items():
        print(f"{leg.name}: {leg.start:+g} → {leg.end:+g} mm  {record.count} 点  "
              f"{record.mark_count} 个请求点  {POWER_PERMILLE if leg.forward else 0}‰")
        if record.path:
            print(record.path)
    print(f"计划 {ROUNDS} 轮，正向连续请求 {files[FORWARD].mark_count / 1000:.3f} s/轮，回程关光。")
    if args.panel:
        open_panel(files)
    return 0


if __name__ == "__main__":
    sys.exit(main())
