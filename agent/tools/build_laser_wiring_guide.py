"""Create a JP4 to JPT DB25 wiring guide from verified firmware pin definitions.

This tool only reads source evidence and writes documents and original drawings.
It never opens ADS, a debugger, a serial port, or laser hardware.
"""
from pathlib import Path
import csv
import hashlib
import json
import math
import re
import shutil
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.shared import Inches, Pt, RGBColor

import build_galvo_calibration_guide as layout

ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'从站/激光'
FIRM=BASE/'STM32源代码/control-test/STM32F407 Ethercat'
RELEASE=BASE/'固件/最新固件/JP4'
WORK=ROOT/'agent/build/laser_wiring_guide_20261115'
ASSETS=WORK/'assets'
OUT=BASE/'电路图、资料/接线指南/output'
NAME='激光从站JP4与JPT_DB25接线指南'
DOCX=OUT/'docx'/(NAME+'.docx')
PDF=OUT/'pdf'/(NAME+'.pdf')
FONT=Path('C:/Windows/Fonts/msyh.ttc')
FONTB=Path('C:/Windows/Fonts/msyhbd.ttc')
INK='#172833';BLUE='#245F83';ORANGE='#9D620D';PURPLE='#6C4A90'
RED='#AC3D31';TEAL='#28706B';GRAY='#5C6871';GRID='#D9DFE4';PALE='#F2F6F9'
layout.ASSETS=ASSETS
p=layout.p;h=layout.h;table=layout.table;picture=layout.picture;font=layout.font
link=layout.link


def new_page(doc,title):
    item=h(doc,title)
    item.paragraph_format.page_break_before=True


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def read_evidence():
    header=FIRM/'Core/Inc/laser_board_jp4.h'
    text=header.read_text(encoding='utf-8')
    manifest=json.loads((RELEASE/'trajectory_laser_db25_jp4.manifest.json').read_text(encoding='utf-8-sig'))
    record=json.loads((RELEASE/'trajectory_laser_db25_jp4.programming.json').read_text(encoding='utf-8-sig'))
    assert digest(RELEASE/manifest['hex'])==manifest['hex_sha256']==record['hex_sha256']
    assert record['independent_readback_match'] is True
    expected=next(d for d in manifest['source_files'] if d['path'].endswith('/laser_board_jp4.h'))
    assert digest(header)==expected['sha256']
    for relative in ['Core/Src/laser_control.c','Core/Src/gpio.c']:
        frozen=next(d for d in manifest['source_files'] if d['path'].endswith('/'+relative))
        assert digest(FIRM/relative)==frozen['sha256'],relative
    tags=[('IP'+str(i),'功率 bit'+str(i)) for i in range(8)]
    tags += [('LATCH','LOCK 功率锁存'),('MO','MO 准备使能'),('PA','PA 出光门控'),('PRR','PRR 频率输入')]
    rows=[]
    colors=[BLUE]*8+[ORANGE,PURPLE,RED,TEAL]
    for i,((tag,description),color) in enumerate(zip(tags,colors),1):
        port=re.search(r'#define\s+LASER_'+tag+r'_PORT\s+GPIO([A-G])',text).group(1)
        match=re.search(r'#define\s+LASER_'+tag+r'_PIN\s+GPIO_PIN_(\d+)\s*/\*\s*JP4-(\d+)\s*->\s*DB25-(\d+)',text)
        rows.append(dict(wire=f'W{i:02}',channel=i,jp=int(match[2]),mcu=f'P{port}{match[1]}',
                         db=int(match[3]),signal='LOCK' if tag=='LATCH' else tag,
                         description=description,color=color))
    assert len({r['jp'] for r in rows})==len({r['mcu'] for r in rows})==len({r['db'] for r in rows})==12
    assert not {r['jp'] for r in rows}&{9,13,15,16}
    with (BASE/'电路图、资料/JP4接线图/signal_wiring.csv').open(encoding='utf-8-sig',newline='') as fh:
        old=list(csv.DictReader(fh))[:12]
    for r,o in zip(rows,old):
        assert (r['jp'],r['mcu'],r['db'])==(int(o['JP4脚号']),o['MCU IO'],int(o['DB25脚号']))
    controls=(FIRM/'Core/Src/laser_control.c').read_text(encoding='utf-8')
    assert re.search(r'#define\s+FREQUENCY_HZ\s+20000U',controls)
    assert re.search(r'#define\s+MO_LEAD_MS\s+8U',controls)
    return rows,manifest,record


