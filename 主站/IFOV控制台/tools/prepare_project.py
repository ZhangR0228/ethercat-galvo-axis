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
    # Preserve this console's existing manual-mode permission and diagnostics.
    swap('xLaserPermit := GVL_IFOV.xLaserPermit AND GVL_IFOV.xLaserHardwarePermit;',
         '''xLaserPermit := GVL_IFOV.xLaserPermit AND GVL_IFOV.xLaserInterlockLinked AND GVL_IFOV.xLaserHardwarePermit
    AND GVL_IFOV.xLaserTimingVerified AND GVL_IFOV.xLaserHeartbeatProtectionVerified;''')
    swap('    ulNow : ULINT;','    ulNow : ULINT;\n    xLaserIoHmi, xPrepareHmi, xMarkHmi : BOOL;\n    uiPowerHmi, uiSegmentHmi : UINT;')
    # Keep raw CSV points relative to the live work origin. Calibration zeros
    # remain engineering parameters and are never rewritten by the desktop.
    for point in ('stCandidate','stCommand'):
        for axis in ('X','Y'):
            old=f'{point}.lrGalvo{axis} * GVL_IFOV.stActiveConfig.lrGalvoScale{axis}'
            new=f'({point}.lrGalvo{axis} * INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkGalvoDirection{axis}) + GVL_IFOV.stActiveConfig.lrGalvoBase{axis}) * GVL_IFOV.stActiveConfig.lrGalvoScale{axis}'
            swap(old,new)
    for point in ('GVL_IFOV.aPoints[0]','GVL_IFOV.aPoints[udiLast]','stCandidate','stCommand'):
        old=f'GVL_IFOV.stActiveConfig.lrAxisBase + {point}.lrAxisPos'
        assert text.count(old)==(2 if point=='stCommand' else 1)
        text=text.replace(old,f'GVL_IFOV.stActiveConfig.lrAxisBase + INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkAxisDirection) * {point}.lrAxisPos')
    swap('lrVel := stCommand.lrAxisVel; lrAcc := stCommand.lrAxisAcc;',
        'lrVel := INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkAxisDirection) * stCommand.lrAxisVel; lrAcc := INT_TO_LREAL(GVL_IFOV.stActiveConfig.iWorkAxisDirection) * stCommand.lrAxisAcc;')
    swap('    AND (fbPreflight.udiValidatedJob = fbLoader.stHeader.udiJobId);',
         '''    AND (fbPreflight.udiValidatedJob = fbLoader.stHeader.udiJobId)
    AND GVL_IFOV.stConfig.xWorkOriginValid AND GVL_IFOV.stConfig.xWorkFieldValid
    AND (GVL_IFOV.stActiveConfig.udiWorkRevision = GVL_IFOV.stConfig.udiWorkRevision);''')
    swap('            AND (ABS(lrCodeY) <= GVL_IFOV.stActiveConfig.lrGalvoLimit);',
         '''            AND (ABS(lrCodeY) <= GVL_IFOV.stActiveConfig.lrGalvoLimit)
            AND F_IFOV_WorkPointInside(lrX := stCandidate.lrAxisPos + stCandidate.lrGalvoX,
                lrY := stCandidate.lrGalvoY, lrXMin := GVL_IFOV.stActiveConfig.lrWorkXMin,
                lrYMin := GVL_IFOV.stActiveConfig.lrWorkYMin, lrXMax := GVL_IFOV.stActiveConfig.lrWorkXMax,
                lrYMax := GVL_IFOV.stActiveConfig.lrWorkYMax);''')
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
    swap('fbLaser(xIoValid := xLaserIoHmi, xPermit := xLaserPermit,',
         'fbLaser(xIoValid := xLaserIoHmi, xPermit := xLaserPermit,\n'
         '    xHeartbeatProtectionVerified := GVL_IFOV.xLaserHeartbeatProtectionVerified,')
    swap('    xPrepare := fbCoordinator.xLaserPrepare,','    xPrepare := xPrepareHmi,')
    swap('    xRequest := fbCoordinator.xLaserPrepare AND fbPlayer.xPointReady AND xPointOk AND (stCommand.usLaser = USINT#1),','    xRequest := xMarkHmi,')
    swap('    xReset := GVL_IFOV.xReset, xStop := GVL_IFOV.xStop,','    xReset := GVL_IFOV.xReset OR GVL_IFOV_HMI.xManualLaserReset, xStop := GVL_IFOV.xStop,')
    swap('    uiPowerSet := uiActivePower, uiSegmentSet := stCommand.uiSegment,','    uiPowerSet := uiPowerHmi, uiSegmentSet := uiSegmentHmi,')
    swap('    xPrepare := xPrepareHmi,','    xLivePower := GVL_IFOV_HMI.xManualLaserActive,\n    xPrepare := xPrepareHmi,')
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


