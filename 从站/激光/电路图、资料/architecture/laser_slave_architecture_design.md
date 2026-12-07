# 激光器 EtherCAT 从站架构设计规划

## 背景与依据

当前工程已经实现了一个基于 `LAN9252 + STM32F407 + SOES/SSC 风格协议栈` 的 EtherCAT 振镜从站。已有振镜从站通过 CoE 对象字典暴露 PDO，主站周期性写入 `x_code/y_code/sequence/control_flags`，从站在收到 RxPDO 后输出 XY2-100。

工程内可见的光学说明面向 CO2 激光振镜系统：激光器输出 `10.6 um` 红外光，经过准直/扩束、RC1001CO2 振镜和 CO2 场镜后到达工件平面。该说明强调：

- CO2 激光不可见，必须把激光使能、功率输出和故障联锁作为安全关键逻辑处理。
- 实际加工线宽受功率、速度、材料热扩散、焦点偏差、脉冲/连续模式影响。
- 振镜负责位置，激光器负责能量，两者必须在同一 EtherCAT 周期内由主站协调。

当前仓库没有单独的激光器电气说明书文件。因此本文按 CO2 激光器常见接口规划架构：`laser_enable`、`PWM/TTL 调制`、可选 `0~10 V 模拟功率`、外部急停/门禁/水冷/电源就绪输入、故障反馈输入。正式落地前必须用真实激光器说明书补齐电平、极性、频率范围、最大占空比、延时和保护时序。

## 设计目标

激光器从站应当是一个独立、可配置、可诊断的 EtherCAT 设备，也可以作为后续多功能板卡的一个模块。核心目标：

- OP 前通过 CoE SDO 配置激光器物理参数、极性、功率限幅、PWM 频率和安全策略。
- OP 中通过 RxPDO 接收周期性激光命令，输出确定性的激光使能和功率调制。
- 任何通信丢失、门禁断开、外部急停、水冷异常、电源未就绪、参数越界都必须进入安全关光。
- TxPDO 提供状态、故障码、实际输出、输入联锁状态和序号回读，便于主站闭环记录。
- 配置参数可写入 STM32 Flash 双槽区域，掉电后自动恢复。

## 推荐硬件接口

建议激光器从站硬件至少提供以下 I/O：

| 类型 | 信号 | 说明 |
| --- | --- | --- |
| 数字输出 | `LASER_ENABLE` | 激光总使能，默认低电平关光，极性可配置 |
| 数字输出 | `LASER_GATE` | 高速门控/出光门，和轨迹同步 |
| PWM 输出 | `LASER_PWM` | 功率/脉冲调制，定时器硬件输出 |
| 模拟输出 | `POWER_AO` | 可选，0~10 V 或 0~5 V 功率设定 |
| 数字输入 | `E_STOP_IN` | 外部急停，硬件优先关光 |
| 数字输入 | `DOOR_IN` | 门禁/盖板联锁 |
| 数字输入 | `WATER_OK_IN` | 水冷/风冷正常 |
| 数字输入 | `PSU_READY_IN` | 激光电源 ready |
| 数字输入 | `LASER_FAULT_IN` | 激光器故障反馈 |
| 模拟输入 | `POWER_FB_AI` | 可选，功率/电流/温度反馈 |

硬件层面建议 `E_STOP_IN` 和 `DOOR_IN` 不只进 MCU，还要能通过硬件门控直接切断 `LASER_ENABLE/LASER_GATE`。软件关光不能替代硬件联锁。

## 固件模块划分

建议在现有工程结构上增加以下模块：

```text
Core/Inc/laser.h
Core/laser.c
Core/Inc/laser_config.h
Core/laser_config.c
Core/Inc/laser_io.h
Core/laser_io.c
SSC/laser_od.c
MDK-ARM/laser_app.c 或并入 app.c
```

职责划分：