class Figure:
    """Draw matching PNG and SVG from the same primitives and row data."""
    def __init__(self,name,height):
        self.name=name;self.height=height
        self.im=Image.new('RGB',(1800,height),'white');self.d=ImageDraw.Draw(self.im)
        self.nodes=['<rect width="1800" height="'+str(height)+'" fill="white"/>']

    def text(self,xy,text,size=34,color=INK,bold=False,anchor='lt'):
        lines=text.split('\n');step=size+15
        y=xy[1]-(len(lines)*step-15)/2 if anchor.endswith('m') else xy[1]
        face=ImageFont.truetype(str(FONTB if bold else FONT),size)
        align={'l':'start','m':'middle','r':'end'}[anchor[0]]
        for i,line in enumerate(lines):
            pos=(xy[0],y+i*step)
            self.d.text(pos,line,font=face,fill=color,anchor=anchor[0]+'t')
            self.nodes.append(f'<text x="{pos[0]}" y="{pos[1]}" text-anchor="{align}" dominant-baseline="text-before-edge" font-size="{size}" font-weight="{700 if bold else 400}" fill="{color}">{escape(line)}</text>')

    def rect(self,xy,fill='white',outline=BLUE,width=3):
        self.d.rectangle(xy,fill=fill,outline=outline,width=width)
        x,y,xx,yy=xy
        self.nodes.append(f'<rect x="{x}" y="{y}" width="{xx-x}" height="{yy-y}" fill="{fill}" stroke="{outline}" stroke-width="{width}"/>')

    def line(self,pts,color=INK,width=4):
        self.d.line(pts,fill=color,width=width)
        self.nodes.append(f'<polyline points="'+ ' '.join(f'{x},{y}' for x,y in pts)+f'" fill="none" stroke="{color}" stroke-width="{width}"/>')

    def circle(self,x,y,r=9,fill='white',outline=BLUE,width=3):
        self.d.ellipse((x-r,y-r,x+r,y+r),fill=fill,outline=outline,width=width)
        self.nodes.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{outline}" stroke-width="{width}"/>')

    def arrow(self,a,b,color=BLUE,width=4):
        self.line([a,b],color,width)
        angle=math.atan2(b[1]-a[1],b[0]-a[0]);n=min(18,.42*math.dist(a,b))
        points=[b,(b[0]-n*math.cos(angle-.45),b[1]-n*math.sin(angle-.45)),
                (b[0]-n*math.cos(angle+.45),b[1]-n*math.sin(angle+.45))]
        self.d.polygon(points,fill=color)
        self.nodes.append('<polygon points="'+' '.join(f'{x},{y}' for x,y in points)+f'" fill="{color}"/>')

    def box(self,xy,title,body='',size=34,color=BLUE):
        self.rect(xy,PALE,color)
        x,y,xx,yy=xy
        if body:
            self.text(((x+xx)/2,y+17),title,size,INK,True,'mt')
            self.text(((x+xx)/2,y+size+37),body,size-3,GRAY,False,'mt')
        else:self.text(((x+xx)/2,(y+yy)/2),title,size,INK,True,'mm')

    def ground(self,x,y,color=TEAL):
        self.line([(x,y),(x,y+25)],color)
        for offset,span in [(25,32),(36,22),(47,12)]:self.line([(x-span,y+offset),(x+span,y+offset)],color,3)

    def save(self):
        self.im.save(ASSETS/(self.name+'.png'),dpi=(300,300))
        svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="1800" height="{self.height}" viewBox="0 0 1800 {self.height}"><g font-family="Microsoft YaHei, Noto Sans CJK SC, sans-serif">'+''.join(self.nodes)+'</g></svg>'
        (ASSETS/(self.name+'.svg')).write_text(svg,encoding='utf-8')


