# 振镜与雷赛 CL3B-EC507 的 C++ 联调测试

本目录包含两个可编译、可运行的 C++17 命令行程序：

| 程序 | 用途 |
| --- | --- |
| `galvo_test.exe` | 振镜 X、Y、小幅圆形轨迹测试 |
| `galvo_axis_test.exe` | 振镜 + 一台 CL3B-EC507；同周期运动或按轴反馈做反向补偿 |

程序使用现有 **SOEM** 作为 EtherCAT 主站，不依赖 PLC 程序，也不依赖 TwinCAT。TwinCAT 在另一台电脑上不影响编译；测试时，一条 EtherCAT 总线只能由当前使用的主站控制。这不是 TwinCAT 实时 C++ 模块工程，Windows 用户态循环的定时抖动仍然存在。

本次交付验证为本机编译、离线轨迹和模拟网络测试，**尚未进行这套新程序的实机运动验证**。不会仅凭源码或型号认定板子当前烧录的固件正确。

## 1. 文件与编译

| 文件 | 内容 |
| --- | --- |
| `galvo_test.cpp` / `galvo_axis_test.cpp` | 两个程序入口 |
| `test_core.cpp` / `.hpp` | 轨迹、单位换算、CiA402 状态判断、PDO 校验 |
| `soem_test.cpp` | 扫描、读取 PDO、OP 切换、循环交换、停止与 CSV |
| `tests/core_tests.cpp` | 轨迹边界、位置溢出、映射、状态机、命令行验证 |
| `tests/fake_network_tests.cpp` | 使用替代 SOEM 函数的正常运行与故障注入测试，不链接真实网络库 |
| `build.ps1` | 编译并运行离线测试；不会启动实机测试 |
| `run_joint.ps1` | 通过具名参数调用联动程序；默认离线，`-Run` 才运动 |

环境：Windows x64、Visual Studio 2022 的 C++ 桌面开发工具、CMake、现有 SOEM 构建。运行真实网络程序还需要 Npcap/兼容的 `wpcap.dll` 和 `Packet.dll`。如果 Npcap 只允许管理员使用，应在管理员终端运行网络测试。

在本目录打开 PowerShell：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

此电脑也可指定 VS 路径：

```powershell
.\build.ps1 -VSInstance 'D:\VSC++\products'
```

生成位置：

```text
build\galvo_commissioning.sln
build\Release\galvo_test.exe
build\Release\galvo_axis_test.exe
```

默认复用 `../../SOEM-master/SOEM-master/build/ifov-eeprom/Release/soem.lib`，不下载依赖。复制到其他电脑时，需要同时提供 SOEM 源码头文件、生成头文件、x64 库；也可以通过 CMake 的 `SOEM_ROOT`、`SOEM_BUILD` 指向其他已有构建。构建脚本将输出写入工作区的 `agent/build/commissioning-tests`。

归档的联调 CSV 见 [测试日志](../../../../多从站联合调试/测试日志/README.md)。

## 2. 四种运行方式

| 参数 | 行为 | 是否运动 |
| --- | --- | --- |
| `--dry-run` | 计算轨迹并导出 CSV，不打开网卡 | 否 |
| `--scan` | SOEM 请求 INIT/PREOP，读取身份和 PDO；不配置过程映像、不请求 OP | 不发送运动 PDO，但会改变 EtherCAT 状态 |
| `--monitor` | 配置过程映像、请求 OP、交换 PDO；振镜 enable=0、轴控制字=0 | 不使能；会接管通讯并影响设备状态 |
| `--run` | 校验通过后使能并运行轨迹 | 是 |

无参数显示帮助。仅指定轨迹参数而未选运行方式时，默认 `--dry-run`。`--list-adapters` 只列出网卡。

实机测试使用独立测试链路：振镜单独测试只允许 1 个从站；联动只允许 1 个振镜 + 1 个轴驱动器。不要接入其他 I/O、激光控制器或正在运行的设备。程序没有出光控制逻辑。

## 3. 先跑离线测试

