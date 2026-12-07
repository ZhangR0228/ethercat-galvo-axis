"""Execute real workspace scalar ST with LREALs; not a PLC or motion simulator.

The shared integer-only runner remains unchanged. This small extension fails
on unsupported syntax and evaluates the source's conditions and assignments.
"""
import math
import re
from pathlib import Path
from st_runner import Parser,ScalarST,strip_comments


class WorkspaceST(ScalarST):
    def __init__(self,path):
        source=Path(path).read_text(encoding='utf-8')
        declaration,body=source.split('// IMPLEMENTATION_START\n',1)
        body=re.sub(r'END_FUNCTION(?:_BLOCK)?\s*$', '',body)
        self.values={};self.types={}
        pattern=r'([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s*:\s*(BOOL|UINT|UDINT|ULINT|LREAL|INT)\s*(?::=\s*([^;]+))?;'
        for match in re.finditer(pattern,strip_comments(declaration)):
            names,kind,initial=match.groups()
            for name in names.split(','):
                name=name.strip();self.types[name]=kind
                self.values[name]=False if kind=='BOOL' else 0. if kind=='LREAL' else 0
                if initial:self.values[name]=float(initial.replace('LREAL#','')) if kind=='LREAL' else self.evaluate(Parser(initial).expr())
        fn=re.match(r'FUNCTION\s+(\w+)\s*:\s*BOOL',declaration)
        if fn:self.types[fn[1]]='BOOL';self.values[fn[1]]=False
        def literal(match):
            name='real_constant_'+str(len(self.values));self.types[name]='LREAL';self.values[name]=float(match[1]);return name
        body=re.sub(r'LREAL#([0-9]+(?:\.[0-9]+)?)',literal,strip_comments(body))
        body=re.sub(r'\bINT#([0-9]+)',r'\1',body)
        parser=Parser(body);self.ast=parser.block();parser.pop('<EOF>')

    def evaluate(self,node):
        if node[0]=='call':
            value=self.evaluate(node[2])
            if node[1]=='F_IFOV_HmiNumberOk':return math.isfinite(value) and abs(value)<=1e6
            if node[1]=='ABS':return abs(value)
            if node[1]=='INT_TO_LREAL':return float(value)
        if node[0]=='op' and node[1]=='/':return self.evaluate(node[2])/self.evaluate(node[3])
        return super().evaluate(node)

    def execute(self,statements):
        for node in statements:
            if node[0]=='set' and self.types[node[1]]=='LREAL':self.values[node[1]]=float(self.evaluate(node[2]))
            elif node[0]=='set' and self.types[node[1]]=='INT':
                value=int(self.evaluate(node[2]));assert -32768<=value<=32767;self.values[node[1]]=value
            elif node[0]=='set':super().execute([node])
            else:
                for condition,branch in node[1]:
                    if self.evaluate(condition):self.execute(branch);break
                else:self.execute(node[2])
