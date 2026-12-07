"""Reuse the existing MPC and export unit-labelled, one-row-per-cycle files."""
from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from datetime import datetime
from functools import lru_cache
import hashlib
from html import escape
import importlib.util
import json
import os
from pathlib import Path
import sys
import time
import uuid

import numpy as np

from . import __version__
from .geometry import load_svg
from .planning import Plan, Settings, plan_drawing
from .runtime import PATHS

SOFTWARE_ROOT = PATHS.software_root
CORE_PATH = PATHS.core
DEFAULT_SVG = PATHS.sample
DEFAULT_OUTPUT = PATHS.output


@lru_cache(maxsize=1)
def load_core():
    if not CORE_PATH.is_file():
        raise FileNotFoundError(f"找不到现有轨迹分解算法：{CORE_PATH}")
    spec = importlib.util.spec_from_file_location('ifov_existing_mpc', CORE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    if not hasattr(module, 'simulate_target'):
        raise RuntimeError("现有 MPC 缺少 simulate_target 数组入口，请使用配套版本")
    return module


@dataclass
class Result:
    plan: Plan
    data: dict
    settings: Settings
    metrics: dict
    mpc_config: dict
    output: Path | None = None


def compute(svg_path, settings, progress=None, cancelled=None):
    start = time.perf_counter()
    settings.validate()
    if progress:
        progress('解析 SVG', 0.)
    drawing = load_svg(Path(svg_path))
    plan = plan_drawing(drawing, settings, progress, cancelled)
    core = load_core()
    cfg = core.Config(Ts=settings.dt, Np=int(np.ceil(settings.horizon_ms/1000/settings.dt)),
                      field_half=settings.field_half, axis_vmax=settings.axis_vmax,
                      axis_amax=settings.axis_amax, galvo_vmax=settings.galvo_vmax)
    extra = 0
    maximum_extra = int(np.ceil(settings.max_end_hold_ms/1000/settings.dt))
    chunk = max(1, int(np.ceil(.5/settings.dt)))
    while True:
        stage = 'MPC 分解' if extra == 0 else 'MPC 末端收敛'
        data = core.simulate_target(cfg, plan.arrays,
                                   progress=(lambda k, n: progress(stage, k/n)) if progress else None,
                                   cancelled=cancelled)
        window = max(1, int(np.ceil(.02/settings.dt)))
        settled = (np.max(np.abs(data['axis_vx'][-window:])) <= settings.end_velocity_tolerance
                   and np.max(np.abs(data['galvo_vx'][-window:])) <= settings.end_velocity_tolerance
                   and np.max(np.abs(data['galvo_x'][-window:])) <= settings.end_x_tolerance)
        if settled or extra >= maximum_extra:
            break
        added = min(chunk, maximum_extra-extra)
        if len(plan.arrays[0])+added > settings.max_samples:
            raise ValueError('末端保持所需的周期点超过上限，请调整参数')
        t, x, y, vx, vy, laser = plan.arrays
        plan.arrays = (np.arange(len(t)+added)*settings.dt,
                       np.r_[x, np.full(added, x[-1])], np.r_[y, np.full(added, y[-1])],
                       np.r_[vx, np.zeros(added)], np.r_[vy, np.zeros(added)],
                       np.r_[laser, np.zeros(added, dtype=int)])
        extra += added
    plan.metrics.update(samples=len(data['t']), duration_s=float(data['t'][-1]),
                        extra_end_hold_cycles=extra, terminal_settled=bool(settled),
                        terminal_axis_v_mm_s=float(data['axis_vx'][-1]),
                        terminal_galvo_x_mm=float(data['galvo_x'][-1]))
    metrics = plan.metrics.copy()
    for key in ('galvo_in_square', 'galvo_speed_ok', 'axis_ok'):
        metrics[key+'_fail_cycles'] = int(np.sum(data[key] == 0))
    metrics.update(
        max_position_reconstruction_error_mm=float(max(np.max(np.abs(data['error_x'])), np.max(np.abs(data['error_y'])))),
        max_velocity_reconstruction_error_mm_s=float(max(np.max(np.abs(data['error_vx'])), np.max(np.abs(data['error_vy'])))),
        max_axis_speed_mm_s=float(np.max(np.abs(data['axis_vx']))),
        max_axis_acceleration_mm_s2=float(np.max(np.abs(data['axis_a']))),
        max_abs_galvo_x_mm=float(np.max(np.abs(data['galvo_x']))),
        max_abs_galvo_y_mm=float(np.max(np.abs(data['galvo_y']))),
        max_galvo_speed_mm_s=float(np.max(data['galvo_speed'])),
        requested_laser_cycles=int(np.sum(data['laser_command'])),
        enabled_laser_cycles=int(np.sum(data['laser_on'])),
        suppressed_laser_cycles=int(np.sum((data['laser_command'] == 1) & (data['laser_on'] == 0))),
        offline_constraints_passed=bool(settled and np.all(data['galvo_in_square'] & data['galvo_speed_ok'] & data['axis_ok'])),
        hardware_validated=False,
        calculation_seconds=round(time.perf_counter()-start, 4),
    )
    return Result(plan, data, settings, metrics, asdict(cfg))


CYCLE_COLUMNS = (
    ('cycle_index', 'k'), ('time_s', 't'),
    ('target_x_mm', 'target_x'), ('target_y_mm', 'target_y'),
    ('target_vx_mm_s', 'target_vx'), ('target_vy_mm_s', 'target_vy'),
    ('axis_x_mm', 'axis_x'), ('axis_vx_mm_s', 'axis_vx'), ('axis_ax_mm_s2', 'axis_a'),
    ('galvo_x_mm', 'galvo_x'), ('galvo_y_mm', 'galvo_y'),
    ('galvo_vx_mm_s', 'galvo_vx'), ('galvo_vy_mm_s', 'galvo_vy'),
    ('laser_request', 'laser_command'), ('laser_on', 'laser_on'),
    ('galvo_in_field', 'galvo_in_square'), ('galvo_speed_ok', 'galvo_speed_ok'), ('axis_ok', 'axis_ok'),
)


def write_csvs(result, directory):
    d = result.data
    keys = [key for _, key in CYCLE_COLUMNS]
    flags = {'k', 'laser_command', 'laser_on', 'galvo_in_square', 'galvo_speed_ok', 'axis_ok'}
    with (directory/'周期序列.csv').open('w', encoding='utf-8', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['cycle_index', 'time_us', 'cycle_us']+[name for name, _ in CYCLE_COLUMNS[1:]]+['valid'])
        for i in range(len(d['t'])):
            values = [int(d[key][i]) if key in flags else format(float(d[key][i]), '.15g') for key in keys[1:]]
            valid = int(d['galvo_in_square'][i] and d['galvo_speed_ok'][i] and d['axis_ok'][i])
            writer.writerow([i, i*result.settings.cycle_us, result.settings.cycle_us]+values+[valid])
    with (directory/'目标采样.csv').open('w', encoding='utf-8', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['cycle_index', 'time_us', 'x_mm', 'y_mm', 'vx_mm_s', 'vy_mm_s', 'laser_request'])
        for i, values in enumerate(zip(*result.plan.arrays)):
            writer.writerow([i, i*result.settings.cycle_us]+[format(float(v), '.15g') for v in values[1:5]]+[int(values[5])])


def write_figure(result, directory):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.patches import Rectangle
    d = result.data
    fig = Figure(figsize=(12, 7.6), layout='constrained', facecolor='#f4f7fa')
    FigureCanvasAgg(fig)
    axes = fig.subplots(2, 2)
    ax = axes[0, 0]
    ax.plot(d['target_x'], d['target_y'], color='#163b65', linewidth=1.2)
    ax.set(title='Target centerline', xlabel='X / mm', ylabel='Y / mm', aspect='equal')
    ax = axes[0, 1]
    ax.plot(d['t'], d['target_speed'], label='Target', color='#163b65')
    ax.plot(d['t'], np.abs(d['axis_vx']), label='Axis |Vx|', color='#de8031', linewidth=.9)
    ax.plot(d['t'], d['galvo_speed'], label='Galvo', color='#138e88', linewidth=.9)
    ax.set(title='Velocity planning and decomposition', xlabel='Time / s', ylabel='Speed / mm/s')
    ax.legend(fontsize=8)
    ax = axes[1, 0]
    ax.plot(d['t'], d['target_x'], label='Target X', color='#163b65')
    ax.plot(d['t'], d['axis_x'], label='Axis X', color='#de8031', linewidth=.9)
    ax.set(title='Long-axis decomposition', xlabel='Time / s', ylabel='Position / mm')
    ax.legend(fontsize=8)
    ax = axes[1, 1]
    ax.plot(d['galvo_x'], d['galvo_y'], color='#138e88', linewidth=.8)
    half = result.settings.field_half
    ax.add_patch(Rectangle((-half, -half), 2*half, 2*half, fill=False, linestyle='--', edgecolor='#b54a45'))
    ax.set(title='Galvo XY and configured field', xlabel='X / mm', ylabel='Y / mm', aspect='equal')
    ax.autoscale_view()
    for ax in axes.ravel():
        ax.grid(alpha=.18)
        ax.set_facecolor('white')
    fig.savefig(directory/'规划图.png', dpi=145)


def write_report(result, directory):
    m, cfg = result.metrics, result.settings
    state = '离线约束检查通过' if m['offline_constraints_passed'] else '存在约束不满足的周期，请调整参数'
    cards = [('采样周期', f'{cfg.cycle_us} μs'), ('周期点数', f"{m['samples']:,}"),
             ('总时长', f"{m['duration_s']:.3f} s"), ('最高目标速度', f"{m['max_target_speed_mm_s']:.3f} mm/s"),
             ('最大离散加速度', f"{m['max_discrete_acceleration_mm_s2']:.3f} mm/s²"),
             ('出光被约束抑制', f"{m['suppressed_laser_cycles']} 周期")]
    cards_html = ''.join(f'<div><span>{label}</span><strong>{value}</strong></div>' for label, value in cards)
    rows = [('振镜视场不满足', m['galvo_in_square_fail_cycles']),
            ('振镜速度不满足', m['galvo_speed_ok_fail_cycles']), ('长轴约束/限幅', m['axis_ok_fail_cycles']),
            ('最大位置重构误差 / mm', f"{m['max_position_reconstruction_error_mm']:.3e}"),
            ('最大速度重构误差 / mm/s', f"{m['max_velocity_reconstruction_error_mm_s']:.3e}"),
            ('末端收敛检查', '通过' if m['terminal_settled'] else '未通过'),
            ('末端长轴速度 / mm/s', f"{m['terminal_axis_v_mm_s']:.6f}"),
            ('额外末端保持周期', m['extra_end_hold_cycles']),
            ('离散校验的额外时间缩放倍数', f"{m['slowdown_factor']:.4f}")]
    table = ''.join(f'<tr><td>{label}</td><td>{value}</td></tr>' for label, value in rows)
    notes = ''.join(f'<li>{escape(note)}</li>' for note in result.plan.drawing.notes)
    html = f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SVG 轨迹规划结果</title>
<style>body{{max-width:1200px;margin:32px auto;padding:0 24px;color:#20364c;background:#f4f7fa;font:15px/1.7 "Microsoft YaHei",sans-serif}}
h1{{font-size:28px}}a{{color:#087c85}}.cards{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}}.cards div,section{{background:white;border:1px solid #dfe6ed;border-radius:8px;padding:18px}}
.cards span{{display:block;color:#63758a}}strong{{font-size:22px}}img{{width:100%;height:auto}}section{{margin:18px 0}}table{{border-collapse:collapse;width:100%}}td{{padding:8px;border-bottom:1px solid #e3e9ee}}.state{{color:{'#087e68' if m['offline_constraints_passed'] else '#aa4530'}}}
</style><body><h1>SVG 轨迹规划与分解结果</h1>
<p>输入：{escape(result.plan.drawing.source.name)} · 宽度 {cfg.width_mm:g} mm · 生成时间 {datetime.now().astimezone().isoformat(timespec='seconds')}</p>
<p class="state">{state}</p><div class="cards">{cards_html}</div>
<section><h2>轨迹与速度</h2><img src="规划图.png" alt="轨迹、速度和分解结果"></section>
<section><h2>检查结果</h2><table>{table}</table></section>
<section><h2>输出文件</h2><p><a href="周期序列.csv">每周期分解序列 CSV</a> · <a href="目标采样.csv">目标采样 CSV</a> · <a href="规划信息.json">参数与校验记录</a> · <a href="轨迹数据.npz">完整数值数组</a></p>
<p>每行对应一个周期。位置单位 mm，速度 mm/s，加速度 mm/s²；time_us 为整数微秒时间戳。laser_request 是规划指令，laser_on 是 MPC 约束门控后的结果。</p></section>
<section><h2>计算范围</h2><p>采用曲率限速、前后向加减速和尖角精确停止；未限制加加速度（jerk）。已检查离散位置二阶差分和速度一阶差分的加速度。静止点与子路径间空移不请求出光。末端会按需延长关光保持，检查长轴速度与振镜 X 偏移是否在阈值内收敛。</p>
<p>结果为离线运动序列，未发送 EtherCAT 报文。主站需匹配周期、坐标、驱动器计数与振镜标定，再实现文件回放。代数重构误差不代表实机跟随精度，离线门控不替代硬件联锁。</p><ul>{notes}</ul></section></body></html>'''
    (directory/'规划报告.html').write_text(html, encoding='utf-8')


def export_result(result, output=DEFAULT_OUTPUT, progress=None, cancelled=None):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    stage = output/('.ifov_stage_'+uuid.uuid4().hex)
    stage.mkdir()
    try:
        if progress:
            progress('导出周期序列', 0.)
        write_csvs(result, stage)
        if cancelled and cancelled():
            raise InterruptedError('已取消导出')
        np.savez_compressed(stage/'轨迹数据.npz', **result.data,
                            cycle_us=np.array(result.settings.cycle_us, dtype=np.int64))
        write_figure(result, stage)
        write_report(result, stage)
        info = dict(schema_version=1, software_version=__version__,
                    generated_at=datetime.now().astimezone().isoformat(timespec='seconds'),
                    source_svg=str(result.plan.drawing.source),
                    source_sha256=hashlib.sha256(result.plan.drawing.source.read_bytes()).hexdigest(),
                    mpc_source_sha256=hashlib.sha256(CORE_PATH.read_bytes()).hexdigest(),
                    settings=asdict(result.settings), mpc_config=result.mpc_config,
                    metrics=result.metrics, notes=result.plan.drawing.notes,
                    coordinates='X: bounds minimum + offset; Y: bounds center + offset; optional Y flip',
                    units=dict(position='mm', velocity='mm/s', acceleration='mm/s^2', time='s', time_us='us'),
                    sample_semantics='position and analytic tangent velocity at t[k]; laser state at this sample',
                    pdo_packed=False, hardware_validated=False,
                    files={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in stage.iterdir()})
        (stage/'规划信息.json').write_text(json.dumps(info, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        if cancelled and cancelled():
            raise InterruptedError('已取消导出')
        # Publish only files generated here; metadata is replaced last.
        for name in ('目标采样.csv', '周期序列.csv', '轨迹数据.npz', '规划图.png', '规划报告.html', '规划信息.json'):
            os.replace(stage/name, output/name)
        result.output = output
        if progress:
            progress('完成', 1.)
    finally:
        # The resolved, owned staging directory is checked before cleanup.
        if stage.resolve().parent == output and stage.name.startswith('.ifov_stage_'):
            for file in stage.iterdir():
                if file.is_file() or file.is_symlink():
                    file.unlink()
            stage.rmdir()
    return result


def run_pipeline(svg_path, settings, output=DEFAULT_OUTPUT, progress=None, cancelled=None):
    return export_result(compute(svg_path, settings, progress, cancelled), output, progress, cancelled)
