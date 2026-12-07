# 振镜主站 C++ Demo

Visual Studio 解决方案：`master-galvo.sln`。

Demo 使用 SOEM + Npcap，以 1 kHz 周期控制第一个 EtherCAT 振镜从站：

- RxPDO（8 字节）：`x_code`、`y_code`、`sequence`、`control_flags`
- TxPDO（6 字节）：`status`、`last_sequence`、`frame_counter`
- `control_flags bit0`：振镜 XY2 输出使能

不带参数运行时会列出可用 Npcap 网卡。默认不使能振镜输出，仅验证 PDO 通信；
必须显式增加 `--enable` 才会输出三角轨迹。

```powershell
.\master-galvo.exe "\Device\NPF_{网卡GUID}" --cycles 10000
.\master-galvo.exe "\Device\NPF_{网卡GUID}" --enable --cycles 10000 --amplitude 1000
```

按 `Ctrl+C` 或运行结束时，主站会连续发送 10 帧禁用命令，然后退回 SAFE-OP。