| 模块 | 职责 |
| --- | --- |
| `laser.c` | 激光状态机、RxPDO 应用、故障处理、关光策略 |
| `laser_io.c` | GPIO/PWM/DAC/ADC 底层驱动，硬件定时器输出 |
| `laser_config.c` | 默认参数、SDO staging 参数、Flash 双槽保存、CRC 校验 |
| `laser_od.c` | CoE 对象字典、PDO 映射、SDO 配置对象 |
| `app.c` | 调用 EtherCAT 栈、连接 PDO update hook 与激光应用 |

不要在 PDO 处理函数中直接做 Flash 擦写、复杂字符串解析或长时间阻塞操作。Flash 保存只能在非出光状态下通过 SDO 控制命令触发。

## 运行状态机

激光器应用状态建议独立于 EtherCAT AL 状态维护：

```text
INIT
  -> CONFIGURED
  -> ARMED
  -> EMISSION
  -> FAULT
```

状态含义：

| 状态 | 含义 |
| --- | --- |
| `INIT` | 上电初始化，输出保持关光 |
| `CONFIGURED` | 参数有效，联锁输入可读，但未允许出光 |
| `ARMED` | 主站允许、联锁正常、激光器 ready，可接受门控命令 |
| `EMISSION` | 当前周期正在输出 gate/PWM/模拟功率 |
| `FAULT` | 故障锁存，必须主站复位且联锁恢复后才能重新 armed |

任何状态下只要出现硬件联锁断开、通信看门狗超时、参数失效或激光器 fault，立即执行：

```text
LASER_GATE = off
PWM duty = 0
POWER_AO = 0
LASER_ENABLE = off 或按配置延时关闭
fault_latched = true
```

## RxPDO 规划

激光器 RxPDO 要满足实时运行，不应依赖 SDO。建议初版控制面保持紧凑：

```c
typedef struct
{
    uint16_t control_word;
    uint16_t sequence;
    uint16_t power_permille;
    uint16_t pulse_width_us;
    uint32_t pulse_period_us;
    uint32_t gate_time_us;
} laser_rxpdo_t;
```

建议控制字：

| bit | 名称 | 说明 |
| --- | --- | --- |
| 0 | `ENABLE` | 允许激光器 armed |
| 1 | `GATE` | 当前周期出光门控 |
| 2 | `PWM_ENABLE` | 使用 PWM 调制 |
| 3 | `ANALOG_ENABLE` | 使用模拟功率输出 |
| 4 | `PULSE_MODE` | 脉冲模式 |
| 5 | `FAULT_RESET` | 故障复位请求 |
| 6 | `GUIDE_BEAM` | 可选红光指示 |
| 15 | `ESTOP_REQUEST` | 主站请求软件急停 |

`power_permille` 建议使用 `0~1000` 表示 0~100.0%，从站按 SDO 配置的最大功率限幅再次裁剪。

## TxPDO 规划

TxPDO 用于主站确认实际状态：

```c
typedef struct
{
    uint16_t status_word;
    uint16_t fault_code;
    uint16_t last_sequence;
    uint16_t actual_power_permille;
    uint16_t input_state;
    uint16_t frame_counter;
} laser_txpdo_t;
```

状态字建议：

| bit | 名称 | 说明 |
| --- | --- | --- |
| 0 | `READY` | 配置有效，硬件初始化完成 |
| 1 | `ARMED` | 已允许出光 |
| 2 | `EMITTING` | 当前 gate/PWM 非零 |
| 3 | `LIMITED` | 功率/频率/脉宽被限幅 |
| 4 | `INTERLOCK_OK` | 所有联锁正常 |
| 5 | `CONFIG_VALID` | 当前配置 CRC 和范围有效 |
| 6 | `WATCHDOG_OK` | PDO 更新正常 |
| 15 | `FAULT` | 故障锁存 |

输入状态建议逐位映射 `E_STOP`、`DOOR`、`WATER_OK`、`PSU_READY`、`LASER_FAULT`、`POWER_FB_VALID`。

