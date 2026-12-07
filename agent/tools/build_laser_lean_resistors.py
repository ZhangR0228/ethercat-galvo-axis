"""Build a separate 28-resistor EasyEDA Pro prototype, preserving both inputs."""
from pathlib import Path
from collections import Counter, defaultdict
import copy
import hashlib
import io
import json
import os
import subprocess
import sys
import uuid
import zipfile
from PIL import Image

import wire_eda_laser_project as eda
import verify_render_eda_laser as preview
from inspect_eda_epro2 import parse

TITLE = 'DB25母转单片机_节省电阻28颗版'
BASE = eda.BASE
OUTPUT = BASE / (TITLE + '.epro2')
WORK = eda.ROOT / 'agent/build/laser_lean_resistors_20261116'
PREVIEW = BASE / '激光接口板28颗电阻版预览'
ORIGINAL_WIRED = BASE / 'DB25母转单片机_已接线.epro2'
EXPECTED_PRESERVED = {
    eda.SOURCE: '53b0f72acfc9173f61001742aeafd1e1f5d7fd02ef61ba348927bcf264a102fb',
    ORIGINAL_WIRED: '3acdf7db06ae8782109cf83fc2e8ccb1169eb4d78ac239d845c0700bc3d2106d',
}
CHANNELS = [
    (1, 'U2', 2, 18, 1, 'IP0'), (2, 'U2', 3, 17, 2, 'IP1'),
    (3, 'U2', 4, 16, 3, 'IP2'), (4, 'U2', 5, 15, 4, 'IP3'),
    (5, 'U2', 6, 14, 5, 'IP4'), (6, 'U2', 7, 13, 6, 'IP5'),
    (7, 'U2', 8, 12, 7, 'IP6'), (8, 'U2', 9, 11, 8, 'IP7'),
    (10, 'U3', 2, 18, 9, 'LOCK'), (11, 'U3', 3, 17, 18, 'MO'),
    (14, 'U3', 4, 16, 19, 'PA'), (12, 'U3', 5, 15, 20, 'PRR'),
]
SERIES = {'LOCK', 'PRR'}


def preserved():
    for path, digest in EXPECTED_PRESERVED.items():
        assert eda.hashfile(path) == digest, ('preserved input changed', str(path))


def configure():
    eda.OUTPUT = OUTPUT
    eda.WORK = WORK
    eda.ident = lambda tag: uuid.uuid5(uuid.NAMESPACE_URL, 'IFOV-LASER-LEAN28-20261116/' + tag).hex[:16]
    preview.PREVIEW = PREVIEW


