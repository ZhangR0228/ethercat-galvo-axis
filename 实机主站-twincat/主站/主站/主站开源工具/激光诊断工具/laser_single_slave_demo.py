"""Host-side regression demo for the STM32F407 laser-slave control rules.

This reproduces the decision logic in trajectory_laser.c and laser_control.c.
It does not access laser hardware and never commands a physical laser.
"""

from dataclasses import dataclass

RUN_ACTIVE = 0x0001
LASER_REQUEST = 0x0002
SEGMENT_RAPID = 0x0000
SEGMENT_MARK = 0x0010
TIMEOUT_MS = 10


@dataclass
class LaserSlave:
    operational: bool = False
    last_sequence: int | None = None
    last_tick_ms: int = 0
    sequence_fault: bool = False
    timeout_fault: bool = False
    emitting: bool = False
    duty_permille: int = 0

    def command(self, now_ms: int, sequence: int, segment_id: int,
                flags: int, duty_permille: int) -> None:
        if self.last_sequence is not None and ((sequence - self.last_sequence) & 0xFFFF) > 1:
            self.sequence_fault = True
        self.last_sequence = sequence
        self.last_tick_ms = now_ms
        self.duty_permille = min(max(duty_permille, 0), 1000)
        fresh = (now_ms - self.last_tick_ms) <= TIMEOUT_MS
        mark = (flags & 0x0030) == SEGMENT_MARK
        permit = (self.operational and fresh and not self.sequence_fault
                  and not self.timeout_fault and bool(flags & RUN_ACTIVE)
                  and bool(flags & LASER_REQUEST) and mark
                  and segment_id != 0 and self.duty_permille != 0)
        self.emitting = permit

    def service(self, now_ms: int) -> None:
        if self.last_sequence is not None and now_ms - self.last_tick_ms > TIMEOUT_MS:
            self.timeout_fault = True
            self.emitting = False


def show(case: str, slave: LaserSlave) -> None:
    print(f"{case:<34} OP={int(slave.operational)}  PWM={slave.duty_permille:4d}/1000  "
          f"EMIT={int(slave.emitting)}  SEQ_FAULT={int(slave.sequence_fault)}  "
          f"TIMEOUT={int(slave.timeout_fault)}")


print("IFOV single laser-slave host-side regression demo")
print("Firmware mapping: PB5=20 kHz PWM, PB8=ENABLE; no physical laser is accessed")
print("-" * 104)

# Demo 1: OP + MARK + gate request produces the expected logical output.
s = LaserSlave(operational=True)
s.command(0, 1, 101, RUN_ACTIVE | LASER_REQUEST | SEGMENT_MARK, 350)
show("DEMO 1  valid MARK command", s)
assert s.emitting and s.duty_permille == 350

# Demo 2: RAPID forces the output off even when a gate request is present.
s.command(1, 2, 102, RUN_ACTIVE | LASER_REQUEST | SEGMENT_RAPID, 350)
show("DEMO 2  RAPID safety blanking", s)
assert not s.emitting

# Demo 3: a missing sequence and a stale command both latch safe-off faults.
s = LaserSlave(operational=True)
s.command(0, 10, 201, RUN_ACTIVE | LASER_REQUEST | SEGMENT_MARK, 600)
s.command(1, 12, 202, RUN_ACTIVE | LASER_REQUEST | SEGMENT_MARK, 600)
show("DEMO 3A sequence jump 10 -> 12", s)
assert s.sequence_fault and not s.emitting

s = LaserSlave(operational=True)
s.command(0, 20, 301, RUN_ACTIVE | LASER_REQUEST | SEGMENT_MARK, 500)
s.service(11)
show("DEMO 3B command timeout at 11 ms", s)
assert s.timeout_fault and not s.emitting

print("-" * 104)
print("RESULT: 4/4 checks passed; logical gate/PWM decisions match the firmware safety rules.")