## CoE 对象字典规划

沿用当前 `0x6000/0x7000` 的 PDO 数据区风格，激光器可以使用独立对象：

```text
0x6000 Laser inputs, TxPDO
0x7000 Laser outputs, RxPDO
0x8000 Laser physical config
0x8010 Laser safety config
0x8020 Laser timing/power config
0x8030 Config control/status
```

建议 SDO 参数：

| Index | Sub | 名称 | 类型 | 访问 |
| --- | --- | --- | --- | --- |
| `0x8000` | 01 | `config_version` | U16 | RWpre |
| `0x8000` | 02 | `laser_wavelength_nm` | U32 | RWpre |
| `0x8000` | 03 | `rated_power_w` | U32 | RWpre |
| `0x8000` | 04 | `power_scale_permille` | U16 | RWpre |
| `0x8000` | 05 | `enable_polarity` | U8 | RWpre |
| `0x8000` | 06 | `gate_polarity` | U8 | RWpre |
| `0x8010` | 01 | `interlock_mask` | U16 | RWpre |
| `0x8010` | 02 | `fault_latch_enable` | U8 | RWpre |
| `0x8010` | 03 | `watchdog_timeout_ms` | U16 | RWpre |
| `0x8010` | 04 | `power_on_delay_ms` | U16 | RWpre |
| `0x8010` | 05 | `power_off_delay_ms` | U16 | RWpre |
| `0x8020` | 01 | `pwm_frequency_hz` | U32 | RWpre |
| `0x8020` | 02 | `min_pulse_width_us` | U16 | RWpre |
| `0x8020` | 03 | `max_pulse_width_us` | U16 | RWpre |
| `0x8020` | 04 | `max_duty_permille` | U16 | RWpre |
| `0x8020` | 05 | `analog_output_mv_max` | U16 | RWpre |
| `0x8030` | 01 | `active_crc` | U32 | RO |
| `0x8030` | 02 | `pending_crc` | U32 | RWpre |
| `0x8030` | 03 | `apply_ram` | U32 | RWpre |
| `0x8030` | 04 | `save_flash` | U32 | RWpre |
| `0x8030` | 05 | `restore_default` | U32 | RWpre |
| `0x8030` | 06 | `config_status` | U16 | RO |
| `0x8030` | 07 | `last_config_error` | U16 | RO |

所有会影响出光行为的参数应限制为 `RWpre`，即只允许 Pre-OP 写入。运行 OP 后只允许读状态和诊断。

## 配置保存策略

配置保存采用 STM32 内部 Flash 双槽：

```text
slot A: magic + version + length + config + sequence + crc32
slot B: magic + version + length + config + sequence + crc32
```

启动时选择 CRC 正确且 sequence 最新的一槽。保存时写入另一槽，写完读回校验成功后才更新活动配置状态。

Flash 保存必须满足：

- EtherCAT 不在 OP，或激光应用状态不是 `ARMED/EMISSION`。
- `LASER_ENABLE/GATE/PWM/AO` 全部为关光状态。
- 所有 SDO staging 参数先通过范围校验。

## 实时输出实现

激光输出不建议用软件循环 bit-bang。推荐：

- `LASER_PWM` 使用 STM32 TIM PWM 硬件输出。
- `LASER_GATE` 可由 GPIO 快速写，也可以由定时器通道/OC 输出控制。
- `POWER_AO` 如果 STM32F407 没有足够 DAC 资源，使用外部 SPI DAC 或 PWM+滤波+运放。
- 输入联锁使用 GPIO 读取，急停/门禁最好同时走硬件门控。

PDO 到来后只更新目标寄存器和状态机，定时器硬件负责稳定波形。这样可以避免 FreeRTOS 调度、SPI 访问 LAN9252、SDO 邮箱处理对激光调制时序造成抖动。