def build():
    configure()
    preserved()
    WORK.mkdir(parents=True, exist_ok=True)
    rows, _, _ = eda.firmware.read_evidence()
    assert [(r['jp'], r['db'], r['signal']) for r in rows] == [(c[0], c[4], c[5]) for c in CHANNELS]
    with zipfile.ZipFile(eda.SOURCE) as z:
        contents = {i.filename: (copy.copy(i), z.read(i.filename)) for i in z.infolist()}
    entry = next(n for n in contents if n.endswith('.epru'))
    eda.DOCS = parse(contents[entry][1].decode('utf-8'))
    eda.STAMP = max(eda.STAMP, max(d['meta'].get('updateTime', 0) for d in eda.DOCS)) + 2
    page = next(d for d in eda.DOCS if d['meta']['docType'] == 'SCH_PAGE')
    frame = eda.original_core(page)
    if not any(h['type'] == 'CANVAS' for h, v in page['records']):
        eda.record(page, 'CANVAS', {'originX': 0, 'originY': 0}, 'CANVAS')
        page['records'].insert(1, page['records'].pop())
    for kind in ['R_H', 'R_V', 'C_V', 'H2', 'NET']:
        eda.make_symbol(kind)
    qfn = next(d for d in eda.DOCS if d['meta']['uuid'] == 'cbd779cbbd8fe0a1')
    idc = next(d for d in eda.DOCS if d['meta']['uuid'] == 'cabdb12127cb7fab')
    fp0603 = eda.make_footprint('IFOV-0603', qfn, next(v for h, v in qfn['records'] if h['type'] == 'PAD'))
    fph2 = eda.make_footprint('IFOV-Header1x2-P2.54', idc, next(v for h, v in idc['records'] if h['type'] == 'PAD'), True)
    for kind in ['R_H', 'R_V', 'C_V']:
        eda.device(kind, fp0603)
    eda.device('H2', fph2)
    sch = next(d for d in eda.DOCS if d['meta']['docType'] == 'SCH')['meta']['uuid']
    page2 = eda.newpage('P2_精简通道外围', 2, sch, frame)
    page3 = eda.newpage('P3_电源与默认禁用', 3, sch, frame)
    eda.DOCS.extend([page2, page3])
    for d in [page, page2, page3]:
        for h, v in d['records']:
            if h['type'] == 'ATTR' and v.get('key') == '@Project Name':
                v['value'] = TITLE
    eda.text(page, '激光接口板 28 颗电阻精简版', 70, -790, 15)
    eda.text(page, '输入直连 A 端；LOCK/PRR 保留 33R；其余输出直连。上下拉见 P2，许可见 P3。', 70, -765, 9)
    for cn, buf, ain, yout, db, sig in CHANNELS:
        eda.stub(page, 'CN1', cn, sig + '_3V3', 'left' if cn % 2 else 'right')
        eda.stub(page, buf, ain, sig + '_3V3', 'left')
        eda.stub(page, buf, yout, sig + ('_BUF' if sig in SERIES else '_5V'), 'right')
        eda.stub(page, 'U1', db, sig + '_5V', 'left')
    eda.stub(page, 'CN1', 16, 'GND', 'right')
    for ref in ['U2', 'U3']:
        eda.stub(page, ref, 1, 'OE_N', 'left')
        eda.stub(page, ref, 19, 'OE_N', 'right')
        eda.stub(page, ref, 20, '5V_BOARD', 'right')
        eda.stub(page, ref, 10, 'GND', 'left')
        eda.stub(page, ref, 21, 'GND', 'down', 15)
    for n in [6, 7, 8, 9]:
        eda.stub(page, 'U3', n, 'GND', 'left')
    for n in [10, 11, 12, 13, 14, 15, 22]:
        eda.stub(page, 'U1', n, 'GND', 'left')
    for n in [16, 21]:
        eda.stub(page, 'U1', n, f'ALARM{n}_5V', 'left')
    eda.stub(page, 'U1', 23, 'STOP_LASER', 'left')
    eda.stub(page, 'U1', 26, 'CHASSIS', 'left')
    eda.stub(page, 'U1', 27, 'CHASSIS', 'right')
    for ref, nums in [('CN1', [9, 13, 15]), ('U1', [17, 24, 25]), ('U3', [11, 12, 13, 14])]:
        for n in nums:
            x, y = eda.pinpos(ref, n)
            eda.text(page, 'NC', x + 6 if ref == 'U3' else x - 20, y - 3, 6.75, '#777777')
    for y, line in [
        (-220, 'CN1 与 MCU 同板/短排线；DB25 短连接打样，实际电缆需测过冲与多重边沿。'),
        (-195, '5V 稳定且 J3 许可悬空：OE_N 上拉禁用；不是完整上电监控或硬件安全关断。'),
        (-170, 'DB25-22 直接接 GND；壳体脚 26/27 为 CHASSIS，不与 GND 自动短接。'),
        (-145, '此为原理图打样方案，未布局布线。高低电平、NC、连接器和封装仍需核验。'),
    ]:
        eda.text(page, line, 70, y, 9)
    eda.text(page2, '十二路外围：26 颗通道电阻', 55, -790, 15)
    eda.text(page2, '12 x 47k 输入下拉 + 12 x 10k 输出下拉 + LOCK/PRR 各 33R；阻值为打样初值。', 55, -765, 9)
    for i, (cn, buf, ain, yout, db, sig) in enumerate(CHANNELS):
        idx = f'{i + 1:02}'
        x = 65 if i < 6 else 625
        y = -710 + (i % 6) * 105
        eda.text(page2, f'{idx} {sig}   CN1-{cn} / {buf} A{i if i < 8 else i-8} / DB25-{db}', x, y - 29, 8.5)
        eda.component(page2, 'R_IPD' + idx, 'R_V', x + 90, y + 35, '47k')
        eda.wire(page2, sig + '_3V3', [[(x, y), (x + 90, y), (x + 150, y)], [(x + 90, y), (x + 90, y + 20)]], (x, y, 'left'))
        eda.wire(page2, 'GND', [[(x + 90, y + 50), (x + 90, y + 65)]], (x + 90, y + 65, 'right'))
        eda.component(page2, 'R_OPD' + idx, 'R_V', x + 360, y + 35, '10k')
        if sig in SERIES:
            eda.component(page2, 'R_OUT' + idx, 'R_H', x + 300, y, '33R')
            eda.wire(page2, sig + '_BUF', [[(x + 240, y), (x + 285, y)]], (x + 240, y, 'left'))
            eda.wire(page2, sig + '_5V', [[(x + 315, y), (x + 360, y), (x + 410, y)], [(x + 360, y), (x + 360, y + 20)]], (x + 410, y, 'right'))
        else:
            eda.text(page2, '输出直连 / 无串阻', x + 245, y - 14, 7.5, '#66717B')
            eda.wire(page2, sig + '_5V', [[(x + 240, y), (x + 360, y), (x + 410, y)], [(x + 360, y), (x + 360, y + 20)]], (x + 410, y, 'right'))
        eda.wire(page2, 'GND', [[(x + 360, y + 50), (x + 360, y + 65)]], (x + 360, y + 65, 'right'))
    eda.text(page2, '不使用电阻分压；输入侧与输出侧下拉不可跨芯片合并。各路互不短接。', 55, -95, 9)
    eda.text(page3, '电源、OE 与 STOP：另有 2 颗电阻', 55, -790, 15)
    eda.text(page3, '总计 28 颗，较原 52 颗减少 24 颗（46.2%）。原始工程和已接线版均保留。', 55, -765, 9)
    eda.component(page3, 'J2', 'H2', 150, -650, '5V / GND')
    eda.stub(page3, 'J2', 1, '5V_BOARD', 'left')
    eda.stub(page3, 'J2', 2, 'GND', 'left')
    for n, x in [(1, 330), (2, 480)]:
        eda.component(page3, f'C{n}', 'C_V', x, -635, '100nF')
        eda.stub(page3, f'C{n}', 1, '5V_BOARD', 'left')
        eda.stub(page3, f'C{n}', 2, 'GND', 'left')
    eda.text(page3, '外部提供稳压保护后的 5V；C1/C2 靠近 U2/U3 电源脚，不能省略去耦。', 80, -560, 9)
    eda.component(page3, 'J3', 'H2', 160, -425, 'OE_N / GND')
    eda.stub(page3, 'J3', 1, 'OE_N', 'left')
    eda.stub(page3, 'J3', 2, 'GND', 'left')
    eda.component(page3, 'R_OE', 'R_V', 385, -445, '10k')
    eda.stub(page3, 'R_OE', 1, '5V_BOARD', 'left')
    eda.stub(page3, 'R_OE', 2, 'OE_N', 'left')
    eda.text(page3, 'R_OE 向 5V 上拉：OE_N 高 = 禁用，外部拉低 = 允许输出。', 80, -355, 9)
    eda.text(page3, '不直接接不耐 5V 的 MCU 引脚。外部许可适用开漏/干接点等，须按实际驱动核对。', 80, -325, 9)
    eda.component(page3, 'J4', 'H2', 790, -650, 'STOP_5V / GND')
    eda.stub(page3, 'J4', 1, 'STOP_LASER', 'left')
    eda.stub(page3, 'J4', 2, 'GND', 'left')
    eda.component(page3, 'R_SPD', 'R_V', 980, -635, '10k')
    eda.stub(page3, 'R_SPD', 1, 'STOP_LASER', 'left')
    eda.stub(page3, 'R_SPD', 2, 'GND', 'left')
    eda.text(page3, 'J4-1 直连 DB25-23：仅接受控 0/5V 信号。', 660, -525, 9)
    eda.text(page3, 'STOP 拉低才有效，须启用 JPT Pin23Stop 并验证内偏置。', 660, -495, 8.5)
    eda.text(page3, 'DB25-22 直接接地，删除原 R_P22（0R）；不控制红光/外部脉宽。', 660, -400, 8.5)
    eda.text(page3, 'R_STOP（33R）已删除，J4 不是 24V 接口。', 660, -370, 8.5)
    for y, line in [
        (-250, '本版未增加欠压监测、EN 锁存或 MCU 心跳关断。5V 建立过程不能仅凭 OE 上拉作保证。'),
        (-220, '许可恢复顺序：MO/PA 先低 -> 允许输出 -> 有效功率数据及新 LOCK -> MO 预备延时 -> PA。'),
        (-190, '需实测激光器接入后高电平 4.6~5.4V、低电平 <0.5V，及禁用/断线时的默认电平。'),
        (-160, '电阻电容为通用 0603；J2/J3/J4 为通用 1x2、P2.54 排针，投板前复核准确封装。'),
        (-130, '原理图没有设置测试通过标志；PCB 未布局，尚未在原生编辑器导入运行 ERC。'),
    ]:
        eda.text(page3, line, 80, y, 8.5)
    # Validate generated/modified records immediately, before publishing a project.
    recordfile = WORK / 'generated_records.json'
    recordfile.write_text(json.dumps(eda.CHANGED, ensure_ascii=False), encoding='utf-8')
    check = subprocess.run([str(eda.NODE), str(Path(__file__).with_name('validate_eda_records.cjs')), str(recordfile)], capture_output=True, text=True, encoding='utf-8')
    (WORK / 'format_validation.json').write_text(check.stdout, encoding='utf-8')
    if check.returncode:
        raise RuntimeError(check.stdout + '\n' + check.stderr)
    assert json.loads(check.stdout)['valid']
    encoded = ''.join(eda.js(h) + '||' + eda.js(v) + '|\n' for d in eda.DOCS for h, v in d['records']).encode('utf-8')
    assert len(parse(encoded.decode('utf-8'))) == len(eda.DOCS)
    project = json.loads(contents['project2.json'][1])
    project.update(title=TITLE, description='28颗电阻精简打样方案。保留全部上下拉与外部OE；LOCK/PRR保留33R。未完成PCB和硬件验证。')
    with zipfile.ZipFile(OUTPUT, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for name, (info, data) in contents.items():
            if name == entry:
                info.filename = TITLE + '.epru'
                info.orig_filename = info.filename
            z.writestr(info, encoded if name == entry else (json.dumps(project, ensure_ascii=False, indent=2).encode('utf-8') if name == 'project2.json' else data))
    preserved()
    design = {
        'title': TITLE, 'output': str(OUTPUT), 'old_resistors': 52, 'new_resistors': 28,
        'removed_resistors': 24, 'reduction_percent': round(24 / 52 * 100, 1),
        'resistor_groups': {'input_pulldown_47k': 12, 'output_pulldown_10k': 12, 'clock_series_33R': 2, 'OE_pullup_10k': 1, 'STOP_pulldown_10k': 1},
        'physical_components': len(eda.INSTANCES), 'pages': 3,
        'format_validation': json.loads(check.stdout), 'output_sha256': eda.hashfile(OUTPUT),
        'preserved_files': {str(p): h for p, h in EXPECTED_PRESERVED.items()},
        'native_gui_import_verified': False, 'native_erc_run': False, 'hardware_tested': False,
        'pcb_routed': False, 'cloud_modified': False,
    }
    assert design['physical_components'] == 37
    (WORK / 'design_manifest.json').write_text(json.dumps(design, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(design, ensure_ascii=False))


def verify():
    configure()
    preserved()
    ds, index = preview.load()
    physical = {}
    membership = defaultdict(set)
    pages = []
    wire_count = flag_count = 0
    for doc in ds:
        ids = [h['id'] for h, v in doc['records'] if 'id' in h]
        assert len(ids) == len(set(ids))
        if doc['meta']['docType'] != 'SCH_PAGE':
            continue
        pages.append(doc)
        a = preview.attrs(doc)
        lines = defaultdict(list)
        for h, v in doc['records']:
            if h['type'] == 'LINE':
                lines[v['lineGroup']].append(v)
        groups = {h['id']: a[h['id']]['NET']['value'] for h, v in doc['records'] if h['type'] == 'WIRE'}
        assert set(groups) == set(lines)
        flags = []
        for inst in preview.instances(doc, index):
            if inst['netflag']:
                flag_count += 1
                name = inst['attrs']['Name']['value']
                assert inst['attrs']['Global Net Name']['value'] == name
                flags.append((next(iter(inst['pins'].values())), name))
            elif inst['reference']:
                ref = inst['reference']
                assert ref not in physical
                physical[ref] = inst
                fp = inst['attrs']['Footprint']['value']
                assert fp in index
                pads = {str(v['num']) for h, v in index[fp]['records'] if h['type'] == 'PAD'}
                assert set(inst['pins']) <= pads
                for num, pos in inst['pins'].items():
                    nets = {groups[g] for g, segs in lines.items() if any(preview.point_on(pos, s) for s in segs)}
                    assert len(nets) <= 1, (ref, num, nets)
                    for net in nets:
                        membership[net].add(f'{ref}.{num}')
        for gid, segs in lines.items():
            wire_count += 1
            visited = {0}
            while True:
                old = len(visited)
                for i, s in enumerate(segs):
                    if any(preview.point_on((s['startX'], s['startY']), segs[j]) or preview.point_on((s['endX'], s['endY']), segs[j]) or preview.point_on((segs[j]['startX'], segs[j]['startY']), s) or preview.point_on((segs[j]['endX'], segs[j]['endY']), s) for j in list(visited)):
                        visited.add(i)
                if len(visited) == old:
                    break
            assert len(visited) == len(segs)
            attached = {name for pos, name in flags if any(preview.point_on(pos, s) for s in segs)}
            assert attached == {groups[gid]}
        # Catch different-net wire endpoints touching, including contacts away from pins.
        items = list(lines.items())
        for i, (g1, ss1) in enumerate(items):
            for g2, ss2 in items[i + 1:]:
                if groups[g1] == groups[g2]:
                    continue
                for s1 in ss1:
                    for s2 in ss2:
                        assert not any(preview.point_on(p, s2) for p in [(s1['startX'], s1['startY']), (s1['endX'], s1['endY'])])
                        assert not any(preview.point_on(p, s1) for p in [(s2['startX'], s2['startY']), (s2['endX'], s2['endY'])])
    expected = {'CN1', 'U1', 'U2', 'U3', 'C1', 'C2', 'J2', 'J3', 'J4', 'R_OE', 'R_SPD', 'R_OUT09', 'R_OUT12'}
    expected |= {f'R_{kind}{i:02}' for i in range(1, 13) for kind in ['IPD', 'OPD']}
    assert set(physical) == expected and len(physical) == 37
    resistor_values = Counter(inst['attrs']['Name']['value'] for ref, inst in physical.items() if ref.startswith('R_'))
    assert resistor_values == {'47k': 12, '10k': 14, '33R': 2}, resistor_values
    ground = {'CN1.16', 'U2.10', 'U2.21', 'U3.10', 'U3.21', 'U3.6', 'U3.7', 'U3.8', 'U3.9', 'C1.2', 'C2.2', 'J2.2', 'J3.2', 'J4.2', 'R_SPD.2', 'U1.22'}
    ground |= {f'U1.{n}' for n in range(10, 16)}
    ground |= {f'R_{kind}{i:02}.2' for i in range(1, 13) for kind in ['IPD', 'OPD']}
    assert membership['GND'] == ground
    for i, (cn, buf, ain, yout, db, sig) in enumerate(CHANNELS):
        n = f'{i + 1:02}'
        assert membership[sig + '_3V3'] == {f'CN1.{cn}', f'{buf}.{ain}', f'R_IPD{n}.1'}
        out = {f'U1.{db}', f'R_OPD{n}.1'}
        if sig in SERIES:
            assert membership[sig + '_BUF'] == {f'{buf}.{yout}', f'R_OUT{n}.1'}
            out.add(f'R_OUT{n}.2')
        else:
            out.add(f'{buf}.{yout}')
            assert sig + '_BUF' not in membership
        assert membership[sig + '_5V'] == out
        assert sig + '_A' not in membership
    assert membership['5V_BOARD'] == {'J2.1', 'U2.20', 'U3.20', 'C1.1', 'C2.1', 'R_OE.1'}
    assert membership['OE_N'] == {'U2.1', 'U2.19', 'U3.1', 'U3.19', 'J3.1', 'R_OE.2'}
    assert membership['STOP_LASER'] == {'J4.1', 'U1.23', 'R_SPD.1'}
    assert membership['CHASSIS'] == {'U1.26', 'U1.27'}
    for ref, nums in [('CN1', [9, 13, 15]), ('U3', [11, 12, 13, 14]), ('U1', [17, 24, 25])]:
        assert not any(f'{ref}.{n}' in pins for n in nums for pins in membership.values())
    assert all(len(nets) >= 1 for nets in membership.values())
    images = [str(preview.render(d, index, n)) for n, d in enumerate(pages, 1)]
    qa = {'physical_components': len(physical), 'resistor_count': sum(resistor_values.values()), 'resistor_values': dict(resistor_values), 'pages': len(pages), 'wire_groups': wire_count, 'global_net_flags': flag_count, 'pin_and_network_check': 'passed', 'preserved_files_unchanged': True, 'nets': {n: sorted(p) for n, p in membership.items()}, 'preview_images': images, 'native_erc_run': False, 'hardware_tested': False}
    (WORK / 'connectivity_verification.json').write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: qa[k] for k in qa if k != 'nets'}, ensure_ascii=False))


