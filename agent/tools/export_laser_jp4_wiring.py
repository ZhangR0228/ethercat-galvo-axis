from pathlib import Path
import csv
import hashlib
import json
import re
import shutil
import zipfile
import pymupdf
from PIL import Image

root = Path(r'E:/IFOV')
base = root / '从站/激光/STM32源代码/control-test/STM32F407 Ethercat'
out = root / '从站/激光/电路图、资料/JP4接线图'
out.mkdir(parents=True, exist_ok=True)
header = (base / 'Core/Inc/laser_board_jp4.h').read_text(encoding='utf-8')
tex = root / '从站/激光/电路图、资料/laser_jp4_wiring_diagrams.tex'
text = tex.read_text(encoding='utf-8-sig')
build = json.loads((root / '从站/激光/固件/最新固件/JP4/trajectory_laser_db25_jp4.manifest.json').read_text(encoding='utf-8-sig'))
record = json.loads((root / '从站/激光/固件/最新固件/JP4/trajectory_laser_db25_jp4.programming.json').read_text(encoding='utf-8-sig'))
assert build['hex_sha256'] == record['hex_sha256']
source_header = next(x for x in build['source_files'] if x['path'].endswith('/Core/Inc/laser_board_jp4.h'))
assert hashlib.sha256((base / 'Core/Inc/laser_board_jp4.h').read_bytes()).hexdigest() == source_header['sha256']

rows = [
    ('IP0',1,'PC11',1,'IP0 / 功率最低位'),
    ('IP1',2,'PC10',2,'IP1 / 功率 bit1'),
    ('IP2',3,'PA10',3,'IP2 / 功率 bit2'),
    ('IP3',4,'PC12',4,'IP3 / 功率 bit3'),
    ('IP4',5,'PD2',5,'IP4 / 功率 bit4'),
    ('IP5',6,'PD3',6,'IP5 / 功率 bit5'),
    ('IP6',7,'PD6',7,'IP6 / 功率 bit6'),
    ('IP7',8,'PD7',8,'IP7 / 功率最高位'),
    ('LATCH',10,'PB3',9,'LOCK / 功率锁存，上升沿有效'),
    ('MO',11,'PA1',18,'MO / 准备使能'),
    ('PA',14,'PC2',19,'PA / 出光门控'),
    ('PRR',12,'PB5',20,'PRR / TIM3_CH2，20 kHz，50%'),
]
for tag,jp,mcu,db,desc in rows:
    port = re.search(r'#define\s+LASER_'+tag+r'_PORT\s+GPIO([A-G])', header).group(1)
    pin = re.search(r'#define\s+LASER_'+tag+r'_PIN\s+GPIO_PIN_(\d+)\s*/\*\s*JP4-(\d+)\s*->\s*DB25-(\d+)', header)
    assert f'P{port}{pin[1]}' == mcu
    assert int(pin[2]) == jp and int(pin[3]) == db
tex_rows = re.findall(r'^\s*(\d+)/(\d+)/(P[A-G]\d+)/(\d+)/(IP\d|LOCK|MO|PA|PRR)/', text, re.M)
assert len(tex_rows) == 12
for expected,actual in zip(rows,tex_rows):
    tag,jp,mcu,db,_ = expected
    n,tjp,tmcu,tdb,tsig = actual
    assert (int(tjp),tmcu,int(tdb),tsig) == (jp,mcu,db,'LOCK' if tag=='LATCH' else tag)
assert len({r[1] for r in rows}) == len({r[2] for r in rows}) == len({r[3] for r in rows}) == 12
assert not {r[1] for r in rows} & {9,13,15,16}

with (out/'signal_wiring.csv').open('w',encoding='utf-8-sig',newline='') as stream:
    writer=csv.writer(stream)
    writer.writerow(['线号','JP4脚号','MCU IO','转换通道示意','MCU侧','激光器侧','DB25脚号','信号与作用','备注'])
    for i,(tag,jp,mcu,db,desc) in enumerate(rows,1):
        writer.writerow([f'W{i}',jp,mcu,f'CH{i}','3.3 V','5 V逻辑',db,desc,'同相转换；CH号是本图线束标记，非指定模块端子号'])
    writer.writerow(['W13',16,'GND','GND','GND_MCU','GND_LASER',10,'信号地','非隔离型共地；真正隔离型两侧地不相连'])
    writer.writerow(['本地短接','不占GPIO','无','无','无','GND_LASER',22,'红光/脉宽使能固定低','YDFLP-E-20-M7-S-R：激光器侧接低，红光及外部脉宽设置关闭'])

lookup={r[1]:r for r in rows}
with (out/'jp4_pinout.csv').open('w',encoding='utf-8-sig',newline='') as stream:
    writer=csv.writer(stream)
    writer.writerow(['JP4脚号','MCU/网络','用途','DB25脚号','状态'])
    for jp in range(1,17):
        if jp in lookup:
            tag,_,mcu,db,desc=lookup[jp]
            writer.writerow([jp,mcu,desc,db,'使用，经电平转换'])
        else:
            network,note={9:('PD4 / FSMC_NOE','总线占用，不接激光'),13:('VCC1','电源脚，未确认电压，不当作5V'),15:('+3.3 V','电源脚，不是5V'),16:('GND','MCU侧信号地')}[jp]
            writer.writerow([jp,network,note,10 if jp==16 else '', '地线' if jp==16 else '保留'])