def make_figures(rows):
    ASSETS.mkdir(parents=True,exist_ok=True)
    f=Figure('01_overview',670)
    f.box((25,110,435,310),'激光从站 JP4','STM32 3.3 V GPIO\n12 路动态控制',36)
    f.box((690,110,1130,310),'U1 同相电平转换','12 路单向 3.3 V → 5 V\n非隔离 共信号地',36)
    f.box((1380,110,1775,310),'JPT 激光器','DB25 公头\n线束使用 DB25 母头',36)
    f.arrow((435,210),(690,210));f.arrow((1130,210),(1380,210))
    f.line([(230,310),(230,460),(1575,460),(1575,310)],TEAL,5)
    f.line([(910,310),(910,460)],TEAL,5)
    f.circle(910,460,7,TEAL,TEAL)
    f.text((900,497),'JP4-16 ＝ U1 GND ＝ DB25-10',39,TEAL,True,'mt')
    f.text((900,587),'逻辑控制走 DB25  激光器 24 V 主电源走专用电源线',34,INK,False,'mt')
    f.save()

    f=Figure('02_full_wiring',1400)
    for a,b,title in [(25,540,'激光从站 JP4'),(670,1130,'U1 逻辑转换'),(1310,1775,'J1 激光器 DB25')]:
        f.rect((a,80,b,1055),PALE,BLUE)
        f.text(((a+b)/2,101),title,37,INK,True,'mt')
    f.text((605,140),'3.3 V',29,GRAY,False,'mt');f.text((1215,140),'5 V',29,GRAY,False,'mt')
    for i,r in enumerate(rows):
        y=205+i*72;c=r['color']
        f.text((45,y-19),f"{r['wire']}  JP4-{r['jp']:02} / {r['mcu']}",34,c)
        f.line([(540,y),(670,y)],c,4);f.arrow((1130,y),(1310,y),c)
        for x in [540,670,1130,1310]:f.circle(x,y,7,'white',c,3)
        f.text((900,y-18),f"IN{r['channel']:02} → OUT{r['channel']:02}",32,c,False,'mt')
        f.text((1330,y-18),f"DB25-{r['db']:02}  {r['signal']}",34,c)
    for a,b,text in [(25,540,'W13  JP4-16 / GND'),(670,1130,'U1 GND / 同一 0 V'),(1310,1775,'DB25-10 / 信号地')]:
        f.rect((a,1100,b,1195),'#EFF6F4',TEAL)
        f.text(((a+b)/2,1147),text,31,TEAL,True,'mm')
    f.line([(540,1147),(670,1147)],TEAL,5);f.line([(1130,1147),(1310,1147)],TEAL,5)
    f.text((900,1245),'W14  在激光器侧将 DB25-22 接至 DB25-10  不占转换通道',34,TEAL,True,'mt')
    f.text((900,1315),'IN / OUT 为本图功能编号  U1 供电见图 5  急停 23 脚见第 8 节',31,GRAY,False,'mt')
    f.save()

    lookup={r['jp']:r for r in rows}
    reserved={9:('PD4 / FSMC_NOE','总线占用 不接激光',RED),
              13:('VCC1','电源网络 电压待核',ORANGE),
              15:('+3.3 V','电源脚 不作控制输出',ORANGE),
              16:('GND','W13 → DB25-10',TEAL)}
    f=Figure('03_jp4_pinout',1130)
    f.text((900,15),'JP4 原理图逻辑视图  左奇右偶',43,INK,True,'mt')
    f.rect((745,108,1055,990),PALE,BLUE)
    for k in range(8):
        y=170+k*105
        for n,x in [(2*k+1,825),(2*k+2,975)]:
            if n in lookup:
                r=lookup[n];a=r['mcu'];b=f"{r['signal']} → CH{r['channel']:02} → DB25-{r['db']:02}";c=r['color']
            else:a,b,c=reserved[n]
            f.circle(x,y,31,'white',c,4);f.text((x,y),str(n),31,c,True,'mm')
            if n%2:
                f.text((705,y-38),a+'\n'+b,31,c,False,'rt')
                f.line([(720,y),(794,y)],c,3)
            else:
                f.text((1095,y-38),a+'\n'+b,31,c)
                f.line([(1006,y),(1080,y)],c,3)
    f.text((900,1030),'以实板丝印针号和通断核验确定朝向  不按本图推定实物正反面',33,RED,True,'mt')
    f.save()

    f=Figure('04_db25_views',1350)
    for k,(title,reverse) in enumerate([
        ('A  激光器 DB25 公头  对插面',False),
        ('B  线束 DB25 母头  对插面',True),
        ('C  同一母头的焊接面或背面',False)]):
        y=45+k*390
        f.text((900,y),title,40,INK,True,'mt')
        points=[(110,y+85),(1690,y+85),(1590,y+305),(210,y+305),(110,y+85)]
        f.line(points,BLUE,5)
        upper=list(range(1,14));lower=list(range(14,26))
        if reverse:upper.reverse();lower.reverse()
        for vals,yy,start in [(upper,y+150,228),(lower,y+245,284)]:
            for j,n in enumerate(vals):
                x=start+112*j
                c=BLUE if n<=9 else (TEAL if n in list(range(10,16))+[22] else RED if n==23 else PURPLE if n in [18,19,20] else GRAY)
                f.circle(x,yy,32,'white',c,3);f.text((x,yy),str(n),32,c,True,'mm')
    f.text((900,1272),'三图均将 13 针长边置于上方  端子板的螺钉排列仍以自身标号为准',33,RED,True,'mt')
    f.save()

    f=Figure('05_power_ground',1000)
    f.box((40,30,530,255),'稳压 5 V 逻辑电源','V+ 只接 U1 的 5 V 供电端\n0 V 接公共信号参考',34)
    f.box((1180,30,1760,345),'U1 非隔离转换模块','3.3 V 输入兼容\n单向同相输出\n实际端子名称按模块手册',34)
    f.line([(530,130),(1030,130),(1180,130)],RED,5)
    f.text((870,80),'+5 V → U1 V5',34,RED,True,'mt')
    f.circle(530,200,9,'white',TEAL)
    f.line([(530,200),(860,200),(860,580)],TEAL,5)
    f.line([(1180,305),(1010,305),(1010,580)],TEAL,5)
    f.box((40,430,560,650),'激光从站','JP4-16 / GND',35)
    f.box((1240,430,1760,650),'激光器逻辑接口','DB25-10 / GND',35)
    f.line([(560,580),(1240,580)],TEAL,5)
    for x in [860,1010]:f.circle(x,580,8,TEAL,TEAL)
    f.text((900,660),'W13  共信号地  不用 PE 替代',36,TEAL,True,'mt')
    f.ground(900,580)
    f.line([(1530,650),(1530,785),(1190,785)],TEAL,5)
    f.circle(1190,785,9,'white',TEAL)
    f.text((1155,765),'W14 / DB25-22',32,TEAL,True,'rt')
    f.text((900,875),'从站电源入口与允许电压按实板确认  不从 JP4 信号脚给板卡供电',32,GRAY,False,'mt')
    f.text((900,932),'激光器 24 V 主电源走专用电源线  不接 U1 的 5 V 端或 DB25 控制脚',32,RED,True,'mt')
    f.save()

    f=Figure('06_signal_meaning',760)
    f.text((900,15),'控制信号的作用与先后关系  示意非实测',41,INK,True,'mt')
    for label,y in [('MO 准备',190),('PA 门控',375)]:
        f.text((40,y-25),label,37,INK,True)
        f.line([(360,y),(1690,y)],GRID,3)
    f.line([(360,190),(550,190),(550,100),(1510,100),(1510,190),(1690,190)],PURPLE,6)
    f.line([(360,375),(925,375),(925,285),(1350,285),(1350,375),(1690,375)],RED,6)
    f.arrow((565,240),(910,240),GRAY,3)
    f.text((740,195),'准备条件满足后允许 PA',30,GRAY,False,'mt')
    f.text((900,455),'功率值：IP0 至 IP7 的 8 位并行码\n功率锁存：LOCK 的上升沿\n重复频率：PRR 方波 当前固件为 20 kHz 50%',37,INK,False,'mt')
    f.text((900,665),'PRR 的占空比不是功率百分比  功率码为零也不代替物理禁光',33,RED,True,'mt')
    f.save()

    f=Figure('07_external_functions',700)
    f.box((35,110,620,315),'独立急停或互锁回路','回路设计与输出电平另行确认\n不由本图的 MCU 输出代替',34,color=RED)
    f.box((1130,110,1765,315),'DB25-23 急停输入','启用 Pin23Stop 后低电平有效\n恢复后还需满足重新使能条件',34,color=RED)
    f.arrow((620,210),(1130,210),RED)
    f.text((875,155),'独立接口',32,RED,False,'mt')
    f.box((35,445,620,635),'未来的状态输入接口','先核对激光器输出类型与电平\n当前固件未分配回读引脚',34,color=GRAY)
    f.box((1130,445,1765,635),'DB25-16 与 21','激光器状态输出\n本线束暂不接入',34,color=GRAY)
    f.arrow((1130,540),(620,540),GRAY)
    f.text((875,475),'方向与控制线相反',31,GRAY,False,'mt')
    f.save()


