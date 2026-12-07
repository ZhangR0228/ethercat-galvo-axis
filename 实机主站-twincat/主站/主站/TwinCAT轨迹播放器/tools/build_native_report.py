"""Create a local acceptance report from actual build and regression evidence."""
from datetime import datetime, timezone, timedelta
from html import escape
from pathlib import Path
import json

BASE=Path(__file__).resolve().parents[1]


def main():
    native=json.loads((BASE/'native_validation'/'native_manifest.json').read_text(encoding='utf-8'))
    offline=json.loads((BASE/'离线验证.json').read_text(encoding='utf-8'))
    sample=json.loads((BASE/'examples'/'sample.json').read_text(encoding='utf-8'))
    assert native['native_build_verified'] and native['last_build_info']==0
    assert offline['successful'] and offline['run']==24
    date=datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d %H:%M %Z')
    rows=[('作业转换器','tools/prepare_job.py','检查 CSV 周期、索引和有效性，生成固定记录和 CRC32。'),
          ('数据装载器','FB_IFOV_FileLoader','空闲时异步读取文件；分块 CRC、点检查、尾字节检查，成功后发布 Ready。'),
          ('整轨迹预检','FB_IFOV_Preflight','按锁存的标定和行程检查所有点，给出错误号和坏点索引。'),
          ('统一周期播放器','FB_IFOV_Player','每个 1 ms 发布一个索引；锁定作业，防止播放中换数。'),
          ('三类设备协调器','FB_IFOV_Coordinator','预定位、准备、播放、收尾、释放、中止和故障锁存。'),
          ('设备接口','FB_IFOV_NcAdapter / GalvoLink / LaserStream','NC 外部位置给定、原版振镜 PDO、激光 MO/请求与回执检查。')]
    module_rows=''.join(f'<tr><td>{escape(a)}</td><td><code>{escape(b)}</code></td><td>{escape(c)}</td></tr>' for a,b,c in rows)
    controls=[('sJobFile / xLoad','指定目标机本地 .ifov，给装载脉冲。'),('xJobReady / udiLoadError','确认完整装载与格式校验通过。'),
              ('udiPreviewIndex / stPreview','查看任意已装载点，预览不向设备发命令。'),('stConfig / xValidate','填写实测参数后预检，并锁存配置。'),
              ('xReset','清故障，等待激光关光回执；协调器故障可能需要第二次复位。'),
              ('xAxisEnable / xMotionPermit','设备接入、标定和条件确认后由操作者启用。'),
              ('xLaserMode / xLaserPermit / uiPowerSet','加工模式与功率；默认关闭、功率为 0。'),
              ('xStart / xStop','人工开始和停止；恢复通信不会自动重启。')]
    control_rows=''.join(f'<tr><td><code>{escape(a)}</code></td><td>{escape(b)}</td></tr>' for a,b in controls)
    fields=native['packed_layouts']['ST_IFOV_Point']['fields']
    layout_rows=''.join(f'<tr><td><code>{escape(name)}</code></td><td>{v["bits"]//8}</td><td>{v["offset"]//8}</td></tr>' for name,v in fields.items())
    report=f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>IFOV TwinCAT 联动工程 · 工程验收</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f2f5f8;color:#182c3a;font:16px/1.7 "Segoe UI","Microsoft YaHei",sans-serif}}
