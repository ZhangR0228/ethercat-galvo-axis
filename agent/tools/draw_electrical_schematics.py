from pathlib import Path
import csv, json, math, html, zipfile
import pymupdf as fitz

ROOT = next(p for p in Path(__file__).resolve().parents if (p / '文件目录大纲').exists())
OUT = ROOT / '多从站联合调试' / '实验硬件布置图' / '电气图' / '标准电气接线图'
SRC = OUT
QA = ROOT / 'agent' / 'tmp' / 'pdfs' / 'electrical_schematics'
for folder in (OUT, SRC, QA): folder.mkdir(parents=True, exist_ok=True)
MM = 72 / 25.4
FONT_PATH = r'C:\Windows\Fonts\simhei.ttf'
FONT = fitz.Font(fontfile=FONT_PATH)
DOC = fitz.open()
WIRES = []
PAGES = []
BLACK = (0, 0, 0)

def wire_record(number, source, target, net, note=''):
    WIRES.append([number, source, target, net, note])

class Sheet:
    def __init__(self, n, title):
        self.n, self.title = n, title
        self.p = DOC.new_page(width=420*MM, height=297*MM)
        self.p.insert_font(fontname='hei', fontfile=FONT_PATH)
        self.svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="420mm" height="297mm" viewBox="0 0 420 297">', '<rect width="420" height="297" fill="white"/>']
        self.rect(10, 10, 400, 277, width=.45)
        self.rect(16, 16, 388, 265, width=.25)
        for i in range(10):
            x = 16 + (i+.5)*38.8
            self.txt(x, 14, str(i+1), 2.5, 'center')
        for i, c in enumerate('ABCDEF'):
            self.txt(13, 36+i*36.2, c, 2.5, 'center')
            self.txt(407, 36+i*36.2, c, 2.5, 'center')
        self.line(16, 261, 404, 261, .4)
        self.txt(21, 25, title, 4.5)
        self.txt(399, 24, 'A3 / 单位:mm / R0 审阅稿', 2.7, 'right')
        self.line(235, 261, 235, 281)
        self.line(340, 261, 340, 281)
        self.line(380, 261, 380, 281)
        self.txt(20, 267, 'IFOV 激光 / 振镜 / EtherCAT运动系统', 3.2)
        self.txt(20, 274, '依据V1.2；单一24V来源；实物端子与保护选型待复核', 2.6)
        self.txt(239, 267, '图号 IFOV-EL-%03d' % n, 3.1)
        self.txt(239, 275, title, 2.5)
        self.txt(344, 267, '2026-11-13', 2.6)
        self.txt(344, 275, '校审: 待核', 2.6)
        self.txt(384, 268, 'E%02d/06' % n, 3.0)
        self.txt(384, 276, 'R0', 2.7)
        PAGES.append(self)

    def txt(self, x, y, s, size=2.7, align='left'):
        s = str(s)
        w = FONT.text_length(s, fontsize=size*MM)/MM
        if align == 'center': x -= w/2
        elif align == 'right': x -= w
        self.p.insert_text((x*MM, y*MM), s, fontsize=size*MM, fontname='hei', color=BLACK)
        self.svg.append(f'<text x="{x:.3f}" y="{y:.3f}" font-size="{size}" font-family="SimHei,Microsoft YaHei,sans-serif" fill="black">{html.escape(s)}</text>')
        if x < 16 or x+w > 404.5 or y < 10 or y > 281:
            if len(s) != 1:
                print('TEXT CHECK', self.n, round(x,1), round(y,1), round(w,1), s)

    def line(self, x1, y1, x2, y2, width=.25, dash=False):
        d = '[3 2] 0' if dash else None
        self.p.draw_line((x1*MM,y1*MM),(x2*MM,y2*MM), color=BLACK, width=width*MM, dashes=d)
        self.svg.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="black" stroke-width="{width}"'+(' stroke-dasharray="1.2 .8"' if dash else '')+'/>')

    def path(self, points, width=.25, dash=False):
        for a,b in zip(points,points[1:]): self.line(*a,*b,width,dash)

    def rect(self,x,y,w,h,width=.25,dash=False):
        for a,b in [((x,y),(x+w,y)),((x+w,y),(x+w,y+h)),((x+w,y+h),(x,y+h)),((x,y+h),(x,y))]: self.line(*a,*b,width,dash)

    def circle(self,x,y,r=.9,fill=False):
        self.p.draw_circle((x*MM,y*MM),r*MM,color=BLACK,fill=BLACK if fill else (1,1,1),width=.2*MM)
        self.svg.append(f'<circle cx="{x}" cy="{y}" r="{r}" stroke="black" stroke-width=".2" fill="'+('black' if fill else 'white')+'"/>')

    def dot(self,x,y): self.circle(x,y,.65,True)
    def term(self,x,y,label='',side='top'):
        self.circle(x,y,1.05)
        if label: self.txt(x, y-2 if side=='top' else y+4, label,2.35,'center')

    def fuse(self,x,y,tag):
        self.line(x-5,y,x-3,y); self.rect(x-3,y-1.5,6,3); self.line(x-3,y,x+3,y); self.line(x+3,y,x+5,y)
        self.txt(x,y-3,tag,2.5,'center')

    def earth(self,x,y,tag='PE'):
        self.line(x,y,x,y+3); self.line(x-3,y+3,x+3,y+3); self.line(x-2,y+4.5,x+2,y+4.5); self.line(x-1,y+6,x+1,y+6)
        self.txt(x+4,y+5,tag,2.4)

    def net(self,x,y,name,ref='',direction='right'):
        if direction=='right':
            self.path([(x-3,y-1.5),(x,y),(x-3,y+1.5)])
            self.txt(x-4,y-2,name,2.5,'right')
            if ref: self.txt(x-4,y+4,ref,2.2,'right')
        else:
            self.path([(x+3,y-1.5),(x,y),(x+3,y+1.5)])
            self.txt(x+4,y-2,name,2.5)
            if ref: self.txt(x+4,y+4,ref,2.2)

    def box(self,x,y,w,h,tag,description='',dash=False):
        self.rect(x,y,w,h,.3,dash)
        self.txt(x+w/2,y+5,tag,3.3,'center')
        if description: self.txt(x+w/2,y+10,description,2.55,'center')

    def note(self,x,y,lines,size=2.6,leading=4.5):
        for i,t in enumerate(lines): self.txt(x,y+i*leading,t,size)

    def table(self,x,y,widths,rows,height=5.2):
        w=sum(widths); self.rect(x,y,w,height*len(rows))
        xx=x
        for ww in widths[:-1]: xx+=ww; self.line(xx,y,xx,y+height*len(rows))
        for i,row in enumerate(rows):
            if i: self.line(x,y+i*height,x+w,y+i*height,.18)
            xx=x
            for ww,s in zip(widths,row):
                fs=2.45
                while FONT.text_length(str(s),fontsize=fs*MM)/MM > ww-3 and fs>1.9: fs-=.1
                self.txt(xx+1.5,y+i*height+3.7,s,fs)
                xx+=ww

