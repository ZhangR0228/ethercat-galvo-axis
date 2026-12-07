# 轨迹段与激光输出绑定算法及状态机

本文以2026-11-17已烧录的JP4固件为准，替代旧文档中的PC9使能和PWM占空比调功描述。源码为 `STM32F407 Ethercat/Core/Src/trajectory_laser.c` 与 `laser_control.c`。状态名称用于归纳布尔标志及输出，不是新增的C枚举，也不增加操作步骤。

## 1. 日常操作与协议

日常控制为开光、关光、调功率。主站周期任务自动递增16位Sequence，关光期间也持续递增；单站调试可以固定SegmentId=1，无需实际轨迹几何。

RxPDO为8字节：DutyPermille / SegmentId / Sequence / ControlFlags，各16位；TxPDO为6字节：Status / LastSequence / FrameCounter，各16位。

| 标志 | 掩码 | 含义 |
| --- | --- | --- |
| 段类型 | 0x0007 | 0=RAPID、1=MARK、2=DWELL，其余不允许PA |
| LASER_REQUEST | 0x0100 | 请求出光 |
| RUN_ACTIVE | 0x0200 | 允许MO预备 |
| FAULT_RESET | 0x8000 | 在无出光请求且有新序号时复位故障 |

| 操作 | Duty | SegmentId | Flags |
| --- | --- | --- | --- |
| 关光复位 | 0 | 0 | 0x8000，新序号 |
| 完全关光 | 0 | 0 | 0x0000，序号仍后台递增 |
| 保留MO待命 | 0 | 0 | 0x0200，序号仍后台递增 |
| 开光或调功率 | 目标0~1000 | 1或实际非零段号 | 0x0301，序号每周期递增 |

## 2. 两层判定

应用层计算：

```text
fresh   = 已有序号 AND uint32(now-last_new_command_tick) <= 10ms
prepare = OP AND fresh AND 无序号/超时故障 AND RUN_ACTIVE
emit    = LASER_REQUEST AND 段类型为MARK AND SegmentId非零
P       = (min(Duty,1000)*255+500)/1000  // 整数功率码
若emit为假，则有效P=0
```

底层在prepare为假时完全关断；prepare为真时启动MO与20kHz、50%占空比的PRR。只有MO预备完成且有效P非零才拉高PA。功率由IP0~IP7并行码控制，不由PRR占空比控制。

## 3. 逻辑状态机

```mermaid
stateDiagram-v2
    [*] --> OFF: 软件初始化
    OFF --> PREPARING: OP且命令新鲜、RUN有效、无故障
    PREPARING --> READY: MO的HAL tick差大于8且有效P为0
    PREPARING --> EMITTING: MO的HAL tick差大于8且有效P非零
    READY --> EMITTING: 有效MARK请求且有效P非零
    EMITTING --> READY: 撤销请求或功率归零，RUN保留
    EMITTING --> UPDATE: 8位功率码改变
    UPDATE --> EMITTING: MO已就绪且新P非零
    UPDATE --> READY: MO已就绪且新P为0
    UPDATE --> PREPARING: MO尚未就绪
    PREPARING --> OFF: RUN清零或退出OP
    READY --> OFF: RUN清零或退出OP
    EMITTING --> OFF: RUN清零或退出OP
    OFF --> FAULT: OP中活性超时或收到异常序号
    PREPARING --> FAULT: 活性超时或异常序号
    READY --> FAULT: 活性超时或异常序号
    EMITTING --> FAULT: 活性超时或异常序号
    FAULT --> OFF: 新序号的0x8000关光复位帧
```

UPDATE是函数调用内的瞬态动作，可发生在首次开光、预备、待命、出光期间；图中只展开在线调功路径，不是独立的PDO状态码。初始化及功率变化还包含功率锁存动作。

| 状态 | MO | PA | PRR | 功率码/说明 |
| --- | --- | --- | --- | --- |
| OFF 关光 | 0 | 0 | 停止 | 0；无故障时输出未允许准备 |
| PREPARING MO预备 | 1 | 0 | 20kHz | 可已锁存非零码，PA仍等待MO |
| READY 待命 | 1 | 0 | 20kHz | 0；MO已就绪 |
| EMITTING PA有效 | 1 | 1 | 20kHz | 非零；软件门控状态，非实测光输出 |
| UPDATE 功率更新 | 保持 | 先置0 | 保持 | 更新并行功率位，等待5us、LOCK高5us后拉低 |
| FAULT 故障关断 | 0 | 0 | 停止 | 0；序号/超时故障锁存 |