pdf = root / '从站/激光/电路图、资料/laser_jp4_wiring_diagrams.pdf'
shutil.copyfile(root/'agent/tmp/pdfs/laser_jp4_wiring/laser_jp4_wiring_diagrams.pdf',pdf)
doc = pymupdf.open(pdf)
assert len(doc)==4
names = ['01_full_wiring','02_jp4_header','03_db25_faces','04_level_shift_and_ground']
for page,name in zip(doc,names):
    assert page.rect.width > page.rect.height
    page.get_pixmap(dpi=300).save(out/f'{name}.png')
    (out/f'{name}.svg').write_text(page.get_svg_image(text_as_path=True),encoding='utf-8')
    page.get_pixmap(matrix=pymupdf.Matrix(.95,.95)).save(root/f'agent/tmp/pdfs/laser_jp4_wiring/final_{name}.png')

manifest = {
    'date':'2026-11-12',
    'board':'LAN9252 407 Protel Schematic.pdf / JP4 HEADER 8X2',
    'firmware_hex':'trajectory_laser_db25_jp4.hex',
    'firmware_sha256':record['hex_sha256'],
    'firmware_programmed_and_readback_verified':True,
    'actual_laser_model':'JPT YDFLP-E-20-M7-S-R',
    'laser_manual':'JPT J-SI-0036, YDFLP-E-20/30-M7-S-R, Version 1.4',
    'laser_ground_pins':'DB25 pins 10 through 15 are internally common; this harness uses pin 10.',
    'dynamic_outputs':12,
    'db25_22':'Held low externally on the laser side, not a GPIO output.',
    'validation':'12 rows checked against the header fingerprint in the programmed firmware manifest; 4 landscape PDF pages visually reviewed. No electrical or optical measurement.',
    'sources':[
        str(base/'Core/Inc/laser_board_jp4.h'),
        r'E:/STM32/resources/LAN9252 407 Protel Schematic.pdf',
        'https://www.assmann-wsw.com/uploads/datasheets/ASS_7208_CA.pdf',
        'https://chpukomplekt.ru/f/jpt_ydflp-e-2030-m7-s-r_user_manual_v14.pdf'
    ],
    'diagram_files':[{ 'file':p.name, 'sha256':hashlib.sha256(p.read_bytes()).hexdigest() }
                     for p in sorted(out.iterdir()) if p.suffix in {'.png','.svg','.csv'}],
    'pdf_sha256':hashlib.sha256(pdf.read_bytes()).hexdigest(),
    'tex_sha256':hashlib.sha256(tex.read_bytes()).hexdigest(),
}
(out/'wiring_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
readme='''激光从站 JP4 接线图组（2026-11-12）

01：完整线序，STM32 / JP4 -> 电平转换 -> 激光器 DB25。
02：JP4 16针排针，左奇右偶为原理图逻辑视图，不是PCB实物朝向。
03：DB25 公头和母座的对插面编号；焊接面左右镜像。
04：非隔离共地与真正隔离的电源、接地功能接法。

每张均提供 300 dpi PNG 和文字转路径的矢量 SVG。
PDF为A4横向，可直接打印；TeX为可编辑原稿，使用XeLaTeX编译，无外部图片依赖。
signal_wiring.csv 和 jp4_pinout.csv 使用带BOM的UTF-8编码，可用Excel打开。

硬件基线是本次确认的 Protel 原理图；12路映射已核对到实际烧录固件的头文件指纹。
激光器型号：JPT YDFLP-E-20-M7-S-R。
激光端已按 JPT J-SI-0036 V1.4（YDFLP-E-20/30-M7-S-R 用户手册）核对。
手册公开副本：https://chpukomplekt.ru/f/jpt_ydflp-e-2030-m7-s-r_user_manual_v14.pdf
修订：该型号 DB25-10--15 内部共地，本线束只需接10；旧CL2参考版的保守标注已更正。
DB25-22在激光器侧固定接低；JP4-9被总线占用，JP4-13/15不是信号脚。
Pin22低时关闭红光并禁用外部脉宽设置；脉宽须通过GUI设置并核对默认脉宽。
使用功率锁存上升沿需在GUI启用Pin9Lock；Pin23Stop启用后23脚低电平急停。
激光器使用独立24V主电源，上电后等待至少12秒；MO与PA按手册留出8--35ms准备间隔。
当前固件20kHz是台架设置，不保证达到额定20W；需按已设脉宽核对截止频率与功率曲线。
CH1--CH12是图中线束标签，不保证与任意转换模块端子编号相同。
接线图不代表电气波形或实际出光已经测量合格。
'''
(out/'README.txt').write_text(readme,encoding='utf-8-sig')
zip_path=root/'从站/激光/电路图、资料/laser_jp4_wiring_pack.zip'
with zipfile.ZipFile(zip_path,'w',compression=zipfile.ZIP_DEFLATED) as z:
    z.write(pdf,pdf.name)
    z.write(tex,tex.name)
    for p in sorted(out.iterdir()):
        z.write(p,'diagrams/'+p.name)
print('PASS: 12 signal mappings match programmed firmware; 4 PDF pages, 4 PNG, 4 SVG, 2 CSV exported.')
print('PDF:',pdf)
print('ZIP:',zip_path,'bytes:',zip_path.stat().st_size)