def page1():
    s=Sheet(1,'交流输入、唯一24V电源与24V分线器')
    s.txt(24,39,'X0  三孔220V AC输入',3.1)
    for y,tag,wire in [(60,'L','100'),(72,'N','101'),(84,'PE','PE01')]:
        s.term(26,y,tag); s.line(27,y,54 if tag!='PE' else 110,y)
        s.txt(34,y-2,wire,2.3)
    # Two-pole switch. PE does not pass through it.
    for y in (60,72):
        s.circle(55,y,.75); s.circle(65,y,.75); s.line(55,y,63,y-4); s.line(66,y,90 if y==60 else 100,y)
    s.line(60,55,60,74,.18,True)
    s.txt(58,48,'QF1 / 2P',2.9,'center'); s.txt(58,52,'额定与保护待选',2.3,'center')
    s.line(90,60,90,140); s.line(100,72,100,152); s.line(110,84,110,216)
    s.txt(87,110,'L',2.4,'right'); s.txt(98,110,'N',2.4,'right'); s.txt(108,110,'PE',2.4,'right')
    s.box(125,51,70,44,'P1','AC220V / DC24V  唯一来源')
    s.box(125,131,70,48,'P2','AC220V / DC +15V/0V/-15V')
    for yy in (60,140):
        s.dot(90,yy); s.line(90,yy,110,yy); s.fuse(116,yy,'FU1' if yy==60 else 'FU2'); s.line(121,yy,125,yy)
        s.term(125,yy); s.txt(128,yy+3,'L',2.4)
    for yy in (72,152):
        s.dot(100,yy); s.line(100,yy,125,yy); s.term(125,yy); s.txt(128,yy+3,'N',2.4)
    for yy in (84,164):
        s.dot(110,yy); s.line(110,yy,125,yy); s.term(125,yy); s.txt(128,yy+3,'FG',2.4)
    # Separate 24 V and 0 V bridged terminal rows.
    for yy,lab in [(60,'+24V'),(72,'0V')]:
        s.term(195,yy); s.txt(191,yy-2,lab,2.4,'right'); s.line(195,yy,245,yy); s.term(245,yy,'1' if yy==60 else '2')
    s.line(245,60,255,60); s.line(255,60,255,190)
    s.line(245,72,270,72); s.line(270,72,270,200)
    s.rect(239,49,48,158,.2,True); s.txt(263,44,'X24 分线器',3.2,'center')
    s.txt(253,56,'+',2.8); s.txt(268,69,'0V',2.4)
    branches=[(90,3,'FU24.1','24L+','A3 激光器 / E03'),(120,5,'FU24.2','24C+','U1 DC/DC / E02'),(150,7,'FU24.3','24A+','A5 CL3B / E05'),(180,9,'FU24.4','24B+','A6 DM3B / E05')]
    for y,t,fu,net,ref in branches:
        s.dot(255,y); s.line(255,y,280,y); s.term(280,y,str(t)); s.line(281,y,305,y); s.fuse(311,y,fu); s.line(316,y,397,y); s.net(397,y,net,ref)
        s.dot(270,y+10); s.line(270,y+10,280,y+10); s.term(280,y+10,str(t+1)); s.line(281,y+10,397,y+10); s.net(397,y+10,'0V',ref)
        s.txt(292,y-2,str(200+t),2.2)
        wire_record('W'+str(200+t),f'X24:{t} / {fu}',ref.split(' / ')[0],net,'24V已由用户确认；保护规格待选')
        wire_record('W'+str(201+t),f'X24:{t+1}',ref.split(' / ')[0]+' DC-', '0V')
    for yy,net in [(140,'P15'),(152,'M0'),(164,'N15')]:
        s.term(195,yy); s.line(195,yy,227,yy); s.net(227,yy,net,'X15 / E02')
    s.line(110,216,197,216); s.term(137,216,'XPE'); s.earth(197,216,'机壳/底板PE')
    s.note(22,236,['1. X24桥接：1-3-5-7-9为+24V；2-4-6-8-10为0V，两组不得互连。',
                   '2. 全部24V支路只来自P1。P1容量、QF1与FU规格按总负载及导线选型。',
                   '3. PE直接进入XPE/FG，不经开关或熔断器；N与PE不在本图短接。',
                   '4. 端子编号为项目编号；插座孔位、电源端子位置按实物L/N/FG标识。'],2.6,5)
    for no,a,b,n in [('W100','X0:L','QF1:L','L'),('W101','X0:N','QF1:N','N'),('W102','QF1:L出','P1:L / FU1','L'),('W103','QF1:N出','P1:N','N'),('W104','QF1:L出','P2:L / FU2','L'),('W105','QF1:N出','P2:N','N'),('W200','P1:+24V','X24:1','+24V'),('W201','P1:0V','X24:2','0V')]: wire_record(no,a,b,n)

