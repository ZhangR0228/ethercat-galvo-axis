"""Document the flashed JP4 implementation; never modify firmware or hardware."""
from pathlib import Path
import hashlib
import html
import json
import math
import shutil
from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

ROOT = Path(__file__).resolve().parents[2]
FW = ROOT / '从站/激光/STM32源代码/control-test/STM32F407 Ethercat'
DOCS = ROOT / '从站/激光/电路图、资料/说明文档'
OUT = DOCS / 'output'
ASSETS = OUT / 'images'
PDF = OUT / 'pdf/激光从站状态机说明.pdf'
WORK = ROOT / 'agent/build/laser_state_machine_20261117'
RELEASE = ROOT / '从站/激光/固件/最新固件/JP4'
CANONICAL = FW.parent / 'docs/architecture/trajectory_segment_laser_binding.md'
MIRROR = ROOT / '从站/激光/电路图、资料/architecture/trajectory_segment_laser_binding.md'
HEX_SHA = '3fff74fb516f8d2874ac3fd5deaeca6322de15742e8756970efad5f473803934'
FONT = 'C:/Windows/Fonts/simhei.ttf'
PILFONT = 'C:/Windows/Fonts/msyh.ttc'
BLUE, GREEN, RED, GRAY, BLACK = '#185C86', '#256D51', '#A53C36', '#56636E', '#17212A'
pdfmetrics.registerFont(TTFont('CNState', FONT))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Figure:
    def __init__(self, name, height):
        self.name, self.w, self.h, self.items = name, 1400, height, []

    def rect(self, bounds, fill='white', stroke=BLUE, radius=12, width=2):
        self.items.append(('rect', bounds, fill, stroke, radius, width))

    def line(self, points, color=BLUE, width=3, arrow=False):
        self.items.append(('line', points, color, width))
        if arrow:
            x, y = points[-1]
            a, b = points[-2]
            angle = math.atan2(y - b, x - a)
            pts = [(x, y)] + [(x - 13 * math.cos(angle + delta), y - 13 * math.sin(angle + delta)) for delta in (-.42, .42)]
            self.items.append(('poly', pts, color))

    def text(self, x, y, text, size=24, color=BLACK, align='left'):
        self.items.append(('text', (x, y), text, size, color, align))

    def state(self, x, y, w, h, title, detail, color=BLUE):
        self.rect((x, y, x + w, y + h), '#F7FAFC', color)
        self.text(x + w / 2, y + 13, title, 30, color, 'center')
        self.text(x + w / 2, y + 56, detail, 22, BLACK, 'center')

    def save(self):
        im = Image.new('RGB', (self.w, self.h), 'white')
        d = ImageDraw.Draw(im)
        svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}"><rect width="100%" height="100%" fill="white"/>']
        for item in self.items:
            kind = item[0]
            if kind == 'rect':
                _, b, fill, stroke, r, width = item
                d.rounded_rectangle(b, r, fill, stroke, width)
                x, y, xx, yy = b
                svg.append(f'<rect x="{x}" y="{y}" width="{xx-x}" height="{yy-y}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>')
            elif kind == 'line':
                _, points, color, width = item
                d.line(points, fill=color, width=width, joint='curve')
                svg.append(f'<polyline points="{" ".join(f"{x},{y}" for x,y in points)}" fill="none" stroke="{color}" stroke-width="{width}"/>')
            elif kind == 'poly':
                _, points, color = item
                d.polygon(points, fill=color)
                svg.append(f'<polygon points="{" ".join(f"{x},{y}" for x,y in points)}" fill="{color}"/>')
            else:
                _, (x, y), text, size, color, align = item
                face = ImageFont.truetype(PILFONT, size)
                for i, line in enumerate(text.split('\n')):
                    yy = y + i * (size + 9)
                    d.text((x, yy), line, font=face, fill=color, anchor={'left':'lt','center':'mt','right':'rt'}[align])
                    svg.append(f'<text x="{x}" y="{yy+size*.86}" text-anchor="{{}}" font-family="Microsoft YaHei, SimHei, sans-serif" font-size="{size}" fill="{color}">{html.escape(line)}</text>'.format({'left':'start','center':'middle','right':'end'}[align]))
        im.save(ASSETS / (self.name + '.png'))
        (ASSETS / (self.name + '.svg')).write_text(''.join(svg) + '</svg>', encoding='utf-8')

    def pdf(self, c, left, top, width, page_height):
        scale = width / self.w
        c.saveState()
        c.translate(left, page_height - top - self.h * scale)
        c.scale(scale, scale)
        for item in self.items:
            kind = item[0]
            if kind == 'rect':
                _, (x, y, xx, yy), fill, stroke, radius, lw = item
                c.setFillColor(HexColor(fill)); c.setStrokeColor(HexColor(stroke)); c.setLineWidth(lw)
                c.roundRect(x, self.h - yy, xx - x, yy - y, radius, fill=1, stroke=1)
            elif kind == 'line':
                _, points, color, lw = item
                c.setStrokeColor(HexColor(color)); c.setLineWidth(lw)
                p = c.beginPath(); p.moveTo(points[0][0], self.h - points[0][1])
                for x, y in points[1:]: p.lineTo(x, self.h - y)
                c.drawPath(p)
            elif kind == 'poly':
                _, points, color = item
                c.setFillColor(HexColor(color))
                p = c.beginPath(); p.moveTo(points[0][0], self.h - points[0][1])
                for x, y in points[1:]: p.lineTo(x, self.h - y)
                p.close(); c.drawPath(p, fill=1, stroke=0)
            else:
                _, (x, y), text, size, color, align = item
                c.setFont('CNState', size); c.setFillColor(HexColor(color))
                draw = {'left':c.drawString, 'center':c.drawCentredString, 'right':c.drawRightString}[align]
                for i, line in enumerate(text.split('\n')): draw(x, self.h - y - i*(size+9) - size*.86, line)
        c.restoreState()
        return self.h * scale


