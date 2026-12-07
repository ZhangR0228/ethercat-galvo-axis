"""Execute the actual FB's scalar IF/assignment ST subset, without TwinCAT.

This deliberately small interpreter fails on unsupported syntax. It is not an
IEC compiler or a timing simulator. The protocol peer below supplies independent
command acknowledgements and fault injection for controller regression tests.
"""
from pathlib import Path
from collections import deque
import json
import re
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
SOURCE = BASE / 'FB_LaserSingleSlaveTest.st'


def strip_comments(text):
    return re.sub(r'\(\*.*?\*\)|//[^\n]*', '', text, flags=re.S)


class Parser:
    token = re.compile(r'\s*(?:((?:BOOL|BYTE|WORD|UINT|UDINT|ULINT)#(?:16#[0-9A-Fa-f]+|[0-9]+))|([A-Za-z_]\w*)|([0-9]+)|(:=|<>|<=|>=|[();,+*/=<>-]))')
    precedence = {'OR': 10, 'AND': 20, '=': 30, '<>': 30, '<': 30,
                  '>': 30, '<=': 30, '>=': 30, '+': 40, '-': 40,
                  '*': 50, '/': 50, 'MOD': 50}

    def __init__(self, text):
        self.tokens = []
        pos = 0
        while pos < len(text):
            if not text[pos:].strip():
                break
            m = self.token.match(text, pos)
            if not m:
                raise AssertionError(f'Unsupported ST syntax at {text[pos:pos+80]!r}')
            self.tokens.append(next(g for g in m.groups() if g is not None))
            pos = m.end()
        self.tokens.append('<EOF>')
        self.i = 0

    def pop(self, expected=None):
        token = self.tokens[self.i]
        if expected is not None:
            assert token == expected, (token, expected, self.tokens[self.i:self.i+10])
        self.i += 1
        return token

    def expr(self, floor=0):
        t = self.pop()
        if t == 'NOT':
            node = ('not', self.expr(60))
        elif t == '-':
            node = ('neg', self.expr(60))
        elif t == '(':
            node = self.expr()
            self.pop(')')
        elif t in ('TRUE', 'FALSE'):
            node = ('lit', t == 'TRUE')
        elif '#' in t:
            raw = t.split('#', 1)[1]
            node = ('lit', int(raw[3:], 16) if raw.startswith('16#') else int(raw))
        elif t.isdigit():
            node = ('lit', int(t))
        elif self.tokens[self.i] == '(':
            self.pop('(')
            node = ('call', t, self.expr())
            self.pop(')')
        else:
            assert re.fullmatch(r'[A-Za-z_]\w*', t), t
            node = ('var', t)
        while self.tokens[self.i] in self.precedence and self.precedence[self.tokens[self.i]] >= floor:
            op = self.pop()
            node = ('op', op, node, self.expr(self.precedence[op] + 1))
        return node

    def block(self):
        result = []
        while self.tokens[self.i] not in ('ELSIF', 'ELSE', 'END_IF', '<EOF>'):
            if self.tokens[self.i] == 'IF':
                self.pop('IF')
                condition = self.expr()
                self.pop('THEN')
                branches = [(condition, self.block())]
                while self.tokens[self.i] == 'ELSIF':
                    self.pop('ELSIF')
                    condition = self.expr()
                    self.pop('THEN')
                    branches.append((condition, self.block()))
                other = []
                if self.tokens[self.i] == 'ELSE':
                    self.pop('ELSE')
                    other = self.block()
                self.pop('END_IF')
                self.pop(';')
                result.append(('if', branches, other))
            else:
                name = self.pop()
                self.pop(':=')
                value = self.expr()
                self.pop(';')
                result.append(('set', name, value))
        return result