## 主站控制流程

推荐主站运行顺序：

```text
ecx_init
ecx_config_init
Pre-OP
  -> SDO 读取身份和配置版本
  -> SDO 写入激光配置
  -> SDO apply_ram
  -> 读回 active_crc/status
Safe-OP
  -> PDO 映射检查
OP
  -> 每周期下发振镜、飞行轴、激光 gate/power
  -> 记录 TxPDO 状态和 fault_code
```

激光器配置失败时，主站禁止进入 OP。OP 期间主站只通过 PDO 控制激光，不再通过 SDO 修改关键参数。

## 与振镜和飞行轴的协同

激光从站应与振镜从站、飞行轴使用同一个 EtherCAT 周期。主站轨迹点应包含：

```text
t
axis_x/axis_y
galvo_x/galvo_y
laser_enable
laser_power
laser_pulse_width
laser_pulse_period
```

同一周期内：

```text
伺服轴目标位置 -> Axis RxPDO
振镜目标位置   -> Galvo RxPDO
激光门控/功率  -> Laser RxPDO
```

激光出光通常需要相对振镜位置做延时补偿。建议先在主站轨迹里预留 `laser_delay_us`，后续如果硬件支持 DC Sync0/定时输出，再把延时补偿放到从站本地实现。

## 故障码建议

| Code | 含义 |
| --- | --- |
| `0x0000` | 无故障 |
| `0x0001` | 外部急停 |
| `0x0002` | 门禁断开 |
| `0x0003` | 水冷异常 |
| `0x0004` | 激光电源未 ready |
| `0x0005` | 激光器 fault 输入有效 |
| `0x0006` | PDO 看门狗超时 |
| `0x0007` | 参数 CRC 错误 |
| `0x0008` | 参数越界 |
| `0x0009` | PWM 频率/脉宽不可实现 |
| `0x000A` | 模拟输出反馈异常 |
| `0x000B` | Flash 保存失败 |

故障复位必须满足：主站撤销 gate、所有联锁恢复、fault 输入消失，然后写 `FAULT_RESET`。不允许在 gate 仍有效时复位。

## 分阶段落地计划

第一阶段：最小激光从站

- 新增 `laser_rxpdo_t/laser_txpdo_t`。
- 支持 `ENABLE/GATE/power_permille`。
- 使用 GPIO + TIM PWM 输出。
- 支持门禁、急停、水冷、ready、fault 输入。
- 故障时立即关光。

第二阶段：CoE 参数配置

- 增加 `0x8000/0x8010/0x8020/0x8030`。
- 支持 Pre-OP SDO 写参数、apply、读回 CRC。
- 上位机配置界面在进 OP 前写入激光配置。

第三阶段：Flash 持久化

- 实现双槽 Flash 配置。
- 支持 `save_flash`、`restore_default`。
- 增加配置版本迁移策略。

第四阶段：同步和高级调制

- 支持 DC Sync0 相位。
- 支持本地激光延时补偿。
- 支持脉冲能量表、功率闭环、温度/电流反馈。

## 仍需确认的激光器说明书参数

正式设计前必须从激光器说明书确认：

- `LASER_ENABLE/GATE/PWM` 的电平标准：TTL、24 V、开漏、差分或光耦。
- 各输入输出的有效极性和最大频率。
- PWM 推荐频率范围、最小脉宽、最大占空比。
- 模拟功率输入范围和输入阻抗。
- 激光器 ready/fault/interlock 的电气形式。
- 上电预热时间、使能到出光延迟、关光延迟。
- 故障复位方式是否需要脉冲、保持或断电。
- 是否允许高频门控，门控寿命或最小周期限制。
- 安全规范要求，例如钥匙开关、急停、门禁双通道、冗余关光。

这些参数决定最终硬件接口和对象字典默认值。当前文档给出的是从站软件和系统架构规划，不替代激光器厂商的电气接线说明。
