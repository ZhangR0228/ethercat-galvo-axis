# TwinCAT 3 激光单从站测试主站

适配当前 STM32F407ZET6 + LAN9252 的 **DB25 版**激光从站。主站使用 8 字节 RxPDO、6 字节 TxPDO，包含复位握手、MO 准备、限时 MARK、段间禁光、停光确认和故障锁存。

本目录提供可添加到 TwinCAT PLC 工程的 `.TcPOU`，以及对应 `.st` 源码；不包含机器专用的网卡、目标 AMS、I/O 链接或许可证配置。**没有执行激活、下载或真实出光。没有完成 TwinCAT 编译及硬件验收。** 离线回归实际解释执行功能块的 ST 子集，不能替代 TwinCAT 编译器和实时系统验证。

## 文件与导入

| 文件 | 用途 |
| --- | --- |
| `FB_LaserSingleSlaveTest.TcPOU` | 单从站测试功能块，可导入 |
| `MAIN_LaserSingleSlaveTest.TcPOU` | PDO 映射和调用程序，可导入 |
| 同名 `.st` | 可阅读、修改的源码；声明和实现用标记分隔 |
| `ESI/IFOV_TrajectoryLaser.xml` | 与当前协议一致的 ESI 副本 |
| `tests/test_controller.py` | 无硬件的 ST 执行回归与协议仿真 |
| `tests/results.json` | 最近一次离线回归结果 |
| `build_imports.py` | 从 ST 重新生成 TcPOU 和来源指纹 |

在现有 TwinCAT 3 PLC 工程的 POU 文件夹，使用 **Add > Existing Item** 添加两个 `.TcPOU`，添加 `Tc2_System` 库，然后把 `MAIN_LaserSingleSlaveTest` 添加到 **1 ms** 的 PLC 任务调用列表中。默认 MAIN 若仍存在，不能再次写同一组 PDO。每个从站只能由一个功能块实例写输出，并在每次任务扫描中调用一次。

