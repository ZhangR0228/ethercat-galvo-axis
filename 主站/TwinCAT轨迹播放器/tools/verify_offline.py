"""Run portable offline checks and build a self-contained report and import ZIP.

No ADS, EtherCAT, runtime activation, firmware flashing or physical I/O.
"""
from datetime import datetime, timezone, timedelta
from html import escape
from pathlib import Path
import hashlib
import io
import json
import sys
import time
import unittest

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from build_imports import build, native_evidence_status
from job_format import Job


class RecordingResult(unittest.TextTestResult):
    def startTest(self, test):
        super().startTest(test)
        self.records.append(dict(id=test.id(), status='running'))
        self.current = self.records[-1]
        self.started = time.perf_counter()

    def stopTest(self, test):
        self.current['seconds'] = round(time.perf_counter()-self.started, 6)
        if self.current['status'] == 'running':
            self.current['status'] = 'passed'
        super().stopTest(test)

    def addSuccess(self, test):
        self.current['status'] = 'passed'
        super().addSuccess(test)

    def addFailure(self, test, err):
        self.current['status'] = 'failed'
        super().addFailure(test, err)

    def addError(self, test, err):
        self.current['status'] = 'error'
        super().addError(test, err)

    def addSkip(self, test, reason):
        self.current.update(status='skipped', reason=reason)
        super().addSkip(test, reason)

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self.current['status'] = 'failed'
        super().addSubTest(test, subtest, err)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records = []


TITLES = {
    'test_wire_sizes_and_little_endian_layout': '32/48 字节格式、字节序和点字段',
    'test_default_csv_roundtrip': '示例作业可无损往返解码',
    'test_crc_detects_any_payload_change': '负载修改由 CRC 检出',
    'test_reject_truncation_trailer_and_wrong_format': '拒绝截断、尾部字节与错误格式',
    'test_reject_nan_even_with_recalculated_crc': 'CRC 正确也拒绝 NaN',
    'test_reject_other_period_invalid_flag_and_first_laser': '拒绝错误周期、valid 与首点出光',
    'test_bad_csv_sequence_or_permission_is_not_silently_dropped': '拒绝 CSV 时间断裂与请求冲突',
    'test_exact_row_order_zero_to_last_no_duplicate': '播放器从零到尾点，无跳点或重复',
    'test_abort_wins_and_requires_new_start_edge': '中止优先，保持 Start 不会自动重启',
    'test_writer_or_job_change_trips_before_row_output': '播放中写入或换作业先故障后阻断发布',
    'test_pause_does_not_skip_points': '播放器不取点时索引不前进',
    'test_reset_prepare_pointwise_mark_blank_and_confirm_off': '复位、MO 准备、逐点 MARK/空走、关光回执',
    'test_missing_permit_and_power_zero_cannot_emit': '缺少实时许可或零功率不能发出出光请求',
    'test_revoking_permit_during_mark_forces_off_in_same_scan': '出光过程中撤销许可，当周期即清除输出',
    'test_feedback_freeze_and_link_loss_force_off': '反馈冻结、通信失效时清除激光请求',
    'test_sequence_wrap_and_two_frame_lag': '65535→0 回绕且允许两帧反馈延迟',
    'test_qualifies_with_idle_frame_counter_and_sequence_wrap': '振镜空闲帧计数不变仍可链路就绪、序号回绕',
    'test_stale_flag_and_stopped_ack_trip_before_enable': '振镜过旧标志或 ACK 冻结使链路失效',
    'test_enabled_frame_counter_must_progress': '振镜使能后帧计数须有进展',
    'test_full_7155_point_joint_playback_and_common_index': '7155 点状态机仿真、5143 个请求逐点一致',
    'test_offline_loading_does_not_authorize_machine_start': '离线允许装载，设备未就绪仍拒绝启动',
    'test_motion_only_never_emits_despite_planned_ones': '仅运动模式始终不请求出光',
    'test_stop_aborts_and_does_not_restart': '停止完成报中止，恢复后不自动重启',
    'test_faults_stop_playback_and_latch': '总线/允许/点/跟随故障锁存并阻断播放',
    'test_imports_roundtrip_actual_st_sources': '13 个 TwinCAT XML 对象和 ST 源码哈希一致',
}


