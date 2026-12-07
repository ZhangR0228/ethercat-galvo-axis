IFOV TwinCAT 联动控制工程
基线日期：2026-11-14

正式工程：工程/IFOV_Controller.sln；操作入口见“开始使用.txt”。
基线工程在本机 TwinCAT 3.1.4024.79 完成 Release / TwinCAT RT (x64) 原生编译，
LastBuildInfo=0，错误列表为空。13 个导入对象与当前 ST 源码逐项核对，
编译 TMC 的 32/48 字节布局和字段偏移与文件格式一致。
基线报告见 native_validation/native_manifest.json、“离线验证报告.html”和
“工程验收报告.html”。当前修改的源码哈希见 source_manifest.json。
尚未激活配置、下载或执行 PLC，也未运行真实 NC、PDO 或激光。
工程已经配置 PLC 1 ms（优先级 3）、NC SAF 1 ms（优先级 4）、NC SVB 10 ms
（优先级 8），并创建 NC_IFOV SAF / Axis_X。轴引用、实际驱动器及两块板的
PDO 仍需现场绑定、标定和验证；所有运动/出光允许默认关闭。

一、数据怎样流动

轨迹规划工作台的周期序列.csv
    → tools/prepare_job.py 校验并转换为 .ifov
    → FB_IFOV_FileLoader 在停止状态预装载、CRC 校验
    → FB_IFOV_Preflight 按实际轴范围和振镜标定检查全部点
    → FB_IFOV_Coordinator 预定位 → 准备 → 播放 → 确认关光 → 结束
    → FB_IFOV_Player 每个 1 ms 周期只发布一个索引 k
    → MAIN_IFOV 用同一个 stCommand[k] 生成：
        1. NC 长轴的位置、速度、加速度外部给定；
        2. 振镜 X/Y 有符号码值与序号；
        3. 激光功率、加工区间号、序号与请求标志。

当前只有一根长轴 X，加上 XY 振镜和激光三类设备。没有添加第二根 NC 轴。
播放期间不解析 SVG、不求解 MPC、不读 CSV、不逐点调用 MC_MoveAbsolute。
MC_MoveAbsolute 只负责作业开始前的首点预定位。

二、目录

plc/DUT       ST_IFOV_Point、ST_IFOV_Header、ST_IFOV_Config
plc/GVL       GVL_IFOV：操作变量、标定参数、PDO 变量及诊断
plc/POU       文件装载、预检、播放器、协调器、振镜链路、激光、NC 和 MAIN
import/       13 个 .TcDUT / .TcGVL / .TcPOU，按原始 ST 打包
tools/        标准库 Python 工具；转换、导入打包、离线验收
工程/         可直接在 TwinCAT XAE 打开的完整解决方案，含 NC 和 PLC 工程
native_validation/ 本机真实 Build 结果、编译结构布局和源文件哈希
tests/        随包提供的 ST 标量子集解释器及回归测试，无外部仓库依赖
examples/     当前规划结果转换出的 sample.ifov 和 sample.json
source_manifest.json  ST 与 TwinCAT 导入对象的 SHA-256
离线验证.json / 离线验证报告.html  可复查的离线结果和范围

三、当前电脑可直接执行的工作

在本目录打开 PowerShell，使用 Python 3.10 或以上版本，无需第三方库。

  python -X utf8 tools/prepare_job.py

默认读取仓库中“轨迹规划软件/发布/输出结果/最新结果/周期序列.csv”；
若不存在，再读取软件源码目录下的最新结果。转换前不会重跑轨迹规划。
指定其他文件：

  python -X utf8 tools/prepare_job.py "D:\作业\周期序列.csv" --output "D:\作业\part.ifov"
  python -X utf8 tools/prepare_job.py --inspect "D:\作业\part.ifov"

转换器保留 laser_on=1 的点，不会自动把所有点置为出光。若 CSV 中存在
valid=0、周期不连续、非有限值、出光字段冲突或不满足首尾条件，整份拒绝，
不会跳过坏点继续加工。

  python -X utf8 tools/verify_offline.py

上条命令重新生成导入对象，执行测试，更新 JSON、HTML 和 ZIP。不会连接
ADS、打开 EtherCAT 网卡、下载 PLC、改写 EEPROM 或烧录从站。
只生成导入对象和 ZIP：python -X utf8 tools/build_imports.py

四、示例作业与文件格式

当前示例：7155 点，1 ms 周期，点时间为 0～7.154 s；5143 点包含出光请求，
分为 11 个连续加工区间。总文件 343472 字节，最大容量 16384 点。
首版模板固定 1000 us；其他周期会拒绝，不能只改一个常量而忽略任务和时序。