def adapted_config():
    text=(CORE/'plc'/'DUT'/'ST_IFOV_Config.st').read_text(encoding='utf-8')
    return text.replace('END_STRUCT','''    // Runtime workpiece setup, separate from machine calibration; non-retained.
    xWorkOriginValid, xWorkFieldValid : BOOL;
    udiWorkRevision : UDINT;
    iWorkAxisDirection, iWorkGalvoDirectionX, iWorkGalvoDirectionY : INT := 1;
    lrGalvoBaseX, lrGalvoBaseY : LREAL;
    lrWorkXMin, lrWorkYMin, lrWorkXMax, lrWorkYMax : LREAL;
END_STRUCT''')


def adapted_preflight():
    text=(CORE/'plc'/'POU'/'FB_IFOV_Preflight.st').read_text(encoding='utf-8')
    text=text.replace('OR NOT ((ABS(stCfg.lrAxisBase)',
        'OR NOT stCfg.xWorkOriginValid OR NOT stCfg.xWorkFieldValid\n        OR NOT ((ABS(stCfg.lrAxisBase)')
    for axis in ('X','Y'):
        text=text.replace(f'p.lrGalvo{axis} * stCfg.lrGalvoScale{axis}',
            f'(p.lrGalvo{axis} * INT_TO_LREAL(stCfg.iWorkGalvoDirection{axis}) + stCfg.lrGalvoBase{axis}) * stCfg.lrGalvoScale{axis}')
    text=text.replace('stCfg.lrAxisBase + p.lrAxisPos','stCfg.lrAxisBase + INT_TO_LREAL(stCfg.iWorkAxisDirection) * p.lrAxisPos')
    old='AND (ABS(lrX) <= stCfg.lrGalvoLimit) AND (ABS(lrY) <= stCfg.lrGalvoLimit)) THEN'
    new='''AND (ABS(lrX) <= stCfg.lrGalvoLimit) AND (ABS(lrY) <= stCfg.lrGalvoLimit)
                       AND F_IFOV_WorkPointInside(lrX := p.lrAxisPos + p.lrGalvoX, lrY := p.lrGalvoY,
                           lrXMin := stCfg.lrWorkXMin, lrYMin := stCfg.lrWorkYMin,
                           lrXMax := stCfg.lrWorkXMax, lrYMax := stCfg.lrWorkYMax)) THEN'''
    assert text.count(old)==1
    return text.replace(old,new)


def adapted_laser_stream():
    """Manual mode follows the accepted power; trajectory mode retains locked power."""
    text=(CORE/'plc'/'POU'/'FB_IFOV_LaserStream.st').read_text(encoding='utf-8')
    for player_version, console_version in (
        ('xIoValid, xPermit : BOOL;', 'xIoValid, xPermit, xHeartbeatProtectionVerified : BOOL;'),
        ('ELSIF xPrepare AND xPermit AND NOT xStop THEN',
         'ELSIF xPrepare AND xPermit AND xHeartbeatProtectionVerified AND NOT xStop THEN'),
        ('(xStop OR NOT xPrepare OR NOT xPermit) THEN',
         '(xStop OR NOT xPrepare OR NOT xPermit OR NOT xHeartbeatProtectionVerified) THEN'),
        ('ELSIF NOT xPermit OR xStop THEN',
         'ELSIF NOT xPermit OR NOT xHeartbeatProtectionVerified OR xStop THEN'),
    ):
        assert text.count(player_version)==1
        text=text.replace(player_version,console_version)
    before='    xPrepare, xRequest, xReset, xStop : BOOL;'
    assert text.count(before)==1
    text=text.replace(before,before+'\n    xLivePower : BOOL; // only used by the manual console')
    before='IF (uiPowerSet < UINT#2) OR (uiPowerSet > UINT#1000) THEN'
    assert text.count(before)==1
    text=text.replace(before,'IF ((NOT xLivePower) AND (uiPowerSet < UINT#2)) OR (uiPowerSet > UINT#1000) THEN')
    before='ELSIF uiState = UINT#60 THEN\n    IF xRequest THEN'
    assert text.count(before)==1
    text=text.replace(before,'''ELSIF uiState = UINT#60 THEN
    IF xLivePower THEN
        IF uiPowerSet > UINT#1000 THEN uiTrip := UINT#4;
        ELSE uiPower := uiPowerSet; END_IF;
    END_IF;
    IF xRequest THEN''')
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
    (BASE/'plc'/'POU'/'FB_IFOV_LaserStream.st').write_text(adapted_laser_stream(),encoding='utf-8')
    (BASE/'plc'/'DUT'/'ST_IFOV_Config.st').write_text(adapted_config(),encoding='utf-8')
    (BASE/'plc'/'POU'/'FB_IFOV_Preflight.st').write_text(adapted_preflight(),encoding='utf-8')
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
