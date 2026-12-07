"""Rerun software acceptance checks and write a self-contained Chinese HTML.

Pass the user-facing acceptance date explicitly; do not infer it from host TZ.
"""
from __future__ import annotations

import argparse
import base64
from collections import Counter
import csv
from datetime import date
from html import escape
import hashlib
import io
import json
from pathlib import Path
import platform
import sys
import time
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT/'上位机前处理'/'轨迹规划软件'
CACHE = ROOT/'agent'/'tmp'/'trajectory_acceptance'
GROUPS = {'GeometryTests': 'SVG 几何解析', 'PlanningTests': '速度规划与采样',
          'PipelineTests': 'MPC 与导出', 'DesktopSmokeTest': '桌面功能冒烟'}
LABELS = {
    'test_relative_repeated_moves_and_close': '相对坐标、隐式重复命令与闭合路径',
    'test_scientific_notation_and_smooth_controls': '科学计数法与光滑曲线控制点反射',
    'test_arc_compact_flags_and_circle_radius': '紧凑圆弧标志与半径一致性',
    'test_arc_radius_correction_and_rotation': '圆弧半径修正与旋转参数',
    'test_exact_curve_extrema_and_transform_order': '贝塞尔极值与变换顺序',
    'test_nested_transform_use_and_hidden_geometry': '组变换、局部引用与隐藏图形',
    'test_reject_unexpanded_visual_effects': '拒绝未展开的裁剪、CSS、文字及图片',
    'test_reject_invalid_path_data': '拒绝缺失参数、非法指令和圆弧标志',
    'test_closed_shapes_and_fill_note': '闭合基本图形与填充提示',
    'test_exact_corner_stops_on_cycle_grid': '折角零速停止并对齐周期网格',
    'test_sample_period_and_zero_rest_ends': '固定采样间隔、端点与首尾零速',
    'test_multi_subpath_travel_never_requests_laser': '多个子路径之间空移不请求出光',
    'test_default_svg_curvature_speed_and_discrete_acceleration': '默认 SVG 的速度与离散加速度约束',
    'test_tight_curve_acceleration_limit': '小半径圆弧的曲率限速',
    'test_offsets_flip_and_bounds': '毫米缩放、偏移与 Y 轴翻转',
    'test_invalid_settings_and_size_guard': '无效参数及采样点数上限',
    'test_cancellation': '速度规划取消',
    'test_reconstruction_and_constraint_gating': '位置/速度重构与末端收敛',
    'test_unsettled_terminal_is_not_reported_as_passed': '末端未收敛时不报告通过',
    'test_failed_constraints_are_visible_and_laser_is_gated': '约束失败可见且关光门控有效',
    'test_exports_time_units_numeric_roundtrip_and_hashes': 'CSV/NPZ 回读、时间戳、精度与哈希',
    'test_cancelled_export_preserves_previous_results': '取消导出时保留已完成的旧结果',
    'test_existing_nc_entry_matches_array_entry': '原 NC 入口与新增数组入口一致',
    'test_mpc_rejects_bad_time_nan_and_laser_state': 'MPC 拒绝异常时序、NaN 和非法激光状态',
    'test_widget_worker_export_and_paging': '隐藏 Tk 窗口、后台计算、导出与分页',
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class RecordedResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.rows, self.starts, self.states, self.details = [], {}, {}, {}

    def startTest(self, test):
        self.starts[test.id()] = time.perf_counter()
        super().startTest(test)

    def addSuccess(self, test):
        self.states[test.id()] = 'PASS'
        super().addSuccess(test)

    def addFailure(self, test, err):
        self.states[test.id()] = 'FAIL'
        self.details[test.id()] = self._exc_info_to_string(err, test)
        super().addFailure(test, err)

    def addError(self, test, err):
        self.states[test.id()] = 'FAIL'
        self.details[test.id()] = self._exc_info_to_string(err, test)
        super().addError(test, err)

    def addSkip(self, test, reason):
        self.states[test.id()] = 'SKIP'
        self.details[test.id()] = reason
        super().addSkip(test, reason)

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self.states[test.id()] = 'FAIL'
            self.details[test.id()] = self._exc_info_to_string(err, test)
        super().addSubTest(test, subtest, err)

    def stopTest(self, test):
        ident = test.id()
        name = ident.rsplit('.', 1)[-1]
        group = ident.split('.')[-2]
        self.rows.append(dict(id=ident, group=GROUPS.get(group, group),
                              title=LABELS.get(name, name), status=self.states.get(ident, 'FAIL'),
                              seconds=round(time.perf_counter()-self.starts[ident], 5),
                              detail=self.details.get(ident, '')))
        super().stopTest(test)


def run_tests():
    sys.path.insert(0, str(APP))
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.discover(str(APP/'tests'), pattern='test_*.py')
    start = time.perf_counter()
    result = unittest.TextTestRunner(stream=stream, verbosity=2, resultclass=RecordedResult).run(suite)
    counts = Counter(row['status'] for row in result.rows)
    return dict(total=result.testsRun, passed=counts['PASS'], failed=len(result.failures)+len(result.errors),
                skipped=len(result.skipped), seconds=round(time.perf_counter()-start, 4),
                successful=bool(result.wasSuccessful() and not result.skipped),
                cases=result.rows, raw_log=stream.getvalue())


def audit():
    from ifov_planner.pipeline import CORE_PATH, CYCLE_COLUMNS, compute, load_core
    from ifov_planner.planning import Settings
    output = APP/'输出结果'/'最新结果'
    info = json.loads((output/'规划信息.json').read_text(encoding='utf-8'))
    cfg = Settings(**info['settings'])
    checks = []
    def check(title, passed, detail, status=None):
        checks.append(dict(id=f'A{len(checks)+1:02d}', title=title,
                           status=status or ('PASS' if passed else 'FAIL'), detail=detail))
    hashes_ok = all((output/name).is_file() and digest(output/name) == value for name, value in info['files'].items())
    check('导出文件 SHA-256', hashes_ok, f"核对元数据中列出的 {len(info['files'])} 个文件，包含 CSV、NPZ、图与规划报告。")
    source = Path(info['source_svg'])
    check('输入 SVG 快照', source.is_file() and digest(source) == info['source_sha256'], source.name)
    check('MPC 源码快照', digest(CORE_PATH) == info['mpc_source_sha256'], info['mpc_source_sha256'])
    with np.load(output/'轨迹数据.npz', allow_pickle=False) as archive:
        data = {key: archive[key].copy() for key in archive.files}
    with (output/'周期序列.csv').open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    with (output/'目标采样.csv').open(encoding='utf-8-sig', newline='') as f:
        target_rows = list(csv.DictReader(f))
    columns = {key: np.array([float(row[key]) for row in rows]) for key in rows[0]}
    n = len(rows)
    check('周期点总数一致', n == len(data['t']) == info['metrics']['samples'] == len(target_rows), f'CSV、目标 CSV、NPZ、规划信息均为 {n:,} 点。')
    check('序号连续且无重复', np.array_equal(columns['cycle_index'], np.arange(n)), f'从 0 到 {n-1:,}。')
    time_us = np.array([int(row['time_us']) for row in rows], dtype=np.int64)
    cycle_us = np.array([int(row['cycle_us']) for row in rows], dtype=np.int64)
    check('整数时间戳与周期', np.array_equal(time_us, np.arange(n)*cfg.cycle_us) and np.all(cycle_us == cfg.cycle_us),
          f'time_us = cycle_index × {cfg.cycle_us} μs；没有跳点或重复时间戳。')
    time_error = float(max(np.max(np.abs(columns['time_s']-data['t'])), np.max(np.abs(data['t']-time_us/1e6))))
    check('秒与微秒时间一致', time_error <= 1e-12, f'最大差异 {time_error:.3e} s。')
    check('全部数值有限', all(np.all(np.isfinite(a)) for a in list(columns.values())+list(data.values())), '逐列检查 CSV 和 NPZ；不含 NaN / Infinity。')
    roundtrip_error = max(float(np.max(np.abs(columns[name]-data[key]))) for name, key in CYCLE_COLUMNS)
    check('周期 CSV 与 NPZ 数值一致', roundtrip_error <= 1e-9, f'18 个对应字段最大绝对差 {roundtrip_error:.3e}，统一判据 ≤ 1e-9。')
    target_keys = [('x_mm', 'target_x'), ('y_mm', 'target_y'), ('vx_mm_s', 'target_vx'), ('vy_mm_s', 'target_vy'), ('laser_request', 'laser_command')]
    target_error = max(float(np.max(np.abs(np.array([float(r[name]) for r in target_rows])-data[key]))) for name, key in target_keys)
    target_times = np.array([int(r['time_us']) for r in target_rows], dtype=np.int64)
    check('目标采样 CSV 与分解输入一致', target_error <= 1e-9 and np.array_equal(target_times, time_us), f'时间戳一致，数值最大差 {target_error:.3e}。')
    binary_names = ['laser_command', 'laser_on', 'galvo_in_square', 'galvo_speed_ok', 'axis_ok']
    check('状态字段只含 0/1', all(np.all(np.isin(data[key], (0, 1))) for key in binary_names) and np.all(np.isin(columns['valid'], (0, 1))), '激光请求/门控、视场、速度、轴约束和 valid。')
    valid = data['galvo_in_square'].astype(bool) & data['galvo_speed_ok'].astype(bool) & data['axis_ok'].astype(bool)
    check('valid 与约束标志一致', np.array_equal(columns['valid'], valid.astype(int)), f'三项约束均通过 {int(np.sum(valid)):,} / {n:,} 周期。')
    expected_laser = data['laser_command'].astype(bool) & valid
    check('激光门控关系一致', np.array_equal(data['laser_on'], expected_laser.astype(int)), 'laser_on = laser_request AND 视场通过 AND 振镜速度通过 AND 轴约束通过。')
    target_speed = np.hypot(data['target_vx'], data['target_vy'])
    stationary = target_speed < 1e-7
    check('静止采样点不请求出光', np.all(data['laser_command'][stationary] == 0), f'检查 {int(np.sum(stationary)):,} 个零速/保持点。')
    check('首尾均关光', all(data[key][idx] == 0 for key in ('laser_command', 'laser_on') for idx in (0, -1)), '起点和最终点的请求、门控输出均为 0。')
    xy = np.column_stack((data['target_x'], data['target_y']))
    position_accel = np.linalg.norm(np.diff(np.vstack((xy[0], xy, xy[-1])), n=2, axis=0)/cfg.dt**2, axis=1)
    velocity_accel = np.hypot(np.diff(data['target_vx']), np.diff(data['target_vy']))/cfg.dt
    max_accel = float(max(np.max(position_accel), np.max(velocity_accel)))
    check('目标离散合加速度', max_accel <= cfg.acceleration_mm_s2*1.00001,
          f'位置二阶差分与速度一阶差分的较大值 {max_accel:.6f} mm/s²；限值 {cfg.acceleration_mm_s2:g} mm/s²（数值容差 1e-5）。')
    speed_limits = np.where(data['laser_command'] == 1, cfg.speed_mm_s, cfg.travel_mm_s)
    check('加工/空移速度约束', np.all(target_speed <= speed_limits*(1+1e-5)), f'最高目标速度 {float(np.max(target_speed)):.6f} mm/s；加工 {cfg.speed_mm_s:g}、空移 {cfg.travel_mm_s:g} mm/s。')
    axis_speed = float(np.max(np.abs(data['axis_vx'])))
    axis_accel = float(np.max(np.abs(data['axis_a'])))
    check('长轴速度约束', axis_speed <= cfg.axis_vmax+1e-9, f'{axis_speed:.6f} ≤ {cfg.axis_vmax:g} mm/s。')
    check('长轴加速度约束', axis_accel <= cfg.axis_amax+1e-9, f'{axis_accel:.6f} ≤ {cfg.axis_amax:g} mm/s²。')
    galvo_x = float(np.max(np.abs(data['galvo_x'])))
    galvo_y = float(np.max(np.abs(data['galvo_y'])))
    check('振镜 X/Y 视场约束', max(galvo_x, galvo_y) <= cfg.field_half+1e-9,
          f'最大 |X|={galvo_x:.6f}、|Y|={galvo_y:.6f} mm；半视场 ±{cfg.field_half:g} mm。')
    galvo_speed = float(np.max(np.hypot(data['galvo_vx'], data['galvo_vy'])))
    check('振镜速度约束', galvo_speed <= cfg.galvo_vmax+1e-9, f'{galvo_speed:.6f} ≤ {cfg.galvo_vmax:g} mm/s。')
    pos_error = float(max(np.max(np.abs(data['target_x']-data['axis_x']-data['galvo_x'])), np.max(np.abs(data['target_y']-data['axis_y']-data['galvo_y']))))
    vel_error = float(max(np.max(np.abs(data['target_vx']-data['axis_vx']-data['galvo_vx'])), np.max(np.abs(data['target_vy']-data['axis_vy']-data['galvo_vy']))))
    check('位置代数重构一致性', pos_error <= 1e-9, f'最大误差 {pos_error:.3e} mm；仅为软件代数关系，不代表实机精度。')
    check('速度代数重构一致性', vel_error <= 1e-9, f'最大误差 {vel_error:.3e} mm/s；仅为软件代数关系。')
    window = max(1, math_ceil(.02/cfg.dt))
    terminal_v = float(np.max(np.abs(data['axis_vx'][-window:])))
    terminal_gv = float(np.max(np.abs(data['galvo_vx'][-window:])))
    terminal_x = float(np.max(np.abs(data['galvo_x'][-window:])))
    settled = terminal_v <= cfg.end_velocity_tolerance and terminal_gv <= cfg.end_velocity_tolerance and terminal_x <= cfg.end_x_tolerance
    check('末 20 ms 收敛窗口', settled and np.all(data['laser_on'][-window:] == 0),
          f'|轴速度|max={terminal_v:.6f} mm/s，|振镜VX|max={terminal_gv:.6f} mm/s，|振镜X|max={terminal_x:.6f} mm；阈值分别 {cfg.end_velocity_tolerance:g}、{cfg.end_velocity_tolerance:g}、{cfg.end_x_tolerance:g}。')
    check('元数据结论与独立复核一致', bool(info['metrics']['offline_constraints_passed']) == bool(np.all(valid) and settled)
          and bool(info['metrics']['terminal_settled']) == bool(settled), '复算逐周期约束与末端阈值，不只读取 passed 标志。')
    start = time.perf_counter()
    replay = compute(source, cfg)
    replay_time = time.perf_counter()-start
    differences = [key for key, value in replay.data.items() if key not in data or not np.array_equal(value, data[key])]
    check('当前源码重算样例', not differences, f"重新计算 {len(replay.data)} 组数组；"+('逐元素完全一致。' if not differences else '不同字段：'+', '.join(differences)))
    baseline = ROOT/'agent'/'tmp'/'trajectory_studio'/'legacy_baseline.npz'
    baseline_info = dict(available=baseline.is_file())
    if baseline.is_file():
        core = load_core()
        nc = core.simulate(core.Config(), CORE_PATH.with_name('position_velocity_joint_mpc_input.nc'))
        with np.load(baseline, allow_pickle=False) as previous:
            mismatch = [key for key in previous.files if key not in nc or not np.array_equal(nc[key], previous[key])]
            baseline_info.update(samples=len(nc['t']), arrays=len(previous.files), sha256=digest(baseline), identical=not mismatch)
        check('修改前 NC 历史基线回归', not mismatch, f"本地历史基线 {baseline_info['samples']:,} 点、{baseline_info['arrays']} 组数组，"+('全部逐元素一致。' if not mismatch else '存在不一致。'))
    else:
        check('修改前 NC 历史基线回归', False, '没有找到本地历史基线，未作前版本比较。', status='SKIP')
    metrics = dict(samples=n, duration_s=float(data['t'][-1]-data['t'][0]), cycle_us=cfg.cycle_us,
                   max_target_speed_mm_s=float(np.max(target_speed)), max_target_accel_mm_s2=max_accel,
                   max_axis_speed_mm_s=axis_speed, max_axis_accel_mm_s2=axis_accel,
                   max_galvo_x_mm=galvo_x, max_galvo_y_mm=galvo_y, max_galvo_speed_mm_s=galvo_speed,
                   terminal_window_axis_speed_mm_s=terminal_v, terminal_window_galvo_x_mm=terminal_x,
                   position_error_mm=pos_error, velocity_error_mm_s=vel_error,
                   enabled_laser_cycles=int(np.sum(data['laser_on'])),
                   suppressed_laser_cycles=int(np.sum((data['laser_command'] == 1) & (data['laser_on'] == 0))),
                   valid_cycles=int(np.sum(valid)), roundtrip_error=roundtrip_error,
                   time_error_s=time_error, replay_seconds=round(replay_time, 4))
    inspector_keys = ['t', 'target_x', 'target_y', 'target_vx', 'target_vy', 'axis_x', 'axis_vx',
                      'galvo_x', 'galvo_y', 'galvo_vx', 'galvo_vy', 'laser_command', 'laser_on']
    inspector = {key: np.round(data[key], 10).tolist() for key in inspector_keys}
    inspector['valid'] = valid.astype(int).tolist()
    inspector['cycle_us'] = cfg.cycle_us
    source_hashes = {str(p.relative_to(APP)): digest(p) for p in sorted(APP.rglob('*.py'))}
    source_hashes[str(CORE_PATH.relative_to(ROOT))] = digest(CORE_PATH)
    return dict(checks=checks, metrics=metrics, original_metadata=info, baseline=baseline_info,
                source_hashes=source_hashes, inspector=inspector, figure_path=output/'规划图.png')


def math_ceil(value):
    import math
    return math.ceil(value)


def html_table(headers, rows, cls=''):
    return '<div class="table-wrap"><table class="'+cls+'"><thead><tr>'+''.join('<th>'+escape(str(h))+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+str(value)+'</td>' for value in row)+'</tr>' for row in rows)+'</tbody></table></div>'