main{{max-width:1160px;margin:auto;padding:34px 24px 60px}}h1{{font-size:30px;line-height:1.4}}h2{{font-size:21px;margin:0 0 12px}}
p{{margin:10px 0}}section,.card{{background:white;border:1px solid #dce5ed;border-radius:12px;padding:22px}}section{{margin:20px 0}}
.badge{{background:#dcefe6;color:#0a5e48;display:inline-block;padding:3px 12px;border-radius:20px;font-weight:600}}
.meta{{color:#586b79;font-size:14px}}a{{color:#086e91}}code,pre{{font-family:Consolas,monospace;font-size:13px;overflow-wrap:anywhere}}
.cards{{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin:24px 0}}.card b{{display:block;color:#086773;font-size:26px}}.card span{{font-size:13px;color:#586b79}}
.flow{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}}.flow div{{background:#eaf4f5;border-radius:8px;padding:16px}}.flow b{{display:block;color:#086773}}
table{{border-collapse:collapse;width:100%;font-size:14px}}th,td{{text-align:left;padding:10px 12px;border-bottom:1px solid #e3eaf0;vertical-align:top}}th{{background:#f2f6f8;white-space:nowrap}}
.table{{overflow:auto}}pre{{background:#f2f6f8;padding:16px;white-space:pre-wrap;border-radius:8px}}.pending{{background:#fffaf0;border-left:4px solid #bd7a26}}
li{{margin:7px 0}}.columns{{display:grid;grid-template-columns:1fr 1fr;gap:24px}}footer{{color:#586b79;font-size:13px}}
@media(max-width:720px){{main{{padding:22px 14px}}h1{{font-size:25px}}.cards,.flow,.columns{{grid-template-columns:1fr 1fr}}section{{padding:18px}}.columns{{grid-template-columns:1fr}}}}
</style></head><body><main><span class="badge">本机 XAE 编译通过 · 尚未执行硬件联动</span>
<h1>数据装载器、统一周期播放器与三类设备状态机</h1>
<p>已形成可在 TwinCAT XAE 打开的完整工程。控制链为 CSV → IFOV 作业 → 预装载与预检 → 每周期同一索引 → 长轴、振镜和激光指令。</p>
<p class="meta">{date} · <a href="工程/IFOV_Controller.sln">正式解决方案</a> · <a href="开始使用.txt">开始使用</a> · <a href="README.txt">接口与限制</a> · <a href="native_validation/native_manifest.json">原生编译证据</a> · <a href="离线验证报告.html">离线回归明细</a></p>
<div class="cards"><div class="card"><b>0</b><span>LastBuildInfo · 错误列表为空</span></div><div class="card"><b>24 / 24</b><span>通过的离线回归用例</span></div>
<div class="card"><b>1 ms</b><span>PLC 与 NC SAF 配置周期</span></div><div class="card"><b>{sample['points']:,}</b><span>完整周期点序列</span></div><div class="card"><b>{sample['laser_request_points']:,}</b><span>计划出光请求点</span></div></div>
<section><h2>完整数据链</h2><div class="flow"><div><b>导入</b>规划软件输出 CSV<br>转换器严格校验，生成 .ifov</div>
<div><b>装载</b>空闲时读取本地文件<br>CRC32、尺寸、有效点、首尾检查</div><div><b>播放</b>锁定作业与参数<br>每个 1 ms 只发布一个索引</div>
<div><b>联动</b>一份 stCommand[k]<br>NC 位置/速度/加速度 + 振镜 X/Y + 激光请求</div></div></section>
<section><h2>已经完成的软件模块</h2><div class="table"><table><thead><tr><th>模块</th><th>入口</th><th>职责</th></tr></thead><tbody>{module_rows}</tbody></table></div></section>
<section><h2>TwinCAT 工程内的操作入口</h2><p>在 <code>GVL_IFOV</code> 中操作。命令 BOOL 使用 FALSE→TRUE→FALSE 脉冲。</p>
<div class="table"><table><thead><tr><th>变量</th><th>操作/含义</th></tr></thead><tbody>{control_rows}</tbody></table></div>
<p>本机已准备 <code>E:\\IFOV\\agent\\jobs\\sample.ifov</code>。载入后预期：7155 点、5143 请求点，首请求索引 251、末请求索引 5403。
预览索引 3000 的计划请求为 1；实际 <code>xCommandedLaser</code> 仍受模式、设备状态和允许链约束。</p></section>
<section><h2>联动顺序</h2><pre>0 空闲 → 20 首点预定位 → 30 NC/MO 准备 → 40 同索引播放
       → 50 尾点保持、确认关光和停稳 → 60 释放外部给定 → 0 完成
任意活动阶段：停止 → 70 中止；故障 → 90 锁存；人工复位后才允许再次开始</pre>
<p>首点预定位使用 MC_MoveAbsolute；播放阶段使用外部位置、速度、加速度给定。逐点不再调用速度规划器或 MPC。</p></section>
<section><h2>本机原生编译及格式核验</h2><div class="columns"><div><ul><li>TwinCAT {native['twincat_version']}，Release / {native['platform']}。</li>
<li>正式工程 13 个对象的声明和实现与当前 ST 源码一致。</li><li>MAIN 每周期调用 MAIN_IFOV 一次。</li><li>PLC 1 ms / 优先级 3；NC SAF 1 ms / 优先级 4；NC SVB 10 ms / 优先级 8。</li>
<li>实际编译 TMC 确认：文件头 32 字节，点记录 48 字节，全部字段偏移匹配。</li></ul></div>
<div class="table"><table><thead><tr><th>编译后的点字段</th><th>字节</th><th>偏移</th></tr></thead><tbody>{layout_rows}</tbody></table></div></div>
<p>作业负载 CRC32：<code>{sample['payload_crc32']}</code>；作业共 {sample['bytes']:,} 字节。CRC 覆盖负载，不代表对来源进行身份认证。</p></section>
<section class="pending"><h2>设备接入仍需完成</h2><ul>
<li>NC_IFOV SAF / Axis_X 已建立。通过 Link To PLC 选择 GVL_IFOV.Axis，再接入实际长轴驱动器并标定单位、回零、限位、速度和减速度。</li>
<li>当前工程没有实体 I/O 设备。按已核实固件版本安装 ESI、绑定振镜/激光 PDO、总线诊断和独立硬件允许输入。</li>
<li>本包使用原振镜 8 字节 RxPDO；12 字节补偿开发版需要配套固件与单独适配。原突发 DMA 尚未证明每 1 ms 物理更新一点。</li>
<li>现有激光固件重复序号仍刷新超时。独立心跳关断保护、光学时序与激光硬件允许尚需验证；出光允许与功率默认关闭/零。</li>
<li>尚未执行原生 PLC 文件读写、NC 外部给定与 MC_Stop 交接、真实 PDO、运动或出光试验。编译和离线状态机仿真分别记录。</li></ul></section>
<section><h2>复现</h2><pre>python -X utf8 tools/prepare_job.py --output E:\\IFOV\\agent\\jobs\\sample.ifov
python -X utf8 tools/verify_offline.py
python -X utf8 tools/verify_native_artifacts.py</pre><p>用 <a href="开始使用.txt">开始使用.txt</a> 依次完成装载、预览、现场绑定、预检和人工开始。此包没有自动激活、下载或启动设备。</p></section>
<footer>软件交付已编译；实际联动的标定、绑定和验收按现场设备继续进行。</footer></main></body></html>'''
    (BASE/'工程验收报告.html').write_text(report,encoding='utf-8')
    print(json.dumps(dict(report=str(BASE/'工程验收报告.html'),last_build_info=0,offline_tests=24,hardware_activated=False),ensure_ascii=False))


if __name__=='__main__': main()