小端二进制格式，头 32 字节，每点 48 字节。对应 ST 结构使用 pack_mode=1。
CRC32/IEEE 覆盖全部点负载，与 Python zlib.crc32 一致。

头：偏移 / 字节 / 字段
  0 / 4 / DWORD magic = 0x564F4649，文件前四字节 IFOV
  4 / 2 / UINT version = 1
  6 / 2 / UINT headerBytes = 32
  8 / 2 / UINT pointBytes = 48
 10 / 2 / UINT flags，bit0 表示存在出光请求
 12 / 4 / UDINT pointCount
 16 / 4 / UDINT cycleUs = 1000
 20 / 4 / UDINT payloadBytes = pointCount * 48
 24 / 4 / DWORD payloadCrc32
 28 / 4 / UDINT jobId，必须非零，默认用负载 CRC32（若 CRC 为零则用 1）

点：偏移 / 类型 / 字段
  0 / LREAL / 长轴位置 mm
  8 / LREAL / 长轴速度 mm/s
 16 / LREAL / 长轴加速度 mm/s²
 24 / LREAL / 振镜局部 X mm
 32 / LREAL / 振镜局部 Y mm
 40 / UINT  / 加工区间号，关光点为 0
 42 / USINT / laser，0 或 1
 43 / USINT / valid，必须为 1
 44 / UDINT / 源索引，必须为 0..N-1

区间号来自 laser_on 的连续非零区间，不代表恢复了原始 SVG 元素或 NC 段号。
文件不包含功率；功率在 PLC 中设置，接受开始命令时锁存。
首尾必须关光，且长轴给定速度绝对值不超过 0.01 mm/s。实际停稳另用 NC 状态确认。

五、正式工程接入，或把模块加入其他工程

1. 正式工程直接打开 工程/IFOV_Controller.sln。合入其他工程时，添加
   Tc2_Standard、Tc2_System、Tc2_EtherCAT、Tc2_MC2、Tc3_Module，
   按 import/导入顺序.txt 导入 DUT、GVL、POU，再执行 Build。
   XML 的 ProductVersion 是打包字段，不能证明它已经用该版本编译。
2. 建立一根以 mm 为单位的 NC 轴，绑定实际 CiA402 驱动器，先独立完成
   方向、编码器/丝杠比例、位置和速度单位、限位、回零及停止调试。
   连接 GVL_IFOV.Axis 的 PlcToNc / NcToPlc 与对应 NC 轴。
3. MAIN_IFOV 只加入一个 1 ms 周期 PLC 任务，周期和相位与 NC SAF、
   EtherCAT I/O 对齐。不得同时让原单从站测试程序写同一组 PDO。
4. 使用与板上固件、EEPROM 完全一致的 ESI，逐项链接下列 PDO 和诊断。
   初次空跑使用 xLaserMode=FALSE，保持加工激光物理隔离。
5. 根据实测填写 stConfig。只由操作者修改 stConfig；stActiveConfig、
   aPoints 和只读诊断由程序独占，播放中不得在线强制改写它们。
6. 把 .ifov 复制到目标运行时可读的本地英文路径，例如
   C:\IFOV_Jobs\sample.ifov。sJobFile 使用目标机路径，不能使用开发机路径。
7. 装载可先于从站就绪：空闲、播放器未运行、NC 未运动/未使能，且当前没有
   MO/RUN 请求时，xLoadAllowed=TRUE。装载和预览本身不生成运动或出光请求。
8. xLoad 给脉冲，等待 xLoadBusy=FALSE、xJobReady=TRUE、udiLoadError=0。
   xValidate 给脉冲，等待 xPreflightBusy=FALSE、xPreflightOk=TRUE。
   修改 stConfig 后须重新 Validate，生效值在 stActiveConfig。
9. 开始运动前，xReset 给一次 FALSE→TRUE→FALSE 脉冲，让激光从站完成
   清故障、关光回执确认。现场确认诊断、协议和周期相位后才设置 Verified / Linked。
   由操作者明确启用 xAxisEnable、xMotionPermit，再给 xStart 脉冲。
   xStop 为停止请求；恢复通信不会自动重启，须消除故障、复位和重新开始。
10. xLaserMode 选择加工模式，xLaserPermit 表示操作者允许，xLaserHardwarePermit
    读取现场独立联锁。LaserStream 根据 OP、PDO 序号回执和帧计数确认链路，
    先清故障并确认关光，再准备 MO，最后按有效轨迹点的 MARK、非零区间及
    有效功率请求出光。xLaserInterlockLinked、xLaserTimingVerified、
    xLaserHeartbeatProtectionVerified 是保留的旧确认变量，当前放行程序不读取它们。