def page2():
    s=Sheet(2,'5V逻辑配电与振镜双电源配电')
    s.box(30,52,61,48,'U1','DC/DC 24V -> 5V，非隔离')
    for y,lab in [(65,'24C+'),(80,'0V')]:
        s.line(19,y,30,y); s.term(30,y); s.net(19,y,lab,'E01','left')
    for y,lab in [(65,'+5V'),(80,'0V')]: s.term(91,y); s.txt(88,y-2,lab,2.5,'right')
    s.line(91,65,130,65); s.line(91,80,145,80); s.term(119,65,'X5:1'); s.term(119,80,'X5:2')
    s.line(130,45,130,220); s.line(145,45,145,225)
    s.dot(130,65); s.dot(145,80)
    s.rect(124,39,46,190,.2,True); s.txt(147,35,'X5  5V分线器',3.0,'center')
    targets=[('A1','激光从站板'),('A2','振镜从站板'),('U2A','激光转换板1'),('U2B','激光转换板2'),('U3','四路差分驱动板')]
    for i,(tag,desc) in enumerate(targets):
        y=55+i*38; t=3+i*2
        s.dot(130,y); s.line(130,y,160,y); s.term(160,y,str(t)); s.line(161,y,190,y); s.fuse(196,y,f'FU5.{i+1}'); s.line(201,y,285,y)
        s.dot(145,y+10); s.line(145,y+10,160,y+10); s.term(160,y+10,str(t+1)); s.line(161,y+10,285,y+10)
        s.box(285,y-8,110,28,tag+'  '+desc)
        s.term(285,y); s.term(285,y+10); s.txt(288,y+3,'+5V',2.5); s.txt(288,y+13,'GND',2.5)
        s.txt(215,y-2,f'W{220+i*2}',2.4); s.txt(215,y+8,f'W{221+i*2}',2.4)
        s.txt(391,y+17,'独立供电口，位置按实物',2.3,'right')
        wire_record(f'W{220+i*2}',f'X5:{t} / FU5.{i+1}',f'{tag}:5V供电口','+5V','不用GPIO或JP4信号脚供电')
        wire_record(f'W{221+i*2}',f'X5:{t+1}',f'{tag}:GND供电口','0V')
    s.txt(23,130,'X15 振镜双电源端子排',3.0)
    for i,(net,volt) in enumerate([('P15','+15V'),('M0','0V中点'),('N15','-15V')]):
        y=150+i*19
        s.line(24,y,108,y); s.term(62,y,str(i+1)); s.term(83,y,str(i+4)); s.txt(62,y-6,'X15',2.4,'center'); s.txt(99,y-2,volt,2.4,'right')
        s.net(24,y,net,'P2 / E01','left'); s.net(108,y,net,'A4 / E04')
        wire_record(f'W{240+i}',f'P2:{volt}',f'X15:{i+1}',net)
        wire_record(f'W{243+i}',f'X15:{i+4}',f'A4:{volt}',net)
    s.note(22,216,['X15：1-4、2-5、3-6各自桥接。',
                   'M0为双电源中点，不是-15V。',
                   '信号参考地与M0内部关系按振镜手册。'],2.4,5)
    s.note(22,242,['X5：1-3-5-7-9-11桥接+5V；2-4-6-8-10-12桥接0V。保护规格待模块与导线确定。',
                   '0V表示非隔离逻辑公共参考；PE不能代替GND。图中不擅自增加0V与PE的连接。'],2.6,5)

