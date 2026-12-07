"""Original vector wiring reference using the user's CN1/U1/U2/U3 designators.

Does not access a cloud EDA project or operate attached hardware.
"""
from pathlib import Path
import json
import math
import hashlib
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A3, landscape
from reportlab.lib.colors import toColor as HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import build_laser_wiring_guide as evidence

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'agent/build/laser_eda_connections_20261116'
OUT=ROOT/'从站/激光/电路图、资料/PCB接口板方案/output'
IMAGES=OUT/'images'
PDF=OUT/'pdf/CN1_U2_U3_DB25连线参考图.pdf'
W=1800;H=1270
BLACK='#14212A';BLUE='#155A89';GREEN='#177655';RED='#A83C32';GRAY='#5A6872'
pdfmetrics.registerFont(TTFont('CNschematic','C:/Windows/Fonts/simhei.ttf'))
evidence.ASSETS=IMAGES


class Sheet(evidence.Figure):
    def __init__(self,c,name,title,num):
        super().__init__(name,H)
        self.c=c
        c.saveState()
        scale=landscape(A3)[0]/W
        c.scale(scale,scale)
        self.text((35,24),title,34,BLACK,True)
        self.text((1760,30),f'2026-11-16  |  {num}/3',20,GRAY,False,'rt')
        self.line([(35,85),(1765,85)],GRAY,1)

    def text(self,xy,text,size=22,color=BLACK,bold=False,anchor='lt'):
        super().text(xy,text,size,color,bold,anchor)
        lines=text.split('\n');step=size+15
        y=xy[1]-(len(lines)*step-15)/2 if anchor.endswith('m') else xy[1]
        self.c.setFillColor(HexColor(color));self.c.setFont('CNschematic',size)
        for i,line in enumerate(lines):
            yy=H-(y+i*step)-size*.86
            method={'l':self.c.drawString,'m':self.c.drawCentredString,'r':self.c.drawRightString}[anchor[0]]
            method(xy[0],yy,line)

    def rect(self,xy,fill='white',outline=BLUE,width=2):
        super().rect(xy,fill,outline,width)
        x,y,xx,yy=xy
        self.c.setFillColor(HexColor(fill));self.c.setStrokeColor(HexColor(outline));self.c.setLineWidth(width)
        self.c.rect(x,H-yy,xx-x,yy-y,fill=1,stroke=1)

    def line(self,pts,color=BLUE,width=2):
        super().line(pts,color,width)
        self.c.setStrokeColor(HexColor(color));self.c.setLineWidth(width)
        p=self.c.beginPath();p.moveTo(pts[0][0],H-pts[0][1])
        for x,y in pts[1:]:p.lineTo(x,H-y)
        self.c.drawPath(p)

    def circle(self,x,y,r=5,fill=GREEN,outline=GREEN,width=1):
        super().circle(x,y,r,fill,outline,width)
        self.c.setFillColor(HexColor(fill));self.c.setStrokeColor(HexColor(outline));self.c.setLineWidth(width)
        self.c.circle(x,H-y,r,fill=1,stroke=1)

    def nc(self,x,y):
        self.line([(x-5,y-5),(x+5,y+5)],GRAY,2)
        self.line([(x-5,y+5),(x+5,y-5)],GRAY,2)

    def resistor(self,x1,y,x2,label,caption=True):
        left=x1+(x2-x1)*.27;right=x1+(x2-x1)*.73
        self.line([(x1,y),(left,y)])
        self.rect((left,y-8,right,y+8),'white',BLUE,2)
        self.line([(right,y),(x2,y)])
        if caption:self.text(((x1+x2)/2,y-29),label,16,BLACK,False,'mt')

    def vres(self,x,y1,y2,label):
        a=y1+(y2-y1)*.25;b=y1+(y2-y1)*.75
        self.line([(x,y1),(x,a)])
        self.rect((x-10,a,x+10,b),'white',BLUE,2)
        self.line([(x,b),(x,y2)])
        self.text((x+18,(a+b)/2),label,20,BLACK,False,'lm')

    def cap(self,x,y1,y2,label):
        a=(y1+y2)/2-6;b=a+12
        self.line([(x,y1),(x,a)])
        self.line([(x-18,a),(x+18,a)])
        self.line([(x-18,b),(x+18,b)])
        self.line([(x,b),(x,y2)])
        self.text((x+25,(a+b)/2),label,20,BLACK,False,'lm')

    def footer(self,text):
        self.line([(35,1205),(1765,1205)],GRAY,1)
        self.text((35,1220),text,17,GRAY)
        self.save();self.c.restoreState();self.c.showPage()