def setup_document():
    doc=Document();s=doc.sections[0]
    s.page_width=Inches(8.5);s.page_height=Inches(11)
    s.top_margin=Inches(.64);s.bottom_margin=Inches(.63)
    s.left_margin=Inches(.78);s.right_margin=Inches(.78)
    s.header_distance=Inches(.26);s.footer_distance=Inches(.27)
    for key in ['Normal','Title','Subtitle','Heading 1','Heading 2','Header','Footer','Caption']:
        style=doc.styles[key];style.font.name='宋体';style.font.size=Pt(11);style.font.color.rgb=RGBColor(0,0,0)
        for e in style.element.xpath('.//w:pBdr'):e.getparent().remove(e)
    font(s.header.paragraphs[0].add_run('JP4 与 JPT DB25 接线指南'),9)
    s.header.paragraphs[0].alignment=WD_ALIGN_PARAGRAPH.RIGHT
    footer=s.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
    font(footer.add_run('第 '),9)
    field=OxmlElement('w:fldSimple');field.set(layout.qn('w:instr'),'PAGE');footer._p.append(field)
    font(footer.add_run(' 页'),9)
    doc.core_properties.title='激光从站 JP4 与 JPT DB25 接线指南'
    doc.core_properties.author='IFOV 项目文档'
    doc.core_properties.subject='JP4 引脚 DB25 针序 12 路同相电平转换和公共信号地'
    return doc