def page3():
    s=Sheet(3,'激光从站JP4、12路同相转换与JPT DB25接线')
    s.box(22,43,61,181,'A1','激光从站 / JP4')
    s.box(145,43,85,148,'U2A + U2B','3.3V -> 5V，12路同相推挽')
    s.box(312,43,88,181,'A3  JPT激光器','YDFLP-E-20-M7-S-R')
    s.txt(270,38,'XL1 / DB25母头端子板',2.7,'center')
    entries=[(1,'PC11',1,'IP0'),(2,'PC10',2,'IP1'),(3,'PA10',3,'IP2'),(4,'PC12',4,'IP3'),(5,'PD2',5,'IP4'),(6,'PD3',6,'IP5'),(7,'PD6',7,'IP6'),(8,'PD7',8,'IP7'),(10,'PB3',9,'LOCK'),(11,'PA1',18,'MO'),(14,'PC2',19,'PA'),(12,'PB5',20,'PRR')]
    for i,(jp,mcu,pin,signal) in enumerate(entries):
        y=66+i*9.2
        mod='U2A' if i<8 else 'U2B'; ch=i+1 if i<8 else i-7
        s.txt(26,y+1,f'JP4-{jp}  {mcu}',2.6)
        s.term(83,y); s.line(84,y,145,y); s.term(145,y)
        s.txt(108,y-2,f'W{301+i}',2.3,'center')
        s.txt(150,y-2,f'{mod}.{ch}',2.35)
        s.path([(181,y-2.7),(181,y+2.7),(188,y),(181,y-2.7)])
        s.line(145,y,181,y); s.line(188,y,230,y)
        s.term(230,y); s.line(231,y,270,y); s.term(270,y,str(pin)); s.line(271,y,312,y); s.term(312,y)
        s.txt(245,y-2,f'W{321+i}',2.3,'center'); s.txt(317,y+1,f'{pin}  {signal}',2.7)
        wire_record(f'W{301+i}',f'A1:JP4-{jp} / {mcu}',f'{mod}:IN{ch}',signal+' 3.3V','转换板端子标号为功能标记，按模块核对')
        wire_record(f'W{321+i}',f'{mod}:OUT{ch}',f'XL1:{pin} -> A3:DB25-{pin}',signal+' 5V','5V高电平须满足JPT输入要求')
    # Common reference is explicit; pin22 tied at laser-side connector.
    s.txt(26,208,'JP4-16 GND',2.6); s.term(83,207); s.line(84,207,312,207)
    s.term(270,207,'10'); s.term(312,207); s.txt(317,208,'10  GND',2.7)
    s.term(312,216); s.txt(317,217,'22  固定低',2.7)
    s.path([(312,216),(292,216),(292,207)]); s.dot(292,207)
    s.txt(275,220,'W335',2.2)
    for x,name in [(166,'+5V'),(210,'GND')]:
        s.term(x,191); s.txt(x,187,name,2.4,'center')
    s.line(210,191,210,207); s.dot(210,207)
    s.line(166,191,166,227); s.net(166,227,'+5V','X5 / E02')
    s.txt(107,205,'W334 / 0V',2.4)
    wire_record('W334','A1:JP4-16 / U2A,B:GND','XL1:10 -> A3:DB25-10','0V','非隔离方案公共参考')
    wire_record('W335','A3:DB25-22','A3:DB25-10','固定低','激光器侧接线；非光纤连接')
    s.line(347,224,347,234); s.term(347,224); s.net(347,234,'24L+','FU24.1 / E01')
    s.line(384,224,384,234); s.term(384,224); s.net(384,234,'0V','X24 / E01')
    s.txt(353,223,'独立24V电源口',2.3)
    s.note(22,239,['1. XL1编号对应JPT DB25真实脚号；XL1必须选母头以匹配激光器公头。',
                   '2. U2A使用8路，U2B使用4路；通道符号不是所购模块的物理端子号。MO/PA须默认低。',
                   '3. DB25-10至15内部共地，外接10；16/21报警预留，23急停接口待独立回路设计；17/24/25未接。',
                   '4. DB25不接24V。输入高电平4.6~5.4V、低电平0~0.5V；应核对转换模块带载电平。'],2.55,4.8)