def left_net(f,x,y,net,color=BLUE,size=20):
    f.line([(x-45,y),(x,y)],color)
    f.text((x-55,y),net,size,color,False,'rm')


def right_net(f,x,y,net,color=BLUE,size=20):
    f.line([(x,y),(x+45,y)],color)
    f.text((x+55,y),net,size,color,False,'lm')


def chip(f,ref,top,signals):
    x1,x2=850,1060
    f.rect((x1,top,x2,top+435),'white',RED,2)
    f.text((955,top-37),f'{ref}  74AHCT541ABQX',23,BLACK,True,'mt')
    control=top+20
    f.text((x1+9,control),'1  #OE0',18,BLACK,False,'lm')
    left_net(f,x1,control,'OE_N',GREEN)
    f.text((x2-8,control),'VCC  20',18,BLACK,False,'rm')
    right_net(f,x2,control,'5V_BOARD',RED)
    first=top+65
    for i in range(8):
        yy=first+i*36
        f.text((x1+9,yy),f'{i+2}  A{i}',18,BLACK,False,'lm')
        f.text((x2-8,yy),f'Y{i}  {18-i}',18,BLACK,False,'rm')
        if i<len(signals):
            sig=signals[i]
            f.line([(785,yy),(850,yy)])
            f.resistor(695,yy,785,'100R')
            f.text((685,yy),sig+'_3V3',19,BLUE,False,'rm')
            f.resistor(1060,yy,1180,'33R')
            f.text((1190,yy),sig+'_5V',19,BLUE,False,'lm')
        else:
            f.line([(795,yy),(850,yy)],GREEN)
            f.line([(1060,yy),(1120,yy)],GRAY);f.nc(1120,yy)
            f.text((1130,yy),'NC',18,GRAY,False,'lm')
    yy=top+375
    f.text((x1+9,yy),'10  GND',18,BLACK,False,'lm')
    left_net(f,x1,yy,'GND',GREEN)
    f.text((x2-8,yy),'#OE1  19',18,BLACK,False,'rm')
    right_net(f,x2,yy,'OE_N',GREEN)
    f.line([(955,top+435),(955,top+463)],GREEN)
    f.text((970,top+450),'21 EP → GND',18,GREEN,False,'lm')
    if len(signals)<8:
        f.line([(795,first+4*36),(795,first+7*36)],GREEN)
        f.line([(795,first+7*36),(795,top+375),(805,top+375)],GREEN)


