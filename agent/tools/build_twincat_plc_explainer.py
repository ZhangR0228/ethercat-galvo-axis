"""Build the illustrated TwinCAT explanation from saved engineering evidence.

Run with the selected Codex runtime Python. This builder never connects to a PLC.
"""
from pathlib import Path
from datetime import datetime, timezone, timedelta
import json
import hashlib
import math
import sys
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ROOT = Path(__file__).resolve().parents[2]
BRIDGE = ROOT/'主站'/'TwinCAT轨迹播放器'
WORK = ROOT/'agent'/'build'/'twincat_plc_explainer_20261114'
ASSETS = WORK/'assets'
OUT = ROOT/'主站'/'TwinCAT原理说明'/'output'
DOCX = OUT/'docx'/'TwinCAT软件PLC原理说明.docx'
PDF = OUT/'pdf'/'TwinCAT软件PLC原理说明.pdf'
FONT = Path('C:/Windows/Fonts/msyh.ttc')
FONT_BOLD = Path('C:/Windows/Fonts/msyhbd.ttc')
INK = '#18232D'
GRAY = '#5C6872'
LINE = '#6A7C88'
BLUE = '#EDF4F8'
GREEN = '#EAF3ED'
ORANGE = '#FFF2DE'


def ft(size=36, bold=False):
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT), size)


class Figure:
    def __init__(self, height):
        self.im = Image.new('RGB',(1800,height),'white')
        self.d = ImageDraw.Draw(self.im)

    def lines(self, text, width, font):
        result=[]
        for line in text.split('\n'):
            current=''
            for char in line:
                if current and self.d.textbbox((0,0),current+char,font=font)[2] > width:
                    result.append(current); current=char
                else:
                    current+=char
            result.append(current)
        return result

    def text(self, xy, text, size=36, fill=INK, anchor='mm', bold=False):
        self.d.text(xy,text,font=ft(size,bold),fill=fill,anchor=anchor)

    def box(self, rect, text, fill=BLUE, size=36):
        x,y,w,h=rect
        self.d.rounded_rectangle((x,y,x+w,y+h),radius=18,fill=fill,outline='#A5B3BE',width=2)
        lines=self.lines(text,w-40,ft(size))
        pitch=round(size*1.52)
        assert len(lines)*pitch <= h-12, (text,rect,lines)
        for i,line in enumerate(lines):
            self.text((x+w/2,y+h/2+(i-(len(lines)-1)/2)*pitch),line,size)

    def arrow(self, points, fill=LINE, width=5):
        self.d.line(points,fill=fill,width=width,joint='curve')
        x,y=points[-1]; px,py=points[-2]
        angle=math.atan2(y-py,x-px)
        length=18
        sides=[(x,y),(x-length*math.cos(angle-.45),y-length*math.sin(angle-.45)),
               (x-length*math.cos(angle+.45),y-length*math.sin(angle+.45))]
        self.d.polygon(sides,fill=fill)

    def save(self,name):
        path=ASSETS/(name+'.png'); self.im.save(path,dpi=(260,260)); return path