导入操作参考 [Beckhoff：Add Existing Item (Object)](https://infosys.beckhoff.com/content/1033/tc3_userinterface/7737742859.html)。若当前 XAE 不接受文件版本，可按 `.st` 分别创建同名 FB 和 PROGRAM，声明放上半区、标记之后到结束关键字之前的内容放实现区。

## PDO 和诊断链接

设备身份：Vendor `0x000FDFFF`、Product `0x4C415352`、Revision `0x00020000`。使用随附 ESI，并在 I/O 启动检查中核对身份；不要因为长度相同就把振镜从站当成激光从站。本程序不写 EEPROM、不请求自动切换 OP，I/O 配置必须先正确工作。

| PLC 变量 | 从站字段 | 类型 / 长度 |
| --- | --- | --- |
| `qDuty` | RxPDO `0x7010:01 duty_permille` | UINT / 16 bit |
| `qSegment` | RxPDO `0x7010:02 segment_id` | UINT / 16 bit |
| `qSequence` | RxPDO `0x7010:03 sequence` | UINT / 16 bit |
| `qFlags` | RxPDO `0x7010:04 control_flags` | UINT / 16 bit |
| `iStatus` | TxPDO `0x6000:01 status` | UINT / 16 bit |
| `iAck` | TxPDO `0x6000:02 last_sequence` | UINT / 16 bit |
| `iCounter` | TxPDO `0x6000:03 frame_counter` | UINT / 16 bit |
| `wMasterDevState` | 主站实时 `DevState`，正常为 0 | WORD / 16 bit |
| `xFrameWcInvalid` | 对应过程数据帧的 `Frm…WcState`，无效为 1 | BOOL / 1 bit |
| `xSlaveWcInvalid` | 激光从站 `WcState`，无效为 1 | BOOL / 1 bit |

诊断变量必须使用实际 I/O 树显示的位宽和实时项；如本机呈现其他类型，修改 MAIN 类型并明确转换，不能靠错位链接凑长度。一个过程数据帧中有多个从站也必须同时检查目标从站 WcState。本程序面向单从站，主站 DevState=0 还承担全部从站 OP 的判断；FB 额外检查从站回传 OPERATIONAL 位。

完成全部链接后，才手动把 `xDiagnosticsLinked` 置 TRUE。该变量初值 FALSE，避免未链接的诊断值恰好为 0 时放行。它只表示工程映射已核对，不代替实际设备身份或物理互锁。

诊断含义参考 [Beckhoff：实时 DevState 与 FrmWcState](https://infosys.beckhoff.com/content/1033/ethercatsystem/2477875083.html) 和 [Beckhoff：WcState](https://infosys.beckhoff.com/content/1033/b110_ethercat_optioninterface/1984417163.html)。WcState 无效时输入可能冻结，所以不能只观察最近一次 `status`。

## 操作顺序

首次调试先断开真实激光器，检查 MCU 侧及电平转换后的逻辑波形。当前 MCU 为 3.3 V，用户 DB25 截图要求高电平 4.6-5.4 V；外部转换和独立禁光链路必须正确。软件 `xPermit` 不是安全认证功能块。

1. 使从站进入 OP，确认 PDO、诊断链接和正确固件版本。`xStart/xReset/xStop` 先置 FALSE。
2. 等待 `fbLaser.uiState=10`，表示链路及返回数据已连续合格至少 50 ms，但仍需复位。
3. `xReset` FALSE→TRUE，下一扫描后撤销。程序发送 `0x8000`，要求该阶段对应序号确实回传、故障清除且无 RUN/MARK/PA，再撤销复位，连续确认关闭至少 5 ms。
4. 等待 `fbLaser.xReady=TRUE`。按测试条件设置 `uiPowerSet`、时长、次数，再给 `xPermit=TRUE`。许可可由现场互锁与人工测试许可组合生成；初值 FALSE，不要 RETAIN。
5. `xStart` FALSE→TRUE，再撤销。程序锁定本次参数，开始准备。待 RUN 的有效反馈确认后，再计满 `udiPrepareMsSet` 才发 MARK。
6. MARK 命令窗口由时间戳计时。窗口结束后按次数进入 BLANK 或 STOPPING；最终保持全零命令，收到新序号对应的关闭反馈且稳定 5 ms 才给 `xDone=TRUE`、`xOffConfirmed=TRUE`。
7. `xStop=TRUE` 立即撤销 RUN/出光请求并进入 STOPPING；确认后 `xAborted=TRUE`、`xDone=FALSE`。不要用停 PLC 或停止调用功能块作为正常停光方式。
8. 故障进入 90，持续发全零；恢复链路不会自动重新出光。待恢复且 Start/Stop 已松开，再人工 Reset，成功后还需新的 Start 上升沿。

Reset 可在 `NEED_RESET/IDLE/FAULT` 接受，且必须松开 Start、Stop；运行中 Reset 不参与清故障，也不会自动启动。故障原因码保留到复位握手成功；握手中 `xFault` 可能仍为 TRUE，应看 uiState 判断复位进度。新启动或复位清除上次 Done/Aborted。

## 参数与时序

| 参数 | 默认值 | 允许范围 / 解释 |
| --- | --- | --- |
| `uiPowerSet` | 0 | 2-1000；0 默认禁止启动；映射为 8 位功率码，不是 PRR 占空比 |
| `uiRepeatSet` | 1 | 1-20 个 MARK 窗口；无无限连续出光模式 |
| `udiPrepareMsSet` | 15 | 15-5000 ms；从有效 RUN 反馈之后开始计时 |
| `udiOnMsSet` | 100 | 10-1000 ms；从首个 MARK 命令进入输出映像开始计时 |
| `udiBlankMsSet` | 100 | 5-5000 ms；从有效的 PA 关闭且 RUN 保持反馈后计时 |

数值范围是台架程序限制，不是具体激光器的安全工艺范围或型号允许范围。功率、时长、次数在 Start 接受时快照锁定；在线改参数只影响下一次测试。

MO 先行与频率由从站执行；PB5（JP4-12）当前固定 20 kHz、50%，本程序没有频率/脉宽字段。主站 MARK 开始后必须在 50 ms 内见到对应新反馈的 EMITTING；对短窗口若结束仍未见到该反馈，也判故障。准备和禁光阶段已确认的 RUN/PA 状态若意外改变，立即判故障；MARK 期间已确认的 EMITTING 若意外撤销，也判故障。`uiCompleted` 只表示程序窗口执行并见过软件出光反馈，不表示实际光学加工完成。

时间来自 [Beckhoff：F_GetSystemTime](https://infosys.beckhoff.com/content/1033/tcplclib_tc2_system/3622991755.html)，单位 100 ns，每次调用读取当前系统时间。没有使用“扫描次数 × 1 ms”作为窗口计时。该函数是系统时间，不是对时钟调整免疫的单调时钟；检测倒退、重复时间或相邻调用间隔超过 3 ms 时，在已建立控制的状态中锁存故障。系统时钟调整可能导致测试中止。

**MARK 命令窗口、PA 高电平时间、真实光学出光时间是不同量。** PLC 扫描、总线和从站处理有延迟，窗口结束在下一次任务执行时处理；CPU 卡死期间这段代码无法主动关闭输出。不能把 100 ms 参数理解为经过测量保证的 100 ms 光脉冲。

## 状态与故障

| uiState | 含义 | flags |
| --- | --- | --- |
| 0 | WAIT_LINK：等待链路稳定 | 0000 |
| 10 | NEED_RESET：等待人工无光复位 | 0000 |
| 20 | RESET_ASSERT：复位命令与反馈握手 | 8000 |
| 30 | RESET_RELEASE：撤销复位并确认关闭 | 0000 |
| 40 | IDLE：可等待新的启动 | 0000 |
| 50 | PREPARE：MO 与频率准备 | 0200 |
| 60 | MARK：限时出光请求 | 0301 |
| 70 | BLANK：段间禁光、MO 保持 | 0200 |
| 80 | STOPPING：持续发送关闭并等待确认 | 0000 |
| 90 | FAULT：故障锁存，禁止自动重启 | 0000 |

| uiFaultCode | 含义 |
| --- | --- |
| 1 | 时间戳倒退/不推进，或相邻调用间隔超过 3 ms |
| 2 | I/O 诊断无效，或从站 OPERATIONAL 撤销 |
| 3 | 返回序号或计数超过 5 ms 未推进、序号滞后超过 4 帧，或 FRAME_FRESH 撤销 |
| 4 | 从站序号/超时故障位非零 |
| 5 | 复位阶段 500 ms 内未获得合格确认 |
| 6 | 启动参数越界 |
| 7 | 准备阶段 50 ms 内未确认正确反馈 |
| 8 | MARK 未确认 EMITTING，或窗口结束仍未确认 |
| 9 | BLANK 阶段 50 ms 内未确认 PA 关闭且 RUN 保持 |
| 10 | 关闭确认 100 ms 超时 |
| 11 | IDLE 出现 RUN/PA，或 PREPARE 意外出现 PA |
| 12 | 非法状态值 |
| 13 | 活跃测试期间许可被撤销 |
| 14 | MARK 已见 EMITTING 后，有效反馈又意外丢失出光状态 |

错误码保留第一项锁存原因。RESET_ASSERT 允许从站旧故障位存在，直到复位确认或超时；该阶段不按旧的序号窗口提前拒绝复位，避免 PLC 重启后的序号重新建立产生死锁。

`sequence` 每个扫描周期递增，在 65535→0 显式回绕；各阶段切换不重置。对返回序号允许最多 4 帧正常滞后；确认阶段使用“该阶段首帧序号 + 已发送次数 + 返回计数已变化”的条件，不把上一阶段的旧零状态当确认。每阶段最大长度远小于 32768 个 1 ms 周期，16 位模比较才保持无歧义。

## 验证与使用边界

在本目录运行：

```powershell
python build_imports.py
python tests/test_controller.py
```

离线测试结果写入 [测试结果](../测试结果/twincat_offline_results.json)。同目录的 `twincat_single_slave.zip` 是 2026-11-11 导出包，保留了当时的目录和脚本。

回归使用受限 ST 解释器执行 **实际 FB 实现文本**，用从站协议仿真注入正常反馈、延迟、冻结、故障和断线。它检查控制顺序和回归属性，不检查 TwinCAT 类型系统、库解析、导入兼容性、实际任务/I/O 相位、抖动或真实波形。修改源码后必须重新生成导入文件并重新测试，之后在 TwinCAT 中 Build。

现场至少验证：不复位不启动；复位不出光；MO 准备先于 MARK；按次数限时停止；Stop/撤销许可/断线/冻结反馈均撤销请求；恢复不自动重新出光；关闭确认超时不报告 Done；参数在测试中不可改变本次波形。进一步测量激光器侧 PA/MO/锁存/20 kHz 波形。

`xOffConfirmed` 是命令和从站软件状态的确认，**不是光学探测器或硬件安全反馈**。2026-11-17 已烧录的 JP4 固件已改为只在新序号时刷新活性，重复旧 MARK 超过 10 ms 将锁存 TIMEOUT 并关断；实际 C 代码回归通过，EtherCAT 实机冻结复测仍待完成。此保护依赖 MCU 代码继续执行，不是独立硬件关断。当前报警引脚和急停反馈未接入该 PDO，不应把 `xPermit` 常量 TRUE 当成已经具备互锁。

既有 PDF 指南的简单 ST 示例仍保留，本目录为增强实现，不覆盖旧示例，也不修改从站固件。