def signals_sheet(c,rows):
    f=Sheet(c,'01_按截图位号连接','激光接口板 十二路信号连接',1)
    f.text((35,104),'沿用截图位号：CN1 输入  U2 功率转换  U3 控制转换  U1 DB25 母口',22,BLACK)
    f.text((35,140),'同名网络必须在 EDA 中放置同名网络标签；串阻后的输入下拉和输出下拉见第 2 页。',20,GRAY)
    f.rect((260,208,380,538),'white',RED,2)
    f.text((320,173),'CN1  2×8',23,BLACK,True,'mt')
    net_by_jp={r['jp']:r['signal']+'_3V3' for r in rows}
    for i in range(8):
        yy=235+i*38
        odd,even=2*i+1,2*i+2
        f.text((270,yy),str(odd),20,BLACK,False,'lm')
        f.text((370,yy),str(even),20,BLACK,False,'rm')
        for pin,x,side in [(odd,260,'left'),(even,380,'right')]:
            net=net_by_jp.get(pin,'GND' if pin==16 else None)
            if net:
                (left_net if side=='left' else right_net)(f,x,yy,net,GREEN if pin==16 else BLUE,19)
            else:
                xx=x-38 if side=='left' else x+38
                f.line([(x,yy),(xx,yy)],GRAY);f.nc(xx,yy)
    f.text((35,592),'CN1 与从站 JP4 按同号相接。',21,BLACK)
    f.text((35,634),'CN1-9 / 13 / 15：不接。\nCN1-16：公共 GND。\n不要从 CN1-13 或 15 取 5V。',20,GRAY)
    f.text((35,810),'控制信号对应关系',23,BLACK,True)
    for j,r in enumerate(rows[8:]):
        f.text((35,858+j*42),f"CN1-{r['jp']:02}  {r['mcu']}  →  {r['signal']}  →  U1-{r['db']}",20,BLACK)
    f.text((35,1070),'连接器实际针 1 朝向、间距及封装\n要在实物和元件库中再次核对。',20,GRAY)
    chip(f,'U2',200,[r['signal'] for r in rows[:8]])
    chip(f,'U3',704,[r['signal'] for r in rows[8:]])
    f.rect((1630,195,1720,1148),'white',RED,2)
    f.text((1645,156),'U1  DB25F',22,BLACK,True,'mt')
    bydb={r['db']:r['signal']+'_5V' for r in rows}
    for pin in range(1,26):
        yy=228+(pin-1)*36
        f.text((1645,yy),str(pin),20,BLACK,False,'lm')
        f.line([(1590,yy),(1630,yy)],GREEN if 10<=pin<=15 else BLUE)
        if pin in bydb:
            f.text((1580,yy),bydb[pin],19,BLUE,False,'rm')
        elif 10<=pin<=15:
            f.line([(1510,yy),(1590,yy)],GREEN)
        elif pin in (16,21):
            f.text((1580,yy),f'TP_ALARM{pin}',18,GRAY,False,'rm')
        elif pin==22:
            f.text((1580,yy),'PIN22_LOW',18,GREEN,False,'rm')
        elif pin==23:
            f.text((1580,yy),'STOP_LASER',18,BLUE,False,'rm')
        else:f.nc(1590,yy)
    f.line([(1510,228+9*36),(1510,228+14*36)],GREEN)
    left_net(f,1510,228+11*36,'GND',GREEN,19)
    f.line([(1675,195),(1675,135),(1600,135)],GRAY)
    f.text((1590,135),'CHASSIS',18,GRAY,False,'rm')
    f.line([(1675,1148),(1675,1177),(1600,1177)],GRAY)
    f.text((1700,180),'26',17,GRAY,False,'lm')
    f.text((1700,1170),'27',17,GRAY,False,'lm')
    f.text((1590,1177),'CHASSIS',18,GRAY,False,'rm')
    f.text((35,1162),'截图 #OE0/#OE1 为脚 1/19；A 版官方名为 #OE1/#OE2。所有连接以脚号为准。',19,BLACK)
    f.footer('信号对应与串阻图，不是生产 PCB。电源、默认状态和 EN 电路见后两页；禁止将 24V 接到逻辑信号。')


def auxiliary_sheet(c):
    f=Sheet(c,'02_供电使能与外围','激光接口板 供电与接口外围连接',2)
    f.text((35,112),'A  十二路均按下图补齐电阻',27,BLACK,True)
    y=275
    f.text((65,215),'信号_3V3',22,BLUE)
    f.resistor(60,y,310,'R_INxx 100R')
    f.line([(310,y),(565,y)])
    f.rect((565,210,815,340),'white',RED,2)
    f.text((690,243),'U2 或 U3',24,BLACK,True,'mt')
    f.text((690,286),'A → Y',23,BLACK,False,'mt')
    f.resistor(815,y,1055,'R_OUTxx 33R')
    f.line([(1055,y),(1290,y)])
    f.text((1310,255),'信号_5V → U1',23,BLUE)
    f.circle(410,y);f.vres(410,y,420,'R_IN_PDxx 47k')
    f.ground(410,420,GREEN)
    f.circle(1165,y);f.vres(1165,y,420,'R_OUT_PDxx 10k')
    f.ground(1165,420,GREEN)
    f.text((35,500),'xx 为 01~12。每路四个电阻，图 1 已画出两个串阻；此处为完整单路。',20,GRAY)
    f.text((35,538),'下拉是打样初值；必须验证 JPT 带载高电平及禁用时的低电平。',20,GRAY)
    f.line([(35,592),(1765,592)],GRAY,1)
    f.text((35,620),'B  两颗转换芯片的电源与使能',27,BLACK,True)
    f.text((35,675),'U2-20、U3-20 → 5V_BOARD\nU2-10、U3-10 → GND\nU2-21、U3-21 EP → GND\nU3-6/7/8/9（A4~A7）→ GND\nU3-14/13/12/11（Y4~Y7）→ NC',22,BLACK)
    f.text((35,920),'EP 是封装焊盘，按数据手册可接地；\n它不能代替 10 脚的逻辑地连接。',20,GRAY)
    f.text((615,680),'5V_BOARD',22,RED,True)
    f.line([(640,720),(640,760),(885,760),(885,720)],RED)
    f.cap(640,760,900,'C1 100nF')
    f.cap(885,760,900,'C2 100nF')
    f.line([(640,900),(885,900)],GREEN);f.ground(750,900,GREEN)
    f.text((615,990),'C1 靠近 U2；C2 靠近 U3。\n5V_BOARD 来源见第 3 页。',20,GRAY)
    f.text((1200,650),'5V_BOARD',22,RED,True)
    f.vres(1230,700,825,'R_OE 10k')
    f.circle(1230,825)
    f.line([(1230,825),(1490,825)],GREEN)
    f.text((1510,810),'OE_N',23,GREEN,True)
    f.text((1290,860),'接 U2-1、19 和 U3-1、19',20,BLACK)
    f.rect((1180,930,1650,1040),'white',RED,2)
    f.text((1415,952),'Q1 拉低电路',23,BLACK,True,'mt')
    f.text((1415,995),'连接定义见第 3 页',21,GRAY,False,'mt')
    f.line([(1230,825),(1230,930)],GREEN)
    f.text((1200,1085),'OE_N 高：全部输出高阻\nOE_N 低：允许十二路传输',21,BLACK)
    f.footer('C1/C2 之外，控制芯片也各配 100nF。U1-10~15 与 CN1-16、本板电源负端共信号地。')


