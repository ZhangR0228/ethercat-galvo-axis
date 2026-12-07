#!/usr/bin/env python3
"""IFOV trajectory studio: no arguments opens the desktop application."""
from pathlib import Path
import argparse
import json
import os
import sys


def write_summary(path, result=None, gui=None, error=None):
    if path is None:
        return
    from ifov_planner import __version__
    from ifov_planner.runtime import describe_runtime
    try:
        runtime = describe_runtime()
    except Exception as exc:
        runtime = dict(frozen=bool(getattr(sys, 'frozen', False)), diagnostics_error=str(exc))
    payload = dict(status='error' if error else 'ok', software_version=__version__, runtime=runtime)
    if result is not None:
        payload.update(output=str(result.output), metrics=result.metrics)
    if gui is not None:
        payload['desktop_checks'] = gui
    if error:
        payload['error'] = str(error)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def main():
    # Windowed PyInstaller applications have no standard streams. Libraries and
    # CLI diagnostics still expect writeable stream objects.
    for stream in ('stdout', 'stderr'):
        if getattr(sys, stream) is None:
            setattr(sys, stream, open(os.devnull, 'w', encoding='utf-8'))
    parser = argparse.ArgumentParser(description='SVG 导入 → 速度规划 → 周期采样 → 现有 MPC 分解')
    parser.add_argument('--cli', action='store_true', help='命令行计算；默认打开桌面界面')
    parser.add_argument('--self-check', action='store_true', help='隐藏窗口完成一次桌面自检后退出')
    parser.add_argument('--summary-json', type=Path, help='将计算/自检结果与运行环境写入 JSON')
    parser.add_argument('--svg', type=Path, help='输入 SVG，默认使用纯线折角圆弧示例')
    parser.add_argument('--output', type=Path, help='输出目录，覆盖软件生成的同名结果文件')
    parser.add_argument('--width', type=float, default=112., help='实际轨迹宽度 / mm')
    parser.add_argument('--speed', type=float, default=40., help='加工速度上限 / mm/s')
    parser.add_argument('--acceleration', type=float, default=500., help='目标合加速度上限 / mm/s²')
    parser.add_argument('--cycle-us', type=int, default=1000, help='周期 / μs')
    parser.add_argument('--tolerance', type=float, default=.01, help='曲线自适应离散误差 / mm')
    parser.add_argument('--settings', type=Path, help='读取完整参数 JSON（由界面保存）')
    args = parser.parse_args()
    try:
        from ifov_planner.planning import Settings
        from ifov_planner.pipeline import DEFAULT_SVG, DEFAULT_OUTPUT
        settings = Settings(width_mm=args.width, speed_mm_s=args.speed,
                            acceleration_mm_s2=args.acceleration,
                            cycle_us=args.cycle_us, tolerance_mm=args.tolerance)
        if args.settings:
            settings = Settings(**json.loads(args.settings.read_text(encoding='utf-8-sig')))
        settings.validate()
        if args.cli or args.self_check:
            from ifov_planner.pipeline import run_pipeline
            gui = None
            if args.self_check:
                from ifov_planner.diagnostics import desktop_self_check
                result, gui = desktop_self_check(args.svg or DEFAULT_SVG, args.output or DEFAULT_OUTPUT, settings)
            else:
                result = run_pipeline(args.svg or DEFAULT_SVG, settings, args.output or DEFAULT_OUTPUT)
            write_summary(args.summary_json, result, gui)
            print(json.dumps(result.metrics, ensure_ascii=False, indent=2))
            print(f'输出目录：{result.output}')
            return 0
        from ifov_planner.gui import launch
        launch(args.svg or DEFAULT_SVG, args.output or DEFAULT_OUTPUT, settings)
        return 0
    except Exception as exc:
        write_summary(args.summary_json, error=exc)
        if args.cli or args.self_check:
            print(f'错误：{exc}', file=sys.stderr)
        else:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            hint = '\n\n请将软件放在可写目录，或检查运行日志。' if getattr(sys, 'frozen', False) else '\n\n缺少依赖时请执行：python -m pip install -r requirements.txt'
            messagebox.showerror('轨迹规划软件启动失败', str(exc)+hint)
            root.destroy()
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