def make_document(rows,manifest,record):
    doc=setup_document()
    title=doc.add_paragraph(style='Title')
    font(title.add_run('激光从站 JP4 与 JPT DB25\n接线指南'),24,True,name='微软雅黑')
    p(doc,'12 路单向同相非隔离转换方案',12,True,after=8)
    p(doc,'版本 1.0    日期 2026年11月15日',9.5,after=9)
    p(doc,'本指南连接 LAN9252 与 STM32F407 激光从站板的 JP4 排针，以及 JPT YDFLP-E-20-M7-S-R 激光器的 DB25 接口。激光器接口已由用户确认为公头，线束端选用 DB25 母头。')
    p(doc,'MCU 输出为 3.3 V，经过 12 路单向同相接口转换为激光器需要的 5 V 逻辑；本方案三端共信号地。转换模块尚未选型，图内 CH、IN、OUT、V5 是功能标号，必须与所购模块手册对应。')
    picture(doc,'01_overview','图 1 接线结构与公共信号地')
    table(doc,['项目','本指南采用的条件'],[
        ['从站板','Protel 原理图 JP4 HEADER 8X2 版'],
        ['激光器','JPT YDFLP-E-20-M7-S-R'],
        ['有效控制线','8 位功率 + LOCK + MO + PA + PRR 共 12 路'],
        ['地与固定线','W13 接 DB25-10 W14 在激光侧将 22 脚接低'],
        ['独立回路','23 脚急停回路另行设计和核实']
    ],[1.45,5.45],size=10.3)
    p(doc,'图示依据现有固件、原理图与 JPT 手册核对。2026年11月12日归档烧录记录通过读回比对；本指南不代表已经完成本次线束的通断、电平或真实出光验收。',10.3)

    new_page(doc,'2 逐线接线总图')
    p(doc,'每条 W 线均经过独立的同相转换通道。IN 侧接 MCU，OUT 侧接激光器；通道不得反接。先按针号制作并检查断电线束，再进行电气测试。',10.5)
    picture(doc,'02_full_wiring','图 2 十二路控制线及信号地完整对应关系')
    p(doc,'W13 是本方案必需的公共信号参考。DB25-10 至 15 在该型号内部互通，本线束选接 10 脚，其余地脚不另占转换通道。W14 只在激光器侧把 22 脚接至 10 脚。',10.5)
    p(doc,'JP4-9、13、15 不接入这十二路控制线。图中的 5 V 表示控制逻辑电平，不表示 DB25 可以给激光器提供主电源。',10.5)

    new_page(doc,'3 按线号制作控制线束')
    p(doc,'表内 CH 是一条完整的单向转换通道，两端必须保持对应。各条 W 线可在转换器输入端和输出端分别套同号标识，检查时同时核对 JP4、MCU 和 DB25 三列。',10.5)
    table(doc,['线号','JP4','MCU','通道','DB25','用途'],[
        [r['wire'],str(r['jp']),r['mcu'],f"CH{r['channel']:02}",str(r['db']),r['description']]
        for r in rows
    ]+[['W13','16','GND','地线','10','公共信号地'],['W14','不接','无','不占用','22→10','激光器侧固定低']],
        [.55,.55,.75,.75,.6,3.7],size=10.1,center=(0,1,2,3,4))
    h(doc,'两块八通道模块的功能编号示例',2)
    table(doc,['本图编号','若采用两块同规格八通道模块'],[
        ['CH01 至 CH08','模块 A 的通道 1 至 8'],
        ['CH09 至 CH12','模块 B 的通道 1 至 4 其余通道按模块手册处理']
    ],[1.7,5.2],size=10.3)
    p(doc,'这只是通道分配示例，不是指定商品的端子定义。两块模块都应满足同相、单向和带载电平要求，并接入相同逻辑参考地。不要将两个输出端并联来代替一条独立通道。',10.5)
    p(doc,'W01 是功率最低位 IP0，W08 是最高位 IP7，顺序不可反。MO、PA 和 PRR 也不能因针号接近而互换；特别注意 JP4-14 对应的是 PA，而 PRR 在 JP4-12。',10.5)

    new_page(doc,'4 确认 JP4 的逻辑针序和实板朝向')
    p(doc,'以下左奇右偶的排布来自原理图，只表示逻辑针号。实物排针可能因观察面或 PCB 朝向而翻转，接线前确认丝印针 1，并核对 GND 和端到端通断。',10.5)
    picture(doc,'03_jp4_pinout','图 3 JP4 逻辑针序 不能据此猜测 PCB 朝向')
    table(doc,['JP4 脚号','功能与处理'],[
        ['9 / PD4','LAN9252 FSMC_NOE 总线占用 不接激光'],
        ['13 / VCC1','电源网络 未确认允许电压 不当作 5 V 输出'],
        ['15 / +3.3 V','电源脚 不作控制输出 也不是 5 V'],
        ['16 / GND','W13 公共信号地 本方案必须连接']
    ],[1.55,5.35],size=10.3)
    p(doc,'PB3 已用于 LOCK。下载调试采用 PA13/PA14 的 SWD，不占用 PB3 的 JTAG/SWO 功能。PC2 已用于 PA，不能再把它作为心跳灯翻转。',10.5)

    new_page(doc,'5 DB25 公母与观察面的区别')
    p(doc,'本图采用标准 D-sub 针号视图：正对插接端为对插面，翻到焊线一侧为背面。公头与母头的对插面左右镜像；配线始终按同号对接，并以连接器壳体和端子板标号复核。[2]',10.5)
    picture(doc,'04_db25_views','图 4 DB25 公头 母头对插面和母头背面的编号')
    table(doc,['DB25 脚号','本线束处理'],[
        ['1 至 9 18 19 20','由十二路电平转换输出驱动'],
        ['10 至 15','内部共地 本线束外接 10 脚'],
        ['16 与 21','激光器状态输出 暂不接 MCU'],
        ['17 24 25','留空'],
        ['22 / 23','22 固定接地 23 接独立急停回路']
    ],[1.65,5.25],size=10.1)
    p(doc,'转接板的螺钉端子可能按另一种物理顺序排列，不能按螺钉从左到右直接数针。断电并与电子设备分离后，用万用表确认“端子编号到母头针位”的通断。',10.3)

    new_page(doc,'6 转换模块供电和公共地')
    picture(doc,'05_power_ground','图 5 非隔离转换模块的 5 V 供电与 GND 接法')
    table(doc,['检查项','要求或边界'],[
        ['信号方向与极性','3.3 V 输入兼容 单向同相 5 V 输出'],
        ['带载电平','按手册 [1]：高电平约 5 V 并处于 4.6 至 5.4 V 范围；低电平接近 0 V 且不高于 0.5 V'],
        ['速度与输出能力','支持当前 PRR 的 20 kHz 方波 检查带载边沿与幅度'],
        ['复位及掉电','MO 与 PA 保持禁光电平 防止悬空 倒灌或误脉冲'],
        ['电源脚','V5 是模块供电功能名称 实物若有双电源需另按手册接线']
    ],[1.45,5.45],size=10.2)
    p(doc,'从站板从其指定电源入口供电。原理图中的 VCC1 未直接标明允许输入电压，本指南不把 JP4-13 当作 5 V 输出。只有实板或厂商资料明确允许时，才可从相应电源分配端给板卡供电；不要把独立电源输出强行并联。',10.2)
    p(doc,'选购时核对实际电路和规格，商品名称中的 PNP 或 NPN 不能保证同相、5 V 幅度和速度。模块输出为高阻时也不等于低电平，应按模块特性设计并验证受控侧的默认禁光状态。',10.2)

    new_page(doc,'7 信号功能与接线后的检查顺序')
    picture(doc,'06_signal_meaning','图 6 MO 准备与 PA 门控的作用示意')
    h(doc,'先检查线束 再检查电气行为',2)
    p(doc,'断开电源，把待测线束与板卡、激光器分离，按 W01 至 W14 逐线确认端到端导通，并检查相邻线、供电线和外壳之间是否误短接。导通蜂鸣测试不要施加到带电电路上。')
    p(doc,'首次通电先保持 DB25 与激光器断开，核对稳压 5 V、板端 3.3 V、信号地及输出极性。利用已核实的调试方式观察数据位、LOCK、MO、PA 和 PRR；测试仪输入额定值应适配被测电平。')
    p(doc,'完成物理禁光和独立互锁条件后，再按设备规程检查激光器输入端的带载电平。接插 DB25 前断电；记录连接器方向、模块端子号及测量结果。')
    table(doc,['确认内容','本项目的对应点'],[
        ['数据与锁存','IP0 最低位 IP7 最高位；采用上升沿锁存方式时 在 JPT GUI 启用 Pin9Lock'],
        ['准备与门控','MO 经 DB25-18；PA 经 DB25-19；准备和初始化条件满足后才能允许门控'],
        ['频率与参数','PB5 输出 PRR 当前为 20 kHz 50%；脉宽与允许频率按激光器设置核对']
    ],[1.5,5.4],size=10.2)
    p(doc,'固件源文件规定 MO 先行至少 8 ms；该数值不是整机光学响应的实测结果。手册另有上电初始化约 12 s 的条件。[1] 完成接线不等于具备可以直接触发加工光的全部条件。',10.2)

    new_page(doc,'8 固定低 急停和报警分别处理')
    picture(doc,'07_external_functions','图 7 急停与报警的方向及现有控制通道的边界')
    h(doc,'DB25 的 22 脚',2)
    p(doc,'本方案由 W14 在激光器侧将 22 脚接至 10 脚，保持红光及外部脉宽控制使能为低。当前固件不分配 GPIO 驱动它；这套接线不支持动态切换红光或外部调脉宽。需要这些功能时，应另行修改接口与控制设计。')
    h(doc,'DB25 的 23 脚',2)
    p(doc,'23 脚是独立急停输入，不与 22 脚混接，也不作为第十三路 MCU 控制输出。使用此功能时，在 JPT GUI 启用 Pin23Stop [1]，由合适的独立回路形成正常允许的高电平与急停的低电平。不要以永久接高或悬空来代替急停回路。')
    p(doc,'本指南没有选定急停回路器件和完整安全架构，因此这里只标出接口，接线完成度不包含这一回路的验收。单个 TTL 输入及软件停止按钮本身不构成安全等级证明。')
    h(doc,'DB25 的 16 和 21 脚',2)
    p(doc,'这两脚由激光器向外输出状态，不能连接本图十二路输出转换器的输出端。当前从站固件没有接收引脚；未来回读时先核实输出类型、电平和输入接口，再分配 MCU 输入。')

    new_page(doc,'9 接线验收记录与依据')
    p(doc,'设备型号 __________    板卡版本 __________    模块型号 __________',10.5)
    p(doc,'制作人员 __________    日期 __________    线束编号 __________',10.5)
    table(doc,['验收项','实测记录或结论'],[
        ['JP4 实板针 1 和朝向确认','____________________________'],
        ['DB25 母头对插面与端子标号确认','____________________________'],
        ['W01 至 W12 逐线导通及误短接检查','____________________________'],
        ['W13 公共地 与 W14 的 22→10 接低','____________________________'],
        ['5 V 逻辑电源与板卡供电入口确认','____________________________'],
        ['带载高低电平及 20 kHz 边沿','____________________________'],
        ['复位 掉电及通信异常时 MO/PA 电平','____________________________'],
        ['独立急停回路与 Pin23Stop 验证','____________________________']
    ],[3.1,3.8],size=10.2)
    p(doc,'存在未确认项时，在本表记录并保留对应测试条件。尤其是转换模块型号、实板朝向、板卡允许供电电压及急停回路，必须以实物和配套资料补全。',10.3)
    h(doc,'文件和手册依据',2)
    p(doc,'引脚定义直接读取 Core/Inc/laser_board_jp4.h，并与 JP4 固件来源清单、烧录记录和原接线表核对；原理图为 LAN9252 407 Protel Schematic.pdf。旧 P2 版接线不用于本图。',10.2)
    link(doc,'[1] JPT J-SI-0036 V1.4  E-20/30-M7-S-R 用户手册',
         'https://chpukomplekt.ru/f/jpt_ydflp-e-2030-m7-s-r_user_manual_v14.pdf')
    p(doc,'按手册印刷页 11 至 12 核对 DB25 定义，按印刷页 22 核对 GUI 选项。此链接为厂商手册的公开镜像，现场以随设备提供的版本为准。',9.8)
    link(doc,'[2] ASSMANN WSW DB25 公母连接器针号图',
         'https://www.assmann-wsw.com/uploads/datasheets/ASS_7208_CA.pdf')
    p(doc,'适用 HEX 摘要 '+manifest['hex_sha256'][:24]+'…；完整文件为 trajectory_laser_db25_jp4.hex。归档记录只证明当时写入与读回一致，本次未读取目标板 Flash 或测量接口波形。',9.8)
    p(doc,'本指南只生成文档与接线图，没有改动固件、烧录设备或触发出光。',9.8)

    DOCX.parent.mkdir(parents=True,exist_ok=True);PDF.parent.mkdir(parents=True,exist_ok=True)
    doc.save(DOCX)
    images=OUT/'images';images.mkdir(parents=True,exist_ok=True)
    for ext in ['png','svg']:
        shutil.copy2(ASSETS/('02_full_wiring.'+ext),images/('JP4_DB25_接线总图.'+ext))
    # A compact machine-readable map is retained with build evidence, not mixed
    # into the user's output directory as a second competing wiring table.
    facts={
        'date':'2026-11-15','model':'JPT YDFLP-E-20-M7-S-R',
        'scheme':'12 channels, unidirectional, non-inverting, non-isolated 3.3V to 5V',
        'firmware_sha256':manifest['hex_sha256'],'signals':rows,
        'jp4_excluded_signal_pins':[9,13,15,16],
        'ground_wire':{'id':'W13','jp4':16,'db25':10},
        'laser_side_jumper':{'id':'W14','pins':[22,10]},
        'standalone_interlock_pin':23,'laser_output_pins_unconnected':[16,21],
        'db25_unused':[17,24,25],
        'module_model':None,'physical_board_orientation_confirmed':False,
        'electrical_optical_measurement_performed':False,'hardware_actions':[],
        'figures':len(doc.inline_shapes),'tables':len(doc.tables),
        'sources':{str(path.relative_to(ROOT)):digest(path) for path in [
            FIRM/'Core/Inc/laser_board_jp4.h',FIRM/'Core/Src/laser_control.c',
            BASE/'电路图、资料/LAN9252 407 Protel Schematic.pdf',
            RELEASE/'trajectory_laser_db25_jp4.hex',
            RELEASE/'trajectory_laser_db25_jp4.manifest.json',
            RELEASE/'trajectory_laser_db25_jp4.programming.json']},
        'public_source_sha256':{p.name:digest(p) for p in (WORK/'sources').glob('*.pdf')}}
    (WORK/'build_evidence.json').write_text(json.dumps(facts,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'docx':str(DOCX),'figures':facts['figures'],'tables':facts['tables'],
                      'signals':len(rows),'verified_header_sha256':digest(FIRM/'Core/Inc/laser_board_jp4.h')},ensure_ascii=False))


if __name__=='__main__':
    rows,manifest,record=read_evidence()
    make_figures(rows)
    make_document(rows,manifest,record)
