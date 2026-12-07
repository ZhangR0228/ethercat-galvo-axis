"""Create a separate HMI-enabled engineering solution from the verified player.

The original controller solution and its source/evidence are not edited.
"""
from pathlib import Path
from uuid import uuid5,NAMESPACE_URL
import hashlib,json,re,shutil
import xml.etree.ElementTree as ET

BASE=Path(__file__).resolve().parents[1]
ROOT=BASE.parents[1]
CORE=BASE.parent/'TwinCAT轨迹播放器'
PROJECT=BASE/'工程'
NS='http://schemas.microsoft.com/developer/msbuild/2003'
ET.register_namespace('',NS)


def adapted_main():
    text=(CORE/'plc'/'POU'/'MAIN_IFOV.st').read_text(encoding='utf-8')
    def swap(a,b):
        nonlocal text
        assert text.count(a)==1,a
        text=text.replace(a,b)
    swap('    ulNow : ULINT;','    ulNow : ULINT;\n    xLaserIoHmi, xPrepareHmi, xMarkHmi : BOOL;\n    uiPowerHmi, uiSegmentHmi : UINT;')
    swap('fbLaser(xIoValid := xBus, xPermit := xLaserPermit,',
         '''xLaserIoHmi := xBus; xPrepareHmi := fbCoordinator.xLaserPrepare;
xMarkHmi := fbCoordinator.xLaserPrepare AND fbPlayer.xPointReady AND xPointOk AND (stCommand.usLaser = USINT#1);
uiPowerHmi := uiActivePower; uiSegmentHmi := stCommand.uiSegment;
IF GVL_IFOV_HMI.xManualLaserActive THEN
    xLaserIoHmi := GVL_IFOV_HMI.xLaserIoValid;
    xPrepareHmi := GVL_IFOV_HMI.xManualLaserPrepare;
    xMarkHmi := GVL_IFOV_HMI.xManualLaserRequest;
    uiPowerHmi := GVL_IFOV_HMI.uiManualPower; uiSegmentHmi := UINT#1;
END_IF;
fbLaser(xIoValid := xLaserIoHmi, xPermit := xLaserPermit,''')
    swap('    xPrepare := fbCoordinator.xLaserPrepare,','    xPrepare := xPrepareHmi,')
    swap('    xRequest := fbCoordinator.xLaserPrepare AND fbPlayer.xPointReady AND xPointOk AND (stCommand.usLaser = USINT#1),','    xRequest := xMarkHmi,')
    swap('    xReset := GVL_IFOV.xReset, xStop := GVL_IFOV.xStop,','    xReset := GVL_IFOV.xReset OR GVL_IFOV_HMI.xManualLaserReset, xStop := GVL_IFOV.xStop,')
    swap('    uiPowerSet := uiActivePower, uiSegmentSet := stCommand.uiSegment,','    uiPowerSet := uiPowerHmi, uiSegmentSet := uiSegmentHmi,')
    pattern=r'fbNc\(Axis := GVL_IFOV.Axis,.*?lrStopDeceleration := GVL_IFOV.stActiveConfig.lrStopDeceleration\);'
    matches=list(re.finditer(pattern,text,re.S));assert len(matches)==1
    m=matches[0];text=text[:m.start()]+'IF NOT GVL_IFOV_HMI.xAxisOverride THEN\n'+m.group()+'\nEND_IF;'+text[m.end():]
    swap('IF GVL_IFOV.qGalvoSequence = UINT#65535 THEN',
         '''IF GVL_IFOV_HMI.xManualGalvoActive THEN
    GVL_IFOV.qGalvoFlags := UINT#0;
    IF GVL_IFOV_HMI.xManualGalvoEnable THEN
        GVL_IFOV.qGalvoX := GVL_IFOV_HMI.iManualGalvoX;
        GVL_IFOV.qGalvoY := GVL_IFOV_HMI.iManualGalvoY;
        GVL_IFOV.qGalvoFlags := UINT#1;
    END_IF;
END_IF;
IF GVL_IFOV.qGalvoSequence = UINT#65535 THEN''')
    swap('IF NOT xBus OR fbNc.xError OR NOT xLaserPermit OR GVL_IFOV.xStop\n   OR fbCoordinator.xPlaybackAbort OR fbPlayer.xFault THEN',
         '''IF NOT xLaserIoHmi OR (fbNc.xError AND NOT GVL_IFOV_HMI.xManualLaserActive)
   OR NOT xLaserPermit OR GVL_IFOV.xStop
   OR ((fbCoordinator.xPlaybackAbort OR fbPlayer.xFault) AND NOT GVL_IFOV_HMI.xManualLaserActive) THEN''')
    return text


