from pathlib import Path
from urllib.parse import unquote
import json,re,os
ROOT=Path(r'E:\IFOV');A=ROOT/'agent'/'目录整理'
nav='''# IFOV 项目导航

目录以根目录的“文件目录大纲”为准。

- [单站主站程序](../主站/主站开源工具/单站主站/)
- [多从站主站和离线测试](../主站/主站开源工具/联合调试主站/commissioning-tests/README.md)
- [激光STM32工程](../从站/激光/STM32源代码/control-test/STM32F407%20Ethercat/README.md)
- [激光最新JP4固件](../从站/激光/固件/最新固件/JP4/README.md)
- [激光TwinCAT脚本](../从站/激光/twincat测试脚本/README.md)
- [振镜STM32工程与补偿协议](../从站/振镜/STM32源代码/F407ZET6+OLED/COMPENSATION_FIRMWARE.md)
- [轨迹分解算法](../上位机前处理/轨迹分解算法/README.md)
- [标准电气图](../多从站联合调试/实验硬件布置图/电气图/标准电气接线图/laser_galvo_electrical_schematics_R0.pdf)
- [硬件清单](../多从站联合调试/硬件清单/试验台BOM.md)
- [最新文档](../历史版本/文档最新稿/)
- [Git保存与恢复方法](Git版本管理.md)

用本目录的 [IFOV.code-workspace](IFOV.code-workspace) 打开整个项目。构建和渲染缓存写入agent/build与agent/tmp。
'''
(ROOT/'agent'/'项目导航.md').write_text(nav,encoding='utf-8')
plan=json.loads((A/'latest_only_plan.json').read_text(encoding='utf-8'))
changes={o['src']:o for o in plan['operations']};fixed=[]
for p in ROOT.rglob('*.md'):
    if '.git' in p.parts or 'SOEM-master' in p.parts or 'npcap-sdk-1.16' in p.parts:continue
    try:old=p.read_text(encoding='utf-8-sig')
    except UnicodeError:continue
    def sub(m):
        raw=m.group(1);val=raw.strip('<>');v,sep,frag=val.partition('#')
        if not v or re.match(r'^[a-z]+:',v,re.I):return m.group(0)
        q=(p.parent/unquote(v)).resolve()
        if not q.is_relative_to(ROOT):return m.group(0)
        rel=q.relative_to(ROOT).as_posix()
        if rel not in changes:return m.group(0)
        op=changes[rel];target=op['dst']
        if not target:
            if rel.startswith('从站/激光/固件/历史固件/'):target='从站/激光/固件/历史固件/README.md'
            elif rel.startswith('从站/振镜/固件/历史固件/'):target='从站/振镜/固件/历史固件/README.md'
            else:target='历史版本/README.md'
        out=os.path.relpath(ROOT/target,p.parent).replace('\\','/').replace(' ','%20')
        if sep and op['dst']:out+='#'+frag
        return ']('+out+')'
    new=re.sub(r'\]\((<[^>]+>|[^\)\n]+)\)',sub,old)
    if new!=old:p.write_text(new,encoding='utf-8');fixed.append(p.relative_to(ROOT).as_posix())
(A/'latest_link_fixes.json').write_text(json.dumps(fixed,ensure_ascii=False,indent=2),encoding='utf-8')
print('LINK_DOCUMENTS_UPDATED',len(fixed))
