"""Package reviewed ST sources as TwinCAT Add Existing Item objects.

This is an XML packager, not a TwinCAT compiler. Never activates hardware.
Run this and tests/test_controller.py after modifying the ST source files.
"""
from pathlib import Path
from uuid import uuid5, NAMESPACE_URL
import hashlib
import json
import shutil
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
NAMES = ['FB_LaserSingleSlaveTest', 'MAIN_LaserSingleSlaveTest']
for name in NAMES:
    source = (HERE / f'{name}.st').read_text(encoding='utf-8')
    decl, impl = source.split('// IMPLEMENTATION_START\n', 1)
    ending = 'END_FUNCTION_BLOCK' if name.startswith('FB_') else 'END_PROGRAM'
    assert impl.rstrip().endswith(ending)
    impl = impl.rstrip()[:-len(ending)].rstrip() + '\n'
    object_id = '{' + str(uuid5(NAMESPACE_URL, f'ifov/twincat/single-laser/{name}')).upper() + '}'
    xml = ('<?xml version="1.0" encoding="utf-8"?>\n'
           '<TcPlcObject Version="1.1.0.1" ProductVersion="3.1.4024.0">\n'
           f'  <POU Name="{name}" Id="{object_id}" SpecialFunc="None">\n'
           f'    <Declaration><![CDATA[{decl.rstrip()}\n]]></Declaration>\n'
           '    <Implementation>\n'
           f'      <ST><![CDATA[{impl}]]></ST>\n'
           '    </Implementation>\n'
           '  </POU>\n</TcPlcObject>\n')
    assert ']]>' not in decl and ']]>' not in impl
    target = HERE / f'{name}.TcPOU'
    target.write_text(xml, encoding='utf-8')
    parsed = ET.parse(target)
    assert parsed.findtext('./POU/Implementation/ST') == impl

esi = HERE.parent / 'ESI文件、EEPROM烧录/IFOV_TrajectoryLaser.xml'
(HERE / 'ESI').mkdir(exist_ok=True)
shutil.copyfile(esi, HERE / 'ESI/IFOV_TrajectoryLaser.xml')
ET.parse(HERE / 'ESI/IFOV_TrajectoryLaser.xml')
manifest = {}
for p in sorted(HERE.glob('*.st')) + sorted(HERE.glob('*.TcPOU')) + [esi]:
    manifest[str(p.relative_to(ROOT)).replace('\\', '/')] = hashlib.sha256(p.read_bytes()).hexdigest()
(HERE / 'source_manifest.json').write_text(json.dumps({
    'date': '2026-11-11',
    'validation_scope': 'XML packaging and ST-subset execution tests only; no TwinCAT compilation or hardware activation.',
    'sha256': manifest,
}, indent=2), encoding='utf-8')
print('Generated two TcPOU objects, copied current ESI, and wrote source_manifest.json')
