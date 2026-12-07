IFOV 设备控制台

这是运行在 Windows 上的桌面前端，日常调试通过 ADS 交给 TwinCAT PLC 执行。
TwinCAT XAE 负责初始工程接入；XAR、PLC、NC 和 EtherCAT 保留在实时侧。
软件没有替代 TwinCAT 实时运行时，也不把 Windows 界面当作 1 ms PDO 发生器。

目录
  发布/IFOV设备控制台.exe  Windows x64 单文件软件，运行不需要单独安装 Python
  工程/IFOV_Console.sln    含 HMI 接口和单站调试的配套 TwinCAT 解决方案
  ifov_console/           前端、ADS 传输、协议、设备演示模型及 CSV 作业转换
  plc/                    新增的 ST 类型、HMI 网关、单站轴、测试脉冲及集成入口
  tests/                  实际标量 ST 源码执行、协议、模型与客户端回归
  native_validation/      本机编译记录、实际 TMC 布局、只读连接结果
  tools/                  工程生成、原生编译核验、打包和验收工具

一 页面和功能

总览：连接方式、控制权、扫描计数、工程接入条件、三类设备状态。
长轴 Axis_X：使能、错误复位、绝对定位、正反步进、停止并禁用、实际位置和速度。
振镜：局部 X/Y 目标、标定码换算、输出启停、ACK 和帧计数；图形表示指令位置。
激光：复位、确认关光、MO 准备、锁存测试功率、按住单次测试请求、关光与回执。
轨迹：CSV 转 .ifov、装载、预检、长轴使能、复位、开始与停止、点数和进度。
诊断：NC、协调器、激光、装载和预检错误，以及从站 ACK/帧计数和操作日志。

二 分层关系

桌面按钮与状态显示
  → ADS 请求邮箱 GVL_IFOV_HMI.stRequest
  → FB_IFOV_HmiGate 检查快照、会话、心跳、命令序号和控制权
  → 单站控制器或原轨迹协调器
  → 统一设备输出边界与 NC 接口
  → TwinCAT 过程映像和 EtherCAT

程序 MAIN 每 1 ms 只调用 MAIN_IFOV_CONSOLE 一次，它在同一扫描内调用核心
MAIN_IFOV 一次。模式 10 为长轴，20 为振镜，30 为激光，40 为轨迹。
单站轴活动期间，核心 NcAdapter 不调用同一根轴；振镜输出只有一个最终赋值位置；
激光仍复用原 LaserStream 协议状态机及最终关断条件。

单站资格只检查所选设备的 OP、WcState、已确认映射与标定，不要求其他设备运动。
若工程含有未接入设备而导致 Master DevState 异常，应先在工程中禁用未接入项并
重新核对期望 WKC，软件不会把总线错误强行当作正常。

三 真实工程准备

1 TwinCAT 版本为 3.1.4024.79，目标 Release / TwinCAT RT (x64)。PLC 与 NC SAF 均为 1 ms。
2 初始设置仍在 XAE 中完成：适用运行时与授权、CPU/任务、网卡、ESI、PDO、轴和诊断。
3 GVL_IFOV.Axis 与 Axis_X 关联。长轴驱动器由 NC 处理，前端不直接写 6040/607A。
4 原振镜协议为 8 字节 RxPDO / 6 字节 TxPDO，不兼容 12 字节补偿开发版。
5 激光协议为 8 字节 RxPDO / 6 字节 TxPDO。

从主站方向看的变量
  振镜输出：qGalvoX INT、qGalvoY INT、qGalvoSequence UINT、qGalvoFlags UINT
  振镜输入：iGalvoStatus UINT、iGalvoAck UINT、iGalvoFrames UINT
  激光输出：qLaserDuty UINT、qLaserSegment UINT、qLaserSequence UINT、qLaserFlags UINT
  激光输入：iLaserStatus UINT、iLaserAck UINT、iLaserFrames UINT
  所有名称位于 GVL_IFOV。

诊断：wMasterDevState、uiAxisEcState/uiGalvoEcState/uiLaserEcState，
xAxisWcInvalid/xGalvoWcInvalid/xLaserWcInvalid，以及独立硬件允许反馈。

单站工程确认标志（均默认 FALSE，只由现场工程配置确认，前端不能写）
  GVL_IFOV_HMI.xAxisDebugCommissioned
  GVL_IFOV_HMI.xGalvoDebugCommissioned
  GVL_IFOV_HMI.xLaserDebugCommissioned

长轴另需 GVL_IFOV.stConfig.xNcScalingVerified、有效行程、最大速度/加速度和停止减速度。
振镜另需 stConfig.xGalvoCalibrationVerified、比例、零点及码范围。
激光另需 xLaserInterlockLinked、xLaserHardwarePermit、xLaserTimingVerified、
xLaserHeartbeatProtectionVerified。前端不提供伪造这些条件的按钮。
轨迹模式沿用原工程全套预检、允许链和实时相位条件。