def state_figure():
    f = Figure('激光从站状态机', 1050)
    f.text(700, 8, '逻辑状态归纳：由实际标志与输出推导，没有新增状态枚举', 25, GRAY, 'center')
    f.state(490, 75, 420, 105, '关光 OFF', 'PA=0 / MO=0 / PRR停止 / 功率码=0')
    f.text(700, 46, '初始化后', 20, GRAY, 'center')
    f.line([(700, 65), (700, 75)], arrow=True)
    f.state(220, 285, 410, 110, 'MO预备 PREPARING', 'MO=1 / PRR运行 / PA=0')
    f.state(220, 540, 410, 110, '待命 READY', 'MO已就绪 / PA=0 / 功率码=0')
    f.state(790, 540, 410, 110, 'PA有效 EMITTING', 'PA=1 / MO=1 / PRR运行')
    f.state(790, 285, 410, 110, '功率更新 UPDATE', '调用内瞬态：先撤PA，再写功率与LOCK')
    f.state(490, 850, 420, 110, '故障关断 FAULT', '故障锁存 / PA=MO=0 / PRR停止', RED)
    f.line([(700, 180), (700, 230), (425, 230), (425, 285)], arrow=True)
    f.text(350, 191, 'OP + 新鲜命令 + RUN + 无故障', 22, BLUE, 'center')
    f.line([(425, 395), (425, 540)], arrow=True)
    f.text(450, 445, 'MO就绪且P=0', 21)
    f.line([(630, 375), (790, 540)], arrow=True)
    f.text(670, 478, 'MO就绪且P>0', 21, BLUE, 'right')
    f.line([(630, 590), (790, 590)], arrow=True)
    f.text(710, 532, '有效MARK\n且功率码>0', 21, BLUE, 'center')
    f.line([(995, 650), (995, 705), (425, 705), (425, 650)], arrow=True)
    f.text(700, 720, '撤销出光请求 / 功率归零，RUN保留', 23, BLUE, 'center')
    f.line([(900, 540), (900, 395)], arrow=True)
    f.text(925, 450, '功率码改变', 21, BLUE)
    f.line([(1110, 395), (1110, 540)], arrow=True)
    f.text(1222, 425, 'MO已就绪\n且新码>0\n恢复PA', 21)
    f.rect((955, 790, 1360, 900), '#FFF9F8', RED)
    f.text(1157, 805, '任意正常状态', 25, RED, 'center')
    f.text(1157, 845, '序号异常 / 活性超时', 22, RED, 'center')
    f.line([(955, 900), (935, 900), (910, 900)], RED, arrow=True)
    f.line([(490, 905), (80, 905), (80, 128), (490, 128)], GREEN, arrow=True)
    f.text(100, 790, '新序号 + 0x8000\n关光复位帧', 22, GREEN)
    f.rect((180, 985, 1260, 1042), '#F3F5F7', GRAY, radius=4, width=1)
    f.text(720, 998, '公共转换：退出OP或RUN=0 -> OFF；故障位仍保留，除非有效复位。', 23, BLACK, 'center')
    return f