def finalize():
    configure()
    preserved()
    qa = json.loads((WORK / 'connectivity_verification.json').read_text(encoding='utf-8'))
    design = json.loads((WORK / 'design_manifest.json').read_text(encoding='utf-8'))
    assert qa['pin_and_network_check'] == 'passed' and design['format_validation']['valid']
    with zipfile.ZipFile(OUTPUT) as z:
        contents = {i.filename: (copy.copy(i), z.read(i.filename)) for i in z.infolist()}
    project = json.loads(contents['project2.json'][1])
    entry = next(n for n in contents if n.endswith('.epru'))
    assert entry == project['title'] + '.epru'
    docs = parse(contents[entry][1].decode('utf-8'))
    pages = [d for d in docs if d['meta']['docType'] == 'SCH_PAGE']
    replacements = {}
    for n, d in enumerate(pages):
        with Image.open(qa['preview_images'][n]) as original:
            image = original.copy()
        image.thumbnail((1400, 1000))
        buf = io.BytesIO()
        image.save(buf, format='WEBP', quality=85)
        replacements['IMAGE/' + d['meta']['uuid'] + '.webp'] = buf.getvalue()
    staging = WORK / 'reviewed.epro2'
    with zipfile.ZipFile(staging, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for name, (info, data) in contents.items():
            z.writestr(info, replacements.pop(name, data))
        for name, data in replacements.items():
            z.writestr(name, data)
    assert OUTPUT.resolve().is_relative_to(eda.ROOT.resolve())
    os.replace(staging, OUTPUT)
    with zipfile.ZipFile(OUTPUT) as z:
        assert z.testzip() is None
    preserved()
    archive = Path(__file__).with_name('vendor') / 'easyeda-format-skill-main/format/SCH_PAGE_lean28_20261116.txt'
    archive.write_bytes(b''.join((eda.js(h) + '||' + eda.js(v) + '|\n').encode('utf-8') for d in pages for h, v in d['records']))
    qa['visual_review'] = [{'page': i + 1, 'path': p, 'sha256': eda.hashfile(Path(p)), 'status': 'opened and reviewed'} for i, p in enumerate(qa['preview_images'])]
    qa['archive_entry_matches_project_title'] = True
    for data in [qa, design]:
        data['output_sha256'] = eda.hashfile(OUTPUT)
    (WORK / 'connectivity_verification.json').write_text(json.dumps(qa, ensure_ascii=False, indent=2), encoding='utf-8')
    (WORK / 'design_manifest.json').write_text(json.dumps(design, ensure_ascii=False, indent=2), encoding='utf-8')
    notes = '''激光接口板：28 颗电阻精简打样方案  2026-11-16

对应工程：DB25母转单片机_节省电阻28颗版.epro2
原始工程与 DB25母转单片机_已接线.epro2 均保留，云端未修改。在嘉立创 EDA 专业版作为新工程导入。
继续使用 CN1、U2/U3（74AHCT541ABQX）与 U1（DB25 母口）；没有换成此前讨论的 74LVC8T245 模块。

一、推荐电阻配置（共 28 颗）
1. R_IPD01~12：47kΩ，12 颗。分别从十二路芯片 A 输入接 GND，放在接口板一侧。
2. R_OPD01~12：10kΩ，12 颗。分别从十二路 DB25 信号接 GND；MO/PA 默认拉低作用尤其重要。
3. R_OUT09、R_OUT12：33Ω，各 1 颗，分别串在 LOCK、PRR 输出；PCB 时靠近 U3 输出脚。
4. R_OE：10kΩ，1 颗。5V_BOARD -> OE_N，上拉两片芯片的四个 OE 脚。
5. R_SPD：10kΩ，1 颗。DB25-23 / STOP_LASER -> GND，保留 STOP 默认拉低措施。
合计：12 + 12 + 2 + 1 + 1 = 28 颗。相比原 52 颗减少 24 颗（46.2%）。
采购按阻值合并：47kΩ x12；10kΩ x14；33Ω x2。全部为打样初值，不代表激光器带载验证通过。

二、具体删改
删除 R_IN01~12（100Ω），将 CN1 信号直接连接对应 A 输入，输入侧只保留 47k 下拉。
删除 R_OUT01~08、R_OUT10、R_OUT11（33Ω），将对应 Y 输出直接连接 DB25，并保留输出下拉。
保留 R_OUT09（LOCK）与 R_OUT12（PRR），其输出下拉位于 33Ω 之后、DB25 一侧。
删除 R_STOP（33Ω），J4-1 直接连接 DB25-23；J4 只接受受控的 0/5V 信号，不能接 24V。
删除 R_P22（0Ω），将 DB25-22 直接接 GND，保持本版不控制红光和外部脉宽的约定。
串联电阻已在本工程改成导线直连，并非留空焊盘；不会因不装而将信号断开。

三、连接和供电约束
MCU/CN1 -> 对应 A 输入：_3V3 网络；47k 下拉连接该网络。
普通 Y 输出 -> DB25：_5V 网络直接相连；10k 下拉连接该网络。
LOCK/PRR：Y 输出 -> _BUF -> 33Ω -> _5V -> DB25；10k 下拉位于 _5V。
J2-1 = 外部稳压保护后的 5V，J2-2 = GND。MCU、接口板和激光器控制地共地。
J3-1 = OE_N，J3-2 = GND。5V 稳定且许可未连接时，上拉使输出禁用；外部拉低才允许传输。
OE_N 有 5V 上拉，不直接连接不耐 5V 的 MCU 引脚；外部回路可用合适的开漏驱动或干接点。
本版没有新增欠压监测、EN 锁存或 MCU 心跳关断，不能保证整个电源爬升过程，也不能处理 MCU 持续输出高电平。
J4-1 = STOP_LASER，J4-2 = GND。低有效；须启用 JPT Pin23Stop 并验证内部偏置与外部回路。
U3 未用输入 A4~A7 接 GND；未用输出 Y4~Y7 不接。
CN1-9/13/15 不接；DB25-17/24/25 不接；DB25-16/21 是激光器输出状态信号，没有连接至 MCU。
DB25 壳体脚 26/27 独立接 CHASSIS，不在图中与 GND 短接。
C1/C2 各 100nF 去耦保留，分别靠近 U2/U3 供电脚。精简电阻不等于省略去耦。

四、适用范围与验证
该版本用于 MCU 到接口板短连接、DB25 短连接的首板试验，不给出未经测量的最大线长保证。
没有串阻的十路输出仍可能因实际电缆出现振铃；LOCK/PRR 保留 33Ω 也不能替代波形测量。
需要在实际 DB25 负载下验证高电平 4.6~5.4V、低电平低于 0.5V；5V 电源并不自动保证输出满足阈值。
10k 输出下拉会产生约 0.5mA/高电平通道的负载；默认拉低效果还取决于激光器内部上拉和泄漏，阻值须据实调整。
重点检查 MCU 复位、排线断开、OE 禁用以及电源不同上电顺序时，MO/PA 是否保持低电平。
许可恢复应先清除出光和预备请求、使 MO/PA 为低，再允许输出并发送有效功率与新 LOCK，按 MO 预备时序再允许 PA。
上述序列是联调要求；此原理图没有自动实现该状态机，也未完成实物或光学验证。

五、工程交付状态
3 页：P1 连接、P2 十二路精简外围、P3 供电与许可/STOP。
37 个物理器件，其中 28 个为电阻，2 个为去耦电容。
官方格式校验和独立逐针网络检查已执行；三页源文件解析预览已检查，预览不是 EDA 编辑器截图。
尚未在原生编辑器导入运行 ERC，尚未布局布线。通用 0603 与 1x2 P2.54 排针封装仍需按最终采购复核。
本版用于原理图评审和打样，不是已验收可直接投产的完整安全接口。

如主要目的是减少焊接器件，可在后续 PCB 定型时将下拉合并为独立电阻阵列；每个信号仍需各自的电阻支路，不可把信号互相短接。

参考：
https://assets.nexperia.com/documents/data-sheet/74AHCT541A.pdf
https://chpukomplekt.ru/f/jpt_ydflp-e-2030-m7-s-r_user_manual_v14.pdf
https://github.com/easyeda/easyeda-format-skill
'''
    notepath = BASE / (TITLE + '_方案说明.txt')
    notepath.write_text(notes, encoding='utf-8')
    print(json.dumps({'project': str(OUTPUT), 'bytes': OUTPUT.stat().st_size, 'resistors': 28, 'notes': str(notepath), 'sha256': eda.hashfile(OUTPUT), 'preserved_files_unchanged': True, 'native_erc_run': False, 'hardware_tested': False}, ensure_ascii=False))


if __name__ == '__main__':
    {'build': build, 'verify': verify, 'finalize': finalize}[sys.argv[1]]()