class STMachine:
    def __init__(self):
        source = SOURCE.read_text(encoding='utf-8')
        decl, body = source.split('// IMPLEMENTATION_START\n', 1)
        body = body.rsplit('END_FUNCTION_BLOCK', 1)[0]
        self.values, self.types = {}, {}
        for m in re.finditer(r'\b(\w+)\s*:\s*(BOOL|UINT|UDINT|ULINT)\s*(?::=\s*([^;]+))?;', strip_comments(decl)):
            name, kind, raw = m.groups()
            self.types[name] = kind
            self.values[name] = False if kind == 'BOOL' else 0
            if raw:
                self.values[name] = self.evaluate(Parser(raw).expr())
        parser = Parser(strip_comments(body))
        self.ast = parser.block()
        parser.pop('<EOF>')
        assert len(self.types) > 60

    def evaluate(self, node):
        kind = node[0]
        if kind == 'lit':
            return node[1]
        if kind == 'var':
            return self.values[node[1]]
        if kind == 'not':
            value = self.evaluate(node[1])
            return not value if isinstance(value, bool) else ~value
        if kind == 'neg':
            return -self.evaluate(node[1])
        if kind == 'call':
            name, value = node[1], self.evaluate(node[2])
            assert name in ('UINT_TO_UDINT', 'UDINT_TO_UINT', 'UDINT_TO_ULINT'), name
            return int(value) & (65535 if name.endswith('_UINT') else (2**64-1 if name.endswith('_ULINT') else 2**32-1))
        op, a, b = node[1], self.evaluate(node[2]), self.evaluate(node[3])
        return {'OR': lambda: a | b, 'AND': lambda: a & b,
                '=': lambda: a == b, '<>': lambda: a != b,
                '<': lambda: a < b, '>': lambda: a > b,
                '<=': lambda: a <= b, '>=': lambda: a >= b,
                '+': lambda: a + b, '-': lambda: a - b,
                '*': lambda: a * b, '/': lambda: a // b,
                'MOD': lambda: a % b}[op]()

    def execute(self, statements):
        for node in statements:
            if node[0] == 'set':
                _, name, expression = node
                value = self.evaluate(expression)
                kind = self.types[name]
                if kind == 'BOOL':
                    value = bool(value)
                else:
                    width = {'UINT': 16, 'UDINT': 32, 'ULINT': 64}[kind]
                    # Reject unintended arithmetic underflow/overflow rather
                    # than relying on a permissive Python integer result.
                    assert 0 <= value < 2**width, (name, value, kind)
                self.values[name] = value
            else:
                for condition, branch in node[1]:
                    if self.evaluate(condition):
                        self.execute(branch)
                        break
                else:
                    self.execute(node[2])

    def scan(self, **inputs):
        assert not (set(inputs) - set(self.types)), set(inputs) - set(self.types)
        self.values.update(inputs)
        self.execute(self.ast)
        return self.values.copy()


class FirmwarePeer:
    """Protocol peer: independent feedback generation, no controller states."""
    def __init__(self):
        self.have_seq = False
        self.seq = 0
        self.count = 0
        self.fault = 0
        self.mo_at = None

    def consume(self, command, now):
        duty, segment, seq, flags = command
        if flags & 0x8000 and not flags & 0x0100:
            self.fault, self.have_seq = 0, False
        if self.have_seq and (seq - self.seq) % 65536 > 1:
            self.fault |= 0x0100
        self.have_seq, self.seq = True, seq
        self.count = (self.count + 1) % 65536
        run, mark = bool(flags & 0x0200), (flags & 7) == 1
        if not run or self.fault:
            self.mo_at = None
        elif self.mo_at is None:
            self.mo_at = now
        code = (min(duty, 1000) * 255 + 500) // 1000
        pa = (self.mo_at is not None and now - self.mo_at > 80000
              and bool(flags & 0x0100) and mark and segment > 0 and code > 0)
        return {'uiStatus': 3 | (4 if run else 0) | (8 if mark else 0)
                | (16 if pa else 0) | self.fault,
                'uiAck': seq, 'uiCounter': self.count}


class Rig:
    def __init__(self, delay=0):
        self.fb = STMachine()
        self.peer = FirmwarePeer()
        self.command = (0, 0, 0, 0)
        self.now = 100000000
        self.delay = delay
        self.queue = deque()
        self.feedback = {'uiStatus': 3, 'uiAck': 0, 'uiCounter': 0}
        self.controls = {'xIoValid': True, 'xPermit': False,
                         'xStart': False, 'xStop': False, 'xReset': False,
                         'uiPowerSet': 100, 'uiRepeatSet': 1,
                         'udiPrepareMsSet': 15, 'udiOnMsSet': 100, 'udiBlankMsSet': 20}
        self.history = []
        self.last = self.fb.values.copy()

    def step(self, dt=10000, modify=None, **controls):
        self.controls.update(controls)
        self.now += dt
        self.queue.append(self.peer.consume(self.command, self.now))
        if len(self.queue) > self.delay:
            self.feedback = self.queue.popleft()
        feedback = self.feedback.copy()
        if modify:
            feedback.update(modify(feedback.copy()))
        self.last = self.fb.scan(**self.controls, **feedback, ulNow100ns=self.now)
        self.command = tuple(self.last[k] for k in ('uiDuty', 'uiSegment', 'uiSequence', 'uiFlags'))
        self.history.append((self.now, self.last.copy()))
        # Invariants hold on every tested scan, including fault scans.
        assert self.last['uiFlags'] in (0, 0x8000, 0x0200, 0x0301)
        if not self.controls['xPermit'] or self.controls['xStop'] or not self.controls['xIoValid']:
            assert not self.last['uiFlags'] & 0x0300, self.last
        if self.last['uiState'] == 90:
            assert self.last['uiDuty'] == self.last['uiSegment'] == self.last['uiFlags'] == 0
        return self.last

    def until(self, condition, limit=1000, modify=None):
        for _ in range(limit):
            result = self.step(modify=modify)
            if condition(result):
                return result
        raise AssertionError(f'Timeout state={self.last["uiState"]}, fault={self.last["uiFaultCode"]}')

    def ready(self):
        self.until(lambda v: v['uiState'] == 10)
        self.step(xReset=True)
        self.step(xReset=False)
        self.until(lambda v: v['xReady'])
        assert not self.last['xFault'] and self.last['xOffConfirmed']
        return self

    def start(self, **parameters):
        self.step(xPermit=True, xStart=True, **parameters)
        self.step(xStart=False)
        return self

    def fault(self, code, modify=None, limit=1000):
        result = self.until(lambda v: v['uiState'] == 90, limit=limit, modify=modify)
        assert result['uiFaultCode'] == code, (result['uiFaultCode'], code)
        return result