```powershell
# 振镜 X；也可把 x 改成 y 或 circle
.\build\Release\galvo_test.exe --dry-run --pattern x --amplitude-code 100 --period-s 4 --cycles 2

# 联动：下面两个换算系数仅是离线示例，不是你的实际标定值
.\build\Release\galvo_axis_test.exe --dry-run --coupling split `
  --axis-counts-per-mm 2000 --galvo-codes-per-mm 1000 `
  --axis-amplitude-mm 0.2 --galvo-amplitude-mm 0.1

# 振镜根据上一周期轴位置作反向补偿
.\build\Release\galvo_axis_test.exe --dry-run --coupling hold-world `
  --axis-counts-per-mm 2000 --galvo-codes-per-mm 1000 `
  --axis-amplitude-mm 0.2 --axis-limit-mm 1 --galvo-limit-code 1000
```

离线联动以“延迟一周期、量化到计数的理想轴”为输入，不模拟电机动力学。CSV 的 `source=simulation`，不能作为实际跟随精度证明。

轨迹每一周期从 0 出发、到达幅值后回到 0；相邻周期正负交替。采用 `64*u^3*(1-u)^3` 包络，周期连接处速度、加速度为 0。`circle` 是从中心平滑展开再收回的圆形扫描轨迹，半径带包络，不是全程恒定半径。

## 4. 实机先扫描、再检查通讯

```powershell
.\build\Release\galvo_test.exe --list-adapters
$nic = Read-Host '粘贴测试网卡的完整 Npcap 名称，例如 \Device\NPF_{...}'
.\build\Release\galvo_test.exe --scan --ifname $nic
```

扫描会输出每个从站的序号、Vendor ID、Product Code、Revision、当前状态和 PDO 对象/位偏移。轴还会尝试读取 `6041`、`6061`、`6092:01`。某项 CoE 读取失败会返回非零退出码，并保留已发现从站的信息。

振镜单独接入时：

```powershell
.\build\Release\galvo_test.exe --monitor --ifname $nic --period-s 5 --cycles 1 --cycle-us 10000 --max-jitter-us 10000
```

振镜 + 轴接入时，填写扫描得到的轴从站序号：

```powershell
$axisIndex = [int](Read-Host 'CL3B-EC507 的从站序号（从 1 开始）')
.\build\Release\galvo_axis_test.exe --monitor --ifname $nic --axis-slave $axisIndex
```

联动 monitor/run 自动配置轴 DC Sync0，并读回 ESC 激活位、周期寄存器。monitor 不切换应用层操作模式，保持读到的 `6061` 模式，发送控制字 0。

扫描和监控会刷新每个从站的 PREOP 状态，再读取 CoE。监控模式使用 10 ms 收帧超时，以上例采用 10 ms 周期检查 Windows 下的振镜单站通信。

通讯检查关注从站能否进入 OP、WKC 是否达到期望值、振镜 `ack` 是否随 sequence 更新。禁用振镜时帧计数可保持原值。进入 OP 失败时，终端会显示从站状态、AL 状态码和 SOEM 错误。

## 5. 振镜实机小幅测试

先确认机械/光学范围允许该码值，再运行。首次使能先给出 X=0、Y=0，振镜没有实际位置反馈，因此这里的零是指令零位，并非自动捕获的当前位置。程序中的码值没有自动转换成角度或毫米。

```powershell
.\build\Release\galvo_test.exe --run --ifname $nic `
  --pattern x --amplitude-code 50 --galvo-limit-code 100 `
  --period-s 4 --cycles 2 --cycle-us 1000
```

Y 测试把 `--pattern x` 改为 `--pattern y`；圆形测试改成 `circle`。

适用的振镜协议严格限定为原先成功版本的 **Rx 8 字节 / Tx 6 字节**：

| 方向 | 对象 | 类型 | 含义 |
| --- | --- | --- | --- |
| 主站 → 振镜 | `7010:01` | INT16 | X 码值 |
| 主站 → 振镜 | `7010:02` | INT16 | Y 码值 |
| 主站 → 振镜 | `7010:03` | UINT16 | sequence |
| 主站 → 振镜 | `7010:04` | UINT16 | control_flags，bit0 为使能 |
| 振镜 → 主站 | `6000:01` | UINT16 | status |
| 振镜 → 主站 | `6000:02` | UINT16 | last_sequence |
| 振镜 → 主站 | `6000:03` | UINT16 | frame_counter |

并核对 Vendor=`0xE0000002`、Product=`0x26483052`、Revision=`0x00010000`。现场 HL-EC-A（STM32F407VET6 / LAN9252 SPI3）使用这组 8/6 字节映射。身份或映射不符时退出测试。