def badge(status):
    return f'<span class="badge {status.lower()}">{dict(PASS="通过", FAIL="未通过", SKIP="未执行")[status]}</span>'


def build_html(report_date, tests, result):
    from ifov_planner import __version__
    import matplotlib
    m, info = result['metrics'], result['original_metadata']
    cfg = info['settings']
    counts = Counter(check['status'] for check in result['checks'])
    success = tests['successful'] and counts['FAIL'] == 0
    result_text = '离线软件验收通过' if success else '离线验收存在未通过项'
    color = 'pass' if success else 'fail'
    cards = [('自动化用例', f"{tests['passed']} / {tests['total']}", f"失败 {tests['failed']} · 跳过 {tests['skipped']}"),
             ('数据独立复核', f"{counts['PASS']} / {len(result['checks'])}", f"未通过 {counts['FAIL']} · 未执行 {counts['SKIP']}"),
             ('周期', f"{m['cycle_us']:,} μs", '本次为 1 ms 离线采样'),
             ('序列点数', f"{m['samples']:,}", 'CSV 每行对应一个周期点'),
             ('序列时长', f"{m['duration_s']:.3f} s", f"{m['samples']-1:,} 个时间间隔"),
             ('出光被约束抑制', str(m['suppressed_laser_cycles']), f"请求与允许均为 {m['enabled_laser_cycles']:,} 周期")]
    cards_html = ''.join(f'<article class="metric"><div>{a}</div><strong>{b}</strong><small>{c}</small></article>' for a, b, c in cards)
    parameters = html_table(['参数', '本次设置', '参数', '本次设置'], [
        ['加工宽度', f"{cfg['width_mm']:g} mm", '目标范围', 'X：0～112 mm；Y：−7～7 mm'],
        ['加工 / 空移速度上限', f"{cfg['speed_mm_s']:g} / {cfg['travel_mm_s']:g} mm/s", '目标合加速度上限', f"{cfg['acceleration_mm_s2']:g} mm/s²"],
        ['曲线离散误差设置', f"{cfg['tolerance_mm']:g} mm", 'MPC 预瞄', f"{cfg['horizon_ms']:g} ms / {info['mpc_config']['Np']} 点"],
        ['半视场', f"±{cfg['field_half']:g} mm", '首尾保持下限', f"{cfg['hold_ms']:g} ms"],
        ['额外末端保持', f"{info['metrics']['extra_end_hold_cycles']:,} 周期 / {info['metrics']['extra_end_hold_cycles']*cfg['cycle_us']/1e6:g} s", 'Y 轴处理', '向上为正；按包围盒中心定位'],
    ])
    numeric = [
        ('目标最高速度', m['max_target_speed_mm_s'], cfg['speed_mm_s'], 'mm/s'),
        ('目标离散合加速度', m['max_target_accel_mm_s2'], cfg['acceleration_mm_s2'], 'mm/s²'),
        ('长轴最大 |VX|', m['max_axis_speed_mm_s'], cfg['axis_vmax'], 'mm/s'),
        ('长轴最大 |AX|', m['max_axis_accel_mm_s2'], cfg['axis_amax'], 'mm/s²'),
        ('振镜最大 |X|', m['max_galvo_x_mm'], cfg['field_half'], 'mm'),
        ('振镜最大 |Y|', m['max_galvo_y_mm'], cfg['field_half'], 'mm'),
        ('振镜最高合速度', m['max_galvo_speed_mm_s'], cfg['galvo_vmax'], 'mm/s'),
        ('末 20 ms 长轴最大 |VX|', m['terminal_window_axis_speed_mm_s'], cfg['end_velocity_tolerance'], 'mm/s'),
        ('末 20 ms 振镜最大 |X|', m['terminal_window_galvo_x_mm'], cfg['end_x_tolerance'], 'mm'),
    ]
    criteria = html_table(['检查项', '独立复算结果', '判定上限', '结果'], [
        [escape(label), f'{value:.6f} {unit}', f'≤ {limit:g} {unit}', badge('PASS' if value <= limit*(1+1e-5) else 'FAIL')]
        for label, value, limit, unit in numeric])
    group_html = ''
    for group in GROUPS.values():
        cases = [row for row in tests['cases'] if row['group'] == group]
        passed = sum(row['status'] == 'PASS' for row in cases)
        rows = [[badge(row['status']), escape(row['title'])+'<code class="test-id">'+escape(row['id'])+'</code>', f"{row['seconds']:.3f} s"] for row in cases]
        group_html += f'<details class="test-group"><summary>{group}<span>{passed} / {len(cases)} 通过</span></summary>'+html_table(['结果', '用例与实际测试 ID', '耗时'], rows)+'</details>'
    checks_html = html_table(['编号', '数据复核项', '证据 / 判据', '结果'], [
        [c['id'], escape(c['title']), escape(c['detail']), badge(c['status'])] for c in result['checks']])
    pending = html_table(['项目', '状态', '需要补充的验收证据'], [
        ['EtherCAT 实际回放', '<span class="badge pending">未执行</span>', '主站读取序列、PDO 映射、WKC、应答序号、DC 同步与实测周期抖动。'],
        ['长轴实际跟随', '<span class="badge pending">未执行</span>', '计数/毫米、坐标符号、零点、实际位置反馈及跟随误差记录。'],
        ['振镜与激光器实测', '<span class="badge pending">未执行</span>', '振镜标定与 XY2-100 波形、激光控制电平、实际光路/出光和联锁验证。'],
        ['窗口视觉与完整交互', '<span class="badge pending">部分完成</span>', '隐藏 Tk 窗口的后台任务/导出/分页已测；可见窗口截图、布局与完整人工操作未验收。'],
        ['独立 EXE 交付', '<span class="badge neutral">当前未提供</span>', '当前为依赖 Python 环境的可双击启动桌面版。'],
        ['Jerk 限制 / 七段 S 曲线', '<span class="badge neutral">当前未实现</span>', '现版本采用限速度、限加速度规划，未限制加加速度。'],
    ])
    hashes = html_table(['代码文件', 'SHA-256'], [[escape(name), '<code>'+value+'</code>'] for name, value in result['source_hashes'].items()])
    image = base64.b64encode(result['figure_path'].read_bytes()).decode('ascii')
    evidence = dict(report_date=report_date, report_type='offline_self_acceptance', software_version=__version__,
                    conclusion=result_text, tests=tests, audits=result['checks'], independently_computed_metrics=m,
                    original_metadata=info, legacy_baseline=result['baseline'], source_hashes=result['source_hashes'],
                    environment=dict(python=platform.python_version(), numpy=np.__version__, matplotlib=matplotlib.__version__, platform=platform.system()),
                    hardware_tests_executed=False, visible_gui_acceptance_completed=False)
    encoded = lambda value: json.dumps(value, ensure_ascii=False, separators=(',', ':')).replace('&', '\\u0026').replace('<', '\\u003c').replace('>', '\\u003e')
    substitutions = dict(
        DATE=report_date, VERSION=__version__, RESULT=result_text, COLOR=color, CARDS=cards_html,
        PARAMETERS=parameters, CRITERIA=criteria, TEST_GROUPS=group_html, CHECKS=checks_html, PENDING=pending,
        HASHES=hashes, IMAGE=image, LOG=escape(tests['raw_log']), TEST_SECONDS=f"{tests['seconds']:.3f}",
        REPLAY_SECONDS=f"{m['replay_seconds']:.3f}", SOURCE_DATE=escape(info['generated_at']),
        PYTHON=platform.python_version(), NUMPY=np.__version__, MATPLOTLIB=matplotlib.__version__,
        POS_ERROR=f"{m['position_error_mm']:.3e}", VEL_ERROR=f"{m['velocity_error_mm_s']:.3e}",
        EVIDENCE=encoded(evidence), CYCLE_DATA=encoded(result['inspector']), LAST=str(m['samples']-1),
    )
    html = TEMPLATE
    for key, value in substitutions.items():
        html = html.replace('@@'+key+'@@', value)
    if '@@' in html:
        raise ValueError('Unreplaced HTML placeholder')
    return html, evidence