def power_figure():
    f = Figure('激光功率更新时序', 350)
    f.text(700, 5, 'MO已就绪、正在出光时，功率码发生改变', 26, BLACK, 'center')
    x0, x1, x2, x3, x4 = 220, 400, 700, 1000, 1270
    for y, label in [(100, 'PA'), (195, 'IP0~IP7'), (290, 'LOCK')]:
        f.text(30, y - 15, label, 26)
    f.line([(x0, 70), (x1, 70), (x1, 115), (x3, 115), (x3, 70), (x4, 70)], GREEN, 4)
    f.line([(x0, 195), (x1, 195), (x1+35, 170), (x3, 170), (x4, 170)], BLUE, 4)
    f.text(280, 205, '旧功率码', 21, BLUE, 'center')
    f.text(920, 205, '新功率码：0~255并行数据', 23, BLUE, 'center')
    f.line([(x0, 300), (x2, 300), (x2, 255), (x3, 255), (x3, 300), (x4, 300)], RED, 4)
    f.text(540, 125, '等待5us', 21, GRAY, 'center')
    f.text(850, 125, 'LOCK高保持5us', 21, GRAY, 'center')
    f.text(1125, 35, '条件仍满足则恢复PA', 21, GREEN, 'center')
    f.text(700, 325, '代码中的DWT等待示意；不是示波器实测波形。新码为0时PA保持低。', 21, GRAY, 'center')
    return f


def timeout_figure():
    f = Figure('激光旧命令超时时序', 400)
    f.text(700, 4, '假设冻结前已出光；横轴为最后一次新序号之后的时间', 25, BLACK, 'center')
    f.text(700, 46, '同一序号持续重复发送，接收计数增长，但活性时间不刷新', 23, GRAY, 'center')
    ticks = [(220, '0'), (620, '10'), (720, '11'), (1260, '200 ms')]
    for x, label in ticks:
        f.line([(x, 95), (x, 345)], '#D0D7DC', 1)
        f.text(x, 350, label, 23, BLACK, 'center')
    f.text(20, 135, 'EMITTING', 24)
    f.line([(220, 120), (720, 120), (720, 170), (1260, 170)], GREEN, 4)
    f.text(20, 245, 'TIMEOUT', 24)
    f.line([(220, 285), (720, 285), (720, 235), (1260, 235)], RED, 4)
    f.text(460, 88, '年龄<=10ms：仍新鲜', 21, BLUE, 'center')
    f.text(1010, 185, '年龄>10ms：锁存故障，持续关断', 22, RED, 'center')
    f.text(1000, 285, '// 横轴压缩 //', 20, GRAY, 'center')
    return f


