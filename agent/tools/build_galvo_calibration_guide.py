"""Create an illustrated calibration procedure. No ADS or hardware access.

Run with the managed Codex runtime Python. Figures are original technical
schematics, not observations of the user's equipment.
"""
from pathlib import Path
import copy
import hashlib
import json
import math

from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from docx.opc.constants import RELATIONSHIP_TYPE as RT


ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / 'agent' / 'build' / 'galvo_calibration_guide_20261115'
ASSETS = WORK / 'assets'
OUT = ROOT / '振镜校正' / 'output'
DOCX = OUT / 'docx' / '二维振镜校正流程与验收指南.docx'
PDF = OUT / 'pdf' / '二维振镜校正流程与验收指南.pdf'
FONT = Path('C:/Windows/Fonts/msyh.ttc')
BOLD = Path('C:/Windows/Fonts/msyhbd.ttc')
INK = '#202C36'
GRAY = '#586874'
GRID = '#CCD4DA'
BLUE = '#24617E'
GREEN = '#367B64'
RED = '#B65342'
PALE = '#F1F6F9'


def ft(size=34, bold=False):
    return ImageFont.truetype(str(BOLD if bold else FONT), size)


class Figure:
    def __init__(self, name, height=680):
        self.name = name
        self.im = Image.new('RGB', (1800, height), 'white')
        self.d = ImageDraw.Draw(self.im)

    def text(self, xy, text, size=34, fill=INK, bold=False, anchor='lt'):
        if '\n' in text:
            lines=text.split('\n');step=size+16
            y=xy[1]-(len(lines)*step-16)/2 if anchor.endswith('m') else xy[1]
            for i,line in enumerate(lines):
                self.d.text((xy[0],y+i*step),line,font=ft(size,bold),fill=fill,anchor=anchor[0]+'t')
        else:
            self.d.text(xy, text, font=ft(size, bold), fill=fill, anchor=anchor)

    def wrapped(self, text, width, size):
        result = []
        for line in text.split('\n'):
            current = ''
            for char in line:
                if current and self.d.textlength(current + char, font=ft(size)) > width:
                    result.append(current)
                    current = char
                else:
                    current += char
            result.append(current)
        return '\n'.join(result)

    def box(self, xy, title, body='', fill=PALE, outline=BLUE, size=34):
        x0, y0, x1, y1 = xy
        self.d.rounded_rectangle(xy, radius=12, fill=fill, outline=outline, width=3)
        if body:
            self.text(((x0+x1)/2, y0+16), title, size=size, bold=True, anchor='mt')
            self.text(((x0+x1)/2, y0+size+34), self.wrapped(body, x1-x0-30, size-3),
                      size=size-3, fill=GRAY, anchor='mt')
        else:
            self.text(((x0+x1)/2, (y0+y1)/2), title, size=size, bold=True, anchor='mm')

    def line(self, points, fill=INK, width=4):
        self.d.line(points, fill=fill, width=width)

    def arrow(self, start, end, fill=BLUE, width=5):
        self.line([start,end], fill, width)
        angle = math.atan2(end[1]-start[1], end[0]-start[0])
        length = min(19, .45*math.hypot(end[0]-start[0],end[1]-start[1]))
        p1 = (end[0]-length*math.cos(angle-.46), end[1]-length*math.sin(angle-.46))
        p2 = (end[0]-length*math.cos(angle+.46), end[1]-length*math.sin(angle+.46))
        self.d.polygon([end,p1,p2], fill=fill)

    def dot(self, x, y, r=9, fill=BLUE, outline=None):
        self.d.ellipse((x-r,y-r,x+r,y+r), fill=fill, outline=outline, width=3)

    def save(self):
        path = ASSETS / (self.name + '.png')
        self.im.save(path, dpi=(300,300))
        return path


