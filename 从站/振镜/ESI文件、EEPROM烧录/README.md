# HL-EC-A VET6 振镜 ESI 与 EEPROM

- [galvo.xml](galvo.xml) 是 TwinCAT 用的 ESI。身份为 Vendor `0xE0000002`、Product `0x26483052`、Revision `0x00010000`，RxPDO 8 字节，TxPDO 6 字节。
- [HL_EC_A_VET6_8Rx6Tx.sii.bin](HL_EC_A_VET6_8Rx6Tx.sii.bin) 是配套 SPI PDI 的 EEPROM 镜像，已和该 VET6 工程的历史 EEPROM 读回逐字节核对。
- [配套 STM32 固件](../固件/最新固件/README.md) · [H3 接线](../电路图、资料/振镜从站引脚与固件状态机说明.html)
- 2026-07-27 的读回文件与 `ssc-reference-readonly` 供历史对照。现场配置用本页列出的 ESI 和 SII。