class Report:
    def __init__(self):
        self.c = canvas.Canvas(str(PDF), pagesize=A4)
        self.c.setTitle('激光从站状态机说明 - JP4 2026-11-17')
        self.c.setAuthor('IFOV 工程文档')
        self.w, self.h = A4
        self.left, self.width, self.y, self.page = 42, A4[0]-84, 0, 0

    def new(self, title):
        if self.page: self.finish_page()
        self.page += 1
        self.y = 43
        self.write(title, 19, 25, after=7)
        self.write('JP4 / STM32F407 + LAN9252    2026-11-17    当前已烧录修复版', 8.5, 12, GRAY, after=13)

    def wrap(self, text, width, size):
        lines = []
        for paragraph in str(text).split('\n'):
            current = ''
            for ch in paragraph:
                if current and pdfmetrics.stringWidth(current+ch, 'CNState', size) > width:
                    lines.append(current); current = ch
                else: current += ch
            lines.append(current)
        return lines

    def write(self, text, size=9.5, leading=14, color=BLACK, after=8):
        self.c.setFont('CNState', size); self.c.setFillColor(HexColor(color))
        for line in self.wrap(text, self.width, size):
            assert self.y + leading < self.h-43, (self.page, 'text overflow', text)
            self.c.drawString(self.left, self.h-self.y-size*.86, line)
            self.y += leading
        self.y += after

    def heading(self, title): self.write(title, 12, 17, after=5)

    def fig(self, fig, width=None):
        width = width or self.width
        height = fig.pdf(self.c, self.left+(self.width-width)/2, self.y, width, self.h)
        self.y += height + 10
        assert self.y < self.h-43, (self.page, 'figure overflow')

    def table(self, headers, rows, widths, size=8.5):
        assert abs(sum(widths)-self.width)<1
        for rownum, row in enumerate([headers]+rows):
            wrapped = [self.wrap(cell, width-10, size) for cell,width in zip(row,widths)]
            rh = max(map(len, wrapped)) * (size+4) + 10
            assert self.y + rh < self.h-43, (self.page, 'table overflow', row)
            x = self.left
            for col, (lines, width) in enumerate(zip(wrapped,widths)):
                self.c.setFillColor(HexColor('#E9F0F6' if rownum==0 else '#FFFFFF'))
                self.c.setStrokeColor(HexColor('#CFD5DA')); self.c.setLineWidth(.4)
                self.c.rect(x, self.h-self.y-rh, width, rh, fill=1, stroke=1)
                self.c.setFont('CNState', size); self.c.setFillColor(HexColor(BLACK))
                for i, line in enumerate(lines): self.c.drawString(x+5, self.h-self.y-5-size*.86-i*(size+4), line)
                x += width
            self.y += rh
        self.y += 11

    def finish_page(self):
        self.c.setFont('CNState', 7.5); self.c.setFillColor(HexColor(GRAY))
        self.c.drawString(self.left, 23, '按实际C代码归纳；EMITTING为软件门控状态，非光学反馈。')
        self.c.drawRightString(self.w-self.left, 23, f'{self.page} / 4')
        self.c.showPage()

    def save(self):
        self.finish_page(); self.c.save()


def evidence():
    manifest = json.loads((RELEASE/'trajectory_laser_db25_jp4.manifest.json').read_text(encoding='utf-8-sig'))
    record = json.loads((RELEASE/'trajectory_laser_db25_jp4.programming.json').read_text(encoding='utf-8-sig'))
    assert sha(RELEASE/'trajectory_laser_db25_jp4.hex') == HEX_SHA == manifest['hex_sha256'] == record['hex_sha256']
    assert record['programmed_to_target'] and record['independent_readback_match'] and record['verified_bytes']==38512
    built = {row['path']:row['sha256'] for row in manifest['source_files']}
    hashes = {}
    for rel in ['Core/Src/trajectory_laser.c','Core/Src/laser_control.c','Core/Inc/trajectory_laser.h','Core/Inc/laser_board_jp4.h']:
        path=FW/rel; hashes[rel]=sha(path)
        assert built[path.relative_to(ROOT).as_posix()] == hashes[rel]
    return hashes