def make_figures():
    ASSETS.mkdir(parents=True, exist_ok=True)
    f = Figure('01_coordinate_chain', 640)
    f.text((900,25), '希望到达的位置与实际到达的位置', 43, bold=True, anchor='mt')
    f.box((35,140,365,305),'目标坐标 t','工作平面毫米坐标')
    f.box((490,140,830,305),'校正映射 C','目标毫米 → 指令码值')
    f.box((950,140,1280,305),'控制与光学系统 F','传输  振镜  场镜')
    f.box((1400,140,1765,305),'实测坐标 m','外部测得的毫米坐标')
    for a,b in [((365,222),(490,222)),((830,222),(950,222)),((1280,222),(1400,222))]:
        f.arrow(a,b)
    f.text((890,165),'q',35,anchor='mt')
    f.line([(1580,305),(1580,422),(660,422),(660,305)],GREEN,5)
    f.arrow((660,422),(660,305),GREEN)
    f.text((1105,445),'根据实测误差更新 C  再用新点验证',36,GREEN,anchor='mt')
    f.text((900,545),'校正目标是在已验证范围内使 m 接近 t',38,bold=True,anchor='mt')
    f.save()

    f = Figure('02_workflow', 1040)
    stages = [
        ('01 明确目标与范围','坐标系  工作平面  允许误差'),
        ('02 固定装置并验证测量','光路与焦平面  尺寸基准'),
        ('03 确认方向与基础比例','已确认中位附近  小范围初标'),
        ('04 采集多点数据','指令码值  实测毫米坐标'),
        ('05 拟合并检查映射','模型复杂度  连续性  边界'),
        ('06 独立静态验收','新点  重复性  边缘误差'),
        ('07 动态验证与归档','速度与转角  激光时序  版本')]
    for i,(title,body) in enumerate(stages):
        y=20+i*133
        f.box((360,y,1410,y+105),title,body,size=32)
        if i<6:f.arrow((885,y+105),(885,y+133))
    f.line([(1410,737),(1670,737),(1670,604),(1410,604)],RED,4)
    f.arrow((1670,604),(1410,604),RED)
    f.text((1655,778),'不合格\n查原因后重测',30,RED,anchor='mt')
    f.text((155,370),'测量不可信\n先修正测量',30,GRAY,anchor='mt')
    f.text((885,983),'每个阶段保留原始记录  正式参数通过验收后启用',34,anchor='mt')
    f.save()

    f = Figure('03_fixed_plane', 790)
    f.box((540,35,1020,155),'固定的 XY 扫描头',size=36)
    f.d.ellipse((580,190,980,255),fill='#EEF2F5',outline=INK,width=4)
    f.text((780,215),'场镜',32,anchor='mm')
    f.arrow((780,155),(780,190),GRAY)
    for x in [420,780,1140]:f.line([(780,255),(x,570)],BLUE,4)
    f.line([(200,570),(1335,570)],INK,7)
    f.line([(200,596),(1335,596)],GRID,3)
    f.text((760,625),'固定工作平面  光斑位置在此平面定义',35,anchor='mt')
    for x in range(340,1241,100):f.line([(x,555),(x,585)],GRAY,3)
    for x in [420,780,1140]:f.dot(x,570,11)
    f.arrow((1390,560),(1390,300),GREEN)
    f.text((1410,360),'高度基准固定\n倾角与焦平面已确认',31,GREEN)
    f.box((40,130,370,285),'光路状态记录','实际波长与场镜型号\n预热条件按厂商要求',size=31)
    f.box((1450,40,1770,200),'测量装置固定','相机读取\n停光后的标记',size=30)
    f.arrow((1580,200),(1195,505),GRAY,3)
    f.text((900,728),'装配位置或工作面高度改变后  原校正需要重新检验',35,RED,anchor='mt')
    f.save()

    f = Figure('04_measurement', 600)
    f.box((40,95,500,300),'图像像素 p','照片中的位置\n同时包含镜头畸变和透视',size=35)
    f.box((670,95,1130,300),'测量映射 M','先去镜头畸变\n再依据共面基准校正透视',size=35)
    f.box((1300,95,1760,300),'实测位置 m','统一工作平面\n统一原点与毫米单位',size=35)
    f.arrow((500,198),(670,198))
    f.arrow((1130,198),(1300,198))
    f.text((900,370),'M 属于测量系统  C 属于振镜控制系统',42,bold=True,anchor='mt')
    f.text((900,465),'用已知尺寸与独立位置验证 M  再用 m 计算振镜校正 C',36,anchor='mt')
    f.save()

    f = Figure('05_distortions', 900)
    transforms = [
        ('平移',lambda x,y:(x+.23,y-.15)),
        ('比例不一致',lambda x,y:(x*1.18,y*.8)),
        ('旋转',lambda x,y:(.94*x-.342*y,.342*x+.94*y)),
        ('非正交',lambda x,y:(x+.24*y,y)),
        ('枕形',lambda x,y:(x*(1+.15*(x*x+y*y)),y*(1+.15*(x*x+y*y)))),
        ('桶形',lambda x,y:(x*(1-.12*(x*x+y*y)),y*(1-.12*(x*x+y*y))))]
    for k,(title,fn) in enumerate(transforms):
        cx=300+(k%3)*600;cy=225+(k//3)*420
        f.text((cx,cy-187),title,37,bold=True,anchor='mt')
        for fixed in [-1,-.5,0,.5,1]:
            for axis in [0,1]:
                pts=[];ideal=[]
                for j in range(51):
                    z=-1+j/25
                    x,y=(fixed,z) if axis==0 else (z,fixed)
                    u,v=fn(x,y)
                    ideal.append((cx+x*125,cy-y*125))
                    pts.append((cx+u*125,cy-v*125))
                f.line(ideal,GRID,3);f.line(pts,BLUE,4)
    f.text((900,858),'灰色为理想网格  蓝色为误差形态  均为夸大示意',32,GRAY,anchor='mt')
    f.save()

    f = Figure('06_sampling_grids', 790)
    for cx,n,title in [(460,3,'九点初标定'),(1330,5,'多点校正与独立验证')]:
        cy=345;span=225
        f.text((cx,30),title,39,bold=True,anchor='mt')
        for j in range(n):
            q=-span+j*2*span/(n-1)
            f.line([(cx-span,cy+q),(cx+span,cy+q)],GRID,3)
            f.line([(cx+q,cy-span),(cx+q,cy+span)],GRID,3)
        for j in range(n):
            for i in range(n):
                x=cx-span+i*2*span/(n-1);y=cy+span-j*2*span/(n-1)
                f.dot(x,y,11)
                if n==3:f.text((x+18,y-20),str(j*n+i+1),28)
        if n==5:
            for j in range(n-1):
                for i in range(n-1):
                    x=cx-span+(i+.5)*2*span/(n-1);y=cy-span+(j+.5)*2*span/(n-1)
                    f.dot(x,y,11,'white',GREEN)
        f.arrow((cx-span-45,cy+span+45),(cx+span+30,cy+span+45),GRAY,3)
        f.arrow((cx-span-45,cy+span+45),(cx-span-45,cy-span-30),GRAY,3)
    f.text((460,665),'首次可在已确认的有限码值范围采点\n不能假定代码零等于光学中心',32,anchor='mt')
    f.text((1330,665),'实心点用于拟合  空心点用于新命令验证\n点数与间距按误差和测量能力确定',32,anchor='mt')
    f.save()

    f=Figure('07_forward_inverse',500)
    f.box((80,35,570,190),'采集到的数据','输入 q  测量 m',size=36)
    f.box((720,35,1210,190),'估计系统关系','正向模型 m = F(q)',size=36)
    f.arrow((570,112),(720,112))
    f.box((80,290,570,445),'需要执行的目标','给定 t  求指令 q',size=36)
    f.box((720,290,1210,445),'部署控制映射','逆向关系 q = C(t)',size=36)
    f.arrow((570,367),(720,367))
    f.text((1475,95),'可直接拟合 m → q\n也可对 F 数值求逆',34,anchor='mt')
    f.arrow((1475,210),(1475,280),GREEN)
    f.text((1475,320),'都必须通过\n实际新点验证',34,GREEN,anchor='mt')
    f.save()

    # Analytic error samples solely illustrate how to read a residual vector map.
    # These are not fitted or measured device performance data.
    f=Figure('08_error_vectors',700)
    summaries=[]
    for panel,cx in enumerate([455,1345]):
        cy=330;span=215;errors=[]
        f.text((cx,20),'误差矢量较大示例' if panel==0 else '误差矢量较小示例',38,bold=True,anchor='mt')
        for q in [-1,-.5,0,.5,1]:
            f.line([(cx-span,cy+q*span),(cx+span,cy+q*span)],GRID,2)
            f.line([(cx+q*span,cy-span),(cx+q*span,cy+span)],GRID,2)
        for j in range(5):
            for i in range(5):
                u=-1+i*.5;v=-1+j*.5
                if panel==0:
                    ex=.07+.05*u+.08*u*(u*u+v*v);ey=-.04+.04*v+.06*v*(u*u+v*v)
                else:
                    ex=.025*math.sin(1.7*i+.8*j);ey=.020*math.cos(.9*i+1.2*j)
                errors.append(math.hypot(ex,ey))
                x=cx+u*span;y=cy-v*span
                f.dot(x,y,5,GRAY)
                f.arrow((x,y),(x+ex*240,y-ey*240),RED if panel==0 else GREEN,4)
        summaries.append({'max_mm':max(errors),'rms_mm':math.sqrt(sum(e*e for e in errors)/len(errors))})
    f.text((900,605),'矢量长度采用相同放大比例  图上位移不等于真实光斑位移',32,GRAY,anchor='mt')
    f.text((900,655),'仅为解析构造的读图示例  不是本项目测量或校正结果',32,RED,anchor='mt')
    f.save()

    f=Figure('09_dynamic_tests',700)
    f.text((300,25),'直线起止与反向',37,bold=True,anchor='mt')
    f.text((900,25),'圆与不同速度',37,bold=True,anchor='mt')
    f.text((1500,25),'转角与连接段',37,bold=True,anchor='mt')
    for y in [220,350]:
        f.line([(90,y),(510,y)],GRID,5)
    f.arrow((145,220),(500,220),BLUE,6)
    f.arrow((465,350),(100,350),BLUE,6)
    f.line([(90,200),(90,240)],RED,4)
    f.text((300,435),'检查线段缺口  重叠\n与正反向位置差',31,anchor='mt')
    f.d.ellipse((725,145,1075,495),outline=GRID,width=6)
    points=[(900+175*math.cos(t/100*math.tau),320+155*math.sin(t/100*math.tau)) for t in range(101)]
    f.line(points,BLUE,6)
    f.text((900,535),'比较轮廓与闭合误差\n逐档改变速度',31,anchor='mt')
    f.line([(1270,460),(1500,460),(1500,170),(1720,170)],GRID,6)
    f.line([(1270,460),(1450,460)],BLUE,6)
    curve=[]
    for i in range(41):
        t=i/40*math.pi/2
        curve.append((1450+50*math.sin(t),410+50*math.cos(t)))
    f.line(curve,BLUE,6)
    f.line([(1500,410),(1500,170),(1720,170)],BLUE,6)
    f.text((1500,535),'检查圆角化  停留痕迹\n和轮廓偏差',31,anchor='mt')
    f.text((900,655),'灰色为设计图形  蓝色为可能的动态现象  均为示意',32,GRAY,anchor='mt')
    f.save()

    f=Figure('10_project_integration',840)
    f.box((45,40,505,200),'IFOV 控制台','人工命令与参数操作\nADS 非实时通信',size=34)
    f.box((45,335,505,495),'轨迹播放器','装载后的逐周期轨迹\n振镜局部坐标 单位 mm',size=34)
    f.box((680,190,1160,370),'统一坐标转换','现有 比例与零点\n待扩展 仿射与畸变映射',size=34)
    f.line([(505,120),(585,120),(585,280),(680,280)],BLUE,4)
    f.arrow((585,280),(680,280))
    f.line([(505,415),(585,415),(585,280)],BLUE,4)
    f.box((1320,190,1760,370),'运行检查','已验收版本  有效区域\n码值边界  状态与互锁',size=34)
    f.arrow((1160,280),(1320,280))
    f.box((1320,535,1760,690),'PDO 与振镜从站','EtherCAT → XY2-100\n从站输出给扫描头',size=34)
    f.arrow((1540,370),(1540,535))
    f.text((690,555),'校正系数应在作业开始时锁定\n运行中的版本保持一致\n外部测量另行完成几何验收',34,anchor='mt')
    f.text((900,775),'此图为推荐集成位置  完整多点校正功能尚未在当前项目实现',33,RED,anchor='mt')
    f.save()
    return summaries


def font(run,size=11,bold=False,color='000000',name='宋体'):
    run.font.name=name;run.font.size=Pt(size);run.bold=bold
    run.font.color.rgb=RGBColor.from_string(color)
    pr=run._element.get_or_add_rPr()
    el=pr.find(qn('w:rFonts'))
    if el is None:el=OxmlElement('w:rFonts');pr.append(el)
    for key in ['ascii','hAnsi','eastAsia','cs']:el.set(qn('w:'+key),name)


def p(doc,text='',size=11,bold=False,after=6,before=0,keep=False):
    item=doc.add_paragraph()
    item.paragraph_format.space_before=Pt(before)
    item.paragraph_format.space_after=Pt(after)
    item.paragraph_format.line_spacing=1.23
    item.paragraph_format.keep_with_next=keep
    font(item.add_run(text),size,bold)
    return item


def h(doc,title,level=1):
    item=doc.add_paragraph(style='Heading '+str(level))
    font(item.add_run(title),17 if level==1 else 12.5,True,name='微软雅黑')
    item.paragraph_format.space_before=Pt(5 if level==1 else 9)
    item.paragraph_format.space_after=Pt(8 if level==1 else 5)
    return item


def new_page(doc,title):
    doc.add_page_break()
    h(doc,title)


def picture(doc,name,caption,width=6.85):
    item=doc.add_paragraph()
    item.alignment=WD_ALIGN_PARAGRAPH.CENTER
    item.paragraph_format.space_before=Pt(3)
    item.paragraph_format.space_after=Pt(1)
    item.paragraph_format.keep_with_next=True
    r=item.add_run()
    shape=r.add_picture(str(ASSETS/(name+'.png')),width=Inches(width))
    shape._inline.docPr.set('descr',caption)
    cap=p(doc,caption,9,after=7)
    cap.alignment=WD_ALIGN_PARAGRAPH.CENTER


def table(doc,headers,rows,widths,size=10.3,center=(),vpad=85):
    t=doc.add_table(rows=1,cols=len(headers))
    t.alignment=WD_TABLE_ALIGNMENT.CENTER;t.autofit=False
    for col,w in zip(t.columns,widths):col.width=Inches(w)
    props=t._tbl.tblPr
    borders=OxmlElement('w:tblBorders')
    for edge in ['top','left','bottom','right','insideH','insideV']:
        el=OxmlElement('w:'+edge)
        for key,val in [('val','single'),('sz','5'),('color','D9D9D9')]:el.set(qn('w:'+key),val)
        borders.append(el)
    props.append(borders)
    marg=OxmlElement('w:tblCellMar')
    for edge,val in [('top',str(vpad)),('bottom',str(vpad)),('left','100'),('right','100')]:
        el=OxmlElement('w:'+edge);el.set(qn('w:w'),val);el.set(qn('w:type'),'dxa');marg.append(el)
    props.append(marg)
    for ri,values in enumerate([headers]+rows):
        row=t.rows[0] if ri==0 else t.add_row()
        trPr=row._tr.get_or_add_trPr()
        nr=OxmlElement('w:cantSplit');trPr.append(nr)
        if ri==0:
            repeat=OxmlElement('w:tblHeader');trPr.append(repeat)
        for ci,(cell,text,w) in enumerate(zip(row.cells,values,widths)):
            cell.width=Inches(w);cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'DCE9F1' if ri==0 else ('F4F7F9' if ri%2==0 else 'FFFFFF'))
            cell._tc.get_or_add_tcPr().append(sh)
            pp=cell.paragraphs[0]
            pp.paragraph_format.space_before=Pt(1);pp.paragraph_format.space_after=Pt(1)
            pp.paragraph_format.line_spacing=1.14
            pp.alignment=WD_ALIGN_PARAGRAPH.CENTER if ci in center else WD_ALIGN_PARAGRAPH.LEFT
            font(pp.add_run(str(text)),size,ri==0)
    p(doc,'',size=2,after=3)
    return t