默认参数下不能启动运动或请求出光：轴和激光允许均为 FALSE，功率为 0，
轴范围、跟随误差上限、振镜比例和预定位参数等待实际填写。

六、PDO 接线表：方向从主站看

振镜原版：RxPDO 共 8 字节，TxPDO 共 6 字节。
Vendor=0xE0000002，Product=0x26483052，Revision=0x00010000。
  主站输出 7010:01 INT   → qGalvoX
  主站输出 7010:02 INT   → qGalvoY
  主站输出 7010:03 UINT  → qGalvoSequence
  主站输出 7010:04 UINT  → qGalvoFlags，bit0=输出使能
  主站输入 6000:01 UINT  → iGalvoStatus
  主站输入 6000:02 UINT  → iGalvoAck
  主站输入 6000:03 UINT  → iGalvoFrames

本包的 8/6 字节映射对应现场 HL-EC-A（STM32F407VET6 / LAN9252 SPI3）。
配套固件与 ESI/SII 见“从站/振镜/固件/最新固件/README.md”。
现场不能确认原版身份和 PDO 长度时，xProtocol8Verified 必须保持 FALSE。

激光：RxPDO 共 8 字节，TxPDO 共 6 字节。
Vendor=0x000FDFFF，Product=0x4C415352，Revision=0x00020000。
  主站输出 7010:01 UINT  → qLaserDuty，0..1000 功率给定
  主站输出 7010:02 UINT  → qLaserSegment
  主站输出 7010:03 UINT  → qLaserSequence
  主站输出 7010:04 UINT  → qLaserFlags
  主站输入 6000:01 UINT  → iLaserStatus
  主站输入 6000:02 UINT  → iLaserAck
  主站输入 6000:03 UINT  → iLaserFrames
  标志：0=关光；0x8000=清故障；0x0200=MO/RUN 准备；0x0301=MARK 请求。
  duty_permille 在此固件中对应 8 位并行功率码，不是调制 PWM 占空比。

诊断输入（实际名称和类型以目标 TwinCAT I/O 树为准）：
  wMasterDevState WORD  ← EtherCAT 主站 DevState，期望为 0
  xGalvoWcInvalid BOOL  ← 振镜 WcState，FALSE 为正常
  xLaserWcInvalid BOOL  ← 激光 WcState
  xAxisWcInvalid BOOL   ← NC 驱动器 WcState
  uiGalvoEcState UINT   ← 振镜 State，期望 8=OP
  uiLaserEcState UINT   ← 激光 State
  uiAxisEcState UINT    ← NC 驱动器 State
  xLaserHardwarePermit BOOL ← 独立硬件允许链的反馈输入

NC 轴由 NC 轴配置和 AXIS_REF 处理，不在这里另写 0x6040/0x607A 等轴 PDO。
现有激光 PDO 没有真实门禁/急停/光功率反馈，不能用 iLaserStatus 代替硬件允许。

七、标定和周期语义

NC 给定 = stActiveConfig.lrAxisBase + 作业长轴位置，单位 mm。
振镜给定 = 局部位置 mm × lrGalvoScaleX/Y + lrGalvoZeroX/Y。
比例可带正负号，分别标定 X/Y；代码不能用一个未经测量的场宽系数替代标定。
预检同时检查 NC 行程、速度/加速度和振镜码范围；越界会拒绝，不裁剪轨迹。

三个命令共享 PLC 周期索引，并不证明三个物理执行时刻已经对齐。必须测量
NC 跟随延迟、EtherCAT 传输/相位、XY2 输出时序与 MO/PA 的实际边沿。
原振镜固件是突发 DMA 输出，ACK 表示命令接收，帧计数表示输出进展；
这些量均不是光斑位置反馈，也不能证明每 1 ms 已物理执行一个点。
若该固件不能满足连续 1 ms XY2 更新，应先改造并验证振镜执行接口，再接入激光。

当前 JP4 固件以最近一次合法新序号判断 10 ms 活性超时。重复旧 MARK 时，
PDO 帧计数可以继续增长，超时仍会触发关断。旧固件曾按收帧刷新该计时。
PLC 运行时检查回执和任务间隔。PLC 停止扫描时，关断依赖目标板的严格新序号
超时和现场独立硬件。应使用与当前协议一致的已验证 JP4 固件，现场验证停帧、
旧帧重放与物理关断。硬件允许输入须链接实际联锁反馈。

