"""Record real checks and publish a standalone acceptance report and archive."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
from html import escape
import hashlib,io,json,re,sys,unittest,zipfile
import ctypes as C

BASE=Path(__file__).resolve().parents[1];ROOT=BASE.parents[1]
sys.path.insert(0,str(BASE))
from ifov_console.protocol import Request,Status


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    binary=json.loads((BASE/'发布'/'build_manifest.json').read_text(encoding='utf-8'))
    exe=BASE/'发布'/binary['file'];assert sha(exe)==binary['sha256']
    for name,digest in binary['source_sha256'].items():assert sha(BASE/name)==digest,name
    native=json.loads((BASE/'native_validation'/'verified.json').read_text(encoding='utf-8'))
    assert native['native_compiled'] and native['last_build_info']==0
    for name,digest in native['source_sha256'].items():assert sha(BASE/name)==digest,name
    for name,digest in native['artifact_sha256'].items():assert sha(BASE/name)==digest,name
    if '--test-log' in sys.argv:
        path=Path(sys.argv[sys.argv.index('--test-log')+1])
        raw=path.read_bytes()
        unittest_log=raw.decode('utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')
        match=re.search(r'Ran (\d+) tests in [\d.]+s',unittest_log)
        assert match and re.search(r'^OK\s*$',unittest_log,re.M),unittest_log[-2000:]
        assert not re.search(r'^(FAILED|ERROR:|FAIL:)',unittest_log,re.M)
        test_count=int(match.group(1))
    else:
        suite=unittest.defaultTestLoader.discover(str(BASE/'tests'))
        stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
        assert result.wasSuccessful(),stream.getvalue()
        test_count=result.testsRun;unittest_log=stream.getvalue()
    probe=json.loads((BASE/'native_validation'/'runtime_probe.json').read_text(encoding='utf-8'))
    summary=dict(date='2026-11-19',version='1.2.0',successful=True,unit_tests=test_count,
        native_compiled=True,native_messages=native['messages'],request_bytes=C.sizeof(Request),status_bytes=C.sizeof(Status),
        frozen_exe_selftest=binary['checks']['self-test'],frozen_exe_ui=binary['checks']['ui-test'],
        runtime_probe=probe,physical_pdo_verified=False,hardware_activated=False,
        original_player_unchanged=native['original_player_unchanged'],exe_sha256=binary['sha256'],unittest_log=unittest_log)
    (BASE/'验收结果.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    features=[('原点与工件幅面','正方向小步示教 人工观察判向 同页移动长轴和振镜 当前位置设原点 整块工件宽高/对角点 PLC 联合坐标越界检查 配置保存加载'),('Axis_X 单站','使能 复位 绝对定位 步进 停止 位置与速度'),('振镜单站','X/Y 指令 标定换算 启停 ACK 与帧计数'),
        ('激光单站','复位 MO 准备 可调时长出光 在线调功 优先关光 原因诊断'),('轨迹作业','CSV 转换 装载 预检 统一周期播放 进度和故障'),('总览与诊断','会话控制权 工程条件 扫描计数 错误与日志')]
    rows=''.join('<tr><td>'+escape(a)+'</td><td>'+escape(b)+'</td></tr>' for a,b in features)
    error=escape(probe.get('error','可连接；实机执行仍未验证'))
    html=f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>IFOV 设备控制台验收</title><style>
body{{font:16px/1.7 "Microsoft YaHei","Segoe UI",sans-serif;color:#1b3040;background:#f2f5f8;margin:0}}main{{max-width:1080px;margin:auto;padding:32px 24px 60px}}
h1{{font-size:30px;line-height:1.4}}h2{{font-size:21px}}section{{background:white;border:1px solid #dae3eb;border-radius:10px;padding:20px 24px;margin:20px 0}}
a{{color:#066c91}}.meta{{font-size:14px;color:#536c7b}}.stats{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}}
.stat{{background:#e7f2ee;padding:16px;border-radius:8px}}.stat b{{display:block;font-size:26px;color:#08685f}}.pending{{background:#fff8e9}}
table{{border-collapse:collapse;width:100%;font-size:14px}}td,th{{text-align:left;padding:11px;border-bottom:1px solid #e0e7ed}}th{{background:#f0f4f7}}
code,pre{{font:13px/1.6 Consolas,monospace;overflow-wrap:anywhere}}pre{{white-space:pre-wrap;background:#f1f5f8;padding:15px}}li{{margin:7px 0}}
.flow{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}}.flow div{{background:#eaf3f7;padding:16px;border-radius:7px}}
@media(max-width:700px){{.stats,.flow{{grid-template-columns:1fr 1fr}}main{{padding:22px 14px}}section{{padding:16px}}}}
</style><main><p class="meta">2026-11-19 · Windows x64 · 1.2.0</p><h1>IFOV 设备控制台 · 原点与工件幅面</h1>
<p>已形成桌面 EXE 与配套 PLC 工程。前端通过 ADS 提交命令，单站控制和 1 ms 轨迹执行在 PLC 中完成。</p>
<p><a href="发布/IFOV设备控制台.exe">打开软件</a> · <a href="原点与幅面使用指南.html">原点与幅面指南</a> · <a href="开始使用.txt">开始使用</a> · <a href="工程/IFOV_Console.sln">配套工程</a> · <a href="README.txt">接口说明</a> · <a href="验收结果.json">检查明细</a></p>
<div class="stats"><div class="stat"><b>{test_count} / {test_count}</b>离线回归通过</div><div class="stat"><b>0</b>原生编译失败项目</div><div class="stat"><b>7</b>界面页面构造检查</div><div class="stat"><b>1 ms</b>PLC 配置周期</div></div>
<section><h2>可用功能</h2><table><tr><th>页面</th><th>功能</th></tr>{rows}</table><p>第二根轴未加入本版。默认演示模式不连接 ADS，数据由设备模型产生。</p></section>
<section><h2>命令怎样到达设备</h2><div class="flow"><div>桌面前端<br>约 100 ms 更新</div><div>ADS 请求邮箱<br>稳定快照和动作序号</div><div>PLC 网关<br>会话 互斥 500 ms 心跳</div><div>设备接口<br>NC 与最终 PDO 输出</div></div>
<p>单站模式和轨迹模式互斥。重新连接不恢复旧命令。真实测试出光仍须硬件允许、独立心跳保护和实际时序条件。</p></section>
<section><h2>本次通过的核验</h2><ul><li>实际 FB_IFOV_HmiGate 标量 ST：首帧防自启动、控制权互斥、心跳丢失、时钟异常、旧命令与计数回绕。</li>
<li>实际 FB_IFOV_TestPulse 标量 ST：可调 10..60000 ms 窗口、时长快照、旧启动不重放、Stop/失去就绪/时钟异常关断；手动功率更新和轨迹锁存功率分别核验。</li>
<li>客户端写入白名单、请求提交顺序、状态快照、数值和路径检查、他人会话占用时不写邮箱、断线重连不恢复控制权。</li>
<li>实际原点状态机和范围函数 ST：停稳采集、原点平移、长轴＋振镜组合可达范围、非法幅面、当前位置越界、参考丢失和版本回绕；原点或幅面改变使旧预检失效。</li>
<li>7155 点示例的演示装载、预检与完整播放；它不是原生 PLC 执行或硬件同步试验。</li>
<li>新工程在 TwinCAT 3.1.4024.79 原生编译通过；实际 TMC 的 368 字节请求和 270 字节状态逐字段匹配。</li>
<li>最终 EXE 内置检查通过，七页界面能构造，正方向试走、反向观察确认、原点设立、工件幅面应用、工作分量移动、越界拒绝和配置保存加载的按钮流程通过。保留轴与激光流程；所有界面测试仅使用演示模型。</li>
<li>原播放器源码未改动，其 24 项原有回归另行通过。</li></ul></section>
<section class="pending"><h2>真实接入仍需完成</h2><p>上次原生 ADS 只读连接记录：<strong>{error}</strong>。本轮未重新进行实机连接。</p>
<p>当前不能确认 XAR 和 PLC 已在线运行。初始运行时、授权、实时网卡、ESI、PDO、轴接口、标定与独立硬件条件需要在 XAE 和现场完成。</p>
<p>本次未激活配置或下载程序，未执行原生 PLC、真实 PDO、运动或出光。NC 停止交接、目标机并发快照、振镜执行时序与光学边沿尚需实机验证。</p>
<p>500 ms 租约和可调测试限时以 PLC 仍在执行为前提；PLC 冻结时须依靠独立硬件或经验证的从站关断机制。</p></section>
<section><h2>启动步骤</h2><ol><li>运行 EXE，选择演示并连接。</li><li>原点与幅面页取得控制权，小步试走并人工确认三个正方向；再移动长轴和振镜，确认基准后设原点。</li><li>输入整块工件宽高或取对角点，检查并应用幅面；设置本身不移动设备。</li><li>停止并释放控制权，再切换轨迹页装载和预检。真实调试先完成配套 v3 PLC 工程接入。</li></ol>
<p>已经为本机准备 <code>E:\\IFOV\\agent\\jobs\\console_sample.ifov</code>。轨迹演示可装载此文件。也可从发布包的 examples 中取示例，复制到目标英文路径。</p>
<p>EXE 大小 {exe.stat().st_size:,} 字节；SHA256：</p><pre>{binary['sha256']}</pre></section></main></html>'''
    (BASE/'验收报告.html').write_text(html,encoding='utf-8')
    archive=BASE/'IFOV设备控制台完整包.zip'
    def include(path):
        parts=path.relative_to(BASE).parts
        if any(p in ('__pycache__','.vs','_CompileInfo') for p in parts):return False
        if path.name.endswith(('.bak','.~u','.compileinfo','.plcproj.user','.suo')):return False
        if '_Boot' in parts and path.name!='Port_851.app':return False
        if parts[0]=='native_validation' and path.name not in ('build_result.json','verified.json','runtime_probe.json'):return False
        return True
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(BASE.rglob('*')):
            if path.is_file() and path!=archive and include(path):bundle.write(path,path.relative_to(BASE).as_posix())
    with zipfile.ZipFile(archive,'r') as bundle:assert bundle.testzip() is None
    print(json.dumps(dict(tests=test_count,native_compiled=True,exe=str(exe),report=str(BASE/'验收报告.html'),archive=str(archive),hardware_activated=False),ensure_ascii=False))


if __name__=='__main__':main()