def control_sheet(c):
    f=Sheet(c,'03_EN与急停连接','激光接口板 电源与 EN 许可电路连接定义',3)
    f.text((35,112),'C  外接 5V 电源与保护',27,BLACK,True)
    f.text((35,158),'J2-1 稳压 5V → F1 250mA 候选 → Q2-D(3)；Q2-S(2) → 5V_BOARD。J2-2 → GND。',22,BLACK)
    f.text((35,200),'Q2 = AO3401A，G(1) 经 100k 接 GND。入口并 10uF + 1uF；核对源漏、保险丝和供电压降。',21,BLACK)
    f.line([(35,250),(1765,250)],GRAY,1)
    f.text((35,276),'D  欠压复位与手动 EN 锁存',27,BLACK,True)
    f.rect((60,355,705,677),'white',RED,2)
    f.text((80,372),'U4  TPS3808G01DBVR',25,BLACK,True)
    items=['6 VDD → 5V_BOARD；2 GND → GND',
           '5 SENSE → 分压中点：上 108k / 下 10k，0.1%',
           '4 CT → 留空；标称复位延迟 20ms',
           '3 /MR → 10k 上拉至 5V；S2 按下接 GND',
           '1 /RESET → RESET_N；10k 上拉至 5V',
           'SENSE 标称触发点约 4.779V；另核算容差']
    for i,s in enumerate(items):f.text((80,425+i*36),s,21,BLACK)
    f.rect((865,355,1730,677),'white',RED,2)
    f.text((885,372),'U5  74AHCT74PW',25,BLACK,True)
    items=['14 VCC → 5V_BOARD；7 GND → GND',
           '1 /1RD → RESET_N；2 D 与 4 /1SD → 5V_BOARD',
           '3 CP → S1 时钟节点；5 Q → EN_LATCH；6 /Q → NC',
           'S1：5V 经常开按钮、1k 串阻到 CP',
           'CP 同时接 10k 下拉和 100nF 对地',
           '未用半片：13 → GND；10 → 5V；11/12 → GND；8/9 → NC']
    for i,s in enumerate(items):f.text((885,425+i*36),s,21,BLACK)
    f.line([(705,569),(785,569),(785,461),(865,461)],GREEN)
    f.text((775,520),'RESET_N',16,GREEN,False,'rt')
    f.text((35,716),'Q1 = AO3400A：EN_LATCH 经 100Ω 到 G(1)；G 再经 100k 下拉；S(2) → GND；D(3) → OE_N。',22,BLACK)
    f.text((35,758),'U4、U5 各配就近 100nF。上电或欠压清除 EN；电源恢复后，再按 S1 才接通信号。',21,BLACK)
    f.text((35,800),'恢复前先由主站撤销 prepare/emit，确认 MO、PA 为低；按 EN 后重新发起准备和出光流程。',21,BLACK)
    f.line([(35,850),(1765,850)],GRAY,1)
    f.text((35,874),'E  DB25 的固定线 急停与外壳',27,BLACK,True)
    f.text((35,925),'PIN22_LOW（U1-22）经 0Ω 接 GND；初版不控制红光或外部脉宽。',21,BLACK)
    f.text((35,967),'J4-1 STOP_EXT_5V 经 33Ω → STOP_LASER（U1-23）；STOP_LASER 经 10k 下拉至 GND；J4-2 → GND。',21,BLACK)
    f.text((35,1009),'23 脚只接独立的 5V 急停接口，不永久接高；需启用 Pin23Stop，并按激光器内部偏置验证断线状态。',21,BLACK)
    f.text((35,1051),'U1-16/21 仅留状态测试点，不驱动。U1-17/24/25 不接。26/27 按库封装核实为外壳后接 CHASSIS。',21,BLACK)
    f.text((35,1093),'EN 不是安全等级急停，也不监控通信心跳。以上仍需原理图 ERC、封装核验及带载测量后定型。',21,GRAY)
    f.text((35,1140),'资料：Nexperia 74AHCT541A 第 2~4 页；TI TPS3808；Nexperia 74AHCT74；JPT J-SI-0036 V1.4 第 11~12 页。',17,GRAY)
    f.footer('此图是按截图位号重绘的接线参考，尚未写入嘉立创云工程；没有制板、通电、下载固件或出光操作。')


