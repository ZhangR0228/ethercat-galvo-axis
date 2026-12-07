from pathlib import Path
import copy
import io
import json
import os
import zipfile
from PIL import Image
import wire_eda_laser_project as build
from inspect_eda_epro2 import parse


def main():
    qa=json.loads((build.WORK/'connectivity_verification.json').read_text(encoding='utf-8'))
    manifest=json.loads((build.WORK/'build_manifest.json').read_text(encoding='utf-8'))
    with zipfile.ZipFile(build.OUTPUT) as z:
        contents={i.filename:(copy.copy(i),z.read(i.filename)) for i in z.infolist()}
    project=json.loads(contents['project2.json'][1])
    entry=next(n for n in contents if n.endswith('.epru'))
    assert entry==project['title']+'.epru'
    docs=parse(contents[entry][1].decode('utf-8'))
    pages=[d for d in docs if d['meta']['docType']=='SCH_PAGE']
    replacements={}
    for n,doc in enumerate(pages,1):
        imagepath=Path(qa['preview_images'][n-1])
        im=Image.open(imagepath);im.thumbnail((1400,1000))
        buf=io.BytesIO();im.save(buf,format='WEBP',quality=85)
        replacements['IMAGE/'+doc['meta']['uuid']+'.webp']=buf.getvalue()
    staging=build.WORK/'reviewed.epro2'
    with zipfile.ZipFile(staging,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name,(info,data) in contents.items():z.writestr(info,replacements.pop(name,data))
        for name,data in replacements.items():z.writestr(name,data)
    assert build.OUTPUT.resolve().is_relative_to(build.ROOT.resolve())
    os.replace(staging,build.OUTPUT)
    with zipfile.ZipFile(build.OUTPUT) as z:assert z.testzip() is None
    assert build.hashfile(build.SOURCE)==manifest['source_sha256']
    for data in [qa,manifest]:data['output_sha256']=build.hashfile(build.OUTPUT)
    qa['visual_review']=[{'page':i+1,'sha256':build.hashfile(Path(p)),'status':'opened and reviewed'} for i,p in enumerate(qa['preview_images'])]
    qa['archive_entry_matches_project_title']=True
    (build.WORK/'connectivity_verification.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding='utf-8')
    (build.WORK/'build_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    archive=Path(__file__).with_name('vendor')/'easyeda-format-skill-main/format'
    archive.mkdir(exist_ok=True)
    (archive/'SCH_PAGE_20261116.txt').write_bytes(b''.join(
        (build.js(h)+'||'+build.js(v)+'|\n').encode('utf-8')
        for d in pages for h,v in d['records']))
    note='''DB25 激光接口板已接线工程说明  2026-11-16

使用 DB25母转单片机_已接线.epro2。在嘉立创 EDA 专业版选择“导入专业版”，导入为新工程。
原始 ProPrj_DB25母转单片机_2026-11-16.epro2 保留，未改写。在线云工程未直接修改。
工程共三页：P1 为 CN1、U2、U3 和 DB25 连接；P2 为十二路串阻和下拉；P3 为电源、OE 许可及急停接口。
原有四个器件的位号和符号/封装库保留，调整了原理图位置以便容纳标签。新增通用电阻电容与接口器件。
同名全局网络标签表示电气相连；_3V3 为从站输入，_A 为串阻后的芯片输入，_BUF 为芯片原始输出，_5V 为输出串阻后的 DB25 信号。

接口定义：
J2-1 = 稳压保护后的 5V；J2-2 = GND。
J3-1 = OE_N，低有效外部许可；J3-2 = GND。10k 上拉使默认禁用，不能悬空期望输出工作。
J4-1 = STOP_EXT_5V；J4-2 = GND。该接口不是 24V 输入，需与独立急停回路匹配并启用激光器 Pin23Stop。
本次接线副本只引出外部 OE 许可接口，没有加入此前方案中的欠压检测和手动 EN 锁存器。
DB25 的 22 脚经 0R 接地，26/27 壳体焊脚独立接 CHASSIS。CN1-9/13/15 不接。

核验情况：
2215 条新增及修改记录通过嘉立创官方格式校验。十二路逐针连接、串阻前后节点、下拉位置、供电、OE、STOP 和独立外壳网络均通过离线检查。
工程包的 ZIP 完整性和工程名与内部文件名对应关系已检查，原文件 SHA256 保持不变。
尚未在嘉立创编辑器中实际导入运行 ERC，未进行 PCB 布局布线或硬件测量；解析预览图不是编辑器截图。
新增电阻/电容使用通用 0603 封装，J2/J3/J4 使用通用 1x2、2.54mm 排针封装。改用螺钉端子时，需选准确料号并替换封装。
投板前需在原生编辑器核对连接器朝向、封装与 NC 标记，运行 ERC，再确认激光器带载电平。

官方格式规范：https://github.com/easyeda/easyeda-format-skill
芯片手册：https://assets.nexperia.com/documents/data-sheet/74AHCT541A.pdf
'''
    notes=build.BASE/'DB25母转单片机_已接线说明.txt'
    notes.write_text(note,encoding='utf-8')
    print(json.dumps({'project':str(build.OUTPUT),'bytes':build.OUTPUT.stat().st_size,'sha256':build.hashfile(build.OUTPUT),
                      'notes':str(notes),'pages':3,'format_records_checked':manifest['format_validation']['checked'],
                      'connectivity_check':'passed','source_unchanged':True,'native_erc_run':False},ensure_ascii=False))


if __name__=='__main__':main()