def render_report(result, log, sample, points):
    passed = result['successful']
    status = '离线检查通过' if passed else '离线检查失败'
    native_label = '另有本机 XAE 编译证据' if result['native_evidence']['verified'] else '未验证本机 XAE 编译'
    rows = ''.join(
        f'<tr><td>{i+1:02}</td><td>{escape(TITLES.get(r["id"].split(".")[-1], r["id"]))}'
        f'<small>{escape(r["id"])}</small></td><td class="{r["status"]}">{escape(r["status"])}</td></tr>'
        for i, r in enumerate(result['tests']))
    chosen = sorted({0, 251, min(3000,len(points)-1), min(5403,len(points)-1), len(points)-1})
    point_rows = ''.join(f'<tr><td>{i}</td><td>{i*result["sample"]["cycle_us"]/1e6:.3f}</td>'
                         f'<td>{points[i].axis_pos:.6f}</td><td>{points[i].galvo_x:.6f}</td>'
                         f'<td>{points[i].galvo_y:.6f}</td><td>{points[i].laser}</td><td>{points[i].segment}</td></tr>'
                         for i in chosen)
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>IFOV · TwinCAT 接入包离线验证</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f3f5f8;color:#172735;font:16px/1.7 "Segoe UI","Microsoft YaHei",sans-serif}}
main{{max-width:1120px;margin:auto;padding:38px 24px 64px}}header{{margin-bottom:24px}}h1{{font-size:30px;line-height:1.4;margin:12px 0}}
h2{{font-size:21px;margin:0 0 14px}}p{{margin:10px 0}}.tag{{display:inline-block;background:#d9eee7;color:#075a45;padding:3px 12px;border-radius:16px;font-weight:600}}
.meta,small{{color:#536574}}.cards{{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin:24px 0}}
.card,section{{background:white;border:1px solid #dfe6ed;border-radius:12px;padding:22px}}.card b{{display:block;font-size:27px;color:#075a65}}
.card span{{font-size:13px;color:#536574}}section{{margin:18px 0}}.notice{{border-left:4px solid #c48328;background:#fffaf0}}
.flow{{display:flex;gap:10px;align-items:stretch;flex-wrap:wrap}}.flow div{{flex:1;min-width:160px;background:#eaf3f6;padding:14px;border-radius:8px}}
.flow strong{{display:block;color:#075a65}}.table{{overflow:auto}}table{{border-collapse:collapse;width:100%;font-size:14px}}
th,td{{text-align:left;border-bottom:1px solid #e3e9ef;padding:10px 12px;vertical-align:top}}th{{background:#f2f6f8;white-space:nowrap}}
td small{{display:block;font-size:11px;overflow-wrap:anywhere}}code,pre{{font-family:Consolas,monospace;font-size:13px;overflow-wrap:anywhere}}
pre{{white-space:pre-wrap;background:#f2f6f8;padding:14px;border-radius:8px}}a{{color:#076b85}}.passed{{color:#07664c;font-weight:600}}.failed,.error{{color:#a11e2d;font-weight:600}}
li{{margin:7px 0}}.scope{{display:grid;grid-template-columns:1fr 1fr;gap:20px}}footer{{font-size:13px;color:#536574}}
@media(max-width:720px){{main{{padding:24px 14px}}h1{{font-size:25px}}.cards{{grid-template-columns:repeat(2,1fr)}}.scope{{grid-template-columns:1fr}}section{{padding:18px}}}}
</style></head><body><main>
<header><span class="tag">{status} · {native_label}</span>
<h1>数据装载、周期播放与设备联动</h1>
<p>本页记录文件转换与标量 ST 的离线测试。本机 TwinCAT 编译证据、正式工程及接入步骤见接入说明。</p>
<p class="meta">生成：{escape(result['generated_at'])} · <a href="README.txt">接入说明</a> · <a href="离线验证.json">机器可读结果</a> · <a href="source_manifest.json">源码哈希</a></p></header>
<div class="cards"><div class="card"><b>{result['passed']}/{result['run']}</b><span>通过的测试用例</span></div>
<div class="card"><b>{len(points):,}</b><span>周期点 · {sample['cycle_us']} μs</span></div>
<div class="card"><b>{sample['laser_request_points']:,}</b><span>规划出光请求点</span></div>
<div class="card"><b>{sample['mark_intervals']}</b><span>连续加工区间</span></div>
<div class="card"><b>13</b><span>TwinCAT 导入对象</span></div></div>
<section><h2>交付路径</h2><div class="flow">
<div><strong>01 作业转换</strong>CSV → IFOV<br>周期、索引、有效点检查</div>
<div><strong>02 停止时装载</strong>32 字节头 + 48 字节点<br>负载 CRC32 + 全点预检</div>
<div><strong>03 统一周期</strong>每个 1 ms 取一个索引<br>预定位 → 准备 → 播放 → 关光</div>
<div><strong>04 三类命令</strong>NC 长轴 / XY 振镜 / 激光<br>共用 MAIN 中的 stCommand</div></div></section>
<section><h2>验证范围</h2><div class="scope"><div><b>本机已验证</b><ul>
<li>文件编解码、CRC、边界和坏输入拒绝。</li><li>直接解释四个标量 ST 模块：播放器、协调器、激光和振镜链路。</li>
<li>联动仿真完整遍历 7155 点，索引连续，5143 个激光请求逐点一致。</li><li>停止、故障、干运行、回执冻结和序号回绕。</li>
<li>13 个导入对象 XML 回读和源码 SHA-256 一致。</li></ul></div><div><b>仍需目标 TwinCAT 与硬件</b><ul>
<li>目标库兼容性及实际 PLC/NC SAF 相位；本机编译结果单独记录。</li><li>原生文件/指针/数组装载、预检、NC 适配器与 MAIN 的完整运行。</li>
<li>实际 PDO、NC 使能/停稳和振镜就绪；仿真中这些由模拟输入提供。</li><li>真实运动、XY2 波形、MO/PA 边沿、实际出光及光斑轨迹。</li></ul></div></div>
<p>ST 子集解释器不支持的语法直接报错。它不能代替 IEC 编译器，也不是物理时序仿真器。</p></section>
<section class="notice"><h2>现场接入前需要解决的已知项</h2><ol>
<li>本包选择原振镜 8 字节 RxPDO。仓库中的 12 字节补偿开发版不兼容，需要核对板上固件、EEPROM、ESI。</li>
<li>原振镜采用突发 DMA，序号 ACK 和帧计数不能证明每 1 ms 实际执行一点；须测量并验证连续更新能力。</li>
<li>JP4 固件只用合法新序号刷新超时。PLC 根据在线通讯和回执关断，实际硬件联锁仍需接入，物理关断须在目标台架验证。</li>
<li>NC 外部给定退出与 MC_Stop 的交接、停机减速度和真实停止距离须实机验证。</li></ol>
<p>轴/激光允许、功率和标定均默认不满足启动条件；本次没有连接或启动硬件，也没有修改或烧录从站固件。</p></section>
<section><h2>示例数据抽查</h2><p>索引是 0..{len(points)-1}，样本末时刻 {(len(points)-1)*sample['cycle_us']/1e6:.3f} s。
连续请求区间号由 laser_on 生成；文件不包含功率。示例中的请求为离线计划，不能当作实际出光记录。</p>
<div class="table"><table><thead><tr><th>索引</th><th>时间 s</th><th>长轴 mm</th><th>振镜 X mm</th><th>振镜 Y mm</th><th>请求</th><th>区间</th></tr></thead>
<tbody>{point_rows}</tbody></table></div><p>文件：{sample['bytes']:,} 字节 · 负载 CRC32：<code>{sample['payload_crc32']}</code><br>
SHA-256：<code>{sample['job_sha256']}</code></p></section>
<section><h2>测试明细</h2><p>耗时 {result['seconds']:.3f} s。通过数统计测试方法，不把 7155 个采样点重复计为 7155 项测试。</p>
<div class="table"><table><thead><tr><th>#</th><th>检查</th><th>结果</th></tr></thead><tbody>{rows}</tbody></table></div>
<details><summary>原始 unittest 日志</summary><pre>{escape(log)}</pre></details></section>
<section><h2>复现与下一步</h2><pre>python -X utf8 tools/prepare_job.py
python -X utf8 tools/verify_offline.py</pre><p>验证工具只处理本地文件。拿到目标电脑后按 <a href="README.txt">README.txt</a> 添加库和 13 个对象、Build、绑定轴/PDO、填写标定，再分阶段验证。</p>
<p>与 NC 外部给定有关的接口依据：<a href="https://infosys.beckhoff.com/content/1033/tcplclib_tc2_mc2/70079755.html">Beckhoff MC_ExtSetPointGenFeed</a>，
<a href="https://infosys.beckhoff.com/content/1033/tf50x0_tc3_nc_ptp/12186882955.html">外部给定发生器要求</a>。Python 离线测试和 XAE 原生编译分别记录。</p></section>
<footer>本页验证本地文件与状态机；实际轴、PDO、联动运行和物理同步仍需现场验证。</footer>
</main></body></html>'''


def main():
    build(build_archive=False)
    suite = unittest.defaultTestLoader.discover(str(BASE/'tests'), top_level_dir=str(BASE))
    log = io.StringIO()
    started = time.perf_counter()
    result = unittest.TextTestRunner(stream=log, verbosity=2, resultclass=RecordingResult).run(suite)
    elapsed = time.perf_counter()-started
    job_path = BASE/'examples'/'sample.ifov'
    job = Job.unpack(job_path.read_bytes())
    sample = json.loads(job_path.with_suffix('.json').read_text(encoding='utf-8'))
    actual_digest = hashlib.sha256(job_path.read_bytes()).hexdigest()
    if actual_digest != sample['job_sha256']:
        raise ValueError('示例 manifest 与 .ifov 不一致；请先 prepare_job.py')
    source_files = [*sorted((BASE/'plc').rglob('*.st')), *sorted((BASE/'tools').glob('*.py')),
                    *sorted((BASE/'tests').glob('*.py')), BASE/'README.txt']
    summary = dict(generated_at=datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds'),
                   successful=result.wasSuccessful(), run=result.testsRun,
                   passed=sum(r['status']=='passed' for r in result.records),
                   failures=len(result.failures), errors=len(result.errors), skipped=len(result.skipped),
                   seconds=round(elapsed,6), tests=result.records, sample=sample,
                   twincat_compiled=native_evidence_status()['verified'],native_build_executed_this_run=False,
                   native_evidence=native_evidence_status(),native_file_blocks_executed=False, native_nc_blocks_executed=False,
                   full_main_executed=False, hardware_activated=False,
                   scalar_st_executed=['FB_IFOV_Player','FB_IFOV_Coordinator','FB_IFOV_LaserStream','FB_IFOV_GalvoLink'],
                   simulation_inputs=['NC axis readiness/standstill/external-generator feedback',
                                      'Galvo readiness in coordinator integration rig', 'Laser protocol model'],
                   source_sha256={p.relative_to(BASE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files},
                   unittest_log=log.getvalue())
    (BASE/'离线验证.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (BASE/'离线验证报告.html').write_text(render_report(summary,log.getvalue(),sample,job.points),encoding='utf-8')
    build(build_archive=True)
    print(json.dumps(dict(passed=summary['passed'],run=summary['run'],successful=summary['successful'],
                         points=len(job.points),laser_request_points=sample['laser_request_points'],
                         twincat_compiled=summary['twincat_compiled'],hardware_activated=False),ensure_ascii=False))
    if not summary['successful']:
        print(log.getvalue())
        return 1
    return 0


if __name__=='__main__':
    raise SystemExit(main())
