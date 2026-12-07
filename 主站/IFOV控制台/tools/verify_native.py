"""Read compiled console artifacts and prove the exact public ABI; no ADS writes."""
from pathlib import Path
import ctypes as C
import hashlib,json,re,sys
import xml.etree.ElementTree as ET

BASE=Path(__file__).resolve().parents[1];CORE=BASE.parent/'TwinCAT轨迹播放器'
sys.path.insert(0,str(BASE))
from ifov_console.protocol import Request,Status


def main():
    build=json.loads((BASE/'native_validation'/'build_result.json').read_text(encoding='utf-8-sig'))
    assert build['LastBuildInfo']==0 and not build['HardwareActivated'],build
    assert Path(build['Solution']).resolve()==(BASE/'工程'/'IFOV_Console.sln').resolve()
    tmc=BASE/'工程'/'IFOV_Controller'/'IFOV_PLC'/'IFOV_PLC.tmc'
    tree=ET.parse(tmc);layouts={}
    for name,ctype in [('ST_IFOV_HmiRequest',Request),('ST_IFOV_HmiStatus',Status)]:
        dtype=next(e for e in tree.iter('DataType') if e.findtext('Name')==name)
        assert int(dtype.findtext('BitSize'))==C.sizeof(ctype)*8,(name,dtype.findtext('BitSize'),C.sizeof(ctype))
        fields={e.findtext('Name'):(int(e.findtext('BitOffs')),int(e.findtext('BitSize'))) for e in dtype.findall('SubItem')}
        for field,kind in ctype._fields_:assert fields[field]==(getattr(ctype,field).offset*8,C.sizeof(kind)*8),(name,field,fields[field])
        layouts[name]=dict(bytes=C.sizeof(ctype),fields={k:dict(offset=v[0]//8,bytes=v[1]//8) for k,v in fields.items()})
    project=ET.parse(BASE/'工程'/'IFOV_Controller'/'IFOV_Controller.tsproj')
    assert len(list(project.iter('Axis')))==1
    assert not project.findall('.//Io/Device')
    rt=next(e for e in project.iter('Task') if e.findtext('Name')=='PlcTask')
    assert rt.get('CycleTime')=='10000' and rt.get('Priority')=='3'
    plc=tmc.parent
    assert ET.parse(plc/'POUs'/'MAIN.TcPOU').findtext('POU/Implementation/ST').strip()=='MAIN_IFOV_CONSOLE();'
    entry=ET.parse(plc/'POUs'/'MAIN_IFOV_CONSOLE.TcPOU').findtext('POU/Implementation/ST')
    assert len(re.findall(r'\bMAIN_IFOV\s*\(\s*\)',entry))==1
    for source in (BASE/'plc').rglob('*.st'):
        kind=source.parent.name;folder={'DUT':'DUTs','GVL':'GVLs','POU':'POUs'}[kind];ext={'DUT':'.TcDUT','GVL':'.TcGVL','POU':'.TcPOU'}[kind]
        actual=ET.parse(plc/folder/(source.stem+ext)).getroot().find(kind)
        text=source.read_text(encoding='utf-8')
        if kind=='POU':
            decl,impl=text.split('// IMPLEMENTATION_START\n',1)
            end='END_PROGRAM' if decl.startswith('PROGRAM') else 'END_FUNCTION_BLOCK' if decl.startswith('FUNCTION_BLOCK') else 'END_FUNCTION'
            impl=impl.rstrip()[:-len(end)].strip()
            assert actual.findtext('Implementation/ST').strip()==impl
        else:decl=text
        assert actual.findtext('Declaration').strip()==decl.strip(),source
    provenance=json.loads((BASE/'project_sources.json').read_text(encoding='utf-8'))
    for name,digest in provenance['core_source_sha256'].items():
        assert hashlib.sha256((CORE/name).read_bytes()).hexdigest()==digest,'The original player changed: '+name
    sources={p.relative_to(BASE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((BASE/'plc').rglob('*.st'))}
    artifacts={p.relative_to(BASE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((BASE/'工程').rglob('*')) if p.is_file() and p.suffix in ('.tmc','.TcPOU','.TcDUT','.TcGVL','.tsproj','.plcproj','.sln','.app')}
    result=dict(native_compiled=True,last_build_info=0,messages=build['Messages'],cycle_us=1000,axis_count=1,layouts=layouts,
        original_player_unchanged=True,plc_runtime_executed=False,physical_io_bound=False,hardware_activated=False,source_sha256=sources,artifact_sha256=artifacts)
    (BASE/'native_validation'/'verified.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(native_compiled=True,last_build_info=0,request_bytes=C.sizeof(Request),status_bytes=C.sizeof(Status),hardware_activated=False)))


if __name__=='__main__':main()