def page4():
    s=Sheet(4,'振镜从站、四路差分驱动与振镜DB25接口')
    s.box(22,45,63,151,'A2','振镜从站 / GPIOG')
    s.box(145,45,76,151,'U3','AM26LS31类 / 四路并行驱动')
    s.box(329,45,71,190,'A4  ZB2D10G','智博泰克 / XY2-100')
    s.txt(275,38,'XTG 项目中继端子排',2.7,'center')
    names=['CLK','SYNC','X','Y']
    for i,name in enumerate(names):
        y=75+i*28
        s.txt(26,y+1,f'PG{i+2}  {name}',2.7)
        s.term(85,y); s.line(86,y,145,y); s.term(145,y)
        s.txt(111,y-2,f'W{401+i}',2.3,'center')
        s.rect(168,y-7,20,14)
        s.txt(176,y+1,'D',3.0,'center'); s.txt(184,y-2,'+',2.5,'center'); s.txt(184,y+5,'-',2.5,'center')
        s.line(145,y,168,y)
        s.line(188,y-4,221,y-5); s.line(188,y+4,221,y+5)
        for j,sign in enumerate(['+','-']):
            yy=y-5+j*10; t=i*2+j+1; num=411+i*2+j
            s.term(221,yy); s.line(222,yy,275,yy); s.term(275,yy,str(t)); s.line(276,yy,329,yy); s.term(329,yy)
            s.txt(239,yy-2,f'W{num}',2.2,'center'); s.txt(333,yy+1,f'p?  {name}{sign}',2.65)
            wire_record(f'W{num}',f'U3:{name}{sign}',f'XTG:{t} -> A4:XG1 p? {name}{sign}',name+sign,'振镜DB25实际针号待该型号接线手册核对')
        wire_record(f'W{401+i}',f'A2:PG{i+2}',f'U3:{name}输入',name+' 3.3V','项目功能端子标记；位时钟2MHz')
    s.txt(333,61,'XG1 / DB25（脚号待核）',2.2)
    s.txt(26,188,'GND',2.7); s.term(85,185); s.line(86,185,329,185)
    s.term(275,185,'9'); s.term(329,185); s.txt(333,186,'p?  信号参考地',2.5)
    s.line(210,196,210,185); s.dot(210,185); s.txt(210,194,'GND',2.3,'right')
    s.line(162,196,162,222); s.term(162,196); s.net(162,222,'+5V','X5 / E02')
    s.txt(126,183,'W419 / 0V',2.3)
    wire_record('W419','A2:GND / U3:GND','XTG:9 -> A4:信号GND','0V','实际DB25针号待核；不以PE代替')
    for y,net,label in [(205,'P15','+15V'),(215,'M0','0V中点'),(225,'N15','-15V')]:
        s.line(302,y,329,y); s.net(302,y,net,'X15 / E02','left'); s.term(329,y); s.txt(333,y+1,label,2.5)
    s.rect(258,63,46,128,.18,True); s.txt(281,202,'C41：4对双绞+参考地',2.4,'center')
    s.note(22,236,['1. XTG:1~9是项目端子排编号，不是振镜DB25针号；p?必须由ZB2D10G实物手册补全。',
                   '2. 差分板输入3.3V单端，输出四对独立差分；不得用单通道UART/RS485板替代。',
                   '3. 屏蔽层与接收端终端电阻按配套手册配置；本图不臆定DB25空闲脚及电源脚。',
                   '4. 激光器至振镜为反射光路，与此电气接口无直接光纤连接；本图不画光路电线。'],2.55,5)