def create_report(figs):
    r = Report()
    r.new('激光从站状态机说明')
    r.write('本文对应2026-11-17已写入激光从站的JP4固件。状态名用于解释代码中的标志组合，固件并没有新增OFF/READY等枚举，也没有增加联锁操作。', after=5)
    r.fig(figs[0])
    r.heading('怎样读这张图')
    r.write('正常操作围绕开光、关光和调功率。主站后台持续递增Sequence；MO预备和功率锁存由从站处理。进入OP本身不会开光，RUN也只表示允许准备。')
    r.write('功率更新是函数内部的短暂动作，可发生在首次开光、MO预备、待命或出光期间；图中只展开正在出光时的调功路径。更新后按MO就绪与新功率条件返回。')
    r.write('故障关断的优先级高于普通状态。退出OP或RUN=0会撤销输出，但不会清除已锁存的故障。复位按新序号、无出光请求的关光复位帧执行。')

    r.new('状态、输出与功率更新')
    w=r.width
    r.table(['图示状态','进入/保持条件','MO / PA / PRR / 功率码'],[
        ['OFF 关光','prepare=0，或软件初始化结束','0 / 0 / 停止 / 0'],
        ['PREPARING MO预备','prepare=1；MO尚未达到预备时限','1 / 0 / 20kHz / 可已锁存非零码'],
        ['READY 待命','MO已就绪；当前不满足出光请求或有效功率为0','1 / 0 / 20kHz / 0'],
        ['EMITTING PA有效','MO已就绪；MARK、非零段号、请求及非零功率码均满足','1 / 1 / 20kHz / 非零'],
        ['UPDATE 功率更新','目标8位功率码与已锁存码不同；调用内瞬态','MO维持；PA先低；更新IP并发LOCK'],
        ['FAULT 故障关断','SEQUENCE_FAULT或TIMEOUT_FAULT置位','0 / 0 / 停止 / 0；故障锁存'],
    ],[95,181,w-276])
    r.heading('两种关光，输出行为不同')
    r.table(['命令示例','实际作用'],[
        ['Flags=0x0200，Duty=0','只撤销PA，功率码归零；MO和PRR保留，达到时限后进入待命。'],
        ['Flags=0x0000，Duty=0','RUN清零，完全关断PA、MO、PRR并清零功率。再次开光需重新预备MO。'],
    ],[155,w-155])
    r.heading('调功率的调用内动作')
    r.fig(figs[1])
    r.write('功率码 P = (min(Duty,1000) * 255 + 500) / 1000，取整数。PRR固定20kHz、50%占空比，功率由IP0~IP7并行码控制。相邻Duty若映射为同一个P，不重复锁存。', size=9)
    r.write('MO预备判定为HAL_GetTick()差值 > 8；1ms主机仿真在第9ms放行。首次直接发送MARK时，非零功率码可能先锁存，PA仍等待MO就绪。', size=9)

    r.new('旧命令超时与故障恢复')
    r.table(['收到的序号/命令','当前处理规则'],[
        ['首次命令 / delta=1','建立或刷新活性时间；65535->0是合法的delta=1。'],
        ['delta=0，重复旧帧','不刷新活性，不执行变化的正功率或重放旧开光。接收计数仍增加。'],
        ['同序号但改成限制性关光','立即完全关断并清除RUN/请求缓存；仍不刷新活性。相同的预备帧不会反复重启MO。'],
        ['delta>1，含跳号或倒退','锁存序号故障并关断。新命令恢复连续也不会自动解除故障。'],
    ],[157,w-157])
    r.fig(figs[2])
    r.write('TIMEOUT触发条件：OP有效、已接收过序号，且距最后新命令 > 10ms。先检查旧期限，再处理新帧，迟到的新帧不能掩盖已发生的超时。关光状态下也受该监督，主站仍应保持序号更新。')
    r.heading('故障复位')
    r.write('推荐复位帧：Duty=0，SegmentId=0，Sequence使用新值，Flags=0x8000。代码要求FAULT_RESET=1且LASER_REQUEST=0，并要求有新序号；同一复位帧反复重发不会反复清故障。')
    r.write('先发关光复位帧，确认故障位清除，再发新的开光命令。软件初始化会清故障；普通关光、退出OP或仅恢复新序号不会清故障。')
    r.write('图中的第11ms关断是1ms步进主机仿真结果。实际关断发生在下一次命令处理/Service执行时，需用实机测量；该机制不是独立硬件看门狗。', color=GRAY)

    r.new('PDO判读与最小操作')
    r.write('RxPDO仍为8字节：DutyPermille、SegmentId、Sequence、ControlFlags，各16位。TxPDO仍为6字节：Status、LastSequence、FrameCounter，各16位。单站可固定SegmentId=1，序号由主站周期程序自动维护。', size=9)
    r.table(['操作','Duty / SegmentId / Flags'],[
        ['关光复位','0 / 0 / 0x8000，新序号'],
        ['完全关光','0 / 0 / 0x0000，后台序号继续递增'],
        ['保留MO待命','0 / 0 / 0x0200，后台序号继续递增'],
        ['开光或调功率','目标0~1000 / 1 / 0x0301，后台序号继续递增'],
    ],[126,w-126])
    r.heading('Status是位集合，不是一个状态编号')
    r.table(['掩码','名称','实际含义'],[
        ['0x0001','OPERATIONAL','EtherCAT输出应用处于OP'],
        ['0x0002','FRAME_FRESH','距最后新命令<=10ms；不代表不存在故障'],
        ['0x0004','RUN_ACTIVE','缓存的RUN位；故障时仍可能为1'],
        ['0x0008','MARK_SEGMENT','缓存的段类型为MARK；不代表已经出光'],
        ['0x0010','EMITTING','软件已允许PA为高；不是光学反馈'],
        ['0x0100','SEQUENCE_FAULT','序号故障锁存'],
        ['0x0200','TIMEOUT_FAULT','命令活性超时锁存'],
    ],[65,133,w-198],8)
    r.write('例如正常MARK可为0x001F；旧MARK超时后可为0x020D：RUN和MARK仍为1，但EMITTING已为0。MO预备中与待命都可能回报0x0007，当前PDO没有独立MO_READY或UPDATE状态位。', size=9)
    r.heading('版本依据与验证范围')
    r.write('依据：trajectory_laser.c/.h、laser_control.c、laser_board_jp4.h及本次J-Link烧录记录。实际C代码19项主机回归与256级功率码回归已通过；38,512字节已写入并独立读回一致。', size=8.7)
    r.write('HEX SHA256：'+HEX_SHA, size=7.5, leading=12)
    r.write('启动后单次寄存器快照显示MO/PA低、PRR停止。旧MARK重复200ms的EtherCAT实机复测、示波器波形和光学测试仍待完成。本说明只描述固件已有行为，不增加硬件联锁或修改前端测试脉冲流程。', size=8.7, color=GRAY)
    r.save()


