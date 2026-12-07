# Laser control system tests

Current hardware (2026-11-12): `LAN9252 407 Protel Schematic.pdf`, JP4 connector.
See the [JP4 pinout and firmware source](../STM32源代码/control-test/STM32F407%20Ethercat/README.md)
and the [JP4 release and programming record](../固件/最新固件/JP4/README.md).
The [P2 firmware backup](../固件/历史固件/README.md)
preserves the files for the earlier board.

- JP4 board: [Protel schematic](LAN9252%20407%20Protel%20Schematic.pdf) and [DB25 wiring diagrams](laser_jp4_wiring_diagrams.pdf).
- P2 board: [LAN9252 + STM32F407 schematic](LAN9252+STM32F407原理图.pdf) and [historical test guide](laser_slave_emission_guide.pdf).

The project is split into two test areas:

- `communication-test/`: STM32F407ZET6 + LAN9252 EtherCAT communication,
  state transition, and PDO exchange tests.
- `control-test/`: laser gate control module, control-chain tests, safety
  constraints, and design notes.

The [communication-test Keil project](../STM32源代码/communication-test/STM32F407%20Ethercat/keil/Project.uvprojx)
references `control-test/laser-module` directly.

The earlier STM32F407VET6 test firmware is under
[`control-test/legacy/`](../../../历史版本/从站源码/激光/control-test_legacy). The independent trajectory-bound
version is under [`control-test/STM32F407 Ethercat/`](../STM32源代码/control-test/STM32F407%20Ethercat).

The [legacy HBI and SPI examples](../../../历史版本/从站源码/激光/legacy) are archived separately.