def page5():
    s=Sheet(5,'EtherCAT链路、两台24V驱动器与电机接线')
    tags=[('A0','PC 主站'),('A1','激光从站'),('A2','振镜从站'),('A5','CL3B-EC502'),('A6','DM3B-EC522')]
    for i,(tag,name) in enumerate(tags):
        x=22+i*77
        s.box(x,43,65,39,tag,name)
        if i==0:
            s.txt(x+32.5,66,'专用EtherCAT网口',2.5,'center'); s.term(x+52,82); s.txt(x+52,77,'ETH',2.4,'center')
        else:
            s.term(x+13,82); s.term(x+52,82); s.txt(x+13,77,'IN',2.5,'center'); s.txt(x+52,77,'OUT',2.5,'center')
        if i<4:
            end=x+77+13
            s.path([(x+52,82),(x+52,96),(end,96),(end,82)],.35)
            s.txt((x+52+end)/2,93,f'C60{i+1}',2.6,'center')
            source='A0:ETH' if i==0 else f'{tag}:OUT'
            wire_record(f'C60{i+1}',source,f'{tags[i+1][0]}:IN','EtherCAT','屏蔽网线；专用EtherCAT端口；不经过普通交换机')
    s.txt(387,92,'末站OUT留空',2.5,'right')
    s.txt(22,112,'A0使用TwinCAT或SOEM中的一个主站；本图不构成环网。',2.7)
    for idx,(driver,name,x,mx,net) in enumerate([('A5','CL3B-EC502',37,171,'24A+'),('A6','DM3B-EC522',236,371,'24B+')]):
        s.box(x,131,83,101,driver+'  '+name,'供电24V（用户已确认）')
        for y,n,port in [(153,net,'DC+'),(166,'0V','DC-')]:
            s.line(x-17,y,x,y); s.net(x-17,y,n,'X24 / E01','left'); s.term(x,y); s.txt(x+3,y+3,port,2.5)
        s.rect(mx-11,149,39,49,.25)
        s.circle(mx+9,173,11); s.txt(mx+9,175,'M',6.0,'center')
        s.txt(mx+9,206,f'M{idx+1}  配套电机',2.7,'center')
        if idx==0: s.txt(mx+9,212,'闭环 / 带编码器',2.4,'center')
        for j,phase in enumerate(['A+','A-','B+','B-']):
            y=155+j*11; s.term(x+83,y); s.line(x+83,y,mx-11,y); s.term(mx-11,y)
            s.txt(x+79,y-2,phase,2.5,'right'); s.txt((x+83+mx-11)/2,y-2,f'W{701+idx*10+j}',2.2,'center')
            wire_record(f'W{701+idx*10+j}',f'{driver}:{phase}',f'M{idx+1}:{phase}',phase,'必须按电机实际绕组配对，不按线色猜测')
        if idx==0:
            s.term(x+54,232); s.path([(x+54,232),(x+54,242),(mx+25,242),(mx+25,198)],.35); s.term(mx+25,198)
            s.txt(x+56,229,'ENC',2.5); s.txt(118,239,'C72 编码器配套线束（针号待核）',2.3)
            wire_record('C72','M1:编码器','A5:ENC','编码器反馈','专用配套线束；接口物理针号待核')
        s.term(x+15,232); s.txt(x+19,229,'机壳PE',2.3); s.line(x+15,232,x+15,243); s.earth(x+15,243,'XPE/E01')
        s.term(mx-6,198); s.line(mx-6,198,mx-6,221); s.earth(mx-6,221,'XPE/E01')
        wire_record(f'PE{11+idx*2}',f'{driver}:机壳接地点','XPE','PE','机壳功能位置，非DC负极')
        wire_record(f'PE{12+idx*2}',f'M{idx+1}:机壳接地点','XPE','PE','按配套电机机壳接地标识')
        s.txt(x+4,222,'电源端子物理编号按实物',2.3)
    s.note(22,251,['PE：驱动器安装面和电机机壳按厂家手册接XPE；0V不代替机壳保护接地。'],2.6)