### MO预备和两种关光

MO预备条件是 `HAL_GetTick()-s_mo_start_tick > 8`。在1ms主机仿真中第9ms允许PA；实际时序仍需测量。预备一旦完成，在保持RUN时可反复门控PA，不必每次重新预备MO。

- 新序号的Flags=0x0200：PA低、功率码0，MO和PRR保留；完成MO预备后待命。
- 新序号的Flags=0x0000：PA低、MO低、PRR停止、功率码0；再次开光重新预备MO。
- 同序号但载荷改成限制性关光：特殊分支立即完全关断，并将缓存RUN/请求清除；不是普通的保留MO待命操作。

首次直接发送MARK时，代码可能先锁存非零功率码，再启动MO并等待预备时限，不能把“MO预备”理解为功率总是0。

### 在线调功动作

1. 只有新命令更新正功率；有效8位码与已锁存码不同才进入锁存。
2. PA拉低，EMITTING清0；更新三组GPIO上的IP0~IP7。
3. DWT等待5us，LOCK拉高；再等待5us后LOCK拉低。
4. MO已就绪且新码非零时恢复PA；码为0则保持PA低，MO尚未就绪则继续预备。

同一8位码不重复锁存。此时PRR仍固定20kHz、50%；不是用功率指令改变PWM占空比。

## 4. 序号、活性与故障恢复

`delta=uint16(sequence-last_sequence)`：首次建立基准，delta=1刷新活性，65535->0合法；delta=0不续期、不重放开光、不改变正功率；delta>1（含倒退）锁存序号故障。

在OP中、已有序号且年龄超过10ms时锁存超时。先检查旧期限，再处理新帧，迟到的新帧不能掩盖超时。即使已关光也受活性监督，主站后台仍需更新序号。

故障关断顺序为PA低、MO低、PRR停止、功率归零；仅恢复新序号、普通关光或退出OP不会清故障。

复位判定为FAULT_RESET=1、LASER_REQUEST=0，且首次或有新序号。推荐整帧Duty=0、SegmentId=0、Flags=0x8000以保持关光；确认故障清除后再发新的开光命令。重复相同复位帧不能反复清故障。

该监督由命令处理/Service执行，不是独立硬件看门狗。1ms主机仿真在最后新命令后的第11ms关断，重复旧MARK持续200ms仍保持关闭；物理关光时间没有据此完成实测验收。

## 5. 状态字的判读

| 掩码 | 名称 | 含义 |
| --- | --- | --- |
| 0x0001 | OPERATIONAL | EtherCAT输出应用处于OP |
| 0x0002 | FRAME_FRESH | 距最后新命令<=10ms，不保证无故障 |
| 0x0004 | RUN_ACTIVE | 缓存RUN位，故障时仍可为1 |
| 0x0008 | MARK_SEGMENT | 缓存段类型为MARK，不代表PA有效 |
| 0x0010 | EMITTING | 软件已允许PA高，不是光学反馈 |
| 0x0100 | SEQUENCE_FAULT | 序号故障锁存 |
| 0x0200 | TIMEOUT_FAULT | 命令活性超时锁存 |

Status是独立位集合，不能当作互斥状态编号。正常MARK可为0x001F；旧MARK超时可为0x020D，RUN和MARK仍为1，但EMITTING已清0。预备中和待命都可能为0x0007，当前PDO没有独立MO_READY或UPDATE位。

LastSequence会回报最近处理的非重复序号，包含已触发序号故障的帧；FrameCounter包含重复和故障帧，不能代替主站活性判断。两个计数器按16位回绕。

## 6. JP4输出与版本依据

MO=PA1/JP4-11/DB25-18；PA=PC2/JP4-14/DB25-19；PRR=PB5/JP4-12/DB25-20；LOCK=PB3/JP4-10/DB25-9。IP0~IP7占JP4-1~8。MCU为3.3V输出，激光器侧5V接口需由转换板提供。

对应HEX SHA256：`3fff74fb516f8d2874ac3fd5deaeca6322de15742e8756970efad5f473803934`。

已完成实际C代码19项主机回归、原JP4全部256级功率码回归、J-Link写入及38,512字节独立读回。启动后单次SWD快照显示MO/PA低、PRR停止。旧MARK的EtherCAT实机复测、示波器和光学验证仍待完成。

本说明描述固件已有逻辑，不更改固件、不增加外部联锁，也不改变前端原有100ms测试脉冲流程。软件EMITTING和GPIO状态不等同于激光器实际发光。
