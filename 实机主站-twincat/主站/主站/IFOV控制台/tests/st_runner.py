"""Portable strict scalar ST subset runner, adapted from the existing laser tests.

This is not a TwinCAT compiler. Arrays, files, NC libraries and physical timing
are outside this runner's scope. Unsupported syntax fails instead of being skipped.
"""
from pathlib import Path
import re

BASE = Path(__file__).resolve().parents[1]


def strip_comments(text):
    return re.sub(r'\(\*.*?\*\)|//[^\n]*', '', text, flags=re.S)


class Parser:
    token = re.compile(r'\s*(?:((?:BOOL|BYTE|WORD|UINT|UDINT|ULINT)#(?:16#[0-9A-Fa-f]+|[0-9]+))|([A-Za-z_]\w*)|([0-9]+)|(:=|<>|<=|>=|[();,+*/=<>-]))')
    precedence = {'OR': 10, 'AND': 20, '=': 30, '<>': 30, '<': 30, '>': 30,
                  '<=': 30, '>=': 30, '+': 40, '-': 40, '*': 50, '/': 50, 'MOD': 50}

    def __init__(self, source):
        self.tokens, pos = [], 0
        while pos < len(source):
            if not source[pos:].strip():
                break
            match = self.token.match(source, pos)
            if not match:
                raise AssertionError(f'Unsupported ST syntax at {source[pos:pos+80]!r}')
            self.tokens.append(next(g for g in match.groups() if g is not None))
            pos = match.end()
        self.tokens.append('<EOF>')
        self.i = 0

    def pop(self, expected=None):
        token = self.tokens[self.i]
        if expected is not None:
            assert token == expected, (token, expected, self.tokens[self.i:self.i+10])
        self.i += 1
        return token

    def expr(self, floor=0):
        token = self.pop()
        if token == 'NOT':
            node = ('not', self.expr(60))
        elif token == '-':
            node = ('neg', self.expr(60))
        elif token == '(':
            node = self.expr(); self.pop(')')
        elif token in ('TRUE', 'FALSE'):
            node = ('lit', token == 'TRUE')
        elif '#' in token:
            raw = token.split('#', 1)[1]
            node = ('lit', int(raw[3:], 16) if raw.startswith('16#') else int(raw))
        elif token.isdigit():
            node = ('lit', int(token))
        elif self.tokens[self.i] == '(':
            self.pop('('); node = ('call', token, self.expr()); self.pop(')')
        else:
            assert re.fullmatch(r'[A-Za-z_]\w*', token), token
            node = ('var', token)
        while self.tokens[self.i] in self.precedence and self.precedence[self.tokens[self.i]] >= floor:
            op = self.pop()
            node = ('op', op, node, self.expr(self.precedence[op]+1))
        return node

    def block(self):
        result = []
        while self.tokens[self.i] not in ('ELSIF', 'ELSE', 'END_IF', '<EOF>'):
            if self.tokens[self.i] == 'IF':
                self.pop('IF'); condition = self.expr(); self.pop('THEN')
                branches, other = [(condition, self.block())], []
                while self.tokens[self.i] == 'ELSIF':
                    self.pop('ELSIF'); condition = self.expr(); self.pop('THEN')
                    branches.append((condition, self.block()))
                if self.tokens[self.i] == 'ELSE':
                    self.pop('ELSE'); other = self.block()
                self.pop('END_IF'); self.pop(';')
                result.append(('if', branches, other))
            else:
                name = self.pop(); self.pop(':='); value = self.expr(); self.pop(';')
                result.append(('set', name, value))
        return result


class ScalarST:
    def __init__(self, filename):
        source = (BASE/'plc'/'POU'/filename).read_text(encoding='utf-8')
        declaration, body = source.split('// IMPLEMENTATION_START\n', 1)
        body = body.rsplit('END_FUNCTION_BLOCK', 1)[0]
        self.values, self.types = {}, {}
        pattern = r'([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s*:\s*(BOOL|UINT|UDINT|ULINT)\s*(?::=\s*([^;]+))?;'
        for match in re.finditer(pattern, strip_comments(declaration)):
            names, kind, initial = match.groups()
            for name in names.split(','):
                name = name.strip()
                self.types[name] = kind
                self.values[name] = False if kind == 'BOOL' else 0
                if initial:
                    self.values[name] = self.evaluate(Parser(initial).expr())
        parser = Parser(strip_comments(body))
        self.ast = parser.block()
        parser.pop('<EOF>')
        assert self.types, filename

    def evaluate(self, node):
        kind = node[0]
        if kind == 'lit': return node[1]
        if kind == 'var': return self.values[node[1]]
        if kind == 'not':
            value = self.evaluate(node[1])
            return not value if isinstance(value, bool) else ~value
        if kind == 'neg': return -self.evaluate(node[1])
        if kind == 'call':
            name, value = node[1], self.evaluate(node[2])
            assert name in ('UINT_TO_UDINT', 'UDINT_TO_UINT', 'UDINT_TO_ULINT'), name
            return int(value) & (65535 if name.endswith('_UINT') else (2**64-1 if name.endswith('_ULINT') else 2**32-1))
        op, a, b = node[1], self.evaluate(node[2]), self.evaluate(node[3])
        return {'OR': lambda:a|b, 'AND': lambda:a&b, '=': lambda:a==b, '<>': lambda:a!=b,
                '<': lambda:a<b, '>': lambda:a>b, '<=': lambda:a<=b, '>=': lambda:a>=b,
                '+': lambda:a+b, '-': lambda:a-b, '*': lambda:a*b, '/': lambda:a//b,
                'MOD': lambda:a%b}[op]()

    def execute(self, statements):
        for node in statements:
            if node[0] == 'set':
                _, name, expression = node
                value, kind = self.evaluate(expression), self.types[name]
                if kind == 'BOOL': value = bool(value)
                else:
                    width = {'UINT':16, 'UDINT':32, 'ULINT':64}[kind]
                    assert 0 <= value < 2**width, (name,value,kind)
                self.values[name] = value
            else:
                for condition, branch in node[1]:
                    if self.evaluate(condition):
                        self.execute(branch); break
                else:
                    self.execute(node[2])

    def scan(self, **inputs):
        assert not (set(inputs)-set(self.types)), set(inputs)-set(self.types)
        self.values.update(inputs)
        self.execute(self.ast)
        return self.values.copy()


class FirmwarePeer:
    """Independent laser protocol model; not an MCU or an optical measurement."""
    def __init__(self):
        self.have_seq, self.seq, self.count, self.fault, self.mo_at = False,0,0,0,None

    def consume(self, command, now):
        duty,segment,seq,flags = command
        if flags & 0x8000 and not flags & 0x0100:
            self.fault,self.have_seq = 0,False
        if self.have_seq and (seq-self.seq)%65536 > 1: self.fault |= 0x0100
        self.have_seq,self.seq = True,seq
        self.count = (self.count+1)%65536
        run,mark = bool(flags & 0x0200),(flags & 7)==1
        if not run or self.fault: self.mo_at = None
        elif self.mo_at is None: self.mo_at = now
        code = (min(duty,1000)*255+500)//1000
        emit = (self.mo_at is not None and now-self.mo_at>80000 and
                bool(flags & 0x0100) and mark and segment>0 and code>0)
        return dict(uiStatus=3|(4 if run else 0)|(8 if mark else 0)|(16 if emit else 0)|self.fault,
                    uiAck=seq,uiCounter=self.count)
