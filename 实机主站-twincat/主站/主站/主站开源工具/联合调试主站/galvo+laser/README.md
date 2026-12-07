# 振镜与激光联合控制逻辑

本文说明 `galvo+laser` 主站、振镜 EtherCAT 从站和激光 EtherCAT 从站之间的信号关系、周期控制顺序及安全约束。

主站演示入口为 [master-galvo-laser.sln](master-galvo-laser.sln)，源码为 [master_galvo_laser_demo.cpp](master_galvo_laser_demo.cpp)。本目录另有 [双从站演示](dual-slave-demo.sln) 和 [XY2 演示](galvo-laser-xy2-demo.sln)，共用同一份 C++ 源码。下文记录接口约定和控制设计。当前激光板接线以 [JP4 固件说明](../../../../从站/激光/STM32源代码/control-test/STM32F407%20Ethercat/README.md) 为准。

## 1. 系统分工

```text
轨迹文件 / 上位机任务
          |
          v
    galvo+laser 主站
      |           |
      | EtherCAT  | EtherCAT
      v           v
  振镜从站       激光从站
      |           |
      | XY2-100   | 5 V TTL
      v           v
  振镜驱动器      N30 CO2 激光器
```

- **主站**：读取同一条轨迹，按 EtherCAT 周期生成振镜位置命令和激光轨迹段命令；决定何时允许运行、何时出光；监视两个从站的状态并执行联锁。
- **振镜从站**：接收目标 X/Y 和序号，在两个 EtherCAT 目标点之间进行高频插补，并输出 XY2-100 信号。它只负责运动，不自行决定是否出光。
- **激光从站**：接收功率、轨迹段编号、序号和控制标志，满足全部安全条件时才输出激光 Enable/PWM；通信异常或命令异常时立即关光。

## 2. 两个从站必须使用同一个轨迹时基

主站每个 EtherCAT 周期只生成一帧联合命令。振镜命令和激光命令必须来自同一个轨迹采样点，并使用相同的 `sequence`。

```text
联合帧 n
  ├─ 振镜：X[n]、Y[n]、sequence=n
  └─ 激光：duty[n]、segment_id[n]、sequence=n、flags[n]
```

不要分别用两个不相关的线程推进振镜和激光轨迹。否则线程调度抖动可能造成“位置已经变化但激光仍在上一段出光”。

推荐主站以固定周期执行：

1. 接收上一周期的 TxPDO。
2. 检查 EtherCAT 工作计数、两个从站状态和故障位。
3. 根据轨迹生成本周期的振镜与激光联合命令。
4. 先在内存中同时更新两个从站的 RxPDO。
5. 一次发送本周期过程数据。
6. `sequence` 加一。

## 3. 振镜从站控制逻辑

### 3.1 主站下发

联合工程应至少向振镜从站发送以下 8 字节数据：

| 字段 | 类型 | 作用 |
| --- | --- | --- |
| `x_code` | `uint16_t` | X 轴目标 XY2-100 位置码 |
| `y_code` | `uint16_t` | Y 轴目标 XY2-100 位置码 |
| `sequence` | `uint16_t` | 联合帧序号 |
| `control_flags` | `uint16_t` | 运行、复位或其他控制标志 |

### 3.2 从站执行

振镜从站收到新目标后：

1. 保存本周期目标 X/Y。
2. 检查序号和 EtherCAT 状态。
3. 在当前点与新目标点之间进行插补。
4. 以约 100 kHz 帧率输出 XY2-100；EtherCAT 周期与 XY2-100 帧率不是同一个频率。
5. 将已接收序号、运行状态或故障状态通过 TxPDO反馈给主站。

退出 OP、PDO 看门狗超时或发生本地故障时，振镜应停止接受新轨迹，并进入预先定义的安全行为。安全行为必须在联调前明确选择：

- 保持最后位置；或
- 移动到安全位置。

无论选择哪一种，主站都必须先关闭激光。

## 4. 激光从站控制逻辑

### 4.1 RxPDO：主站到激光从站

现有激光轨迹固件使用 8 字节 RxPDO：

| 字段 | 类型 | 取值/作用 |
| --- | --- | --- |
| `duty_permille` | `uint16_t` | 功率占空比，范围 `0..1000` |
| `segment_id` | `uint16_t` | 非零轨迹段编号 |
| `sequence` | `uint16_t` | 联合帧序号 |
| `flags` | `uint16_t` | 段类型、出光请求、任务运行和故障复位 |

`flags` 定义：

| 位 | 名称 | 含义 |
| --- | --- | --- |
| `0..2` | 段类型 | `0=RAPID`，`1=MARK`，`2=DWELL` |
| `8` | `LASER_REQUEST` | 请求出光 |
| `9` | `RUN_ACTIVE` | 联合任务正在运行 |
| `15` | `FAULT_RESET` | 在无出光请求时复位锁存故障 |

激光从站只有在以下条件**全部成立**时才允许出光：

```text
EtherCAT 为 OP
AND 最近一帧 PDO 未超过 10 ms
AND sequence 连续
AND RUN_ACTIVE = 1
AND 段类型为 MARK
AND segment_id != 0
AND LASER_REQUEST = 1
AND duty_permille != 0
AND 无序号故障
AND 无超时故障
```

`RAPID` 快移段不得出光。当前固件也不会在 `DWELL` 段出光；如果后续工艺需要驻留打点，必须明确修改协议和从站逻辑，不能仅由主站把 PWM 置高。

### 4.2 TxPDO：激光从站到主站

| 字段 | 类型 | 作用 |
| --- | --- | --- |
| `status` | `uint16_t` | 工作状态与故障位 |
| `last_sequence` | `uint16_t` | 最近接受的序号 |
| `frame_counter` | `uint16_t` | 已接收帧计数 |