def write_connections(rows):
    lines=['激光接口板接线清单  2026-11-16',
           '截图位号：CN1 输入；U2 功率；U3 控制；U1 DB25。',
           '本清单不是可直接导入 EDA 的工程或网表格式。','']
    spec=[]
    for i,r in enumerate(rows):
        ic='U2' if i<8 else 'U3';ch=i if i<8 else i-8;idx=f'{i+1:02}'
        sig=r['signal']
        lines.append(f'{sig}: CN1-{r["jp"]} ({r["mcu"]}) → R_IN{idx} 100Ω → {ic}-{ch+2} A{ch}; '
                     f'{ic}-{18-ch} Y{ch} → R_OUT{idx} 33Ω → U1-{r["db"]}')
        lines.append(f'  R_IN{idx} 后的 A 节点 → R_IN_PD{idx} 47k → GND；'
                     f'U1-{r["db"]} 节点 → R_OUT_PD{idx} 10k → GND。')
        spec.append({**r,'buffer':ic,'input_pin':ch+2,'output_pin':18-ch,
                     'input_series':f'R_IN{idx}','input_pulldown':f'R_IN_PD{idx}',
                     'output_series':f'R_OUT{idx}','output_pulldown':f'R_OUT_PD{idx}'})
    lines+=['','公共连接：',
            'CN1-9、13、15 不连接；CN1-16 接 GND。',
            'U2/U3 的 20 接 5V_BOARD；10 接 GND；21 EP 可接 GND。',
            'U2/U3 的 1、19 全部接 OE_N；OE_N 通过 10k 上拉至 5V_BOARD。',
            'U3 的 6/7/8/9 接 GND；14/13/12/11 不接。',
            'U1 的 10~15 接 GND；22 经 0Ω 接 GND。',
            'U1-23 接 STOP_LASER，经 33Ω 接独立 STOP_EXT_5V；另通过 10k 下拉。',
            'U1-16/21 只留测试点；17/24/25 不接。26/27 按封装核实外壳焊脚。',
            'EN_LATCH 与电源保护按同目录连线 PDF 第 3 页补全；当前 PLC 不回读新增 EN 状态。',
            '数值为打样初值，连接器与 GPIO 方向应按实物核验；带载电平尚未测量。']
    (OUT/'CN1_U2_U3_DB25逐脚接线清单.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return spec


def main():
    rows,manifest,record=evidence.read_evidence()
    WORK.mkdir(parents=True,exist_ok=True);IMAGES.mkdir(parents=True,exist_ok=True);PDF.parent.mkdir(parents=True,exist_ok=True)
    c=canvas.Canvas(str(PDF),pagesize=landscape(A3))
    c.setTitle('CN1 U2 U3 DB25 激光接口板连线参考图')
    c.setAuthor('IFOV 项目文档')
    signals_sheet(c,rows);auxiliary_sheet(c);control_sheet(c);c.save()
    spec=write_connections(rows)
    report={'date':'2026-11-16','channels':spec,'cloud_project_modified':False,
            'hardware_actions':[],'stage':'connection reference','pages':3,
            'source_header_sha256':evidence.digest(evidence.FIRM/'Core/Inc/laser_board_jp4.h'),
            'firmware_hex_sha256':manifest['hex_sha256'],
            'sources':['https://assets.nexperia.com/documents/data-sheet/74AHCT541A.pdf',
                       'https://www.ti.com/lit/ds/symlink/tps3808.pdf',
                       'https://assets.nexperia.com/documents/data-sheet/74AHC_AHCT74.pdf',
                       'https://chpukomplekt.ru/f/jpt_ydflp-e-2030-m7-s-r_user_manual_v14.pdf']}
    (WORK/'connections.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'pdf':str(PDF),'pages':3,'images':str(IMAGES),'channels':len(spec),'cloud_project_modified':False},ensure_ascii=False))


if __name__=='__main__':main()