def make_figures():
    result={}
    f=Figure(1070)
    f.d.rounded_rectangle((25,20,1775,735),radius=22,outline=LINE,width=3)
    f.text((900,65),'同一台电脑中的工程环境和实时运行环境',42,bold=True)
    f.box((70,125,740,210),'Windows 应用和 XAE 工程环境\n轨迹规划  编辑编译  人机界面',BLUE,38)
    f.box((990,125,740,210),'XAR 实时运行环境\nPLC 逻辑  NC 运动  EtherCAT 主站',GREEN,38)
    f.arrow([(810,225),(990,225)]); f.text((900,175),'ADS',32)
    f.arrow([(440,335),(440,440)]); f.arrow([(1360,335),(1360,440)])
    f.box((70,440,1660,210),'电脑硬件提供运算和通信资源\nCPU 执行实时任务  内存保存程序状态和过程映像\n适配网卡与实时驱动承担 EtherCAT 通信',BLUE,38)
    f.arrow([(900,650),(900,825)])
    f.text((1120,780),'EtherCAT 过程数据',34)
    for x,txt in [(55,'长轴驱动器\n执行电机闭环'),(650,'振镜从站板\n输出振镜接口信号'),(1245,'激光从站板\n输出激光控制信号')]:
        f.box((x,880,500,155),txt,GREEN,36)
        f.arrow([(900,825),(x+250,825),(x+250,880)])
    result['architecture']=f.save('01_architecture')

    f=Figure(870)
    f.text((900,45),'固定周期调度与各任务的处理职责',42,bold=True)
    starts=[260,755,1250]
    for i,x in enumerate(starts+[1745]):
        f.d.line((x,140,x,750),fill='#CBD4DC',width=2)
        f.text((x,110),f'{i} ms',34)
    f.text((25,300),'PLC',35,anchor='lm',bold=True)
    f.text((25,500),'NC SAF',35,anchor='lm',bold=True)
    f.text((25,675),'EtherCAT',32,anchor='lm',bold=True)
    for k,x in enumerate(starts):
        f.box((x+10,230,95,135),'读\n入',BLUE,30)
        f.box((x+112,230,255,135),f'状态机与点\nk + {k}',GREEN,33)
        f.box((x+374,230,95,135),'写\n出',BLUE,30)
        f.box((x+10,440,460,120),'NC 处理外部给定',BLUE,34)
        f.box((x+10,610,460,120),'过程映像按相位交换',ORANGE,33)
    f.text((900,815),'示意图  色块宽度不代表本机实测耗时  NC 与 I/O 相位须单独配置验证',29,fill=GRAY)
    result['cycle']=f.save('02_cycle')

    f=Figure(1050)
    labels=[('安装与选择目标','安装工程环境和适用的运行时  确定本机或远程控制器'),
            ('工程配置与编程','配置实时任务 NC 和 I/O  编写 ST 控制程序'),
            ('Build 编译','生成 PLC 应用和符号  此时可验证语法及接口'),
            ('Activate Configuration','将系统配置交给目标  系统是否进 RUN 需在线确认'),
            ('PLC Login 与 Download','连接对应 PLC Runtime  下载当前应用'),
            ('PLC Start 与周期执行','用户程序由任务周期调用  设备还需各自就绪和允许')]
    for i,(a,b) in enumerate(labels):
        y=20+i*170
        f.box((90,y,1620,135),f'{i+1}  {a}\n{b}',GREEN if i==5 else BLUE,36)
        if i<5: f.arrow([(900,y+135),(900,y+170)])
    result['lifecycle']=f.save('03_lifecycle')

    f=Figure(760)
    f.box((45,260,490,210),'IFOV_Controller\n正式 TwinCAT 工程',BLUE,39)
    rows=[('SYSTEM','任务周期 优先级 CPU 与实时设置'),('MOTION','NC_IFOV SAF / Axis_X 长轴配置'),
          ('PLC','MAIN → MAIN_IFOV 与七个功能块'),('I/O','网卡 从站和 PDO 映射  当前待绑定')]
    for i,(a,b) in enumerate(rows):
        y=20+i*185
        f.box((685,y,1065,150),a+'\n'+b,GREEN if a=='PLC' else BLUE,36)
        f.arrow([(535,365),(605,365),(605,y+75),(685,y+75)])
    result['tree']=f.save('04_project_tree')

    f=Figure(1030)
    texts=['CSV 周期点\n轴 p v a\n振镜 X Y 出光位','转换为 .ifov\n索引和周期校验\n32 字节头 48 字节点',
           '预装载和预检\n内存 aPoints\n行程及标定检查','人工开始\n首点预定位\n轴和激光准备']
    for x,txt in zip([30,480,930,1380],texts):
        f.box((x,30,390,240),txt,BLUE,32)
        if x<1380: f.arrow([(x+390,150),(x+450,150)])
    f.arrow([(1575,270),(1575,355),(900,355),(900,420)])
    f.box((340,420,1120,180),'1 ms 播放器发布索引 k\n读取 aPoints[k] 形成同一个 stCommand',GREEN,40)
    for x,txt in [(35,'长轴指令\nNC 外部位置 速度 加速度'),(640,'振镜指令\n局部 X Y 换算为码值'),(1245,'激光指令\n计划出光位结合实际允许')]:
        f.arrow([(900,600),(900,680),(x+260,680),(x+260,740)])
        f.box((x,740,520,185),txt,BLUE,34)
    f.text((900,990),'三路指令共用索引 k  设备实际执行的时间差仍需测量',34,fill=GRAY)
    result['dataflow']=f.save('05_dataflow')

    f=Figure(970)
    f.text((400,55),'PLC 或 NC 侧的软件变量',38,bold=True)
    f.text((1390,55),'轴接口或从站过程数据',38,bold=True)
    rows=[('GVL_IFOV.Axis','NC Axis_X 再连接驱动器',False),
          ('qGalvoX / qGalvoY','振镜从站 RxPDO',False),
          ('qLaserDuty / qLaserFlags','激光从站 RxPDO',False),
          ('iLaserStatus / iLaserAck','激光从站 TxPDO',True)]
    for i,(a,b,back) in enumerate(rows):
        y=135+i*200
        f.box((35,y,740,150),a,BLUE,35)
        f.box((1015,y,740,150),b,GREEN,35)
        f.arrow([(1015,y+75),(775,y+75)] if back else [(775,y+75),(1015,y+75)])
    result['mapping']=f.save('06_mapping')

    f=Figure(390)
    for i,(a,b) in enumerate([('工程编译','已确认'),('运行时可连接','未取得在线证据'),('PLC 程序运行','尚未确认'),('从站 OP 与 PDO','尚未实机验证'),('设备联动','尚未实机验证')]):
        x=25+i*355
        f.box((x,75,330,230),a+'\n'+b,GREEN if i==0 else ORANGE,33)
        if i<4: f.arrow([(x+330,190),(x+355,190)])
    result['evidence']=f.save('07_evidence')
    return result