# Native Word equations. Subscripts, fractions, radicals, and summation remain
# structured OMML and are verified in the rendered Word export.
def mr(text):
    r=OxmlElement('m:r');t=OxmlElement('m:t');t.text=text;r.append(t);return r


def sub(base,index):
    s=OxmlElement('m:sSub')
    e=OxmlElement('m:e');e.append(mr(base));s.append(e)
    b=OxmlElement('m:sub');b.append(mr(index));s.append(b);return s


def power(node,exponent):
    s=OxmlElement('m:sSup');e=OxmlElement('m:e');e.append(copy.deepcopy(node));s.append(e)
    q=OxmlElement('m:sup');q.append(mr(exponent));s.append(q);return s


def frac(top,bottom):
    f=OxmlElement('m:f')
    for tag,nodes in [('num',top),('den',bottom)]:
        e=OxmlElement('m:'+tag)
        for node in nodes:e.append(copy.deepcopy(node))
        f.append(e)
    return f


def radical(nodes):
    r=OxmlElement('m:rad');pr=OxmlElement('m:radPr')
    hidden=OxmlElement('m:degHide');hidden.set(qn('m:val'),'1');pr.append(hidden);r.append(pr)
    r.append(OxmlElement('m:deg'));e=OxmlElement('m:e')
    for node in nodes:e.append(copy.deepcopy(node))
    r.append(e);return r


