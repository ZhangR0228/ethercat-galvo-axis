"""Download the selected public-domain horizontal SVGs and build their local gallery."""
from pathlib import Path
import urllib.request, concurrent.futures, xml.etree.ElementTree as ET, json, re, hashlib
from datetime import datetime, timezone, timedelta
from html import escape
import pymupdf

ROOT=Path(__file__).resolve().parents[2]
CACHE=ROOT/'agent'/'tmp'/'svg_candidates'
CACHE.mkdir(parents=True,exist_ok=True)
CANDIDATES=[
 (226338,'ornamental-divider','Ornamental Divider','kobes'),
 (226339,'slim-ornamental-divider','Slim ornamental divider','kobes'),
 (201868,'ornamental-divider-englische-linie-fix','Ornamental Divider / Englische Linie','IceHand'),
 (1530,'filigree','filigree','molumen'),
 (309004,'fancy-decorative-divider','Fancy Decorative Divider','GDJ'),
 (342191,'decorative-divider','Decorative Divider','j4p4n'),
]
DEST=ROOT/'上位机前处理'/'输入轨迹SVG图'
SELECTED=[
 ('01_菱形折线长条.svg','菱形折线长条','直线、尖角、对称轮廓；建议首先转换此图。'),
 ('02_细菱形超长条.svg','细菱形超长条','很窄的折线长条，可用于大横向跨度轨迹。'),
 ('03_圆弧中环超长条.svg','圆弧中环超长条','两端渐细、中央圆环，包含直线和曲线。'),
 ('04_连续卷草长条.svg','连续卷草长条','重复回环曲线，可用于连续曲率变化的轨迹。'),
 ('05_对称复合花纹长条.svg','对称复合花纹长条','多组独立轮廓、直线和曲线组合。'),
 ('06_凯尔特编织长条.svg','凯尔特编织长条','复杂密集轮廓，含裁剪定义；适合后续复杂轨迹测试。'),
]

def num(s):
    m=re.match(r'\s*([-+.0-9eE]+)(.*)',s or '')
    if not m:return None
    value=float(m[1]);unit=m[2].strip()
    return value*{'mm':96/25.4,'cm':96/2.54,'in':96,'pt':96/72,'px':1,'':1}.get(unit,1)

def fetch(c):
    ident,slug,title,author=c
    url=f'https://openclipart.org/download/{ident}'
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0 (SVG research download)'})
    try:
        with urllib.request.urlopen(req,timeout=25) as r:
            data=r.read(2_000_001);content_type=r.headers.get('Content-Type','');final_url=r.url
        if len(data)>2_000_000:raise ValueError('SVG too large for this sample set')
        tree=ET.fromstring(data)
        if tree.tag.split('}')[-1]!='svg':raise ValueError('Not SVG XML')
        counts={}
        for e in tree.iter():
            tag=e.tag.split('}')[-1];counts[tag]=counts.get(tag,0)+1
        dims=[float(x) for x in re.split(r'[ ,]+',tree.get('viewBox','').strip()) if x]
        w,h=(dims[2],dims[3]) if len(dims)==4 else (num(tree.get('width')),num(tree.get('height')))
        external=[]
        for e in tree.iter():
            tag=e.tag.split('}')[-1]
            if tag in {'image','script','foreignObject','text'}:external.append(tag)
            for k,v in e.attrib.items():
                if k.split('}')[-1]=='href' and not v.startswith('#'):external.append('external href:'+v[:120])
                if re.search(r'url\(\s*[\"\x27]?https?://',v):external.append('external URL')
        out=CACHE/f'{ident}.svg';out.write_bytes(data)
        preview=CACHE/f'{ident}.png'
        doc=pymupdf.open(stream=data,filetype='svg')
        page=doc[0]; scale=min(1800/page.rect.width,420/page.rect.height)
        page.get_pixmap(matrix=pymupdf.Matrix(scale,scale),alpha=False).save(preview)
        return dict(id=ident,title=title,author=author,source_page=f'https://openclipart.org/detail/{ident}/{slug}',download_url=url,final_download_url=final_url,content_type=content_type,width=w,height=h,aspect_ratio=w/h if w and h else None,bytes=len(data),counts=counts,unsupported=external,sha256=hashlib.sha256(data).hexdigest(),local_svg=str(out),preview=str(preview),license='CC0 1.0 / public domain per Openclipart',license_source='https://openclipart.org/share')
    except Exception as e:return {'id':ident,'error':repr(e),'download_url':url}

