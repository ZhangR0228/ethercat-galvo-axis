"""Package ST as TwinCAT import objects. Not a compiler or deployment tool."""
from pathlib import Path
from uuid import uuid5, NAMESPACE_URL
import hashlib
import json
import zipfile
import xml.etree.ElementTree as ET

BASE = Path(__file__).resolve().parents[1]


def native_evidence_status():
    path = BASE/'native_validation'/'native_manifest.json'
    if not path.exists():
        return dict(verified=False)
    data = json.loads(path.read_text(encoding='utf-8'))
    expected = data.get('plc_sha256', {})
    artifacts = data.get('artifact_sha256', {})
    verified = bool(expected and artifacts and data.get('native_build_verified') and
                    all((BASE/name).exists() and hashlib.sha256((BASE/name).read_bytes()).hexdigest()==digest
                        for name,digest in (expected|artifacts).items()))
    return dict(verified=verified, twincat_version=data.get('twincat_version'),
                platform=data.get('platform'), runtime_executed=False,
                solution=data.get('solution'), nc_axis_ref_bound=data.get('nc_axis_ref_bound',False))


def include_in_archive(path):
    relative = path.relative_to(BASE)
    if relative.parts[0] == 'project':
        return False
    if relative.as_posix() == 'tools/xae_project.ps1':
        return False
    if any(part in ('__pycache__','.vs','_CompileInfo') for part in relative.parts):
        return False
    if path.name.endswith(('.bak','.~u','.compileinfo','.plcproj.user','.suo')):
        return False
    if relative.parts[0] == 'native_validation':
        return path.name in {'build_result.json','native_manifest.json','last_build_info.txt',
                             'nc_axis.xml','nc_task.xml','nc_link_status.txt','mapping.xml'} or path.name.startswith('task_')
    if '_Boot' in relative.parts:
        return path.name == 'Port_851.app'
    return True


def build(build_archive=True):
    generated = []
    for source in sorted((BASE/'plc').rglob('*.st')):
        text = source.read_text(encoding='utf-8')
        name = source.stem
        ident = '{'+str(uuid5(NAMESPACE_URL, 'ifov/trajectory-player/'+name)).upper()+'}'
        kind = source.parent.name
        extension = {'POU': '.TcPOU', 'DUT': '.TcDUT', 'GVL': '.TcGVL'}[kind]
        target = BASE/'import'/kind/(name+extension)
        target.parent.mkdir(parents=True, exist_ok=True)
        if kind == 'POU':
            declaration, implementation = text.split('// IMPLEMENTATION_START\n', 1)
            ending = ('END_FUNCTION_BLOCK' if declaration.lstrip().startswith('FUNCTION_BLOCK') else
                      'END_PROGRAM' if declaration.lstrip().startswith('PROGRAM') else 'END_FUNCTION')
            assert implementation.rstrip().endswith(ending), source
            implementation = implementation.rstrip()[:-len(ending)].rstrip()+'\n'
            body = f'<POU Name="{name}" Id="{ident}" SpecialFunc="None"><Declaration><![CDATA[{declaration.rstrip()}\n]]></Declaration><Implementation><ST><![CDATA[{implementation}]]></ST></Implementation></POU>'
        else:
            body = f'<{kind} Name="{name}" Id="{ident}"><Declaration><![CDATA[{text}]]></Declaration></{kind}>'
        xml = '<?xml version="1.0" encoding="utf-8"?>\n<TcPlcObject Version="1.1.0.1" ProductVersion="3.1.4024.0">'+body+'</TcPlcObject>\n'
        target.write_text(xml, encoding='utf-8')
        root = ET.parse(target).getroot()
        assert root.find(kind).get('Name') == name
        if kind == 'POU':
            assert root.findtext('./POU/Implementation/ST') == implementation
        generated.append(target)
    files = sorted((BASE/'plc').rglob('*.st'))+generated
    native = native_evidence_status()
    manifest = dict(format='TwinCAT-import-objects', objects=len(generated),
                    twincat_compiled=native['verified'], native_evidence=native, hardware_activated=False,
                    validation_scope='XML roundtrip, wire format and scalar ST execution; separate native XAE evidence when source/artifact hashes match. Native runtime and hardware commissioning remain untested.',
                    sha256={p.relative_to(BASE).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    (BASE/'source_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    (BASE/'import'/'导入顺序.txt').write_text('优先打开 工程/IFOV_Controller.sln，完整工程已通过本机 XAE 编译。\n以下仅供导入其他工程时使用：\n1. 新建空的 TwinCAT PLC 工程。\n2. 添加 Tc2_Standard、Tc2_System、Tc2_EtherCAT、Tc2_MC2、Tc3_Module。\n3. Add Existing Item 导入 DUT、GVL、POU 目录中的对象。\n4. MAIN_IFOV 只调用一次，放入 1 ms 且与 NC SAF 同步的任务。\n5. Build 后再按 README.txt 链接 Axis 和 PDO；不要直接激活未配置的工程。\n', encoding='utf-8')
    archive = BASE/'TwinCAT_IFOV接入包.zip'
    if build_archive:
        with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as zip_file:
            for path in sorted(BASE.rglob('*')):
                if not path.is_file() or path == archive or not include_in_archive(path):
                    continue
                zip_file.write(path, path.relative_to(BASE).as_posix())
        print(json.dumps(dict(objects=len(generated), archive=str(archive), twincat_compiled=native['verified']), ensure_ascii=False))
    return manifest


if __name__ == '__main__':
    build()