def page6():
    s=Sheet(6,'端子排对照、元件代号与待核项目')
    x24=[['X24端子','网络','去向 / 桥接']]
    x24 += [['1 / 2','+24V / 0V','P1电源输入'],['3 / 4','+24V / 0V','FU24.1 -> A3 激光器'],['5 / 6','+24V / 0V','FU24.2 -> U1 24/5V'],['7 / 8','+24V / 0V','FU24.3 -> A5 驱动器'],['9 / 10','+24V / 0V','FU24.4 -> A6 驱动器'],['桥接','奇数端子组','1-3-5-7-9'],['桥接','偶数端子组','2-4-6-8-10']]
    s.table(22,39,[30,39,112],x24,5.8)
    x5=[['X5端子','网络','去向 / 桥接'],['1 / 2','+5V / 0V','U1降压输出输入此端子排'],['3 / 4','+5V / 0V','A1 激光从站'],['5 / 6','+5V / 0V','A2 振镜从站'],['7 / 8','+5V / 0V','U2A 同相转换板1'],['9 / 10','+5V / 0V','U2B 同相转换板2'],['11 / 12','+5V / 0V','U3 四路差分驱动板'],['桥接','奇数端子组','1-3-5-7-9-11'],['桥接','偶数端子组','2-4-6-8-10-12']]
    s.table(22,96,[30,39,112],x5,5.8)
    s.table(22,158,[30,39,112],[['X15端子','网络','输入 / 输出'],['1 / 4','P15 +15V','P2 +15V -> A4 +15V'],['2 / 5','M0 中点','P2 0V -> A4 0V'],['3 / 6','N15 -15V','P2 -15V -> A4 -15V'],['桥接','分别绝缘','1-4；2-5；3-6']],5.8)
    s.table(22,200,[30,151],[['主要代号','说明'],['QF / FU','总开关 / 支路熔断器；额定规格待选'],['P1 / P2 / U1','24V电源 / ±15V电源 / 24->5V DC/DC'],['A1 / A2 / A3 / A4','激光从站 / 振镜从站 / 激光器 / 振镜'],['A5 / A6 / M1 / M2','闭环驱动器 / 步进驱动器 / 配套电机1、2'],['U2A / U2B / U3','两块同相转换板 / 四路差分驱动板']],5.8)
    s.table(218,39,[28,49,105],[['XTG端子','网络','A4 DB25实际针号'],['1 / 2','CLK+ / CLK-','待ZB2D10G接线手册核对'],['3 / 4','SYNC+ / SYNC-','待ZB2D10G接线手册核对'],['5 / 6','X+ / X-','待ZB2D10G接线手册核对'],['7 / 8','Y+ / Y-','待ZB2D10G接线手册核对'],['9','信号参考地','待ZB2D10G接线手册核对']],5.8)
    s.table(218,81,[31,151],[['XL1 DB25','JPT激光控制功能'],['1~8','IP0~IP7；每路经同相3.3->5V转换'],['9 / 18 / 19 / 20','LOCK / MO / PA / PRR'],['10','公共信号GND；11~15为内部共地'],['22','激光器侧固定接信号GND'],['16 / 21 / 23','报警输出预留 / 急停接口待回路设计'],['17 / 24 / 25','不连接']],5.8)
    s.note(219,131,['接线图读法',
                    '实心圆点=导线连接；交叉无圆点=不连接。',
                    '空心圆=接线端子；虚线框=模块/端子排边界。',
                    '24L+/24C+/24A+/24B+均由E01同一P1取得。',
                    '同名网络与页码为跨页连接；W为线号，C为电缆号。',
                    '功能端子和实际产品孔位不能混同。'],2.65,5)
    s.note(219,167,['待核项目（完成后才可转施工版）',
                    '1. CL3B-EC502铭牌型号；旧项目EC507不作替换。',
                    '2. 振镜DB25脚号、公母和屏蔽端接。',
                    '3. 两块从站板实际5V供电口及正负极。',
                    '4. 转换模块端子、带载电平与MO/PA默认低。',
                    '5. 总电源容量、导线截面、保护规格及独立安全回路。'],2.65,5)
    s.note(219,205,['依据与边界',
                    '按电气接线图方式转绘，不宣称已完成标准符合性校审。',
                    '资料：JPT J-SI-0036 V1.4；ZB2D10G厂家规格；',
                    'TI AM26LS31资料；项目JP4接线表与振镜固件。',
                    '反射光路不属于本套电气导线；无准直器/直连光纤。',
                    '完整来源链接与可编辑SVG见配套文件包。'],2.5,5)

def main():
    page1(); page2()
    for func in [globals().get('page3'),globals().get('page4'),globals().get('page5'),globals().get('page6')]:
        if func: func()
    pdf=OUT/'laser_galvo_electrical_schematics_R0.pdf'
    DOC.set_metadata({'title':'IFOV标准电气接线图 R0','author':'IFOV','subject':'V1.2转绘；单一24V电源；A3接线图'})
    DOC.save(pdf,garbage=4,deflate=True)
    for s in PAGES:
        (SRC/f'IFOV_EL_{s.n:03d}.svg').write_text('\n'.join(s.svg+['</svg>']),encoding='utf-8')
        DOC.load_page(s.n-1).get_pixmap(matrix=fitz.Matrix(1.4,1.4),alpha=False).save(QA/f'E{s.n:02d}.png')
    with (SRC/'wire_list.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['线号','起点','终点','网络/电压','备注']);w.writerows(WIRES)
    print(json.dumps({'pdf':str(pdf),'pages':len(PAGES),'wire_rows':len(WIRES)},ensure_ascii=False))

if __name__=='__main__': main()
