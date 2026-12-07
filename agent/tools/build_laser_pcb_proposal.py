"""Reviewable interface PCB proposal, not fabrication CAD or a safety design."""
from pathlib import Path
import json
import hashlib
import shutil
from docx import Document
from docx.shared import Inches, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
import build_laser_wiring_guide as wiring
import build_galvo_calibration_guide as layout

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'agent/build/laser_interface_pcb_20261115'
ASSETS=WORK/'assets'
OUT=ROOT/'从站/激光/电路图、资料/PCB接口板方案/output'
NAME='激光器3V3转5V_DB25接口板设计方案'
DOCX=OUT/'docx'/(NAME+'.docx')
PDF=OUT/'pdf'/(NAME+'.pdf')
wiring.ASSETS=ASSETS;layout.ASSETS=ASSETS
Figure=wiring.Figure
p=layout.p;h=layout.h;table=layout.table;picture=layout.picture;font=layout.font;link=layout.link
BLUE=wiring.BLUE;INK=wiring.INK;GRAY=wiring.GRAY;TEAL=wiring.TEAL;RED=wiring.RED


def newpage(doc,title):
    item=h(doc,title);item.paragraph_format.page_break_before=True


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def figures():
    ASSETS.mkdir(parents=True,exist_ok=True)
    f=Figure('01_architecture',810)
    f.box((25,145,420,360),'J1 输入 IDC16','沿用激光从站 JP4\n12 路 3.3 V GPIO',35)
    f.box((645,70,1125,240),'U1 74AHCT541A','8 路功率 IP0 至 IP7',35)
    f.box((645,300,1125,470),'U2 74AHCT541A','LOCK MO PA PRR\n另 4 路不连接激光器',35)
    f.box((1390,145,1775,360),'J3 DB25 母口','输出 5 V 同相逻辑\n匹配激光器公头',35)
    f.line([(420,250),(535,250),(535,155),(645,155)],BLUE,4)
    f.line([(535,250),(535,385),(645,385)],BLUE,4)
    f.line([(1125,155),(1245,155),(1245,250),(1390,250)],BLUE,4)
    f.line([(1125,385),(1245,385),(1245,250)],BLUE,4)
    f.box((645,570,1125,750),'5 V 供电与 EN 控制','外接稳压 5 V  欠压复位\n手动 EN 后接通信号',34,color=TEAL)
    f.arrow((790,570),(790,470),TEAL)
    f.text((1235,615),'全部共信号地\n不增加 EtherCAT 或 MCU',33,GRAY)
    f.text((225,590),'JP4-9 13 15 不使用\nJP4-16 接 GND',32,RED,False,'mt')
    f.save()

    f=Figure('02_one_channel',830)
    f.text((900,25),'十二路通道采用同一结构  MO 与 PA 另重点测量默认低电平',36,INK,True,'mt')
    f.text((65,280),'JP4 GPIO\n3.3 V',34,INK,True)
    f.rect((350,265,510,340));f.text((430,302),'100 Ω',32,INK,False,'mm')
    f.line([(205,302),(350,302)],BLUE);f.line([(510,302),(720,302)],BLUE)
    f.circle(610,302,7,TEAL,TEAL)
    f.line([(610,302),(610,480)],TEAL)
    f.rect((555,480,665,595));f.text((610,535),'47 kΩ',29,INK,False,'mm');f.ground(610,595)
    f.box((720,180,1030,420),'74AHCT541A','A → Y\n5 V 供电',34)
    f.line([(1030,302),(1140,302)],BLUE)
    f.rect((1140,265,1300,340));f.text((1220,302),'33 Ω',32,INK,False,'mm')
    f.line([(1300,302),(1630,302)],BLUE);f.circle(1400,302,7,TEAL,TEAL)
    f.text((1670,280),'DB25',34,INK,True)
    f.line([(1400,302),(1400,480)],TEAL)
    f.rect((1345,480,1455,595));f.text((1400,535),'10 kΩ',29,INK,False,'mm');f.ground(1400,595)
    f.text((900,680),'OE1 与 OE2 接公共 OE_N  高电平禁用  低电平同相传输',35,TEAL,True,'mt')
    f.text((900,750),'电阻是打样初值  负载电流与默认低电平仍需验证',34,RED,True,'mt')
    f.save()

    f=Figure('03_enable_logic',1020)
    f.box((20,40,510,240),'U3 TPS3808G01','检测 5V_BOARD\n欠压时 RESET_N 拉低',33)
    f.box((665,40,1155,240),'U4 74AHCT74','D = 1  RD_N = RESET_N\nSD_N = 1  Q = EN_LATCH',33)
    f.arrow((510,140),(665,140),TEAL)
    f.box((1310,40,1780,240),'Q1 AO3400A','Q 为高时拉低 OE_N\nQ 为低时释放 OE_N',33)
    f.arrow((1155,140),(1310,140),BLUE)
    f.box((665,420,1155,595),'S1 手动 EN','按钮上升沿送到 CP\n先确认 MO 与 PA 输入为低',33)
    f.arrow((910,420),(910,240),BLUE)
    f.box((20,420,510,595),'S2 解除 EN','将 U3 的 MR_N 拉低\n清除 Q 并重新等待电源稳定',33)
    f.line([(260,420),(260,240)],TEAL,4)
    f.box((1310,420,1780,595),'U1 U2 输出使能','OE_N 由 10 kΩ 上拉到 5 V\n连接两芯片的 1 和 19 脚',33)
    f.arrow((1545,240),(1545,420),BLUE)
    f.text((900,710),'上电或欠压 → Q 清零 → 输出禁用\n电源恢复稳定后 Q 仍为零 → 再次按 EN 才接通',39,INK,True,'mt')
    f.text((900,875),'这是信号路径许可  不监视 EtherCAT 心跳  不代替独立急停',34,RED,True,'mt')
    f.save()

    f=Figure('04_power',880)
    f.box((25,65,380,245),'J2 稳压 5 V','建议输入 5.0 V ±2%\n与信号共地',34)
    f.box((550,65,910,245),'F1 与 Q2','250 mA 保险丝\nAO3401A 反接保护',34)
    f.box((1110,65,1775,245),'5V_BOARD','U1 U2 U3 U4 的供电\n每颗芯片就近 100 nF 去耦',34)
    f.arrow((380,155),(550,155),RED);f.arrow((910,155),(1110,155),RED)
    f.text((400,350),'Q2：D 接保险丝后输入；S 接 5V_BOARD；G 经 100 kΩ 接地\n体二极管启动方向为输入 → 板内电源  源漏与封装必须复核',31,GRAY)
    f.line([(710,500),(710,550)],RED)
    f.text((710,440),'5V_BOARD',34,RED,True,'mt')
    f.rect((650,550,770,635));f.text((710,590),'108 kΩ',28,INK,False,'mm')
    f.line([(710,635),(710,700)],TEAL);f.circle(710,670,7,TEAL,TEAL)
    f.rect((650,700,770,785));f.text((710,740),'10 kΩ',28,INK,False,'mm');f.ground(710,785)
    f.box((1110,550,1775,790),'U3 SENSE','标称欠压点约 4.779 V\n分压电阻用 0.1%\nCT 留空 标称复位延迟 20 ms',34,color=TEAL)
    f.arrow((710,670),(1110,670),TEAL)
    f.save()

    f=Figure('05_layout',1030)
    f.text((900,15),'初版布局概念  约 85 mm × 65 mm',42,INK,True,'mt')
    f.rect((120,125,1680,895),'#F6F8F9',TEAL,5)
    for x,y in [(180,185),(1620,185),(180,835),(1620,835)]:f.circle(x,y,24,'white',GRAY,4)
    f.box((215,280,510,675),'J1 IDC16','靠近板边\n针 1 清晰标记',34)
    f.box((650,285,1000,450),'U1','8 位功率通道',33)
    f.box((650,540,1000,705),'U2','4 路控制通道',33)
    f.box((1260,235,1550,760),'J3 DB25F','母口朝向外部\n外壳与固定螺柱\n按实物料号',33)
    f.arrow((510,370),(650,370));f.arrow((1000,370),(1260,370))
    f.arrow((510,625),(650,625));f.arrow((1000,625),(1260,625))
    f.box((600,755,1190,865),'供电 监测与 EN 按钮',size=31)
    f.text((900,947),'不是 PCB 布线结果  外形 孔位和连接器尺寸在锁定料号后调整',33,RED,True,'mt')
    f.save()