def sigma(nodes):
    n=OxmlElement('m:nary');pr=OxmlElement('m:naryPr')
    char=OxmlElement('m:chr');char.set(qn('m:val'),'∑');pr.append(char);n.append(pr)
    for tag,text in [('sub','i = 1'),('sup','N')]:
        el=OxmlElement('m:'+tag);el.append(mr(text));n.append(el)
    e=OxmlElement('m:e')
    for node in nodes:e.append(copy.deepcopy(node))
    n.append(e);return n


def equation(doc,nodes):
    item=doc.add_paragraph();item.alignment=WD_ALIGN_PARAGRAPH.CENTER
    item.paragraph_format.space_before=Pt(3);item.paragraph_format.space_after=Pt(6)
    root=OxmlElement('m:oMathPara');math_el=OxmlElement('m:oMath')
    for node in nodes:math_el.append(copy.deepcopy(node))
    root.append(math_el);item._p.append(root)


def link(doc,label,url):
    pp=doc.add_paragraph();pp.paragraph_format.space_after=Pt(5)
    rel=pp.part.relate_to(url,RT.HYPERLINK,is_external=True)
    hy=OxmlElement('w:hyperlink');hy.set(qn('r:id'),rel)
    run=OxmlElement('w:r');pr=OxmlElement('w:rPr')
    color=OxmlElement('w:color');color.set(qn('w:val'),'215C79');pr.append(color)
    fonts=OxmlElement('w:rFonts');fonts.set(qn('w:eastAsia'),'宋体');pr.append(fonts)
    sz=OxmlElement('w:sz');sz.set(qn('w:val'),'21');pr.append(sz)
    run.append(pr);text=OxmlElement('w:t');text.text=label;run.append(text)
    hy.append(run);pp._p.append(hy)