原协议没有振镜实际位置反馈。sequence 应答、frame_counter 增长只用于检查固件应用处理情况；XY2-100 电气波形仍需用示波器/逻辑分析仪验证。旧固件的突发输出方式也不能据此视为连续、DC 锁相的 XY2-100 输出。

## 6. CL3B-EC507 的 PDO 与换算

程序读 `1C12/1C13` 以及其指向的映射对象，按实际位偏移访问数据，不假定轴 PDO 固定为 7 字节。当前支持的轴应用对象如下：

| 方向 | 必需对象 | 位宽 |
| --- | --- | --- |
| Rx | `6040:00` 控制字 | 16 |
| Rx | `607A:00` 目标位置 | 32 |
| Rx | `6060:00` 操作模式 | 8 |
| Tx | `6041:00` 状态字 | 16 |
| Tx | `6064:00` 实际位置 | 32 |
| Tx | `6061:00` 模式显示 | 8 |

字段可换序、可有 padding；Tx 可包含额外反馈字段。Rx 除以上对象和 padding 外暂不接受其他对象，避免把额外数字输出/偏移等误写成零。若当前 PDO 不匹配，先用驱动器配置工具或 TwinCAT 在 PREOP 配置专用映射，并核对重新上电后的实际映射。本程序**不自动重映射，不写 EEPROM，不自动清故障，不回零**。

可供配置核对的最小布局：

```text
1C12:01 -> 1600
1600:01 = 0x60400010
1600:02 = 0x607A0020
1600:03 = 0x60600008
1600:00 = 3, 1C12:00 = 1

1C13:01 -> 1A00
1A00:01 = 0x60410010
1A00:02 = 0x60640020
1A00:03 = 0x60610008
1A00:00 = 3, 1C13:00 = 1
```

这张表是映射内容，不是可以按列出顺序直接执行的 SDO 写入脚本。修改映射需要先清分配/映射计数、写条目、恢复计数，具体以驱动器手册及当前 ESI 为准。

轴运动采用 CSP，`6060=8`，并等待 `6061=8` 后进入 Operation Enabled。使能前捕获 `6064` 为测试起点，目标为：

```text
607A = 起点计数 + round(相对位移毫米 × axis_counts_per_mm)
```

丝杠轴可按以下关系初算，再用实际位移标定：

```text
axis_counts_per_mm = 电机每转指令计数 × (电机转数 / 丝杠转数) / 丝杠导程(mm/转)
```

CL3B 的细分数可由 `2001` 或 `6092:01` 核对，两者关联；**不要直接把编码器分辨率当成每毫米位置计数**。程序只读取细分数，不修改它。两个换算系数允许负号，以统一轴运动和振镜投影的 X 正方向。

`galvo_codes_per_mm` 是工作平面上的振镜 X 码值/mm 标定，取决于镜头、工作距离等。它不能由驱动器型号推得；只在已标定的小范围内使用线性换算。

## 7. 实机联动命令

下面的脚本会要求输入尚未确定的标定、身份和幅值。所有幅值、限幅均相对测试起点；没有回原点动作。先用相同参数去掉 `-Run` 生成离线轨迹，再加 `-Run` 做实际测试。

```powershell
$axisVendor = Read-Host '扫描得到的轴 Vendor ID，例如 0x...'
$axisProduct = Read-Host '扫描得到的轴 Product Code，例如 0x...'
$axisScale = [double](Read-Host '已标定的轴计数/mm，可带负号')
$galvoScale = [double](Read-Host '已标定的振镜 X 码值/mm，可带负号')
$axisAmplitude = [double](Read-Host '允许的轴测试幅值，mm')
$axisLimit = [double](Read-Host '允许的轴相对行程限幅，mm')
$maxSpeed = [double](Read-Host '允许的轴规划速度上限，mm/s')
$followingLimit = [double](Read-Host '允许的轴跟随误差，mm')
$galvoLimit = [int](Read-Host '允许的振镜码值限幅')

# 默认离线；同一组参数确认后加 -Run，才会访问网卡并运动
.\run_joint.ps1 -IfName $nic -AxisSlave $axisIndex `
  -AxisVendor $axisVendor -AxisProduct $axisProduct `
  -AxisCountsPerMm $axisScale -GalvoCodesPerMm $galvoScale `
  -AxisAmplitudeMm $axisAmplitude -AxisLimitMm $axisLimit `
  -MaxSpeedMmS $maxSpeed -FollowingErrorMm $followingLimit `
  -GalvoLimitCode $galvoLimit -Coupling hold-world
