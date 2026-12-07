"""Adapter for the installed IFOV trajectory planning workbench."""

import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from .job_format import Job, MAX_POINTS

DEFAULT_WORKBENCH = Path('C:/zhangruisong/IFOV/IFOV1/上位机前处理/轨迹规划软件')


def plan_svg(source, width, settings_file=None):
    workbench = Path(os.environ.get('IFOV_PLANNER_ROOT', DEFAULT_WORKBENCH))
    executable = workbench / '发布' / 'IFOV轨迹规划工作台.exe'
    if not executable.is_file():
        raise FileNotFoundError(f'找不到工作台程序：{executable}。可通过 IFOV_PLANNER_ROOT 指定目录。')

    options = {}
    if settings_file:
        options = json.loads(Path(settings_file).read_text(encoding='utf-8-sig'))
        if not isinstance(options, dict):
            raise ValueError('规划参数 JSON 必须是工作台导出的对象')
    if options.get('cycle_us', 1000) != 1000:
        raise ValueError('PLC 作业要求规划参数使用 1000 μs 周期')
    if width is not None:
        options['width_mm'] = width
    options['max_samples'] = min(options.get('max_samples', MAX_POINTS), MAX_POINTS)
    with TemporaryDirectory(prefix='ifov_plan_') as folder:
        directory = Path(folder)
        settings = directory / 'settings.json'
        settings.write_text(json.dumps(options), encoding='utf-8')
        summary = directory / 'summary.json'
        output = directory / 'output'
        args = [str(executable.resolve()), '--cli', '--svg', str(Path(source).resolve()),
                '--settings', str(settings), '--summary-json', str(summary), '--output', str(output)]
        bundled_dlls = getattr(sys, '_MEIPASS', None)
        if bundled_dlls:
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            process = subprocess.Popen(args, creationflags=subprocess.CREATE_NO_WINDOW,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, encoding='utf-8', errors='replace')
        finally:
            if bundled_dlls:
                ctypes.windll.kernel32.SetDllDirectoryW(bundled_dlls)
        with process:
            _, error = process.communicate()
        if not summary.is_file():
            raise RuntimeError(error.strip() or f'工作台未返回规划结果（退出码 {process.returncode}）')
        result = json.loads(summary.read_text(encoding='utf-8'))
        if process.returncode or result.get('status') != 'ok':
            raise ValueError(result.get('error') or f'工作台运行失败（退出码 {process.returncode}）')
        if not result['metrics']['offline_constraints_passed']:
            raise ValueError('MPC 分解未通过运动约束或末端收敛检查')
        return Job.from_csv(output / '周期序列.csv')