def test_normal_sequence_and_handshakes():
    r = Rig().ready().start()
    r.until(lambda v: v['xDone'])
    states = [v['uiState'] for _, v in r.history]
    compact = [s for i, s in enumerate(states) if i == 0 or s != states[i-1]]
    assert compact == [0, 10, 20, 30, 40, 50, 60, 80, 40], compact
    assert r.last['xOffConfirmed'] and r.last['uiCompleted'] == 1
    mark = [t for t, v in r.history if v['uiFlags'] == 0x0301]
    assert len(mark) == 100 and mark[-1] - mark[0] == 990000
    stop = next(t for t, v in r.history if v['uiState'] == 80)
    assert r.history[-1][0] - stop >= 50000


def test_start_cannot_bypass_manual_reset():
    r = Rig()
    for _ in range(200):
        r.step(xStart=True, xPermit=True)
    assert r.last['uiState'] == 10 and not any(v['uiFlags'] & 0x0300 for _, v in r.history)


def test_reset_without_permission_has_no_run_or_request():
    r = Rig().ready()
    assert any(v['uiFlags'] == 0x8000 for _, v in r.history)
    assert not any(v['uiFlags'] & 0x0300 for _, v in r.history)


def test_start_held_during_reset_is_rejected():
    r = Rig()
    r.until(lambda v: v['uiState'] == 10)
    r.step(xStart=True, xReset=True)
    assert r.last['uiState'] == 10


def test_stop_immediate_then_acknowledged():
    r = Rig().ready().start()
    r.until(lambda v: v['uiState'] == 60)
    v = r.step(xStop=True)
    assert v['uiState'] == 80 and v['uiFlags'] == 0 and not v['xOffConfirmed']
    r.until(lambda v: v['xReady'])
    assert r.last['xAborted'] and not r.last['xDone']


def test_stop_overrides_simultaneous_start():
    r = Rig().ready()
    r.step(xPermit=True, xStart=True, xStop=True)
    assert r.last['uiState'] == 40 and r.last['uiFlags'] == 0


def test_link_loss_no_automatic_restart():
    r = Rig().ready().start()
    r.until(lambda v: v['uiState'] == 60)
    v = r.step(xIoValid=False)
    assert v['uiState'] == 90 and v['uiFaultCode'] == 2 and v['uiFlags'] == 0
    for _ in range(100):
        r.step(xIoValid=True, xStart=True)
    assert r.last['uiState'] == 90
    r.step(xStart=False)
    r.step(xReset=True)
    r.step(xReset=False)
    r.until(lambda v: v['xReady'])
    assert r.last['uiFlags'] == 0


def test_permission_loss_latches_fault():
    r = Rig().ready().start()
    r.until(lambda v: v['uiState'] == 60)
    v = r.step(xPermit=False)
    assert v['uiState'] == 90 and v['uiFaultCode'] == 13
    for _ in range(20):
        r.step(xPermit=True)
    assert r.last['uiState'] == 90


def test_frozen_ack_is_detected_despite_live_counter():
    r = Rig().ready().start()
    r.until(lambda v: v['uiState'] == 60)
    ack = r.feedback['uiAck']
    r.fault(3, modify=lambda f: {'uiAck': ack}, limit=10)