```

两种联动的定义：

| 模式 | 轴目标 | 振镜目标 |
| --- | --- | --- |
| `split` | `A × b(t)` | `B × b(t)`，同时运动；通过 `-GalvoAmplitudeMm` 设置 B |
| `hold-world` | `A × b(t)` | `-上一有效周期的轴实际相对位移`，补偿轴运动 |

`hold-world` 假定该机械布局满足 `工件平面 X ≈ 轴相对 X + 振镜相对 X`，需要先标定符号；它是单轴、小范围验证，不包含双轴坐标变换、延迟预测或视场畸变补偿。CSV 中的 `world_x_estimate_mm` 用“本次收到的轴位置 + 本次发送的振镜指令换算值”计算，存在传输/执行延迟，且没有光学位置反馈，不能当成实际光斑精度。

正式联动前，配置并核对 `60B0=0`、`605A=2 或 6`、`6085>0`。程序会读回检查；按规划速度推算的急停减速时间须不超过 1 秒。所有硬件限位、急停、驱动器速度/加速度限制仍需在现场配置。

根据雷赛 [CL3B-EC507 用户手册 V1.4](https://test.leisai.com/upload/file/2025/07/31/CL3B-EC507%E2%80%94%E7%94%A8%E6%88%B7%E6%89%8B%E5%86%8C%20V1.4.pdf) 第 5.1.2、6.7、6.8、7.4 节及对象字典，CSP 应使用 DC 同步，周期按 250 μs 的整数倍选择。本程序把可选周期收紧为 1–10 ms，默认 1 ms；仅使能轴 Sync0，原振镜固件仍按自身逻辑执行。

## 8. 日志、退出与判定

默认 CSV 写入启动目录下的 `logs/`，包含时间、主机迟到量、WKC、振镜码值/应答/帧计数、轴状态/模式/目标/实际计数和位移。`--log 路径.csv` 可指定位置；已有文件不会覆盖。正常退出码 0，参数错误、通讯或运动检查失败为 1。

程序逐周期检查 WKC，检查应答是否超过 100 ms 不更新；使能振镜后检查 frame_counter 是否超过 250 ms 不增长。联动再检查轴故障、限位状态、运行模式、相对行程和跟随误差。轨迹速度采用保守上界 `6*abs(A)/周期` 校验，不代表已验证实际速度、加速度或机械负载能力。

正常结束：轨迹回到相对零位，保持至轴接近起点并稳定至少 100 ms（最多等待 2 秒），再禁用输出并请求 SAFEOP。

Ctrl+C、WKC 不符、异常模式等：保留最后的轴目标值，请求 `6040=2` 快速停止，禁用振镜；最多等待 2 秒后发送 `6040=0`，请求 SAFEOP 并关闭连接。停止行为由 `605A/6085` 和机械配置决定。程序终止、网线中断、Windows 卡顿可能使停止请求无法送达，所以它不替代硬件急停/限位，尤其不能把软件停止当作垂直轴抱闸控制。

默认主机迟到阈值 1000 μs，CSP 运行时不能设置得超过一个周期。程序使用绝对时间调度和有限幅 DC 相位修正；迟到超限立即停止，不跳过轨迹点追赶。严格同步/生产精度测试应移到可保证时序的实时主站环境，当前程序用于分步联调。

CSV 在停止后集中写盘，若进程被强杀/断电，本次内存日志可能丢失。通常只需保留对应 CSV 和终端错误即可定位问题。

## 9. 本目录验证范围

`build.ps1` 运行 18 项 CTest：8 项核心/离线/参数检查，以及 10 项模拟网络场景。模拟场景包括正常振镜、正常联动、WKC 丢失、模式丢失、跟随误差、驱动故障、DC 时间停止、缺失 PDO、错误身份和 OP 失败，验证使能、停止和拒绝运行的路径。

模拟网络测试不验证实际 LAN9252 固件、CL3B ESI、实际 DC 相位、Windows 实机定时、XY2-100 波形或机械位移；这些需要按前述步骤在现场完成。
