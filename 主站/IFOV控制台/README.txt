IFOV 设备控制台

当前版本 1.2.0 / 2026-11-19
新增原点与幅面页面：联合示教、当前位置设原点、整块工件幅面、对角点取界、
工作坐标定位、PLC 越界检查、配置保存与加载。保留定时出光和在线调功。
须同时更新配套 PLC：控制台协议 v3，请求 368 字节，状态 270 字节。
上次只读记录中 AdsPortOpenEx 返回 0，Router 客户端端口未能打开；真实设备尚未运行。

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
激光：复位、确认关光、MO 准备、可调时长的单次出光、在线应用功率、关光与回执。
轨迹：CSV 转 .ifov、装载、预检、长轴使能、复位、开始与停止、点数和进度。
诊断：NC、协调器、激光、装载和预检错误，以及从站 ACK/帧计数和操作日志。
原点与幅面：同页移动 Axis_X 和振镜，记录当前基准，输入宽高或取对角点，
应用整块工件的矩形范围；显示工件坐标、两个设备分量与已应用边界。

原点与幅面的操作方法
  1 连接，进入原点与幅面页，取得本页控制权（模式 50）。
  2 先用机械标定坐标移动长轴和振镜。振镜先写目标、再启用输出。
  3 确认三个坐标方向，再确认基准光斑已对准；停稳后点击“当前位置设为工作原点”。
  4 输入整块工件宽高，选择原点位于左边中点、左下角或中心；也可填写自定义边界。
  5 点击“应用工件幅面”。或移动至矩形对角点，点击“取当前点为对角点”，检查后应用。
  6 工作坐标下，长轴和振镜输入框分别表示各自相对原点的分量；工件 X 是两者相加。
  7 停止并释放本页，再进入轨迹页装载、整轨预检、使能和人工开始。

正方向示教
  先在工件上约定 +X 和 +Y 的实际方向。逐一选择长轴 Axis_X、振镜 X、振镜 Y，
  设置小步长，点击“按标定 + 方向小步试走”。等待停止/指令稳定后，人工观察
  指示光斑相对工件的移动，选择“工件正方向”或“工件负方向”，记录为 +1/-1。
  长轴移动工件时，光斑相对工件的方向可能与台面的移动方向相反，应按前者判断。
  观察结果先填入草稿；三个方向都确认后，点击“确认并应用三个方向”。
  已经确定方向时，也可直接选择三个 +1/-1 并人工应用，不必重复试走。
  应用方向会清除旧原点、幅面和轨迹预检。然后重新对准基准、设原点、应用幅面。
  试走不会请求出光；需要已对准的指示光或其他位置测量方式。无光斑反馈时不能自动判向。
  本版只处理三个方向的正负翻转，不处理 X/Y 交换、安装旋转或光学畸变。

公式（sA/sX/sY 是确认的三个 +/-1，适用于本项目平行 X 轴模型）
  工件 X = sA × (长轴实际位置 - 长轴原点) + sX × (振镜指令 X - 振镜原点 X)
  工件 Y = sY × (振镜指令 Y - 振镜原点 Y)
  CSV 回放的长轴目标 = 长轴原点 + sA × CSV 长轴分量，速度和加速度也乘 sA。
  CSV 回放的振镜码 = (振镜原点 + sX或sY × CSV 振镜分量) × 标定比例 + 标定零偏。

原点在 PLC 中采集和保存为非保留状态，不改变 NC 机械位置、振镜标定零偏或从站固件。
原点/幅面修改会使旧轨迹预检失效。PLC 先检查每个手动定位目标的联合坐标，
整轨预检和周期点检查也使用同一工件矩形；机械行程和振镜码限制继续生效。
范围是软件命令范围，不能确认实际光斑位置，也不是机械硬限位。
示教期间逐个移动设备，避免长轴运动和振镜目标修改同时发生。

配置 JSON 可保存幅面、方向和原点记录。加载只填入幅面/方向草稿，不恢复旧原点、不自动应用、
不移动设备。PLC 重启、轴/振镜通信资格丢失或振镜标定参数改变时原点失效。
NC 坐标重新设定、硬件重新安装或机械基准改变后，应人工清除并重建工作原点。
设置宽高不会自动标定毫米比例或缩放已有 CSV；需要有效的设备标定和匹配尺寸的轨迹。
振镜中心码/XY2 编码尚需按实际 ZB2D10G 核实，软件不假定原始码 0 是物理中心。