def object_xml(source):
    kind=source.parent.name; name=source.stem;text=source.read_text(encoding='utf-8')
    ident='{'+str(uuid5(NAMESPACE_URL,'ifov/console/'+name)).upper()+'}'
    if kind=='POU':
        declaration,implementation=text.split('// IMPLEMENTATION_START\n',1)
        ending='END_PROGRAM' if declaration.startswith('PROGRAM') else 'END_FUNCTION_BLOCK' if declaration.startswith('FUNCTION_BLOCK') else 'END_FUNCTION'
        assert implementation.rstrip().endswith(ending)
        implementation=implementation.rstrip()[:-len(ending)].rstrip()+'\n'
        body=f'<POU Name="{name}" Id="{ident}" SpecialFunc="None"><Declaration><![CDATA[{declaration}]]></Declaration><Implementation><ST><![CDATA[{implementation}]]></ST></Implementation></POU>'
    else:body=f'<{kind} Name="{name}" Id="{ident}"><Declaration><![CDATA[{text}]]></Declaration></{kind}>'
    return '<?xml version="1.0" encoding="utf-8"?><TcPlcObject Version="1.1.0.1" ProductVersion="3.1.4024.0">'+body+'</TcPlcObject>'


def main():
    assert BASE.resolve().is_relative_to(ROOT.resolve())
    PROJECT.mkdir(parents=True,exist_ok=True)
    dest=PROJECT/'IFOV_Controller'
    if not dest.exists():
        shutil.copytree(CORE/'工程'/'IFOV_Controller',dest,ignore=shutil.ignore_patterns('.vs','_Boot','_CompileInfo','*.tmc','*.compileinfo','*.user','*.bak','*.~u'))
    shutil.copy2(CORE/'工程'/'IFOV_Controller.sln',PROJECT/'IFOV_Console.sln')
    main_st=BASE/'plc'/'POU'/'MAIN_IFOV.st'
    main_st.write_text(adapted_main(),encoding='utf-8')
    plc=dest/'IFOV_PLC';proj=ET.parse(plc/'IFOV_PLC.plcproj');root=proj.getroot()
    group=next(e for e in root.findall('{'+NS+'}ItemGroup') if e.find('{'+NS+'}Compile') is not None)
    includes={e.get('Include') for e in group.findall('{'+NS+'}Compile')}
    count=0
    for source in sorted((BASE/'plc').rglob('*.st')):
        folder={'DUT':'DUTs','GVL':'GVLs','POU':'POUs'}[source.parent.name]
        ext={'DUT':'.TcDUT','GVL':'.TcGVL','POU':'.TcPOU'}[source.parent.name]
        target=plc/folder/(source.stem+ext);target.write_text(object_xml(source),encoding='utf-8')
        include=folder+'\\'+target.name
        if include not in includes:
            c=ET.SubElement(group,'{'+NS+'}Compile',Include=include);ET.SubElement(c,'{'+NS+'}SubType').text='Code'
        count+=1
    proj.write(plc/'IFOV_PLC.plcproj',encoding='utf-8',xml_declaration=True)
    entry=plc/'POUs'/'MAIN.TcPOU'
    tree=ET.parse(entry);tree.find('POU/Implementation/ST').text='MAIN_IFOV_CONSOLE();\n'
    tree.write(entry,encoding='utf-8',xml_declaration=True)
    for name in ('XaeBridge.cs','xae_message_filter.ps1','xae_strong.ps1'):
        shutil.copy2(CORE/'tools'/name,BASE/'tools'/name)
    p=BASE/'tools'/'xae_strong.ps1';text=p.read_text(encoding='utf-8').replace('IFOV_Controller.sln','IFOV_Console.sln');p.write_text(text,encoding='utf-8')
    manifest=dict(core_source_sha256={p.relative_to(CORE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((CORE/'plc').rglob('*.st'))},
                  adapted_entry='plc/POU/MAIN_IFOV.st',console_objects=count,activated=False,solution='工程/IFOV_Console.sln')
    (BASE/'project_sources.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(solution=str(PROJECT/'IFOV_Console.sln'),console_objects=count,activated=False),ensure_ascii=False))


if __name__=='__main__':main()
