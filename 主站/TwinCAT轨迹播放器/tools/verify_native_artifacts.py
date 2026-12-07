"""Verify saved XAE build evidence, compiled layouts and the delivered sources.

This tool reads local artifacts. It does not activate a configuration or use ADS.
"""
from pathlib import Path
import hashlib
import json
import re
import xml.etree.ElementTree as ET

BASE = Path(__file__).resolve().parents[1]
PROJECT = BASE/'工程'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clean(text):
    return (text or '').replace('\r\n','\n').strip()


def main():
    build = json.loads((BASE/'native_validation'/'build_result.json').read_text(encoding='utf-8-sig'))
    assert build['LastBuildInfo'] == 0, build
    assert not build['HardwareActivated']
    assert Path(build['Solution']).resolve() == (PROJECT/'IFOV_Controller.sln').resolve()
    ns = '{http://schemas.microsoft.com/developer/msbuild/2003}'
    plc = PROJECT/'IFOV_Controller'/'IFOV_PLC'
    project = ET.parse(plc/'IFOV_PLC.plcproj')
    included = {Path(e.get('Include').replace('\\','/')).name for e in project.iter(ns+'Compile')}
    objects = []
    for source in sorted((BASE/'import').rglob('*.Tc*')):
        kind = source.parent.name
        folder = {'DUT':'DUTs','GVL':'GVLs','POU':'POUs'}[kind]
        compiled = plc/folder/source.name
        assert compiled.name in included and compiled.exists(), compiled
        expected = ET.parse(source).getroot().find(kind)
        actual = ET.parse(compiled).getroot().find(kind)
        assert clean(expected.findtext('Declaration')) == clean(actual.findtext('Declaration')), compiled
        if kind == 'POU':
            assert clean(expected.findtext('Implementation/ST')) == clean(actual.findtext('Implementation/ST')), compiled
        objects.append(compiled)
    assert len(objects) == 13
    wrapper = ET.parse(plc/'POUs'/'MAIN.TcPOU').findtext('POU/Implementation/ST')
    assert len(re.findall(r'\bMAIN_IFOV\s*\(\s*\)\s*;',wrapper)) == 1
    plc_task = ET.parse(plc/'PlcTask.TcTTO')
    assert plc_task.findtext('Task/CycleTime') == '1000'
    assert plc_task.findtext('Task/Priority') == '3'
    assert [e.text for e in plc_task.findall('Task/PouCall/Name')] == ['MAIN']
    tsproj = PROJECT/'IFOV_Controller'/'IFOV_Controller.tsproj'
    system = ET.parse(tsproj)
    assert system.getroot().get('TcVersion') == '3.1.4024.79'
    plc_rt = next(t for t in system.iter('Task') if t.findtext('Name')=='PlcTask')
    saf = next(system.iter('SafTask'))
    svb = next(system.iter('SvbTask'))
    assert (plc_rt.get('CycleTime'),plc_rt.get('Priority')) == ('10000','3')
    assert (saf.get('CycleTime'),saf.get('Priority')) == ('10000','4')
    assert (svb.get('CycleTime'),svb.get('Priority')) == ('100000','8')
    assert len(list(system.iter('Axis'))) == 1
    assert not system.findall('.//Io/Device'), 'Physical I/O was not part of this offline build.'
    tmc = ET.parse(plc/'IFOV_PLC.tmc')
    layouts = {}
    for dtype in tmc.iter('DataType'):
        name = dtype.findtext('Name','')
        if name in ('ST_IFOV_Point','ST_IFOV_Header'):
            layouts[name] = dict(bits=int(dtype.findtext('BitSize')),
                fields={e.findtext('Name'):dict(bits=int(e.findtext('BitSize')),offset=int(e.findtext('BitOffs')))
                        for e in dtype.findall('SubItem')})
    assert layouts['ST_IFOV_Point']['bits'] == 384
    assert layouts['ST_IFOV_Header']['bits'] == 256
    expected_point = dict(lrAxisPos=0,lrAxisVel=64,lrAxisAcc=128,lrGalvoX=192,lrGalvoY=256,
                          uiSegment=320,usLaser=336,usValid=344,udiIndex=352)
    assert {k:v['offset'] for k,v in layouts['ST_IFOV_Point']['fields'].items()} == expected_point
    expected_header = dict(dwMagic=0,uiVersion=32,uiHeaderBytes=48,uiPointBytes=64,uiFlags=80,
                           udiCount=96,udiCycleUs=128,udiPayload=160,dwPayloadCrc=192,udiJobId=224)
    assert {k:v['offset'] for k,v in layouts['ST_IFOV_Header']['fields'].items()} == expected_header
    app = PROJECT/'IFOV_Controller'/'_Boot'/'TwinCAT RT (x64)'/'Plc'/'Port_851.app'
    assert app.exists() and app.stat().st_size > 0
    links = list(system.iter('Link'))
    native_bound = any('GVL_IFOV.Axis.NcToPlc' in str(e.attrib) for e in links) and any('GVL_IFOV.Axis.PlcToNc' in str(e.attrib) for e in links)
    files = [PROJECT/'IFOV_Controller.sln',tsproj,plc/'IFOV_PLC.plcproj',plc/'PlcTask.TcTTO',
             plc/'POUs'/'MAIN.TcPOU',plc/'IFOV_PLC.tmc',app,*objects]
    summary = dict(native_build_verified=True,twincat_version='3.1.4024.79',platform='TwinCAT RT (x64)',
                   configuration='Release',last_build_info=0,compiler_messages=build['Messages'],
                   source_objects_verified=13,entry_program='MAIN -> MAIN_IFOV, once per PlcTask',
                   plc_cycle_us=1000,nc_saf_cycle_us=1000,nc_svb_cycle_us=10000,
                   plc_priority=3,nc_saf_priority=4,nc_svb_priority=8,
                   packed_layouts=layouts,nc_axis='NC_IFOV SAF / Axis_X',nc_axis_ref_bound=native_bound,
                   physical_io_devices=0,hardware_activated=False,native_plc_runtime_executed=False,
                   physical_pdo_exchange_verified=False,nc_stop_handover_tested=False,
                   solution=(PROJECT/'IFOV_Controller.sln').relative_to(BASE).as_posix(),
                   plc_sha256={p.relative_to(BASE).as_posix():digest(p) for p in sorted((BASE/'plc').rglob('*.st'))},
                   artifact_sha256={p.relative_to(BASE).as_posix():digest(p) for p in files},
                   pending=['Bind GVL_IFOV.Axis to Axis_X and select/commission the actual drive.' if not native_bound else 'Select and commission the actual drive.',
                            'Import firmware-matched ESI and bind physical galvo/laser PDOs and diagnostics.',
                            'Verify scaling, hardware permit, independent heartbeat protection and physical timing.',
                            'Verify native runtime file loading, NC external-setpoint/stop handover and device synchronization.'])
    out=BASE/'native_validation'/'native_manifest.json'
    out.write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(native_build_verified=True,objects=13,plc_cycle_us=1000,
                         layouts_verified=True,nc_axis_ref_bound=native_bound,hardware_activated=False),ensure_ascii=False))
    return summary


if __name__=='__main__': main()