二 分层关系

桌面按钮与状态显示
  → ADS 请求邮箱 GVL_IFOV_HMI.stRequest
  → FB_IFOV_HmiGate 检查快照、会话、心跳、命令序号和控制权
  → 单站控制器或原轨迹协调器
  → 统一设备输出边界与 NC 接口
  → TwinCAT 过程映像和 EtherCAT

程序 MAIN 每 1 ms 只调用 MAIN_IFOV_CONSOLE 一次，它在同一扫描内调用核心
MAIN_IFOV 一次。模式 10 为长轴，20 为振镜，30 为激光，40 为轨迹，50 为原点与幅面。
模式 50 可移动长轴和振镜，但不接受激光命令；设置原点和幅面本身不产生运动。
单站轴活动期间，核心 NcAdapter 不调用同一根轴；振镜输出只有一个最终赋值位置；
激光仍复用原 LaserStream 协议状态机及最终关断条件。

单站资格只检查所选设备的 OP、WcState、已确认映射与标定，不要求其他设备运动。
若工程含有未接入设备而导致 Master DevState 异常，应先在工程中禁用未接入项并
重新核对期望 WKC，软件不会把总线错误强行当作正常。

三 真实工程准备

1 TwinCAT 版本为 3.1.4024.79，目标 Release / TwinCAT RT (x64)。PLC 与 NC SAF 均为 1 ms。
2 初始设置仍在 XAE 中完成：适用运行时与授权、CPU/任务、网卡、ESI、PDO、轴和诊断。
3 GVL_IFOV.Axis 与 Axis_X 关联。长轴驱动器由 NC 处理，前端不直接写 6040/607A。
4 现场 HL-EC-A 振镜板为 STM32F407VET6 / LAN9252 SPI3，接口为 8 字节 RxPDO / 6 字节 TxPDO。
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

HMI 周期约 100 ms。请求为 368 字节，状态为 270 字节，pack_mode=1，小端。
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
准备 MO 和“应用功率”另允许 0。100 ‰ = 10%，不是实测光功率瓦数。
持续时间为 10..60000 ms，由 PLC 接受启动时锁定；修改输入框不会延长当前窗口。
点击“定时出光”发出一条启动命令；到时撤销 PA，MO 保留待命。
点击“应用功率”使当前输入生效；应用 0 撤销 PA，计时继续，不延长窗口。
“关光并退出 MO”优先于普通待确认命令，清除客户端中尚未执行的命令队列。
关光撤销 PA、MO、PRR。重新连接、恢复 Ready 或重复旧命令不会自动再次启动。
页面分开显示请求、固件 EMITTING、剩余时间和未就绪原因；EMITTING 不是光学反馈。
窗口时间是 PLC 命令时间，实际 PA 边沿和光学持续时间仍须在现场测量。

HMI 心跳超 500 ms 时，PLC 撤销控制权并请求停机/关光；时钟不前进、倒退或
1 ms 任务间隔超过 2 ms 同样撤销控制权。前提是 PLC 仍能执行这段检测逻辑。
PLC 自身冻结时，软件租约和脉冲计时也会冻结，必须由独立硬件或经验证的从站
新序号超时机制关断。2026-11-17 JP4 固件已修复重复序号刷新活性的问题：
重复旧 MARK 不刷新活性，距最后新序号超过 10 ms 锁存 TIMEOUT 并关断。
实际 C 代码回归和 J-Link 独立读回已通过；EtherCAT 冻结旧 MARK 的实机复测仍待完成。
本版没有代替现场验证而把工程确认或硬件允许标志强制置 TRUE。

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
  303 请先准备 MO 并等待 PLC 就绪
  304 当前定时窗口尚未结束
  305 持续时间不在 10..60000 ms
  400 当前不能装载
  401 尚未装载或正在运行
  500 修改原点或幅面时设备未停稳、轨迹忙或未关光
  501 轴或振镜未就绪，或未启用并稳定输出目标
  502 工作原点未建立
  503 幅面边界无效或不包含原点
  504 幅面超出组合后的机器可达包络
  505 当前位置不在拟应用幅面中
  506 定位目标超出工件幅面
  507 轨迹要求先建立原点与幅面
  508 联合示教时另一设备尚在运动或等待目标稳定
  509 坐标方向未确认，或方向不是 +1/-1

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