def make_document(summaries):
    doc=Document()
    section=doc.sections[0]
    section.page_width=Inches(8.5);section.page_height=Inches(11)
    section.top_margin=Inches(.66);section.bottom_margin=Inches(.65)
    section.left_margin=Inches(.78);section.right_margin=Inches(.78)
    section.header_distance=Inches(.27);section.footer_distance=Inches(.28)
    for name in ['Normal','Title','Subtitle','Heading 1','Heading 2','Heading 3','Header','Footer','Caption']:
        s=doc.styles[name];s.font.name='宋体';s.font.size=Pt(11)
        s.font.color.rgb=RGBColor(0,0,0)
        pr=s.element.get_or_add_rPr();ff=OxmlElement('w:rFonts')
        ff.set(qn('w:eastAsia'),'宋体');pr.append(ff)
        for b in s.element.xpath('.//w:pBdr'):
            b.getparent().remove(b)
    doc.styles['Normal'].paragraph_format.line_spacing=1.23
    doc.styles['Normal'].paragraph_format.space_after=Pt(6)
    hdr=section.header.paragraphs[0]
    font(hdr.add_run('二维振镜校正流程与验收指南'),9)
    hdr.alignment=WD_ALIGN_PARAGRAPH.RIGHT
    footer=section.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
    font(footer.add_run('第 '),9)
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');footer._p.append(field)
    font(footer.add_run(' 页'),9)
    doc.core_properties.title='二维振镜校正流程与验收指南'
    doc.core_properties.subject='固定工作平面下的二维振镜标定 校正与独立验收'
    doc.core_properties.author='IFOV 项目文档'
    doc.core_properties.keywords='振镜 校正 标定 XY2-100 TwinCAT 视场 几何误差'

    title=doc.add_paragraph(style='Title')
    font(title.add_run('二维振镜校正流程与验收指南'),25,True,name='微软雅黑')
    title.paragraph_format.space_after=Pt(9)
    p(doc,'适用于单套 XY 扫描头与固定工作平面',12,bold=True)
    p(doc,'版本 1.0    编制日期 2026年11月15日',9.5,after=11)
    p(doc,'振镜校正的目标，是让给定的毫米坐标准确落在工作平面上。通用做法是固定装置与测量条件，采集“指令码值与实际位置”的对应数据，计算校正映射，再用未参与拟合的新点和实际轨迹验证。')
    p(doc,'你目前已有一套 ZB2D10G、场镜，并能测量光斑位置，具备开展单振镜静态几何标定的条件。长轴与振镜的联合坐标校正，可在长轴接入后另行进行。')
    picture(doc,'01_coordinate_chain','图 1 目标位置 指令码值和实测位置之间的关系')
    table(doc,['工作内容','回答的问题','本指南范围'],[
        ['通信与协议检查','命令是否被正确接收和输出','校正前置条件'],
        ['静态几何校正','停稳后的位置和尺寸是否准确','主要内容'],
        ['动态与出光时序验证','运动中的轮廓和标记是否正确','静态验收后进行'],
        ['伺服内部整定','电机环路是否稳定与快速','按厂商程序另行处理']
    ],[1.5,2.7,2.7])
    p(doc,'阅读路径：总流程见第 2 节；采点与拟合见第 5 至 7 节；验收见第 8 至 9 节；本项目接入见第 10 节；现场记录表见第 12 节。',10)

    new_page(doc,'2 通用校正流程')
    p(doc,'校正是一个测量和验证的循环。先建立可信的测量结果，再计算控制参数；验收不通过时，应根据误差形态定位原因，避免反复增加拟合阶数。')
    picture(doc,'02_workflow','图 2 从准备到归档的校正闭环',6.1)
    table(doc,['阶段','应保留的结果'],[
        ['准备与初标','硬件标识 工作面高度 坐标定义 有限测试范围'],
        ['数据采集与拟合','原始指令 实测位置 测量图像 模型和参数'],
        ['独立验收与部署','验证点误差 有效区域 参数版本 运行边界']
    ],[1.7,5.2],size=10.3)
    p(doc,'行业校正方案也采用测试图形、实际测量、更新校正数据和再次验证的循环。[1] 本指南中的九点、二十五点和后续试验顺序，是便于工程实施的建议，点数不构成统一强制标准。',10.5)

    new_page(doc,'3 固定光学和机械条件')
    p(doc,'校正参数属于确定的扫描头、场镜、光路和工作平面组合。开始前记录装配状态，并按厂商要求完成预热。工作面应与设定的焦平面及安装基准一致；焦距标称值不能直接代替实际工作距离。')
    p(doc,'按设备规程确认中心聚焦状态，并检查边缘聚焦与工作面平面度。若某处明显离焦，先处理光学安装或缩小有效区域；XY 位置映射本身不能修复离焦。',10.5)
    picture(doc,'03_fixed_plane','图 3 固定扫描头 场镜 工作平面与测量装置的关系')
    table(doc,['条件','现场确认内容'],[
        ['设备与光学配置','扫描头标识 场镜型号 波长 光路状态'],
        ['安装与高度','支架固定 工作面高度和倾角 基准点'],
        ['测量基准','标尺或网格尺寸 精度说明 与测量平面共面'],
        ['输出与边界','协议及轴对应 已确认中位 允许测试区域'],
        ['环境与稳定性','预热状态 环境温度 采集期间的中心漂移']
    ],[1.5,5.4])
    p(doc,'使用加工激光采集标记时，按设备规程使用封闭防护、联锁及适配的测量设施；先关闭加工光完成通信与方向检查。可见定位光可用于预校准，最终仍应在实际加工光路和工作面上复验。',10.5)

    new_page(doc,'4 先验证测量系统')
    p(doc,'测量系统会把自己的误差带入振镜校正。无论采用标尺、相机还是影像测量设备，都先用已知尺寸检查量程、比例、原点和重复性，再测量振镜输出。')
    table(doc,['测量方式','适合的阶段','需要控制的误差'],[
        ['标尺或网格人工读数','方向确认和粗标定','刻度精度 视差 光斑中心判读'],
        ['固定相机或手机','采点与标记位置提取','镜头畸变 透视 共面关系 分辨率'],
        ['平板扫描已加工试片','平面标记的离线测量','扫描比例 方向性失真 试片放置'],
        ['影像测量或测量显微镜','精细验收与复核','设备校准 定位基准 拼接和重复性']
    ],[1.55,2.05,3.3])
    picture(doc,'04_measurement','图 4 图像测量映射与振镜控制校正必须分别验证')
    h(doc,'图像测量的处理顺序',2)
    p(doc,'使用相机时，先校准镜头并去除径向、切向畸变，再利用同一平面上已知坐标的基准点建立图像到毫米的映射。平面透视变换不能替代镜头畸变校正。[3][4]')
    p(doc,'测量定位采用同一种规则，例如标记十字的交点或统一算法提取的中心。保留原图、曝光和识别结果；不要混用光斑边缘、烧蚀斑边缘和图形交点。')
    p(doc,'在记录表中写明测量不确定度或可辨认范围，并在验收前约定判定规则。测量误差接近允许误差时，应先改善测量，再解释振镜的拟合结果。')

    new_page(doc,'5 确认方向 零点和基础比例')
    picture(doc,'05_distortions','图 5 常见几何误差的夸大示意')
    p(doc,'先从已确认的中位附近进行小范围试验，保持另一轴不变，分别增加和减少 X、Y 指令。确认哪一轴在移动、移动方向是否符合坐标定义，并重复返回中心观察漂移。码值零点、扫描头机械中位和工作坐标原点必须分别确认。')
    p(doc,'当两轴近似对齐、交叉影响很小时，可先采用每轴独立的比例和零点模型。这里 q 为指令码值，x 为实测毫米坐标，比例单位为码值每毫米。')
    equation(doc,[sub('q','x'),mr(' = '),sub('s','x'),mr(' x + '),sub('z','x')])
    equation(doc,[sub('s','x'),mr(' = '),frac([sub('q','2'),mr(' − '),sub('q','1')],[sub('x','2'),mr(' − '),sub('x','1')]),mr('     '),sub('z','x'),mr(' = '),sub('q','1'),mr(' − '),sub('s','x'),mr(' '),sub('x','1')])
    p(doc,'计算示例：q₁ = −1000、q₂ = 1000，实测 x₁ = −9.8 mm、x₂ = 10.2 mm，则比例为 100 码值/mm，零点为 −20 码值。这组数字仅解释公式，不是本机参数，也不是推荐点动范围。',10.3)
    p(doc,'实际计算宜使用多个点做最小二乘拟合。若改变 X 指令时 Y 明显变化，先检查轴对应和安装，再考虑完整仿射模型；单独修改两个比例不能描述旋转与非正交误差。',10.3)

    new_page(doc,'6 采集九点和多点数据')
    p(doc,'首次没有可靠毫米映射时，可在已核实的有限码值范围内建立采点网格，记录每个指令对应的实测坐标。获得初步映射后，再按期望的物理视场布局新目标点，逐步扩大覆盖范围。')
    picture(doc,'06_sampling_grids','图 6 初标定网格和独立验证点布局示意')
    h(doc,'每个点如何采集',2)
    p(doc,'记录指令并移动到目标，确认输出稳定后，按已验证的测量方式读取光斑或短时测试标记的位置。稳定等待时间由实际响应和重复性确定，不直接把产品页的响应时间当成全系统等待时间。')
    p(doc,'每组采点之间复测中心和若干边缘点；改变到达方向做重复测量。若中心随时间持续漂移，或同一命令结果显著分散，先排查预热、固定、测量和通信，再继续拟合。')
    table(doc,['字段','单位或取值','记录目的'],[
        ['point_id 与 role','编号 fit 或 validate','区分拟合点与独立验证点'],
        ['qx 与 qy','码值','完整保存实际发送的指令'],
        ['measured_x 与 measured_y','mm','同一坐标系下的实测位置'],
        ['target_x 与 target_y','mm 可空','初次码值采点可空 验证时必填'],
        ['时间 方向 重复号 图像编号','原始记录','识别漂移和追溯测量过程']
    ],[2.25,1.75,2.9],size=10)
    p(doc,'九点适合初步比例、偏移和仿射检查。更密的点阵用于识别位置相关误差，点数应与模型参数数量、误差变化及测量能力相适应。',10.3)

    new_page(doc,'7 拟合从目标毫米到指令码值的映射')
    p(doc,'控制端最终需要的是“目标位置输入，指令码值输出”。可以直接用实测位置拟合到指令码值，也可先建立正向系统模型再求逆。非线性模型的反向关系不能通过简单取倒数获得。')
    picture(doc,'07_forward_inverse','图 7 采集方向与控制所需映射方向的区别')
    table(doc,['模型','能描述的主要误差','采用条件'],[
        ['独立比例与零点','平移 X/Y 比例和方向','交叉影响可忽略'],
        ['二维仿射','平移 比例 旋转 非正交','线性耦合明显且残差无强烈弯曲'],
        ['低阶多项式','平滑的位置相关畸变','覆盖充分 并通过独立验证'],
        ['二维查表与插值','局部变化的误差场','网格足够密 插值连续且边界可控']
    ],[1.45,3.25,2.2],size=10.3)
    p(doc,'完整仿射模型包含交叉项，能把安装旋转等因素纳入坐标转换。系数由同一组二维数据共同求解。')
    equation(doc,[sub('q','x'),mr(' = '),sub('a','11'),mr(' x + '),sub('a','12'),mr(' y + '),sub('b','x')])
    equation(doc,[sub('q','y'),mr(' = '),sub('a','21'),mr(' x + '),sub('a','22'),mr(' y + '),sub('b','y')])
    p(doc,'拟合前统一单位，检查错点、异常值和几何分布；剔除数据必须记录理由。对坐标进行适当归一化，防止数值尺度差异造成病态。不要用更高阶模型去吸收随机噪声或时间漂移。',10.5)
    p(doc,'部署前检查有效区域内的连续性、单值性、局部方向与增益，检查码值越界和整数化误差。校正范围应取测量覆盖区域与允许输出区域的交集，区域外命令拒绝执行；不依靠默默限幅获得合格结果。',10.5)

    new_page(doc,'8 用新命令完成独立静态验收')
    p(doc,'拟合完成后，另选未参与计算的位置，利用新映射发送命令，再实际测量。验证点覆盖中心、边缘、角部及网格间隙，并包含重复到达和不同方向到达。仅重新计算原始点的残差，不构成设备验收。')
    p(doc,'统一采用误差等于“实测减目标”的约定。[5] 每个点先保留 X/Y 分量，再计算平面位置误差。')
    equation(doc,[sub('e','x,i'),mr(' = '),sub('m','x,i'),mr(' − '),sub('t','x,i'),mr('     '),sub('e','y,i'),mr(' = '),sub('m','y,i'),mr(' − '),sub('t','y,i')])
    equation(doc,[
        sub('e','i'),mr(' = '),
        radical([power(sub('e','x,i'),'2'),mr(' + '),power(sub('e','y,i'),'2')]),
        mr('     '),sub('E','RMS'),mr(' = '),
        radical([frac([mr('1')],[mr('N')]),sigma([power(sub('e','i'),'2')])])
    ])
    picture(doc,'08_error_vectors','图 8 误差矢量图的读图示例 不代表本设备性能',6.4)
    table(doc,['验收项','应报告的结果'],[
        ['位置与尺寸','最大位置误差 RMS X/Y 偏差 边缘误差'],
        ['重复性与稳定性','重复到达离散程度 中心漂移 正反向差异'],
        ['有效范围与判定','实际覆盖区域 测量不确定度 预先约定的阈值']
    ],[1.7,5.2],size=10.2)
    p(doc,'合格阈值由加工需求和测量能力事先确定，不能用拟合结果反推一个容易通过的标准。通过时保存原始数据、校正前后独立测量结果、参数版本和适用条件；不通过则根据误差形态返回对应步骤。',10.5)

    new_page(doc,'9 静态合格后验证动态轨迹与出光时序')
    p(doc,'静态校正解决停稳后的空间位置。连续加工还会受轨迹速度、加速度、扫描头响应、从站输出节拍及激光开关时序影响。应先确认静态模型，再逐档提高运行速度；每次只改变有依据的一组参数。')
    picture(doc,'09_dynamic_tests','图 9 直线 圆和转角用于检查不同动态现象')
    table(doc,['图样或动作','主要观察量','优先检查方向'],[
        ['正反向直线','起止缺口 重叠 位置差','激光时序与到达方向'],
        ['圆与闭合图形','径向误差 闭合误差 随速度变化','跟随响应与插补节拍'],
        ['直角和连续圆弧','转角偏差 停留痕迹 连接连续性','速度规划与响应限制'],
        ['空跳后立即标记','首段位置与标记完整性','稳定等待与开光时序']
    ],[1.45,2.75,2.7],size=10.3)
    p(doc,'对近似匀速且可近似为纯延迟的段，时延 τ 对应的沿程偏差可估为速度 v 与 τ 的乘积。这只能用于估算，转角、加减速和振荡不能统一按一个延迟修正。')
    equation(doc,[mr('Δs ≈ v τ')])
    p(doc,'标记外观还会受材料、功率、脉冲和光斑影响。把几何位置、运动时序与工艺参数分别记录；激光器的内部“正在出光”状态位不能代替光学响应测量。')

    new_page(doc,'10 在现有 IFOV 和 TwinCAT 项目中应用')
    p(doc,'几何校正适合放在“振镜局部毫米坐标转换为指令码值”的位置。人工点动与轨迹播放应使用同一套校正定义，并在作业开始时锁定版本。SVG 几何数据保留物理含义，校正跟随具体扫描头和场镜配置。')
    picture(doc,'10_project_integration','图 10 本项目推荐的校正集成位置')
    table(doc,['项目项','当前文件能够确认的状态'],[
        ['毫米换算','已有 X/Y 独立比例和零点换算'],
        ['参数单位','lrGalvoScaleX/Y 为码值/mm 零点为码值'],
        ['运行许可','毫米调试要求工程确认和校正确认标志'],
        ['尚需开发','受限原始码值标定 采点导入 仿射/畸变拟合与验收'],
        ['反馈含义','ACK 和帧计数反映通信 不提供光斑毫米位置']
    ],[1.5,5.4],size=10.2)
    p(doc,'当前参数不能表示交叉项或完整非线性视场校正。不要通过直接设置校正已确认标志来代替采点和验收。初次采点应有单独的受限码值模式，明确中位、边界与允许状态。',10.3)
    p(doc,'ZB2D10G 官方页面列出 XY2-100 输入协议。[6] 本项目的有符号 PDO 数值、中位与最终 XY2 编码关系仍应按实际烧录版本核对；通信成功不等于坐标映射正确。本节依据文件静态检查，不表示已经完成上机校正。',10.3)

    new_page(doc,'11 排查误差并维护校正版本')
    table(doc,['现象','优先排查','建议处置'],[
        ['整体位置平移','原点 工作台基准 零点漂移','核对基准后更新偏移'],
        ['尺寸整体偏大或偏小','码值/mm 单位 高度或镜头变化','复核高度和比例'],
        ['图形旋转或成斜四边形','轴对应 安装角度 交叉耦合','核对接线后采用仿射关系'],
        ['中心准确 边缘弯曲','视场畸变 测量镜头畸变','先验证测量 再评估非线性模型'],
        ['同点重复结果分散','固定 温漂 测量噪声 输出不稳','暂停拟合 先恢复可重复状态'],
        ['慢速合格 高速变差','跟随响应 周期输出 运动限制','做动态测试 调整规划与时序'],
        ['照片畸变 尺量正常','相机镜头 透视 共面关系','重建测量坐标映射'],
        ['边缘输出饱和或越界','校正区域与输出范围不匹配','缩小有效区域或拒绝越界点']
    ],[1.7,2.65,2.55],size=10.4)
    h(doc,'什么时候需要重新检验',2)
    p(doc,'更换扫描头、场镜或光路元件，调整工作距离、安装角度或基准，改变实际波长条件，或更新涉及编码和坐标换算的固件后，重新做基准检查和独立验证。根据影响范围决定局部复验还是完整重标。')
    p(doc,'长期使用时定期复测中心与边缘参考点。若参考点超过约定漂移阈值，或环境与预热条件不再满足记录条件，应暂停采用原验收结论。')
    h(doc,'每个正式版本保留哪些文件',2)
    p(doc,'保留原始采点表、测量图像、相机或量具校准记录、拟合方法和系数、有效区域、独立验收数据，以及控制端与固件版本。参数配置使用唯一编号和摘要，启用前校验与硬件配置是否匹配。')
    p(doc,'版本库可只保留当前启用的参数入口，历史参数和报告通过 Git 历史或标签追溯。更换参数时，应能同时恢复与它对应的代码和适用条件。')

    new_page(doc,'12 现场采点与验收记录表')
    p(doc,'下表为可填写模板，留空项均表示待实测；填入内容并不自动构成合格结论。首次九点用于初标，独立验证使用另外选择的新目标位置。',10.4)
    p(doc,'扫描头与场镜标识 ____________________    波长 ______    固件版本 ______',10.5)
    p(doc,'工作面高度与基准 __________________    有效区域 __________________',10.5)
    p(doc,'测量方法 日期与预热 __________________    参数版本与人员 __________',10.5)
    h(doc,'初标采点记录',2)
    table(doc,['点号','qx 码值','qy 码值','实测 X mm','实测 Y mm'],[
        [str(i),'________','________','________','________'] for i in range(1,10)
    ],[.6,1.55,1.55,1.6,1.6],size=10,center=(0,1,2,3,4),vpad=45)
    h(doc,'独立验证结果摘要',2)
    table(doc,['项目','预定要求','实测结果'],[
        ['验证点数与覆盖位置','________________','________________'],
        ['最大位置误差 与 RMS','________________','________________'],
        ['重复性 与中心漂移','________________','________________'],
        ['测量不确定度 与判定规则','________________','________________'],
        ['动态图形与运行速度','________________','________________']
    ],[2.5,2.2,2.2],size=10,vpad=45)
    p(doc,'结论 __________    有效条件 ____________________    审核与日期 __________',10.4)
    p(doc,'附件应另列逐点目标坐标、实际发送码值、实测坐标、误差分量、重复测量及原始图像编号。保存原始数据，不用汇总数值替代采点表。',10.2)

    new_page(doc,'13 资料来源与本项目文件依据')
    p(doc,'以下为编制时查阅的厂商与官方技术资料，访问日期为 2026年11月15日。文中点数安排、模型选择顺序与记录表为工程实施建议，应结合设备手册、实际误差和测量能力调整。',10.5)
    references=[
        ('[1] SCANLAB  Image Field Calibration','https://www.scanlab.de/en/service/glossary/image-field-calibration','说明测试图形 测量 个体校正与再次验证的基本过程。'),
        ('[2] SCANLAB  CALsheet 校正方法说明','https://www.scanlab.de/en/news-events/press-releases/smartphones-improve-laser-processing-quality','展示网格基准结合拍照或扫描测量的厂商方案。'),
        ('[3] OpenCV  Camera Calibration','https://docs.opencv.org/4.13.0/dc/dbb/tutorial_py_calibration.html','用于区分相机的径向和切向畸变及其校准。'),
        ('[4] OpenCV  Homography and Perspective Correction','https://docs.opencv.org/4.13.0/d9/dab/tutorial_homography.html','说明共面坐标之间的投影关系及透视校正。'),
        ('[5] RAYLASE  FieldCorrection ApplyErrors','https://software.raylase.de/rpi/RAYLASE/RAYGUIDE/SDKManual/html/f1aaeb5f-7a38-ad80-b621-f9c879f011e4.htm','用于核对误差采用实际值减期望值的符号约定。'),
        ('[6] 智博泰克  ZB2D10G 产品页面','https://www.zhibo-tech.com/pd.jsp?id=256','用于核对具体型号的 XY2-100 输入协议。')]
    for label,url,note in references:
        link(doc,label,url)
        p(doc,note,10,after=9)
    h(doc,'本项目静态文件核对范围',2)
    local=[
        ('主站/IFOV控制台/plc/POU/MAIN_IFOV_CONSOLE.st','第 77 至 103 行附近为毫米调试许可 比例零点换算与码值边界检查。'),
        ('主站/IFOV控制台/plc/POU/MAIN_IFOV.st','轨迹输出使用锁定的 stActiveConfig 完成当前比例零点换算。'),
        ('主站/TwinCAT轨迹播放器/plc/DUT/ST_IFOV_Config.st','定义比例 零点 边界和校正确认标志的单位与默认值。')]
    for path,note in local:
        p(doc,path,9.4,bold=True,after=3)
        p(doc,note,10,after=7)
    p(doc,'本文图示均为自绘。数字和误差矢量均明确标注为演示；实际设备的采点结果与验收结论应另行测量记录。',10.2)
    # Source [2] is cited here as a measurement-method reference, not as an
    # accuracy claim or compatibility claim for our custom control stack.
    for pp in doc.paragraphs:
        if pp.text.startswith('测量系统会把自己的误差'):
            font(pp.add_run(' 网格基准结合图像测量的厂商实例见资料 [2]。'),11)
            break
    DOCX.parent.mkdir(parents=True,exist_ok=True)
    PDF.parent.mkdir(parents=True,exist_ok=True)
    doc.save(DOCX)
    sources={}
    for path,_ in local:
        source=ROOT/path
        sources[path]=hashlib.sha256(source.read_bytes()).hexdigest()
    evidence={
        'title':doc.core_properties.title,'date':'2026-11-15',
        'docx':str(DOCX),'pdf_expected':str(PDF),
        'figures':len(list(ASSETS.glob('*.png'))),
        'tables':len(doc.tables),
        'native_equations':len(doc.element.xpath('.//m:oMath')),
        'web_sources':[{'title':a,'url':b} for a,b,_ in references],
        'local_source_sha256':sources,
        'illustrative_vector_statistics_not_measured':summaries,
        'hardware_actions':[]}
    (WORK/'build_evidence.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:evidence[k] for k in ['docx','figures','tables','native_equations']},ensure_ascii=False))


if __name__=='__main__':
    make_document(make_figures())