def publish(results):
    """Keep source SVG bytes intact; refuse to overwrite a locally edited SVG."""
    date=datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    DEST.mkdir(parents=True,exist_ok=True)
    rows=[]
    for r,(filename,label,note) in zip(results,SELECTED):
        if 'error' in r or r['unsupported']:
            raise ValueError(f"SVG validation failed: {r}")
        data=Path(r['local_svg']).read_bytes()
        target=DEST/filename
        if target.exists() and target.read_bytes()!=data:
            raise FileExistsError(f'Locally modified SVG: {target}')
        row={k:v for k,v in r.items() if k not in {'local_svg','preview'}}
        row.update(filename=filename,label=label,note=note,downloaded_on=date,
                   license_url='https://creativecommons.org/publicdomain/zero/1.0/',
                   modified=False)
        rows.append(row)
    for r in rows:
        (DEST/r['filename']).write_bytes((CACHE/f"{r['id']}.svg").read_bytes())
    (DEST/'sources.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

    table=['| 文件 | 原始宽高比 | 特征 | 作者 / 来源 |',
           '| --- | ---: | --- | --- |']
    cards=[]
    for r in rows:
        table.append(f"| [{r['filename']}]({r['filename']}) | {r['aspect_ratio']:.2f}:1 | {r['note']} | [{r['author']} · {r['title']}]({r['source_page']}) |")
        cards.append(f'''<article>
<h2><a href="{escape(r['filename'],quote=True)}">{escape(r['filename'])}</a></h2>
<div class="drawing"><img src="{escape(r['filename'],quote=True)}" alt="{escape(r['label'],quote=True)}"></div>
<p>宽高比 {r['aspect_ratio']:.2f}:1 · {escape(r['note'])}</p>
<p><a href="{escape(r['source_page'],quote=True)}">原作品：{escape(r['title'])}</a> · {escape(r['author'])}</p>
</article>''')
    readme=f'''# 长条形 SVG 轨迹测试素材

从网上选取的 6 张横向长条纯矢量图，下载日期：{date}。打开 [预览.html](预览.html) 可集中查看，点击文件名可打开原始 SVG。

{chr(10).join(table)}

## 来源和授权

图形均下载自 Openclipart，保留下载所得 SVG 原始字节，没有拉伸、重画或转为位图。
Openclipart 的[授权说明](https://openclipart.org/share)将站内作品发布为公共领域 / [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)。
每张图的原作品页面、作者、实际下载地址、下载日期和 SHA-256 校验值保存在 [sources.json](sources.json)。

## 用于本项目

- 这些图主要使用黑色填充的闭合轮廓，不是单线连续走笔轨迹。一个 SVG `<path>` 也可能包含多个不连续子路径。
- 当前 `../轨迹分解算法/源代码/position_velocity_joint_mpc_split_demo.py` 读取 NC/G-code，尚不直接导入 SVG。
- 转换时先选择轮廓描边或填充扫描，展开变换和裁剪，将曲线按精度离散为直线，再生成 G0/G1 轨迹及出光状态。描边加工应沿矢量轮廓走线；黑色区域不会自动变成填充扫描线。
- 宽高比来自原始画布尺寸，不是毫米尺寸。加工前应按实际行程等比缩放并设置原点，确认空移段与加工段。
- 建议先用 `01`、`02` 检查折线，再用 `03`、`04` 检查曲线，最后用 `05`、`06` 检查多轮廓和复杂图形。

## 重新下载

在项目根目录执行 `python agent/tools/collect_strip_svg.py`，需要 `pymupdf`。脚本会检查 SVG XML、外部资源及渲染结果；如果目标 SVG 已被本地修改，会停止覆盖。
'''
    (DEST/'README.md').write_text(readme,encoding='utf-8')
    gallery='''<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>长条形 SVG 轨迹素材</title>
<style>
*{box-sizing:border-box}body{margin:32px auto;padding:0 20px;max-width:1240px;background:#f3f5f7;color:#192633;font:16px/1.6 "Microsoft YaHei",sans-serif}
h1{font-size:28px;margin-bottom:8px}h2{font-size:19px;margin:0 0 12px}a{color:#165fa3;text-decoration:none}a:hover{text-decoration:underline}
article{background:white;border:1px solid #dbe2e8;border-radius:10px;padding:20px;margin:22px 0}p{margin:8px 0;color:#536373}
.drawing{padding:20px 8px;min-height:100px;background:#fff;display:flex;align-items:center;justify-content:center}
img{display:block;width:100%;height:auto;max-height:300px;object-fit:contain}
</style><body><h1>长条形 SVG 轨迹素材</h1>
<p>6 张网上下载的原始矢量图 · 点击文件名打开 SVG · 画布宽高比约 4:1～24:1</p>
<p>图案为轮廓素材，转换为 NC/G-code 后可用于当前轨迹分解程序。<a href="README.md">使用说明</a> · <a href="sources.json">来源记录</a></p>
'''+''.join(cards)+'''
<p>来源：<a href="https://openclipart.org/share">Openclipart · 公共领域 / CC0 1.0</a></p></body></html>'''
    (DEST/'预览.html').write_text(gallery,encoding='utf-8')
    for r in rows:
        print(f"{r['filename']}  ratio={r['aspect_ratio']:.2f}:1  bytes={r['bytes']}  SHA256={r['sha256']}")

if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool: results=list(pool.map(fetch,CANDIDATES))
    (CACHE/'candidates.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    publish(results)