def test_frozen_counter_is_detected_despite_live_ack():
    r = Rig().ready().start()
    count = r.feedback['uiCounter']
    r.fault(3, modify=lambda f: {'uiCounter': count}, limit=10)


def test_unchanging_old_zero_feedback_cannot_complete_reset():
    r = Rig()
    r.until(lambda v: v['uiState'] == 10)
    r.step(xReset=True)
    r.controls['xReset'] = False
    old = r.feedback.copy()
    r.fault(5, modify=lambda f: old, limit=510)
    assert not r.last['xOffConfirmed']


def test_task_gap_trips_before_another_mark():
    r = Rig().ready().start()
    r.until(lambda v: v['uiState'] == 60)
    v = r.step(dt=40000)
    assert v['uiFaultCode'] == 1 and v['uiFlags'] == 0


def test_clock_reversal_and_duplicate_timestamp():
    for dt in (-10000, 0):
        r = Rig().ready().start()
        v = r.step(dt=dt)
        assert v['uiFaultCode'] == 1 and v['uiFlags'] == 0


def test_prepare_response_timeout():
    r = Rig().ready().start()
    r.fault(7, modify=lambda f: {'uiStatus': 3}, limit=60)


def test_prepare_never_confirmed_does_not_advance_to_mark():
    r = Rig().ready()
    r.step(xStart=True, xPermit=True)
    r.controls['xStart'] = False
    r.fault(7, modify=lambda f: {'uiStatus': 3}, limit=60)
    assert not any(v['uiFlags'] == 0x0301 for _, v in r.history)


def test_blank_lost_confirmation_does_not_resume_mark():
    r = Rig().ready().start(uiRepeatSet=2, udiOnMsSet=10, udiBlankMsSet=100)
    r.until(lambda v: v['uiState'] == 70 and v['xPhaseSeen'])
    r.fault(9, modify=lambda f: {'uiStatus': 3}, limit=1)


def test_one_scan_start_on_recovery_cannot_override_fault():
    r = Rig().ready().start()
    r.step(xIoValid=False)
    r.step(xIoValid=True, xStart=True)
    assert r.last['uiState'] == 90 and r.last['uiFlags'] == 0


def test_unknown_state_is_rejected():
    r = Rig().ready()
    r.fb.values['uiState'] = 777
    r.fault(12, limit=1)


def test_reset_assert_still_obeys_bad_io_diagnostics():
    r = Rig()
    r.until(lambda v: v['uiState'] == 10)
    r.step(xReset=True)
    assert r.last['uiState'] == 20
    r.step(xReset=False, xIoValid=False)
    assert r.last['uiState'] == 90 and r.last['uiFaultCode'] == 2
    assert r.last['uiFlags'] == 0


def test_mark_response_timeout():
    r = Rig().ready().start()
    r.until(lambda v: v['uiState'] == 60)
    r.fault(8, modify=lambda f: {'uiStatus': f['uiStatus'] & ~16}, limit=60)


def test_short_mark_must_still_observe_emitting():
    r = Rig().ready().start(udiOnMsSet=10)
    r.until(lambda v: v['uiState'] == 60)
    r.fault(8, modify=lambda f: {'uiStatus': f['uiStatus'] & ~16}, limit=20)


def test_stop_timeout_never_reports_done():
    r = Rig().ready().start()
    r.until(lambda v: v['uiState'] == 60)
    r.step(xStop=True)
    r.fault(10, modify=lambda f: {'uiStatus': f['uiStatus'] | 16}, limit=110)
    assert not r.last['xDone'] and not r.last['xOffConfirmed']


def test_blank_response_timeout():
    r = Rig().ready().start(uiRepeatSet=2, udiOnMsSet=10)
    r.until(lambda v: v['uiState'] == 70)
    r.fault(9, modify=lambda f: {'uiStatus': f['uiStatus'] | 16}, limit=60)


def test_running_parameter_edits_do_not_change_snapshot():
    r = Rig().ready().start(uiRepeatSet=3, udiOnMsSet=10, uiPowerSet=100)
    r.controls.update(uiPowerSet=900, uiRepeatSet=20, udiOnMsSet=1000)
    r.until(lambda v: v['xDone'])
    frames = [v for _, v in r.history if v['uiFlags'] == 0x0301]
    assert len(frames) == 30 and {v['uiDuty'] for v in frames} == {100}
    assert {v['uiSegment'] for v in frames} == {1, 2, 3}
    assert r.last['uiCompleted'] == 3