TEMPLATE = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>IFOV 轨迹规划软件 · 离线验收报告</title>
<style>
:root{--navy:#173a60;--ink:#22364b;--muted:#62768b;--teal:#087c72;--line:#dce5ed;--paper:#f3f6f9;--amber:#9b6210}*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.75 "Microsoft YaHei","PingFang SC",sans-serif}a{color:#0a6e9c;text-decoration:none}a:hover{text-decoration:underline}
header{background:var(--navy);color:white;padding:42px max(24px,calc((100vw - 1200px)/2));border-bottom:5px solid #12968b}.eyebrow{font-size:12px;letter-spacing:2px;color:#a9d6dd}h1{font-size:32px;line-height:1.35;margin:9px 0 10px}header p{color:#d4e2ee;margin:0}header .meta{margin-top:19px;display:flex;flex-wrap:wrap;gap:9px 24px;font-size:13px}
main{max-width:1248px;margin:auto;padding:28px 24px 56px}.toolbar{display:flex;flex-wrap:wrap;gap:10px;justify-content:space-between;align-items:center;margin-bottom:18px}.toolbar nav{display:flex;flex-wrap:wrap;gap:16px}button{font:inherit;padding:7px 15px;border:1px solid var(--line);border-radius:6px;background:white;color:var(--navy);cursor:pointer}button:hover{background:#e8f2f5}.actions{display:flex;gap:8px}
.conclusion{background:#eaf6f2;border:1px solid #b4dcd1;border-left:5px solid var(--teal);padding:20px 24px;border-radius:8px}.conclusion h2{font-size:22px;color:var(--teal);margin:0 0 5px}.conclusion p{margin:0}.conclusion.fail{background:#fff0ed;border-color:#d69a8e}.conclusion.fail h2{color:#a73f31}.scope-note{margin:11px 0 22px;padding:12px 16px;background:#fff7e6;border:1px solid #eedcb1;border-radius:6px;color:#795d29}
.metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:24px}.metric{background:white;border:1px solid var(--line);border-radius:8px;padding:18px 20px}.metric div{color:var(--muted);font-size:13px}.metric strong{display:block;color:var(--navy);font-size:29px;line-height:1.5;font-variant-numeric:tabular-nums}.metric small{color:var(--muted);font-size:12px}
section{background:white;border:1px solid var(--line);border-radius:9px;margin:18px 0;padding:22px 24px;scroll-margin-top:18px}h2{font-size:20px;margin:0 0 12px;color:var(--navy)}h3{font-size:16px;margin:16px 0 8px}.section-note{color:var(--muted);font-size:13px;margin:0 0 15px}.table-wrap{width:100%;overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:10px 12px;text-align:left;border-bottom:1px solid #e5ecf2;vertical-align:top}th{background:#f3f7fa;color:#50677e;font-weight:600}tbody tr:last-child td{border-bottom:0}td:first-child{min-width:100px}code{font:12px/1.6 Consolas,monospace;overflow-wrap:anywhere}.test-id{display:block;color:#7a8793;font-size:11px;margin-top:3px}.badge{display:inline-block;padding:2px 9px;border-radius:4px;white-space:nowrap;font-size:12px}.pass{background:#e4f5ee;color:#0a7059}.fail{background:#fdeae5;color:#a43f30}.skip,.pending{background:#fff1d6;color:#94600b}.neutral{background:#edf1f5;color:#566b7c}
details{border:1px solid var(--line);border-radius:6px;margin:10px 0;overflow:hidden}summary{cursor:pointer;padding:12px 15px;background:#f7fafc;font-weight:600}summary span{float:right;color:var(--teal);font-size:12px}.test-group .table-wrap{padding:0 7px 6px}pre{margin:0;padding:16px;white-space:pre-wrap;word-break:break-word;font:12px/1.65 Consolas,monospace;background:#f7fafc}.figure{display:block;width:100%;height:auto;border-radius:5px}.legend-note{font-size:13px;color:var(--muted);margin-top:9px}.small-grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}.mini{padding:13px 16px;background:#f5f8fb;border-radius:6px}.mini strong{display:block;color:var(--navy);font-size:18px}ul{padding-left:20px;margin:7px 0}.inspector-controls{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:15px 0}.inspector-controls input[type=range]{flex:1;min-width:180px;accent-color:var(--teal)}input[type=number]{width:100px;font:inherit;border:1px solid var(--line);padding:5px 8px;border-radius:5px}#cycle-summary{font-variant-numeric:tabular-nums;color:var(--teal);font-weight:600}.inspector-values{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}.inspector-values div{padding:12px;background:#f5f8fb;border-radius:5px;min-width:0}.inspector-values small{display:block;color:var(--muted);font-size:12px}.inspector-values strong{display:block;font-size:15px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}.path-preview{width:100%;height:210px;border:1px solid var(--line);border-radius:6px;background:#fbfdff}.path-preview text{font-family:"Microsoft YaHei",sans-serif;font-size:12px;fill:var(--muted)}footer{color:var(--muted);font-size:12px;margin-top:22px;text-align:center}.noscript{padding:10px;background:#fff1d6}.source-meta{font-size:12px;color:var(--muted);overflow-wrap:anywhere}
@media(max-width:800px){header{padding:28px 20px}h1{font-size:26px}main{padding:18px 12px 35px}section{padding:17px 14px}.metrics{grid-template-columns:repeat(2,1fr);gap:10px}.metric{padding:14px}.metric strong{font-size:24px}.small-grid{grid-template-columns:1fr}.inspector-values{grid-template-columns:repeat(2,1fr)}.toolbar{align-items:flex-start}.toolbar nav{gap:8px 14px}summary span{float:none;display:block}.path-preview{height:170px}td,th{padding:8px}.actions{flex-wrap:wrap}}
@media print{@page{size:A4;margin:12mm}body{background:white;font-size:10pt}header{padding:12px 0;color:var(--navy);background:white;border-color:var(--teal)}header p,header .eyebrow{color:var(--muted)}h1{font-size:23px}main{padding:12px 0;max-width:none}.toolbar,.inspector-controls,footer{display:none}.metrics{grid-template-columns:repeat(3,1fr);gap:8px}.metric{padding:10px}.metric strong{font-size:22px}section{padding:12px 0;border:0;border-radius:0;margin:12px 0}h2,summary{break-after:avoid}tr,.metric,.small-grid{break-inside:avoid}details{overflow:visible}th,td{font-size:9pt;padding:6px}pre,code{font-size:8pt}.figure{max-height:175mm;object-fit:contain}.path-preview{height:140px}}
</style></head><body>
<header><div class="eyebrow">IFOV · SOFTWARE ACCEPTANCE</div><h1>轨迹规划软件离线验收报告</h1><p>SVG 导入 → 速度规划 → 固定周期采样 → 现有 MPC 分解 → 周期序列导出</p><div class="meta"><span>复验日期：@@DATE@@（北京时间）</span><span>软件版本：@@VERSION@@ · Python 桌面版</span><span>验收方式：自动化自检 + 独立数据复算</span></div></header>
<main><div class="toolbar"><nav><a href="#overview">结论</a><a href="#limits">数值判据</a><a href="#tests">测试明细</a><a href="#cycles">周期抽查</a><a href="#pending">待验收项</a></nav><div class="actions"><button type="button" id="save-evidence">下载验收证据 JSON</button><button type="button" id="print-report">打印 / 保存 PDF</button></div></div>
<div class="conclusion @@COLOR@@" id="overview"><h2>@@RESULT@@</h2><p>已复验 SVG 到周期点的离线软件链路，逐项检查测试用例、导出数组、整数时间戳、运动约束、门控关系及末端收敛。</p></div>
<p class="scope-note"><strong>验收范围：</strong>本报告确认离线软件与样例数据结果。EtherCAT 实际回放、驱动器跟随、振镜/激光器出光和完整可见窗口交互尚未验收。此结果不代表实机验收通过，也不代替客户签字验收。</p>
<div class="metrics">@@CARDS@@</div>
<section><h2>01 · 输入与验收条件</h2><p class="section-note">样例：07_纯线_折角圆弧测试.svg，含直线、直角/斜角、圆弧与贝塞尔曲线。使用当前工作区代码复算，并与已交付序列比对。</p>@@PARAMETERS@@<p class="source-meta">既有样例导出时间：@@SOURCE_DATE@@；本次复验日期：@@DATE@@。复验不覆盖原有样例文件。</p></section>
<section id="limits"><h2>02 · 数值验收结果</h2><p class="section-note">以下数值由导出 NPZ / CSV 独立复算；不是只读取元数据中的“通过”标志。合加速度同时检查位置二阶差分与速度一阶差分。</p>@@CRITERIA@@<div class="small-grid"><div class="mini">位置代数重构最大误差<strong>@@POS_ERROR@@ mm</strong></div><div class="mini">速度代数重构最大误差<strong>@@VEL_ERROR@@ mm/s</strong></div></div><p class="legend-note">这些误差衡量 target = axis + galvo 的数值一致性；不包含电机、振镜、通信延迟及光学标定误差，不能作为实机加工精度。</p></section>
<section><h2>03 · 轨迹、速度与分解曲线</h2><img class="figure" src="data:image/png;base64,@@IMAGE@@" width="1740" height="1102" alt="目标轨迹、目标和分解速度、长轴位置及振镜视场图"><p class="legend-note">Target：目标；Axis：长轴；Galvo：振镜。末端有额外关光保持段，用于检查 MPC 收敛。长轴可暂时快于目标速度，只要不超过设定轴限速，差额由振镜补偿。</p></section>
<section id="tests"><h2>04 · 自动化用例验收</h2><p class="section-note">本轮实际执行耗时 @@TEST_SECONDS@@ s。每个用例可包含多个子场景；数量按 unittest 测试方法统计。点击组名可查看实际测试 ID。</p>@@TEST_GROUPS@@<details><summary>原始测试日志</summary><pre>@@LOG@@</pre></details></section>
<section><h2>05 · 导出数据独立复核</h2><p class="section-note">核对当前文件快照，并重新计算样例；本轮重算耗时 @@REPLAY_SECONDS@@ s（仅供参考，无性能 SLA 判定）。</p><details><summary>展开全部复核项与判据</summary>@@CHECKS@@</details><p>周期定义：<code>time_us = cycle_index × cycle_us</code>。7,155 个点对应 7,154 个时间间隔，因此末点时间为 7.154 s。各点含长轴、振镜的物理位置/速度与激光请求/门控状态。</p></section>
<section id="cycles"><h2>06 · 按周期抽查</h2><p class="section-note">下方使用本次读取的完整 7,155 行数据快照。图形仅作轨迹定位预览；数值显示取自对应周期，单位与原 CSV 一致。</p><noscript><p class="noscript">启用 JavaScript 后可抽查周期点；上方验收表、图和原始日志无需脚本即可阅读。</p></noscript>
<svg id="trajectory-preview" class="path-preview" viewBox="0 0 1160 210" role="img" aria-label="周期点在目标路径中的位置"><text x="28" y="25">目标轨迹与当前采样点</text><path id="preview-line" fill="none" stroke="#173a60" stroke-width="2"/><circle id="preview-marker" r="6" fill="#07877f" stroke="white" stroke-width="2"/></svg>
<div class="inspector-controls"><button type="button" id="previous-cycle">上一点</button><input type="range" id="cycle-range" min="0" max="@@LAST@@" value="0" aria-label="周期点序号"><button type="button" id="next-cycle">下一点</button><input type="number" id="cycle-number" min="0" max="@@LAST@@" step="1" value="0" aria-label="跳转周期点"></div>
<p id="cycle-summary" aria-live="polite">正在载入周期快照…</p><div class="inspector-values"><div><small>目标 X / Y · mm</small><strong id="target-value">—</strong></div><div><small>长轴 X · mm</small><strong id="axis-value">—</strong></div><div><small>振镜 X / Y · mm</small><strong id="galvo-value">—</strong></div><div><small>目标 VX / VY · mm/s</small><strong id="velocity-value">—</strong></div><div><small>长轴 VX · mm/s</small><strong id="axis-speed-value">—</strong></div><div><small>振镜 VX / VY · mm/s</small><strong id="galvo-speed-value">—</strong></div><div><small>激光请求 / 门控结果</small><strong id="laser-value">—</strong></div><div><small>本周期运动约束</small><strong id="valid-value">—</strong></div></div></section>
<section id="pending"><h2>07 · 尚未完成的验收与版本边界</h2>@@PENDING@@<p class="legend-note">主站回放还需匹配周期、坐标方向、零点、驱动器计数/毫米与振镜码值标定。本次没有发送 EtherCAT 报文，没有触发实际出光。</p></section>
<section><h2>08 · 证据与复现</h2><p>执行环境：Python @@PYTHON@@ / NumPy @@NUMPY@@ / Matplotlib @@MATPLOTLIB@@。本报告已嵌入曲线图片、测试日志、验收证据和周期抽查数据，无需联网。</p><p><a href="README.md">软件使用说明</a> · <a href="输出结果/最新结果/周期序列.csv">原始周期 CSV</a> · <a href="输出结果/最新结果/目标采样.csv">目标采样 CSV</a> · <a href="输出结果/最新结果/规划信息.json">原始规划信息</a> · <a href="输出结果/最新结果/规划报告.html">原始规划报告</a></p><p class="section-note">上述相对链接指向工作区中的原始文件；复制本 HTML 到其他位置后，报告正文与内嵌证据仍可阅读，相对链接可能失效。</p><details><summary>当前代码文件的 SHA-256 快照</summary>@@HASHES@@</details><pre>python -m unittest discover -s tests -v
python trajectory_studio.py --cli

重新生成本验收报告（项目根目录）：
python agent/tools/build_trajectory_acceptance.py --report-date YYYY-MM-DD</pre></section>
<footer>IFOV · 离线软件自检验收 · @@DATE@@ · 无实机出光记录</footer></main>
<script type="application/json" id="acceptance-evidence">@@EVIDENCE@@</script>
<script type="application/json" id="cycle-data">@@CYCLE_DATA@@</script>
<script>
(()=>{'use strict';
const evidence=JSON.parse(document.getElementById('acceptance-evidence').textContent);
const d=JSON.parse(document.getElementById('cycle-data').textContent), last=d.t.length-1;
const el=id=>document.getElementById(id), fmt=v=>Number(v).toFixed(6), pair=(a,b,k)=>fmt(d[a][k])+' / '+fmt(d[b][k]);
const xmin=Math.min(...d.target_x),xmax=Math.max(...d.target_x),ymin=Math.min(...d.target_y),ymax=Math.max(...d.target_y);
const scale=Math.min(1090/Math.max(xmax-xmin,1e-9),145/Math.max(ymax-ymin,1e-9));
const px=x=>580+(x-(xmin+xmax)/2)*scale,py=y=>118-(y-(ymin+ymax)/2)*scale;
let path='';for(let k=0;k<=last;k+=3)path+=(path?'L':'M')+px(d.target_x[k]).toFixed(3)+','+py(d.target_y[k]).toFixed(3);
path+='L'+px(d.target_x[last]).toFixed(3)+','+py(d.target_y[last]).toFixed(3);el('preview-line').setAttribute('d',path);
function show(value){const k=Math.max(0,Math.min(last,Math.round(Number(value)||0)));
el('cycle-range').value=k;el('cycle-number').value=k;
el('cycle-summary').textContent='周期 '+k.toLocaleString('zh-CN')+' / '+last.toLocaleString('zh-CN')+' · '+(k*d.cycle_us).toLocaleString('zh-CN')+' μs · '+(k*d.cycle_us/1e6).toFixed(6)+' s';
el('target-value').textContent=pair('target_x','target_y',k);el('axis-value').textContent=fmt(d.axis_x[k]);
el('galvo-value').textContent=pair('galvo_x','galvo_y',k);el('velocity-value').textContent=pair('target_vx','target_vy',k);
el('axis-speed-value').textContent=fmt(d.axis_vx[k]);el('galvo-speed-value').textContent=pair('galvo_vx','galvo_vy',k);
el('laser-value').textContent=d.laser_command[k]+' / '+d.laser_on[k];el('valid-value').textContent=d.valid[k]?'通过':'未通过';
el('preview-marker').setAttribute('cx',px(d.target_x[k]));el('preview-marker').setAttribute('cy',py(d.target_y[k]));
document.documentElement.dataset.selectedCycle=String(k);}
el('cycle-range').addEventListener('input',e=>show(e.target.value));el('cycle-number').addEventListener('input',e=>show(e.target.value));
el('previous-cycle').addEventListener('click',()=>show(Number(el('cycle-range').value)-1));el('next-cycle').addEventListener('click',()=>show(Number(el('cycle-range').value)+1));
el('save-evidence').addEventListener('click',()=>{const blob=new Blob([JSON.stringify(evidence,null,2)],{type:'application/json;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='IFOV_离线验收证据_'+evidence.report_date+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
const closeAfterPrint=[];el('print-report').addEventListener('click',()=>{document.querySelectorAll('.test-group').forEach(node=>{if(!node.open){closeAfterPrint.push(node);node.open=true;}});window.print();});window.addEventListener('afterprint',()=>{closeAfterPrint.splice(0).forEach(node=>node.open=false);});
show(0);document.documentElement.dataset.reportReady='true';
})();
</script></body></html>'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report-date', required=True, help='验收日期 YYYY-MM-DD，使用用户所在时区日期')
    parser.add_argument('--output', type=Path, default=APP/'验收报告.html')
    args = parser.parse_args()
    date.fromisoformat(args.report_date)
    CACHE.mkdir(parents=True, exist_ok=True)
    print('Running the existing acceptance suite...', flush=True)
    tests = run_tests()
    print(f"Tests: {tests['passed']}/{tests['total']} passed; skipped {tests['skipped']}", flush=True)
    result = audit()
    html, evidence = build_html(args.report_date, tests, result)
    args.output.write_text(html, encoding='utf-8')
    from verify_trajectory_exe import attach_release_summary
    attach_release_summary(args.output)
    (CACHE/'acceptance_evidence.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    (CACHE/'test_log.txt').write_text(tests['raw_log'], encoding='utf-8')
    counts = Counter(c['status'] for c in result['checks'])
    print(json.dumps(dict(report=str(args.output), bytes=args.output.stat().st_size,
                          tests_passed=tests['passed'], tests_total=tests['total'],
                          audits=dict(counts), metrics=result['metrics']), ensure_ascii=False, indent=2))
    return 0 if tests['successful'] and counts['FAIL'] == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