def set_font(run, size=11, bold=False, color='000000', name='宋体'):
    run.font.name=name; run.font.size=Pt(size); run.bold=bold
    run.font.color.rgb=RGBColor.from_string(color)
    props=run._element.get_or_add_rPr()
    fonts=props.find(qn('w:rFonts'))
    if fonts is None:
        fonts=OxmlElement('w:rFonts'); props.append(fonts)
    for key in ('ascii','hAnsi','eastAsia','cs'): fonts.set(qn('w:'+key),name)


def para(doc,text='',size=11,bold=False,after=7):
    p=doc.add_paragraph(); p.paragraph_format.space_after=Pt(after)
    p.paragraph_format.line_spacing=1.28
    set_font(p.add_run(text),size,bold)
    return p


def heading(doc,text):
    p=doc.add_paragraph(style='Heading 1'); p.paragraph_format.space_after=Pt(9)
    p.paragraph_format.space_before=Pt(0)
    set_font(p.add_run(text),18,True,name='微软雅黑')
    return p


def picture(doc,path,caption,width=7.05):
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after=Pt(2); p.paragraph_format.keep_with_next=True
    run=p.add_run(); run.add_picture(str(path),width=Inches(width))
    run._r.xpath('.//wp:docPr')[0].set('descr',caption)
    p=doc.add_paragraph(); p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after=Pt(8); p.paragraph_format.line_spacing=1.1
    set_font(p.add_run(caption),9,color='555555')


def table(doc,headers,rows,widths):
    t=doc.add_table(rows=1,cols=len(headers)); t.alignment=WD_TABLE_ALIGNMENT.CENTER; t.autofit=False
    for i,w in enumerate(widths): t.columns[i].width=Inches(w)
    for i,h in enumerate(headers): t.rows[0].cells[i].text=h
    for row in rows:
        cells=t.add_row().cells
        for i,v in enumerate(row): cells[i].text=str(v)
    tblPr=t._tbl.tblPr
    borders=OxmlElement('w:tblBorders')
    for edge in ('top','left','bottom','right','insideH','insideV'):
        node=OxmlElement('w:'+edge); node.set(qn('w:val'),'single');node.set(qn('w:sz'),'5');node.set(qn('w:color'),'D9D9D9');borders.append(node)
    tblPr.append(borders)
    for ri,row in enumerate(t.rows):
        trPr=row._tr.get_or_add_trPr()
        no_split=OxmlElement('w:cantSplit');trPr.append(no_split)
        if ri==0: trPr.append(OxmlElement('w:tblHeader'))
        for ci,cell in enumerate(row.cells):
            cell.width=Inches(widths[ci]); cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            tcPr=cell._tc.get_or_add_tcPr()
            margins=OxmlElement('w:tcMar')
            for edge in ('top','left','bottom','right'):
                x=OxmlElement('w:'+edge);x.set(qn('w:w'),'85');x.set(qn('w:type'),'dxa');margins.append(x)
            tcPr.append(margins)
            if ri==0:
                shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'EAF0F5');tcPr.append(shade)
            for p in cell.paragraphs:
                p.paragraph_format.space_after=Pt(0);p.paragraph_format.line_spacing=1.16
                if ci==0 and len(p.text)<18: p.alignment=WD_ALIGN_PARAGRAPH.CENTER
                for run in p.runs:set_font(run,9.5,ri==0)
    para(doc,'',after=1,size=3)
    return t