def markdown():
    return '''# 轨迹段与激光输出绑定算法及状态机

本文以2026-11-17已烧录的JP4固件为准，替代旧文档中的PC9使能和PWM占空比调功描述。源码为 `STM32F407 Ethercat/Core/Src/trajectory_laser.c` 与 `laser_control.c`。状态名称用于归纳布尔标志及输出，不是新增的C枚举，也不增加操作步骤。

## 1. 日常操作与协议

日常控制为开光、关光、调功率。主站周期任务自动递增16位Sequence，关光期间也持续递增；单站调试可以固定SegmentId=1，无需实际轨迹几何。

RxPDO为8字节：DutyPermille / SegmentId / Sequence / ControlFlags，各16位；TxPDO为6字节：Status / LastSequence / FrameCounter，各16位。

| 标志 | 掩码 | 含义 |
| --- | --- | --- |
| 段类型 | 0x0007 | 0=RAPID、1=MARK、2=DWELL，其余不允许PA |
| LASER_REQUEST | 0x0100 | 请求出光 |
| RUN_ACTIVE | 0x0200 | 允许MO预备 |
| FAULT_RESET | 0x8000 | 在无出光请求且有新序号时复位故障 |

| 操作 | Duty | SegmentId | Flags |
| --- | --- | --- | --- |
| 关光复位 | 0 | 0 | 0x8000，新序号 |
| 完全关光 | 0 | 0 | 0x0000，序号仍后台递增 |
| 保留MO待命 | 0 | 0 | 0x0200，序号仍后台递增 |
| 开光或调功率 | 目标0~1000 | 1或实际非零段号 | 0x0301，序号每周期递增 |

## 2. 两层判定

应用层计算：

```text
fresh   = 已有序号 AND uint32(now-last_new_command_tick) <= 10ms
prepare = OP AND fresh AND 无序号/超时故障 AND RUN_ACTIVE
emit    = LASER_REQUEST AND 段类型为MARK AND SegmentId非零
P       = (min(Duty,1000)*255+500)/1000  // 整数功率码
若emit为假，则有效P=0
```

底层在prepare为假时完全关断；prepare为真时启动MO与20kHz、50%占空比的PRR。只有MO预备完成且有效P非零才拉高PA。功率由IP0~IP7并行码控制，不由PRR占空比控制。

## 3. 逻辑状态机

```mermaid
stateDiagram-v2
    [*] --> OFF: 软件初始化
    OFF --> PREPARING: OP且命令新鲜、RUN有效、无故障
    PREPARING --> READY: MO的HAL tick差大于8且有效P为0
    PREPARING --> EMITTING: MO的HAL tick差大于8且有效P非零
    READY --> EMITTING: 有效MARK请求且有效P非零
    EMITTING --> READY: 撤销请求或功率归零，RUN保留
    EMITTING --> UPDATE: 8位功率码改变
    UPDATE --> EMITTING: MO已就绪且新P非零
    UPDATE --> READY: MO已就绪且新P为0
    UPDATE --> PREPARING: MO尚未就绪
    PREPARING --> OFF: RUN清零或退出OP
    READY --> OFF: RUN清零或退出OP
    EMITTING --> OFF: RUN清零或退出OP
    OFF --> FAULT: OP中活性超时或收到异常序号
    PREPARING --> FAULT: 活性超时或异常序号
    READY --> FAULT: 活性超时或异常序号
    EMITTING --> FAULT: 活性超时或异常序号
    FAULT --> OFF: 新序号的0x8000关光复位帧
```

UPDATE是函数调用内的瞬态动作，可发生在首次开光、预备、待命、出光期间；图中只展开在线调功路径，不是独立的PDO状态码。初始化及功率变化还包含功率锁存动作。

| 状态 | MO | PA | PRR | 功率码/说明 |
| --- | --- | --- | --- | --- |
| OFF 关光 | 0 | 0 | 停止 | 0；无故障时输出未允许准备 |
| PREPARING MO预备 | 1 | 0 | 20kHz | 可已锁存非零码，PA仍等待MO |
| READY 待命 | 1 | 0 | 20kHz | 0；MO已就绪 |
| EMITTING PA有效 | 1 | 1 | 20kHz | 非零；软件门控状态，非实测光输出 |
| UPDATE 功率更新 | 保持 | 先置0 | 保持 | 更新并行功率位，等待5us、LOCK高5us后拉低 |
| FAULT 故障关断 | 0 | 0 | 停止 | 0；序号/超时故障锁存 |

### MO预备和两种关光

MO预备条件是 `HAL_GetTick()-s_mo_start_tick > 8`。在1ms主机仿真中第9ms允许PA；实际时序仍需测量。预备一旦完成，在保持RUN时可反复门控PA，不必每次重新预备MO。

- 新序号的Flags=0x0200：PA低、功率码0，MO和PRR保留；完成MO预备后待命。
- 新序号的Flags=0x0000：PA低、MO低、PRR停止、功率码0；再次开光重新预备MO。
- 同序号但载荷改成限制性关光：特殊分支立即完全关断，并将缓存RUN/请求清除；不是普通的保留MO待命操作。

首次直接发送MARK时，代码可能先锁存非零功率码，再启动MO并等待预备时限，不能把“MO预备”理解为功率总是0。

### 在线调功动作

1. 只有新命令更新正功率；有效8位码与已锁存码不同才进入锁存。
2. PA拉低，EMITTING清0；更新三组GPIO上的IP0~IP7。
3. DWT等待5us，LOCK拉高；再等待5us后LOCK拉低。
4. MO已就绪且新码非零时恢复PA；码为0则保持PA低，MO尚未就绪则继续预备。

同一8位码不重复锁存。此时PRR仍固定20kHz、50%；不是用功率指令改变PWM占空比。

## 4. 序号、活性与故障恢复

`delta=uint16(sequence-last_sequence)`：首次建立基准，delta=1刷新活性，65535->0合法；delta=0不续期、不重放开光、不改变正功率；delta>1（含倒退）锁存序号故障。

在OP中、已有序号且年龄超过10ms时锁存超时。先检查旧期限，再处理新帧，迟到的新帧不能掩盖超时。即使已关光也受活性监督，主站后台仍需更新序号。

故障关断顺序为PA低、MO低、PRR停止、功率归零；仅恢复新序号、普通关光或退出OP不会清故障。

复位判定为FAULT_RESET=1、LASER_REQUEST=0，且首次或有新序号。推荐整帧Duty=0、SegmentId=0、Flags=0x8000以保持关光；确认故障清除后再发新的开光命令。重复相同复位帧不能反复清故障。

该监督由命令处理/Service执行，不是独立硬件看门狗。1ms主机仿真在最后新命令后的第11ms关断，重复旧MARK持续200ms仍保持关闭；物理关光时间没有据此完成实测验收。

## 5. 状态字的判读

| 掩码 | 名称 | 含义 |
| --- | --- | --- |
| 0x0001 | OPERATIONAL | EtherCAT输出应用处于OP |
| 0x0002 | FRAME_FRESH | 距最后新命令<=10ms，不保证无故障 |
| 0x0004 | RUN_ACTIVE | 缓存RUN位，故障时仍可为1 |
| 0x0008 | MARK_SEGMENT | 缓存段类型为MARK，不代表PA有效 |
| 0x0010 | EMITTING | 软件已允许PA高，不是光学反馈 |
| 0x0100 | SEQUENCE_FAULT | 序号故障锁存 |
| 0x0200 | TIMEOUT_FAULT | 命令活性超时锁存 |

Status是独立位集合，不能当作互斥状态编号。正常MARK可为0x001F；旧MARK超时可为0x020D，RUN和MARK仍为1，但EMITTING已清0。预备中和待命都可能为0x0007，当前PDO没有独立MO_READY或UPDATE位。

LastSequence会回报最近处理的非重复序号，包含已触发序号故障的帧；FrameCounter包含重复和故障帧，不能代替主站活性判断。两个计数器按16位回绕。

## 6. JP4输出与版本依据

MO=PA1/JP4-11/DB25-18；PA=PC2/JP4-14/DB25-19；PRR=PB5/JP4-12/DB25-20；LOCK=PB3/JP4-10/DB25-9。IP0~IP7占JP4-1~8。MCU为3.3V输出，激光器侧5V接口需由转换板提供。

对应HEX SHA256：`3fff74fb516f8d2874ac3fd5deaeca6322de15742e8756970efad5f473803934`。

已完成实际C代码19项主机回归、原JP4全部256级功率码回归、J-Link写入及38,512字节独立读回。启动后单次SWD快照显示MO/PA低、PRR停止。旧MARK的EtherCAT实机复测、示波器和光学验证仍待完成。

本说明描述固件已有逻辑，不更改固件、不增加外部联锁，也不改变前端原有100ms测试脉冲流程。软件EMITTING和GPIO状态不等同于激光器实际发光。
'''