默认参数、映射和允许均未被本次工作强制启用。配置未核实前，真实动作会被拒绝。
本次没有激活配置、下载 PLC、启动电机、出光或烧录从站。

四 请求和状态接口

HMI 周期约 100 ms。请求为 324 字节，状态为 144 字节，pack_mode=1，小端。
布局已用实际编译 TMC 对照 Python ctypes 的每个字段偏移与长度。

请求写入顺序：
  1 udiRequestGuard 写为奇数
  2 整块写入 stRequest
  3 udiRequestGuard 写为新的偶数
PLC 在复制前后检查相同的非零偶数 guard。只使用已接受的稳定快照。
状态读取同样检查 udiStatusGuard 前后相同且为非零偶数。
真实高负载并发一致性和任务时序仍需要目标运行时验证。

桌面写入白名单只有 udiRequestGuard 和 stRequest。
协议包含版本、会话、心跳、命令 ID、模式、参数、功率和运行时文件路径。
这是一套操作互斥协议，不是 ADS 身份认证或权限隔离机制。

每条动作只按新的命令 ID 接受一次，旧命令与重复命令不会重复执行。
命令回执表示命令已经接受或拒绝，不表示机械已到位或实际出光。
动作完成看位置、运动状态、协调器与设备回执。
多个客户端同时控制不受支持；发现别的会话持有控制权时，客户端不写邮箱。
连接故障不自动重连，不重发尚未确认的动作；重新连接后需要人工取得控制权。

五 激光测试和超时语义

测试功率 2..1000 对应固件的并行功率码；不代表光功率瓦数或 PWM 占空比。
MO 准备时锁存功率；改功率须先关光，再准备。
MO 就绪后先释放测试按钮，再按下，PLC 才产生一次最多 100 ms 的测试请求。
持续按住、恢复 Ready 或断线重连不会自动再次请求。该脉冲功能块的实际 ST
源码有离线执行测试，原生运行时和光学边沿仍未实测。

HMI 心跳超 500 ms 时，PLC 撤销控制权并请求停机/关光；时钟不前进、倒退或
1 ms 任务间隔超过 2 ms 同样撤销控制权。前提是 PLC 仍能执行这段检测逻辑。
PLC 自身冻结时，软件租约和脉冲计时也会冻结，必须由独立硬件或经验证的从站
新序号超时机制关断。现有固件重复序号刷新超时的限制没有被前端消除。

振镜当前输出为原版突发 DMA，回执不是实测光斑位置；实际 1 ms 执行语义及
NC 停止交接、通信相位和光学时序仍须现场验证。

六 常见拒绝码
  2 心跳未建立或已过期
  3 资源仍忙，不能切换控制权
  4 会话或模式不匹配
  5/6 未知模式或不属于当前模式的命令
  7 心跳租约失效
  100 轴未完成工程确认、标定或 OP
  101 轴未使能
  102 位置、速度、步距越界
  103 轴未停稳或上一定位尚未完成
  200 振镜标定、OP 或回执资格不足
  201 振镜目标超出码范围
  202 尚未写入有效目标
  300 激光硬件、时序、心跳或 OP 条件不足
  301 功率无效
  302 请先复位/确认关光或退出现有 MO
  400 当前不能装载
  401 尚未装载或正在运行

七 验证和构建

python -X utf8 -m unittest discover -s tests -v
python -X utf8 console.py --self-test --output selftest.json
python -X utf8 console.py --ui-test --output ui-test.json
python -X utf8 tools/verify_native.py

UI 自测只使用设备模型。Windows EXE 的 Tcl 临时资源在受限执行环境中可能被阻止，
本次已在正常 Windows 文件访问环境下运行 EXE 界面自测。
源码使用 Python 标准库和 Tkinter；EXE 已内置所需 Python/Tcl/Tk，真实 ADS 使用
目标电脑已安装的官方 x64 TcAdsDll.dll，不分发或替代 TwinCAT 驱动和授权。

原始工程派生：tools/prepare_project.py 从相邻 TwinCAT轨迹播放器 生成新工程。
两个共享模块由 tools/sync_shared.py 原样复制并记录哈希。发布包的 EXE、转换器、
离线测试和已生成工程可以独立使用；再次派生工程需要原仓库相邻核心目录。

本机实际状态与测试明细见 native_validation、发布/build_manifest.json 和 验收报告.html。

官方接口来源
  https://infosys.beckhoff.com/content/1033/tc3_adsdll2/117540619.html
  C:\TwinCAT\AdsApi\TcAdsDll\Include\TcAdsAPI.h
  https://infosys.beckhoff.com/content/1033/tcplclib_tc2_mc2/70094731.html
  https://infosys.beckhoff.com/content/1033/tcplclib_tc2_mc2/70108555.html