`status` 位：

| 位掩码 | 含义 |
| --- | --- |
| `0x0001` | 从站处于 Operational |
| `0x0002` | PDO 命令仍在 10 ms 有效期内 |
| `0x0004` | 任务运行 |
| `0x0008` | 当前为 MARK 段 |
| `0x0010` | 激光正在输出 |
| `0x0100` | sequence 跳变故障 |
| `0x0200` | PDO 超时故障 |

序号跳变或 PDO 超时会锁存故障并关光。复位步骤为：

1. 主站先清除 `LASER_REQUEST`，并令 `duty_permille=0`。
2. 发送带 `FAULT_RESET` 的安全帧。
3. 确认激光 TxPDO 故障位清零。
4. 从新的连续序号开始运行。

## 5. 主站联合状态机

推荐主站使用以下状态机：

### `INIT`

- 两个从站输出均置为安全值。
- 激光 `duty=0`、`LASER_REQUEST=0`、`RUN_ACTIVE=0`。
- 扫描并核对振镜从站和激光从站的身份、PDO 长度及排列顺序。

### `WAIT_OP`

- 请求两个从站进入 OP。
- 未确认两个从站均为 OP 前，禁止置位激光运行和出光标志。

### `READY`

- 通信正常，振镜保持起始位置。
- 激光保持关闭。
- 等待人工启动、门禁闭合、急停释放及其他设备就绪。

### `RUN`

- 每周期同时发送振镜和激光联合帧。
- `RAPID`：更新振镜位置，激光功率为零且不请求出光。
- `MARK`：更新振镜位置；仅在全部联锁成立时发送功率和出光请求。
- `DWELL`：振镜保持目标位置；按当前协议保持关光。
- 每周期核对两个从站反馈的序号、工作计数和故障位。

### `STOPPING`

正常停止也必须按安全顺序执行：

1. 先发送至少一个明确的关光帧。
2. 确认激光 `EMITTING` 位已经清零。
3. 再停止振镜轨迹或移动到安全位置。
4. 清除 `RUN_ACTIVE`。

### `FAULT`

任一条件异常时立即进入：

- 任一从站离开 OP；
- EtherCAT 工作计数不正确；
- PDO 超时或 sequence 不连续；
- 振镜从站报告故障；
- 激光从站报告故障；
- 门禁、急停、冷却或激光器本体状态异常；
- 主站轨迹数据耗尽、越界或解析失败。

进入 `FAULT` 后，主站首先发送关光命令，并禁止自动恢复出光。故障复位应要求故障原因消失并由操作者明确确认。

## 6. 信号控制原则

### 运动与出光的先后关系

- 启动：通信正常 → 振镜到起点 → 确认联锁 → 允许任务运行 → MARK 段请求出光。
- 停止：撤销出光请求 → 确认关光 → 停止振镜。
- 故障：不等待振镜响应，立即撤销激光 Enable/PWM。

### 软件与硬件联锁

EtherCAT/PDO 联锁不能替代硬件安全回路。建议将急停、门禁和激光器外部安全锁直接串入激光器 `Control Enable` 硬件链路。主站和激光从站的软件只提供第二层许可。

激光器上的 RJ45 是 TTL 控制 I/O，不是以太网接口；它应连接专用的 5 V TTL 驱动/隔离板，不能接 EtherCAT 网口、普通交换机或电脑网卡。

## 7. 主站实现时必须确认的项目

- 实际 EtherCAT 周期以及 DC/Sync0 策略。
- 振镜从站最终的 RxPDO、TxPDO 字节布局。
- 两个从站的固定识别方式，不能只依赖总线位置。
- 振镜异常时“保持最后位置”还是“回安全位置”。
- `DWELL` 是否永远禁光；若需要驻留出光，应新增明确模式。
- 激光器 `LASER OK`、`Temperature OK`、`Voltage OK` 是否进入激光从站 TxPDO。
- 主站 WKC 期望值、丢帧阈值和故障恢复流程。
- 真实激光器接入前，先断开光源，用示波器验证 Enable/PWM、断网、退出 OP、序号跳变和急停时的关光行为。

## 8. 联合主站 Demo

Visual Studio 解决方案：`master-galvo-laser.sln`。

程序按产品码识别振镜和激光从站，不依赖物理站位；旧振镜 EEPROM 身份不匹配时，
仅在另一个从站的 PDO 严格为 8 字节输出/6 字节输入时允许兼容识别。

安全通信测试（两个从站均不执行输出）：

```powershell
.\master-galvo-laser.exe "\Device\NPF_{网卡GUID}"
```

只运行振镜轨迹、不出光：

```powershell
.\master-galvo-laser.exe "\Device\NPF_{网卡GUID}" --run --ms 3000 --amplitude 1000
```

振镜与激光联合运行（示例为 10% 占空比）：

```powershell
.\master-galvo-laser.exe "\Device\NPF_{网卡GUID}" --run --fire --duty 100 --ms 3000 --amplitude 1000
```

状态机顺序为 READY/RAPID → MARK → STOPPING；停止时先撤销激光请求并确认
`EMITTING` 清零，再禁用振镜。WKC、振镜 STALE 或激光故障均会进入联合停止流程。

## 9. 当前实现状态

- `多从站联合调试/galvo+laser/`：已有 SOEM C++ 联合控制 Demo 和 Visual Studio 解决方案。
- 激光轨迹从站：已有 8 字节轨迹段 PDO、10 ms 看门狗、序号检查和关光保护。
- 振镜从站：已有 EtherCAT PDO 到 XY2-100 输出的相关工程和验证记录，但联合主站实现前仍需锁定最终使用的固件版本及 PDO。
