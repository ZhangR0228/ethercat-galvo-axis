# F407ZET6 激光控制测试固件

本目录复制自已完成 OLED、LAN9252 SPI HBI 调试的 `lan9252-stm32f407zet6`，原测试目录未修改。

## 当前控制约定

- EtherCAT 必须进入 OP，`APPL_StartOutputHandler()` 才会授权激光输出。
- RxPDO `0x7010:01`（原 `LED1`）作为激光请求位。
- 激光门控默认输出为 `PB10`，高电平有效。
- 退出 OP、通信看门狗触发或调用 `APPL_StopOutputHandler()` 时立即关断。
- 上电、初始化和异常回退路径默认关断。

## PDO 操作

当前 RxPDO 仍为原工程的 16 位数字输出，不修改已验证的对象字典：

- bit 0 = 1：在 OP 状态请求开启激光。
- bit 0 = 0：关闭激光。
- bit 1..7：仍保留原数字输出用途。

## 硬件适配

实际接激光器前，请在 `User/Laser/laser_control.h` 中确认：

- `LASER_GATE_GPIO_PORT`
- `LASER_GATE_GPIO_PIN`
- `LASER_GATE_ACTIVE_HIGH`

PB10 只能作为逻辑门控测试信号。真实激光器必须通过隔离、门控驱动和独立硬件急停/门禁链路连接，不能由 MCU GPIO 直接驱动激光电源。

## 后续扩展

当前版本先保持 PDO 兼容，用于验证“OP + PDO bit0 -> PB10”的控制链。正式版本建议扩展专用激光 RxPDO/TxPDO，加入功率、脉宽、序号、联锁输入、故障锁存和 PDO 超时状态。