def test_invalid_parameters_never_emit():
    for config in ({'uiPowerSet': 0}, {'uiPowerSet': 1}, {'uiPowerSet': 1001},
                   {'uiRepeatSet': 0}, {'uiRepeatSet': 21},
                   {'udiPrepareMsSet': 14}, {'udiOnMsSet': 9},
                   {'udiOnMsSet': 1001}, {'udiBlankMsSet': 4}):
        r = Rig().ready().start(**config)
        assert r.last['uiFaultCode'] == 6 and r.last['uiFlags'] == 0


def test_firmware_fault_causes_immediate_off():
    r = Rig().ready().start()
    r.until(lambda v: v['uiState'] == 60)
    r.fault(4, modify=lambda f: {'uiStatus': f['uiStatus'] | 0x0100}, limit=1)


def test_unexpected_pa_in_idle_and_prepare():
    for active in (False, True):
        r = Rig().ready()
        if active:
            r.start()
        r.fault(11, modify=lambda f: {'uiStatus': f['uiStatus'] | 16}, limit=1)


def test_emitting_drop_is_not_counted_as_success():
    r = Rig().ready().start()
    r.until(lambda v: v['xEmitSeen'])
    r.fault(14, modify=lambda f: {'uiStatus': f['uiStatus'] & ~16}, limit=1)
    assert not r.last['xDone']


def test_three_cycle_feedback_latency_is_allowed():
    r = Rig(delay=3).ready().start()
    r.until(lambda v: v['xDone'])
    assert r.last['uiFaultCode'] == 0


def test_uint_sequence_and_counter_wrap():
    r = Rig().ready()
    r.fb.values.update(uiSequence=65530, uiPreviousSent=65530, uiPreviousAck=65530,
                       uiPreviousCount=65530)
    r.peer.seq, r.peer.count = 65530, 65530
    r.command = (0, 0, 65530, 0)
    r.feedback.update(uiAck=65530, uiCounter=65530)
    r.start()
    r.until(lambda v: v['xDone'])
    assert any(v['uiSequence'] == 0 for _, v in r.history)
    assert r.last['uiFaultCode'] == 0


def test_stopping_requires_new_command_ack_not_old_zero_status():
    r = Rig().ready().start()
    r.until(lambda v: v['uiState'] == 50)
    # Stop in prepare while the returned PA is already zero. It must still
    # wait for the first STOP command to be acknowledged, then stable-off.
    v = r.step(xStop=True)
    assert v['uiState'] == 80 and not v['xOffConfirmed']
    v = r.step()
    assert not v['xOffConfirmed']
    r.until(lambda v: v['xOffConfirmed'])


def test_done_does_not_auto_start_again_with_start_held():
    r = Rig().ready()
    r.step(xPermit=True, xStart=True)
    r.until(lambda v: v['xDone'])
    old_len = len(r.history)
    for _ in range(100):
        r.step()
    assert r.last['uiState'] == 40
    assert all(v['uiFlags'] == 0 for _, v in r.history[old_len:])


def test_imports_match_source_and_esi():
    for name in ('FB_LaserSingleSlaveTest', 'MAIN_LaserSingleSlaveTest'):
        xml = ET.parse(BASE / f'{name}.TcPOU')
        decl, impl = (BASE / f'{name}.st').read_text(encoding='utf-8').split('// IMPLEMENTATION_START\n', 1)
        ending = 'END_FUNCTION_BLOCK' if name.startswith('FB_') else 'END_PROGRAM'
        impl = impl.rstrip()[:-len(ending)].rstrip() + '\n'
        assert xml.findtext('./POU/Declaration').strip() == decl.strip()
        assert xml.findtext('./POU/Implementation/ST') == impl
    esi = ET.parse(BASE / 'ESI/IFOV_TrajectoryLaser.xml')
    assert [int(e.findtext('BitLen')) for e in esi.findall('.//RxPdo/Entry')] == [16]*4
    assert [int(e.findtext('BitLen')) for e in esi.findall('.//TxPdo/Entry')] == [16]*3


if __name__ == '__main__':
    results = []
    for name, test in sorted(globals().copy().items()):
        if name.startswith('test_') and callable(test):
            try:
                test()
                results.append({'test': name, 'passed': True})
                print('PASS', name)
            except Exception as exc:
                results.append({'test': name, 'passed': False, 'error': repr(exc)})
                print('FAIL', name, repr(exc))
    report = {'scope': 'Execute actual ST subset with simulated firmware; NOT TwinCAT compilation or hardware verification.',
              'passed': sum(r['passed'] for r in results), 'total': len(results), 'tests': results}
    (BASE.parent / '测试结果/twincat_offline_results.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(f'{report["passed"]}/{report["total"]} passed')
    sys.exit(0 if report['passed'] == report['total'] else 1)
