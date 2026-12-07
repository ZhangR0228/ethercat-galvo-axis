# 激光从站 OLED 演示主站

Visual Studio 解决方案：`laser-oled-demo.sln`

程序以 1 kHz 周期控制单个激光从站，要求 PDO 为：

- RxPDO：64 bit（Duty、Segment、Sequence、ControlFlags）
- TxPDO：48 bit（Status、LastSequence、FrameCounter）

## 安全 OLED 演示

不添加 `--fire` 时，每轮发送 2000 个数据帧：

1. 0–299：RAPID/OFF。
2. 300–599：MARK准备，显示功率但 REQ=0。
3. 600–999：开光请求窗口，但安全模式强制 Duty=0。
4. 1000–1199：段间关光。
5. 1200–1499：第二开光请求窗口，使用新段号。
6. 1500–1799：DWELL请求；固件只允许 MARK出光，因此保持关闭。
7. 1800–1999：结束关光。

OLED会显示 Duty、Segment、Sequence、Frame、REQ、RUN和段类型的连续变化。默认安全模式不会实际出光。

```powershell
.\x64\Release\master-laser.exe "\Device\NPF_{网卡GUID}" --duty 250 --repeat 5
```

## 实际出光

只有显式加入 `--fire`，程序才同时发送 MARK、RUN_ACTIVE 和 LASER_REQUEST。执行前必须确认光路、联锁和人员安全。

```powershell
.\x64\Release\master-laser.exe "\Device\NPF_{网卡GUID}" --fire --duty 100 --off-ms 1000 --on-ms 1000 --repeat 3
```

遇到 WKC、序号或超时故障时，程序立即退出出光状态，并在关闭主站前连续发送关光帧。