def create():
    rows,manifest,record=wiring.read_evidence()
    spec=[]
    for i,row in enumerate(rows):
        ch=i if i<8 else i-8
        item=dict(row);item.update(ic='U1' if i<8 else 'U2',a=f'A{ch}',a_pin=ch+2,
                                  y=f'Y{ch}',y_pin=18-ch)
        spec.append(item)
    assert len({(r['ic'],r['a_pin']) for r in spec})==12
    figures()
    doc=wiring.setup_document()
    header=doc.sections[0].header.paragraphs[0]
    header.clear()
    font(header.add_run('激光器接口转换板 PCB 设计方案'),9)
    doc.core_properties.title='激光器 3.3 V 转 5 V DB25 接口板设计方案'
    doc.core_properties.subject='JP4 十二路非隔离同相电平转换与 DB25 母口接口板'
    title=doc.add_paragraph(style='Title')
    font(title.add_run('激光器接口转换板\nPCB 设计方案'),25,True,name='微软雅黑')
    p(doc,'JP4 输入  12 路 3.3 V 转 5 V  DB25 母口',12,True)
    p(doc,'版本 1.0    日期 2026年11月15日    阶段 方案评审与打样准备',9.5)
    p(doc,'建议制作一块非隔离接口 PCB：两颗 Nexperia 74AHCT541APW 完成十二路单向同相转换，输出直接接 DB25 母口。增加输入及输出下拉、串联电阻、5 V 欠压检测、手动 EN 锁存和测试点。该芯片具有 TTL 输入与掉电 Ioff 特性，适合此类 3.3 V 到 5 V 转换。[1]')
    p(doc,'本板对应 JPT YDFLP-E-20-M7-S-R，沿用当前激光从站的十二路 GPIO，不增加 MCU，也不改变 EtherCAT PDO。它需要外接稳压 5 V 直流电源；3.3 V 指输入信号幅度。供电可来自现有 24 V 分线器下的 5 V 降压支路。')
    picture(doc,'01_architecture','图 1 推荐板卡结构')
    table(doc,['项目','初版建议'],[
        ['输入与输出','J1 IDC16 接 JP4；J3 DB25 母口接激光器公头'],
        ['主器件','U1 U2 均用 74AHCT541APW TSSOP20'],
        ['供电与尺寸','外接 5 V；约 85 × 65 mm 双层板，尺寸待机械复核'],
        ['设计边界','非隔离；欠压与手动 EN 仅管理信号路径许可']
    ],[1.4,5.5],size=10.3)

    newpage(doc,'2 十二路信号和芯片引脚定义')
    p(doc,'以下映射直接沿用 laser_board_jp4.h，并核对归档固件来源。A0 至 A7 和 Y0 至 Y7 为本次选定 Nexperia 器件的命名，不按其他厂商的编号猜测。[1]',10.5)
    table(doc,['JP4','MCU','输入端 脚号','输出端 脚号','DB25','信号'],[
        [str(r['jp']),r['mcu'],f"{r['ic']}.{r['a']} ({r['a_pin']})",
         f"{r['ic']}.{r['y']} ({r['y_pin']})",str(r['db']),r['signal']]
        for r in spec
    ],[.5,.75,1.5,1.5,.65,2.0],size=10.2,center=(0,1,2,3,4))
    table(doc,['芯片公共连接','原理图定义'],[
        ['U1 U2 脚 20 与脚 10','20 接 5V_BOARD；10 接 GND；各配就近 100 nF'],
        ['U1 U2 脚 1 与脚 19','四个 OE 输入并到 OE_N；由 10 kΩ 上拉至 5V_BOARD'],
        ['U2 A4 至 A7','脚 6 至 9 接 GND，不悬空'],
        ['U2 Y4 至 Y7','脚 14 至 11 留空，不接激光器任何引脚'],
        ['JP4 的其他脚','16 接 GND；9 13 15 保持不连接']
    ],[1.8,5.1],size=10.1)
    p(doc,'本方案的 JP4-15 不用于取电；JP4-13 的 VCC1 未确认为 5 V；JP4-9 是 FSMC_NOE 总线信号。连接器的实际间距、针 1 与排线对应关系在画封装前现场确认。',10.3)

    newpage(doc,'3 通道电路与电平裕量')
    picture(doc,'02_one_channel','图 2 每路信号的建议电路与打样初值')
    p(doc,'每路输入经过 100 Ω 串联电阻后进入 A 端，A 端用 47 kΩ 下拉。Y 端经过 33 Ω 输出串联电阻到 DB25，在连接器侧用 10 kΩ 下拉。输出禁用时芯片为高阻，下拉用于形成默认低电平；MO 和 PA 应在复位、断电与线束断开条件下重点测试。')
    h(doc,'候选芯片仍需按负载确认',2)
    p(doc,'输入侧采用 TTL 门限，3.3 V GPIO 可以被识别为高电平。输出侧由 5 V 电源提供电平，但输出高电压随电流变化。例如该数据手册在 4.5 V 供电时，8 mA 拉电流条件的保证高电平低于 4.6 V。因此不能仅凭“5 V 供电”证明符合激光器输入要求。[1]')
    p(doc,'JPT 接口要求高电平处于约 4.6 至 5.4 V、低电平接近 0 V 且不高于约 0.5 V。[6] 激光器输入电流及内部拉电阻尚未给出，74AHCT541A 在本方案中为推荐打样候选，正式定型需要输入负载资料及带载验证。')
    p(doc,'10 kΩ 输出下拉在高电平时自身消耗约 0.5 mA。禁用状态若要保持低于 0.5 V，流入该节点的总漏电或上拉电流应低于约 50 μA。应同时检查激光器内部偏置、芯片 Ioff、ESD 器件漏电和线束条件。电阻可调整，但不能只改善低电平而忽略高电平裕量。',10.5)

    newpage(doc,'4 供电 欠压与手动 EN 锁存')
    picture(doc,'03_enable_logic','图 3 电源监测和手动 EN 的逻辑关系',6.2)
    p(doc,'U3 选 TPS3808G01DBVR，供电为 5V_BOARD。SENSE 上分压 108 kΩ、下分压 10 kΩ，均取 0.1%；按标称 0.405 V 阈值计算，欠压点约 4.779 V，容差和迟滞另行复核。CT 留空时标称复位延迟 20 ms，该等待只用于板卡电源稳定。[2]')
    table(doc,['连接','定义'],[
        ['U3 DBV 封装','1 RESET_N、2 GND、3 MR_N、4 CT、5 SENSE、6 VDD'],
        ['RESET_N 与 MR_N','RESET_N 经 10 kΩ 上拉至 5 V，接 U4 脚 1；MR_N 经 10 kΩ 上拉，S2 按下将 MR_N 接地'],
        ['U4 通道 1','脚 2 D 与脚 4 SD_N 接 5 V；脚 3 CP 接 S1 上升沿；脚 5 Q 经 100 Ω 接 Q1 栅极；脚 6 留空'],
        ['S1 与 Q1','S1 通过 1 kΩ 接 5 V；CP 用 10 kΩ 下拉和 100 nF 对地。Q1 栅极串 100 Ω，另用 100 kΩ 下拉'],
        ['Q1 与 OE_N','AO3400A：G=1 S=2 D=3；S 接 GND，D 接 OE_N；EN 锁存为 1 时允许输出'],
        ['U4 未用通道','脚 13 接 GND；10 接 5 V；11、12 接 GND；8、9 留空；14 为 VCC，7 为 GND']
    ],[1.45,5.45],size=9.9)
    p(doc,'S1 为信号路径 EN。恢复时先由主站撤销 prepare 与 emit，使固件回到关闭状态，确认 MO 与 PA 为低；按 EN 后再重新发起准备及出光流程，以重新建立功率锁存和 MO 先导时序。该逻辑不检测 MCU 重启、通信心跳或光学输出，现有 PLC 也不回读 EN 状态。[3][4]',10.2)

    newpage(doc,'5 供电接口 DB25 外围与布局')
    picture(doc,'04_power','图 4 供电保护与欠压分压网络',6.0)
    table(doc,['接口或网络','要求'],[
        ['J2 与供电','输入稳压 5 V，建议 5.0 V ±2%。F1 初值 250 mA；经 Q2 反接保护后形成 5V_BOARD'],
        ['电源压降','复核保险丝、Q2、走线与连接器压降；监测点在保护器件之后。禁止把 24 V 接到本板'],
        ['DB25 10 至 15','PCB 均并入信号 GND；与 JP4-16 及本板 GND 共地'],
        ['DB25-22','经 R_P22 0 Ω 接 GND，初版不支持动态红光或外部脉宽控制'],
        ['DB25-23','单独引至 J4：STOP_5V 和 GND；预留 33 Ω 串联及 10 kΩ 下拉。外部回路提供规定电平，不永久接高'],
        ['其他 DB25 脚','16、21 只留状态测试点，不驱动、不接 MCU；17、24、25 不连接'],
        ['外壳与屏蔽','DB25 外壳引至独立 SHIELD/CHASSIS 焊盘，接地方式按机箱方案确定，不代替信号地']
    ],[1.6,5.3],size=10)
    p(doc,'Q2 的源漏连接与封装须按数据手册复核。[5] Pin23Stop 及独立急停回路按激光器手册与整机方案实现，外部 24 V 控制信号不能直接接 STOP_5V。10 kΩ 下拉仍须按激光器内部偏置验证，不能仅凭原理图宣称断线一定急停。[6]',10.2)

    newpage(doc,'6 机械结构与 PCB 布局建议')
    picture(doc,'05_layout','图 5 建议分区与走线方向 不是生产布局文件')
    p(doc,'建议双层 FR-4 板、约 85 × 65 mm，底层尽量保留连续 GND。J1 输入与 J3 输出分别靠近两侧，U1、U2 位于其间；串联电阻靠近驱动输出，输出下拉靠近连接器，去耦靠近芯片电源脚。')
    table(doc,['位置或约束','落实方法'],[
        ['J1 输入接口','带防反插结构的 2×8 接口，2.54 mm 作为候选间距；实板核实后再锁定'],
        ['J3 输出接口','25 位 DB25 母口、弯脚通孔、带固定螺柱；先选准确料号再建立封装'],
        ['孔位与安装','预留安装孔和绝缘间距，实际孔位结合连接器与机箱核对'],
        ['信号完整性','边沿远快于 20 kHz 的重复周期；保留串阻调整位，避免支线和大回路'],
        ['测试点','十二路输入及输出、5V_BOARD、GND、OE_N、RESET_N、EN_LATCH'],
        ['指示灯','电源灯接 5V_BOARD；EN 灯接 U4 Q，各经限流电阻；不直接挂在 PA 或 PRR 信号线上'],
        ['ESD 预留','输出端预留低电容 ESD 阵列位置，器件需按工作电压、漏电、钳位和输出负载选定']
    ],[1.5,5.4],size=10.1)
    p(doc,'不要把 74HC541、74AHC541 或不同型号的 245 直接当作替换料。候选芯片、DB25 母口和防反插排针都要依据各自数据手册核对符号、针号和焊盘；图 5 不能作为尺寸或布线依据。',10.2)

    newpage(doc,'7 初版 BOM 与装配参数')
    table(doc,['位号或组别','建议器件或初值','数量'],[
        ['U1 U2','Nexperia 74AHCT541APW，TSSOP20 / SOT360-1','2'],
        ['U3','TI TPS3808G01DBVR，SOT-23-6','1'],
        ['U4','Nexperia 74AHCT74PW，TSSOP14 / SOT402-1','1'],
        ['Q1 / Q2','AO3400A N-MOS / AO3401A P-MOS，SOT-23','各 1'],
        ['J1 / J2','IDC16 候选 2.54 mm / 5 V 两位电源端子','各 1'],
        ['J3 / J4','DB25 母口弯脚通孔 / 两位 STOP_5V 端子','各 1'],
        ['S1 S2','EN 按钮 / 解除 EN 按钮，常开瞬时型','2'],
        ['每路输入串阻','100 Ω，0603，1%','12'],
        ['每路输入下拉','47 kΩ，0603，1%','12'],
        ['每路输出串阻','33 Ω，0603，1%，保留调值','12'],
        ['每路输出下拉','10 kΩ，0603，1%，打样验证值','12'],
        ['SENSE 分压','108 kΩ 与 10 kΩ，0.1%','各 1'],
        ['控制电阻','OE、RESET、MR、CP 的 10 kΩ；Q1 栅极 100 Ω / 100 kΩ；Q2 栅极 100 kΩ；CP 串阻 1 kΩ','按连接表'],
        ['R_P22 与 STOP','0 Ω 固定低；STOP 33 Ω 串阻与 10 kΩ 下拉','各 1'],
        ['去耦与储能','每颗 U 各 100 nF；入口 10 μF + 1 μF；CP 100 nF','4 + 2 + 1'],
        ['F1 / 指示灯','低阻 250 mA 保险丝；电源和 EN 灯各带 2.2 kΩ 限流','1 / 2 组'],
        ['ESD 阵列','按十二路预留，型号及装配状态待定','待选']
    ],[1.4,4.7,.8],size=10)
    p(doc,'以上是设计与打样 BOM，连接器、ESD 和保险丝的准确料号尚未锁定。不能用未核对的通用封装直接投板。AHCT 输入为 3.3 V 高时有额外静态电流，电源预算应包含此项、输出下拉、激光器负载和指示灯。[1]',10.3)
    p(doc,'原理图建议采用统一网络名：IP0_3V3 至 IP7_3V3，LOCK_3V3、MO_3V3、PA_3V3、PRR_3V3，以及对应的 _5V 输出；另列 5V_BOARD、GND、OE_N、RESET_N、EN_LATCH。',10.3)

    newpage(doc,'8 打样验收与投板前待确认项')
    table(doc,['验收项目','判定或记录'],[
        ['针号与封装','逐线核对十二路映射；DB25 公母、背面及焊盘方向正确；ERC / DRC 通过'],
        ['输入与同相','3.3 V 输入在输出得到同相变化；逐位走码核对 IP0 至 IP7'],
        ['带载电平','激光器输入端的高低电平满足其手册，并记录电源、负载、温度及线束条件'],
        ['20 kHz 与锁存','测量 PRR 方波及 LOCK 脉冲幅度、宽度、边沿和通道延迟'],
        ['默认状态','上电未按 EN 时禁用；S2 或欠压清除许可；恢复后再次按 EN 才接通'],
        ['断电与复位','分别测试 MCU 与本板掉电、上电顺序、复位、拔掉输入线束；重点观察 MO / PA'],
        ['急停接口','独立验证 Pin23Stop 及外部回路；板卡 EN 不作为急停安全等级证明'],
        ['测试方式','先用等效负载测试；接入激光器量电平时保持独立物理禁光']
    ],[1.35,5.55],size=10.1)
    p(doc,'投板前的关键未决项是：激光器输入电流及内部偏置、板上供电压降、JP4 实物间距与朝向、DB25 准确封装、ESD 器件。方案完成后应先出原理图并评审，再完成布局、ERC / DRC、封装一比一打印核验和小批打样。',10.3)
    p(doc,'本方案尚未完成电路仿真、PCB 布线或硬件测量。电源监测与 EN 状态由新增电路管理，PLC 当前不回读该状态；软件的出光请求或固件状态位不能证明已经通过本板输出。',10.3)
    h(doc,'主要资料',2)
    refs=[
        ('[1] Nexperia 74AHCT541A','https://assets.nexperia.com/documents/data-sheet/74AHCT541A.pdf'),
        ('[2] TI TPS3808','https://www.ti.com/lit/ds/symlink/tps3808.pdf'),
        ('[3] Nexperia 74AHCT74','https://assets.nexperia.com/documents/data-sheet/74AHC_AHCT74.pdf'),
        ('[4] AOS AO3400A','https://www.aosmd.com/sites/default/files/res/datasheets/AO3400A.pdf'),
        ('[5] AOS AO3401A','https://www.aosmd.com/sites/default/files/res/datasheets/AO3401A.pdf'),
        ('[6] JPT J-SI-0036 V1.4','https://chpukomplekt.ru/f/jpt_ydflp-e-2030-m7-s-r_user_manual_v14.pdf')]
    for a,b in refs:link(doc,a,b)
    p(doc,'编制日期 2026年11月15日。十二路引脚依据当前 JP4 固件头文件，相关源文件和 HEX 与归档烧录来源一致。全部图示为设计示意，无实际制板或出光操作。',9.8)
    DOCX.parent.mkdir(parents=True,exist_ok=True);PDF.parent.mkdir(parents=True,exist_ok=True)
    doc.save(DOCX)
    specdata={'title':doc.core_properties.title,'date':'2026-11-15','stage':'proposal',
              'channels':spec,'buffer':'74AHCT541APW','buffer_quantity':2,
              'supply':'external regulated 5V','isolated':False,
              'vtrip_nominal':.405*(1+108000/10000),'supervisor':'TPS3808G01DBVR',
              'enable_latch':'74AHCT74PW','module_gpio_or_pdo_changes':False,
              'input_pulldown_ohm':47000,'output_pulldown_ohm':10000,
              'input_series_ohm':100,'output_series_ohm':33,
              'firmware_header_sha256':digest(wiring.FIRM/'Core/Inc/laser_board_jp4.h'),
              'firmware_hex_sha256':manifest['hex_sha256'],
              'figures':len(doc.inline_shapes),'tables':len(doc.tables),
              'manufacturing_ready':False,'actual_hardware_measurements':False,
              'open_items':['laser input load and bias','power budget and voltage margins','JP4 mechanical details',
                            'exact DB25 part and footprint','ESD selection','schematic and PCB verification'],
              'sources':refs,'hardware_actions':[]}
    (WORK/'design_spec.json').write_text(json.dumps(specdata,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'docx':str(DOCX),'figures':len(doc.inline_shapes),'tables':len(doc.tables),'channels':len(spec),'vtrip':specdata['vtrip_nominal']},ensure_ascii=False))


if __name__=='__main__':create()