def page(doc,title):
    p=heading(doc,title)
    p.paragraph_format.page_break_before=True


def source_link(doc,label,url):
    p=doc.add_paragraph();p.paragraph_format.space_after=Pt(8);p.paragraph_format.line_spacing=1.08
    set_font(p.add_run(label+'\n'),10,True)
    set_font(p.add_run(url),8.5,color='344C62',name='Calibri')


def main():
    ASSETS.mkdir(parents=True,exist_ok=True); DOCX.parent.mkdir(parents=True,exist_ok=True);PDF.parent.mkdir(parents=True,exist_ok=True)
    for name in ('official_task.png','official_attach.png'):
        assert (ASSETS/name).exists(),f'Download the original official interface image: {name}'
    figures=make_figures()
    build=json.loads((BRIDGE/'native_validation'/'build_result.json').read_text(encoding='utf-8-sig'))
    native=json.loads((BRIDGE/'native_validation'/'native_manifest.json').read_text(encoding='utf-8'))
    checks=json.loads((BRIDGE/'离线验证.json').read_text(encoding='utf-8'))
    sample=json.loads((BRIDGE/'examples'/'sample.json').read_text(encoding='utf-8'))
    sys.path.insert(0,str(BRIDGE/'tools'))
    from build_imports import native_evidence_status
    evidence=native_evidence_status()
    assert build['LastBuildInfo']==0 and checks['successful'] and checks['passed']==24 and evidence['verified']
    project=ET.parse(BRIDGE/'工程'/'IFOV_Controller'/'IFOV_Controller.tsproj')
    assert not project.findall('.//Io/Device')
    metadata=dict(date='2026-11-14',twincat_version=native['twincat_version'],build=build,
                  native_evidence=evidence,offline_tests=checks['passed'],points=sample['points'],laser_points=sample['laser_request_points'],
                  ads_observation=dict(system_port=10000,plc_port=851,result='timeout',error_code=1861,state_confirmed=False),
                  screenshots='Official Beckhoff examples, explicitly captioned. No local TwinCAT screenshot was obtained.',
                  renderer='Microsoft Word native PDF export; packaged render_docx rasterizer with a Windows conversion adapter')
    (WORK/'document_evidence.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    d=Document();s=d.sections[0]
    s.page_width=Inches(8.5);s.page_height=Inches(11)
    s.top_margin=Inches(.68);s.bottom_margin=Inches(.62);s.left_margin=s.right_margin=Inches(.7)
    s.footer_distance=Inches(.28)
    for style in d.styles:
        if style.type==1:
            style.font.name='宋体';style.font.size=Pt(11);style.font.color.rgb=RGBColor(0,0,0)
            if style.element.rPr is not None:
                for color in style.element.rPr.findall(qn('w:color')):
                    for attr in ('themeColor','themeTint','themeShade'):
                        color.attrib.pop(qn('w:'+attr),None)
            for ppr in style.element.findall(qn('w:pPr')):
                for border in list(ppr.findall(qn('w:pBdr'))):ppr.remove(border)
    normal=d.styles['Normal'];normal.paragraph_format.space_after=Pt(7);normal.paragraph_format.line_spacing=1.28
    normal.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'宋体')
    foot=s.footer.paragraphs[0];foot.alignment=WD_ALIGN_PARAGRAPH.CENTER
    set_font(foot.add_run('第 '),9)
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');foot._p.append(field)
    set_font(foot.add_run(' 页'),9)
    d.core_properties.title='TwinCAT软件PLC原理说明';d.core_properties.author='Codex';d.core_properties.subject='IFOV 工程中的 PC 实时控制原理'

    p=d.add_paragraph(style='Title');p.paragraph_format.space_after=Pt(9)
    border_override=OxmlElement('w:pBdr')
    for edge in ('top','bottom','left','right','between','bar'):
        edge_element=OxmlElement('w:'+edge);edge_element.set(qn('w:val'),'nil');border_override.append(edge_element)
    p._p.get_or_add_pPr().append(border_override)
    set_font(p.add_run('TwinCAT 将电脑用作 PLC 的原理说明'),25,True,name='微软雅黑')
    para(d,'以 IFOV 长轴 振镜 激光联动工程为例',12,after=10)
    para(d,'2026年11月14日  本机工程版本 TwinCAT 3.1.4024.79',9.5,after=12)
    para(d,'电脑承担 PLC 功能，依靠的是运行在电脑上的实时控制系统：CPU 执行控制程序，内存保存状态，实时调度器按周期调用任务，现场总线把输出和反馈与设备交换。Windows 仍可同时承担编辑、显示和文件处理。')
    para(d,'TwinCAT 将这些职责分成工程环境 XAE 和运行环境 XAR。前者负责配置与编译，后者负责周期执行。两者可以位于同一台电脑，也可以分别位于工程电脑和现场控制器。[1][2]')
    picture(d,figures['architecture'],'图 1  电脑内部的工程环境 实时运行环境与外部设备关系示意',6.9)
    table(d,['PLC 的组成','在 PC 和 TwinCAT 中的对应部分'],[
        ('处理器和程序存储','PC 的 CPU 内存及目标机上的 PLC 应用'),
        ('扫描周期和状态','XAR 实时任务及程序中的持久状态'),
        ('输入和输出接口','过程映像 实时网卡 EtherCAT 从站和驱动器')],[1.5,5.55])

    page(d,'1 实时调度怎样形成 PLC 扫描周期')
    para(d,'在 Windows 实时运行方式下，TwinCAT 的实时驱动在内核中工作，以中断节拍触发调度。任务按周期和优先级获得 CPU 执行时间，切换任务时保存运行上下文；高优先级任务可抢占低优先级任务。实时通信还依靠专用网络驱动直接访问网口。[3][4]')
    picture(d,figures['cycle'],'图 2  1 ms 周期中的任务职责示意  不是本机实测耗时曲线',7.05)
    para(d,'典型处理关系是更新输入、执行用户程序、更新输出。若启用 I/O at task start，输出更新可能使用前一周期的计算结果。因此任务同为 1 ms，还需要核实先后顺序、数据交接和总线相位。[3][5][9]')
    table(d,['本工程任务','配置周期','优先级','主要职责'],[
        ('PlcTask','1 ms','3','调用 MAIN 再调用 MAIN_IFOV'),
        ('NC_IFOV SAF','1 ms','4','处理长轴周期给定和轴接口'),
        ('NC_IFOV SVB','10 ms','8','NC 后台处理')],[1.6,.8,.8,3.85])
    para(d,'表中数值来自正式工程配置。TwinCAT 的优先级数值越小，优先级越高。配置周期不代表程序执行正好耗时 1 ms；需要在线查看执行时间、抖动和超周期计数。[6]')
    para(d,'多核电脑可把部分核心与 Windows 共享，也可配置隔离核心。隔离核心用于减少操作系统切换带来的影响，具体是否采用以及采用哪个核心，需以目标系统配置为准。[3]')

    page(d,'2 从编辑工程到 PLC 实际运行')
    para(d,'打开 TwinCAT 编辑器，只表明工程工具可用。电脑作为控制器执行 PLC 程序，还需要目标端实时运行环境、有效配置、可运行的应用，以及相应授权和硬件条件。下面各步骤完成的事情不同。[1][2]')
    picture(d,figures['lifecycle'],'图 3  从工程准备到周期执行的功能链  各步骤须分别核验',6.8)
    table(d,['状态所在层','需要确认的内容'],[
        ('TwinCAT 系统','Config Run Stop 是运行系统的模式'),
        ('PLC 应用','应用是否已经下载 当前是否处于 Run'),
        ('现场设备','EtherCAT 从站是否 OP 轴是否就绪 允许链是否满足')],[1.4,5.65])
    para(d,'TwinCAT 系统处于 RUN，不自动证明当前 PLC 应用正在执行，也不证明现场设备已经具备运动或出光条件。系统模式可以从状态图标识别，PLC 和设备状态还需分别观察。[7]')

    page(d,'3 怎样阅读 TwinCAT 工程界面')
    para(d,'当前 IFOV 工程把实时设置、运动控制、PLC 程序和设备 I/O 分开组织。工程树用于定位配置对象；主程序和变量表用于描述控制逻辑及数据。')
    picture(d,figures['tree'],'图 4  根据本机正式工程整理的结构示意  非软件界面截图',6.75)
    picture(d,ASSETS/'official_task.png','图 5  Beckhoff 官方 Task 设置界面示例  非本机截图  来源 [5]',5.25)
    para(d,'图 5 中的 Cycle ticks 与基准时间共同确定任务周期；Priority 决定任务在调度中的优先级。自动优先级管理和超周期警告属于任务配置。图中示例数值不代表本工程采用的数值，本工程参数见前表。[5]')

    page(d,'4 IFOV 数据怎样成为周期控制指令')
    para(d,'本项目的上位机软件已经完成 SVG 几何处理、速度规划、采样和轨迹分解。主站侧把周期序列 CSV 转为 .ifov 文件，整份装入 PLC 缓冲区，预检合格并接受人工开始后，再按点索引播放。')
    picture(d,figures['dataflow'],'图 6  已实现的 IFOV 数据处理链  三路指令共用同一轨迹点',6.9)
    table(d,['模块','在本工程中的作用'],[
        ('FileLoader','异步读取 .ifov 校验格式 长度 CRC 与点数据'),
        ('Preflight','依据轴限制与振镜标定预检所有点'),
        ('Coordinator','组织预定位 准备 播放 收尾 停止和故障'),
        ('Player','每周期发布一个点索引 锁定正在播放的作业'),
        ('NcAdapter','长轴使能 首点预定位 外部给定和停止'),
        ('GalvoLink','检查振镜状态 ACK 与帧计数'),
        ('LaserStream','准备 MO 生成逐点请求并检查激光回执')],[1.4,5.65])
    para(d,'模块完整名称使用 FB_IFOV_ 前缀。振镜坐标换算及 PDO 输出赋值在 MAIN_IFOV 内完成。示例文件有 7155 点，其中 5143 点包含计划出光位；功率由 PLC 单独设置并在开始时锁存。',10)

    page(d,'5 Attach Variable 怎样连接软件与设备')
    para(d,'PLC 变量先存在于内存。建立变量链接后，TwinCAT 才知道哪个软件变量对应哪个轴接口或从站过程数据。Attach Variable 树形窗口就是选择链接对象的界面，标题中的名称表示当前待链接项。[8]')
    picture(d,ASSETS/'official_attach.png','图 7  Beckhoff 官方 Attach Variable 界面示例  非本机截图  来源 [8]',5.7)
    picture(d,figures['mapping'],'图 8  本工程所需链接关系示意  RxPDO 与 TxPDO 名称从从站方向命名',6.4)
    para(d,'q 变量是本工程给设备的输出，i 变量是设备返回的输入。建立映射需要同时核对含义、方向、类型和长度。轴通过 AXIS_REF 和 NC 配置连接，振镜与激光通过各自 PDO 连接；这些链接不会改变离线轨迹表的内容。',10)

    page(d,'6 当前电脑已经验证到哪一步')
    para(d,'本机当前具备已安装的 TwinCAT 工程环境，并已生成可打开的 IFOV 正式解决方案。以下结论来自工程文件、原生编译记录和本次只读查询，不把编辑器打开或 Build 成功等同于设备已经运行。')
    picture(d,figures['evidence'],'图 9  已取得的工程证据与仍需在线核验的层级',7.05)
    table(d,['项目','当前证据或结论'],[
        ('原生编译','TwinCAT 3.1.4024.79 Release x64 LastBuildInfo 为 0 错误列表为空'),
        ('数据与程序核对','13 个对象与 ST 源码一致 文件头 32 字节 每点 48 字节'),
        ('离线回归','24 项用例通过 含 7155 点完整顺序播放'),
        ('当前系统和 PLC 状态','本次 ADS 查询端口 10000 和 851 均返回 1861 超时 未取得在线状态'),
        ('实体设备配置','正式工程尚未配置物理 I/O Axis_X 的 PLC 轴引用仍待绑定'),
        ('实机执行','原生文件装载 实际 NC 运动 PDO 交换和出光同步尚未验证')],[1.55,5.5])
    para(d,'因此，可以确认工程的软件实现和编译结果。要确认这台电脑已经在承担实时 PLC 运行任务，还应取得本机 XAR 在线状态、PLC Run 状态、任务计数持续增加以及真实 I/O 反馈。ADS 超时本身不能确定原因，不能仅凭这次查询断言运行时不存在。')
    para(d,'本工程当前只建立一根 NC 长轴，加上 XY 振镜和激光。PLC 负责流程与联动；NC 负责轴运动接口；驱动器和从站固件承担各自底层执行。三路指令使用同一索引，不等于三个物理执行时刻已对齐。')
    para(d,'出光允许默认关闭。现有激光固件对重复序号仍刷新超时，独立心跳关断保护仍需落实；振镜原版突发 DMA 的实际输出周期也须测量。这些属于设备接入和实机验证条件。',10)

    page(d,'资料来源与工程依据')
    para(d,'官方资料用于说明 TwinCAT 的职责和接口；工程文件用于记录 IFOV 的具体实现。官方界面图片仅作示例，已在图下注明。核查日期为 2026年11月14日。',10)
    refs=[
      ('[1] Beckhoff Philosophy 工程环境与运行环境','https://infosys.beckhoff.com/content/1033/tc3_overview/4275768971.html'),
      ('[2] Beckhoff Routing XAE 与 XAR 的通信关系','https://infosys.beckhoff.com/content/1033/tc3_grundlagen/10696058891.html'),
      ('[3] Beckhoff Real Time 实时调度 过程映像与核心','https://infosys.beckhoff.com/content/1033/tc3_grundlagen/6828869003.html'),
      ('[4] Beckhoff Tasks 任务周期和上下文','https://infosys.beckhoff.com/content/1033/tc3_grundlagen/17677068555.html'),
      ('[5] Beckhoff Task tab 任务设置与图 5 来源','https://infosys.beckhoff.com/content/1033/tc3_system/5210416139.html'),
      ('[6] Beckhoff Priorities tab 优先级含义','https://infosys.beckhoff.com/content/1033/tc3_system/5206503819.html'),
      ('[7] Beckhoff Information bar 系统模式显示','https://infosys.beckhoff.com/content/1033/tc3_userinterface/2867291659.html'),
      ('[8] Beckhoff Linking of process data 变量链接与图 7 来源','https://infosys.beckhoff.com/content/1033/ps2001-4810-1001/12128008459.html'),
      ('[9] Beckhoff Sync tasks 任务与 EtherCAT 帧的同步关系','https://infosys.beckhoff.com/content/1033/tc3_io_intro/1842809099.html')]
    for label,url in refs: source_link(d,label,url)
    para(d,'本机工程依据',11,True,after=5)
    for text in [
      '主站/TwinCAT轨迹播放器/工程/IFOV_Controller.sln',
      'plc/POU/MAIN_IFOV.st 及 FB_IFOV_* 功能块',
      'tools/prepare_job.py 和 tools/job_format.py',
      'native_validation/build_result.json 和 native_manifest.json',
      '离线验证.json 和 examples/sample.json']:
        para(d,text,9.5,after=4)
    para(d,'除第一条外，上述相对路径均以 主站/TwinCAT轨迹播放器 为根目录。本文记录状态不构成激活配置 下载程序或启动设备的操作指令。',9.5)
    d.save(DOCX)
    print(json.dumps(dict(docx=str(DOCX),pdf=str(PDF),figures=len(figures)+2,source_objects=13,expected_pages=8,bytes=DOCX.stat().st_size),ensure_ascii=False))


if __name__=='__main__':main()