NC 适配器还需现场验证外部给定发生器与 MC_Stop 的切换、停机减速度、
Axis.Status 字段和目标库版本。该包没有证明当前硬件的停止距离或停机时序。
正常完成时，适配器在最后一点后多保持一个非零方向周期，再置零方向以等待
NC 停稳回执；不能仅凭给定速度为零就断言机械轴已经停止。

八、状态和诊断

uiState：0 空闲；20 首点预定位；30 外部给定/MO 准备；40 周期播放；
         50 尾点保持并确认关光、停稳；60 释放外部给定；70 中止；90 故障锁存。
xDone 只表示正常完成；xAborted 表示人工停止完成，停止不会报正常完成。
没有断点续播模式，下一次 Start 会从首点重新预定位。

uiFault：
 1 未装载/正写入/未预检；2 配置或运动允许不足；3 总线/振镜未就绪；
 4 NC 未使能或错误；5 激光未确认关光；6 激光允许丢失/激光故障；
 7 预定位超时；8 准备超时；9 尾部确认超时；10 释放超时；
11 中止超时；12 无效状态；13 时间不前进或周期间隔>2ms；
14 运动允许丢失；15 作业/播放器改变；16 外部给定意外退出；17 点或跟随误差无效。

udiLoadError：1 不能装载/路径空；2 文件头读取；3 头格式；4 点块读取；
5 CRC；6 点格式；7 首尾；8 请求标志；9 额外尾字节；10 内部状态；11 装载允许丢失。
其他数值可能是文件库返回的错误号，以 fbLoader 状态和 TwinCAT 诊断为准。
uiPreflightError：1 预检条件；2 标定配置；3 作业改变；4 点越界，见 udiBadPoint。
uiPlayerError：1 启动参数；2 播放中作业改变；3 索引越界。
uiLaserFault：1 复位回执超时；2 关光确认超时；3 空闲时仍 RUN/EMITTING；
4 功率无效；5 准备时异常 EMITTING；6 准备超时；7 加工区间号为零；
8 长请求无 EMITTING；9 持续关光后仍 EMITTING；10 状态错误；
11 链路/时钟；12 回执过旧/序号滞后；13 从站序号或超时故障。

激光 EMITTING 状态来自固件内部逻辑，不是实测出光信号。
激光和协调器同时故障时，先 Reset 让激光确认关光，等待确认后再给一次 Reset
清协调器锁存；任何复位都不会自动 Start。

九、离线验证能证明什么

测试执行实际 FB_IFOV_Player、FB_IFOV_Coordinator、FB_IFOV_LaserStream、
FB_IFOV_GalvoLink 的标量 ST 源码，而非另写一份状态机代替被测代码。
独立协议模型提供激光回执，NC 使能/停稳/外部给定与振镜就绪是模拟输入。
文件转换/CRC、拒绝坏输入、7155 点顺序、5143 个请求、干运行、停止、
故障锁存、ACK 冻结、序号回绕以及 13 个 XML 导入对象均有离线检查。

本机已原生编译：TwinCAT 文件库调用、指针和数组装载器、预检器、NC 适配器、
MAIN_IFOV 集成。没有执行这些模块的原生 PLC 运行时测试，编译成功不代表实机通过。
没有测试：真实网络/PDO、NC 运动、振镜光学输出、激光实际出光和物理同步。

新增界面诊断：udiLaserPointCount、udiFirstLaserIndex、udiLastLaserIndex。
示例对应 5143、251、5403。udiPreviewIndex 默认 3000，装载后可查看 stPreview：
其 usLaser 为 1，udiIndex 为 3000。预览索引只读缓冲区，不驱动设备。
没有请求点时，首尾请求索引为 4294967295；以计数为 0 判断“无请求”。

十、Beckhoff 原始接口资料

MC_ExtSetPointGenFeed：
https://infosys.beckhoff.com/content/1033/tcplclib_tc2_mc2/70079755.html
外部给定发生器的周期/方向要求：
https://infosys.beckhoff.com/content/1033/tf50x0_tc3_nc_ptp/12186882955.html
MC_ExtSetPointGenEnable：
https://infosys.beckhoff.com/content/1033/tcplclib_tc2_mc2/70076683.html
MC_ExtSetPointGenDisable：
https://infosys.beckhoff.com/content/1033/tcplclib_tc2_mc2/70078219.html
MC_Stop：
https://infosys.beckhoff.com/content/1033/tcplclib_tc2_mc2/70108555.html
FB_FileRead：
https://infosys.beckhoff.com/content/1033/tcplclib_tc2_system/30980619.html
F_GetActualDcTime64：
https://infosys.beckhoff.com/content/1033/tcplclib_tc2_ethercat/2268416395.html