def integrate_docs():
    before = WORK/'before'
    before.mkdir(parents=True, exist_ok=True)
    targets = [(CANONICAL,'source_architecture.md'),(MIRROR,'reference_architecture.md'),(FW/'README.md','firmware_README.md')]
    for path, name in targets:
        if not (before/name).exists(): shutil.copy2(path, before/name)
    article=markdown()
    CANONICAL.write_text(article, encoding='utf-8')
    MIRROR.write_text(article, encoding='utf-8')
    readme=FW/'README.md'
    value=readme.read_text(encoding='utf-8-sig')
    start='## 激光从站状态机\n'
    if start in value:
        left, rest=value.split(start,1)
        value=left+rest[rest.index('## TxPDO'):]
    section='''## 激光从站状态机

下图按当前已烧录的JP4代码归纳；状态名不是新增枚举或PDO状态码。

![激光从站状态机](../../../电路图、资料/说明文档/output/images/激光从站状态机.svg)

正常转换：关光 -> MO预备 -> 待命/PA有效；有效新功率码变化时先撤PA、更新并行码与LOCK，再按MO就绪状态恢复。FAULT优先关断，必须用新的无出光请求复位帧解除。

- 只撤销出光请求但RUN保留：PA关、功率码0，MO/PRR保留待命。
- RUN清零或退出OP：PA、MO、PRR全部关闭，功率归零。
- MO预备中可已锁存非零功率，PA仍需等待HAL tick差大于8。
- 预备中与待命都可能回报0x0007；Status是位集合，没有独立MO_READY状态位。

图示状态及全部输出、超时与复位条件见 [当前算法与状态机](../docs/architecture/trajectory_segment_laser_binding.md)。
可直接阅读 [状态机PDF说明](../../../电路图、资料/说明文档/output/pdf/激光从站状态机说明.pdf)。

'''
    value=value.replace('## TxPDO（6 字节）',section+'## TxPDO（6 字节）',1)
    readme.write_text(value,encoding='utf-8',newline='\n')


def main():
    for path in [ASSETS, PDF.parent, WORK]: path.mkdir(parents=True, exist_ok=True)
    hashes=evidence()
    figures=[state_figure(),power_figure(),timeout_figure()]
    for fig in figures: fig.save()
    create_report(figures)
    integrate_docs()
    assert evidence()==hashes
    report={'client_date':'2026-11-17','pdf':str(PDF),'pdf_sha256':sha(PDF),'hex_sha256':HEX_SHA,
            'source_files':hashes,'logical_states':['OFF','PREPARING','READY','EMITTING','UPDATE (transient)','FAULT'],
            'diagrams':[str(ASSETS/(f.name+'.svg')) for f in figures],
            'firmware_modified':False,'hardware_actions':[], 'visual_review_pending':True}
    (WORK/'manifest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:report[k] for k in ['pdf','logical_states','firmware_modified','visual_review_pending']},ensure_ascii=False))


if __name__=='__main__':main()
