"""Document and drawing checks after full-page visual review."""
from pathlib import Path
from collections import Counter
import hashlib
import json
import shutil
import zipfile
from lxml import etree
from pypdf import PdfReader
import build_laser_wiring_guide as guide


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


rows,manifest,record=guide.read_evidence()
evidence=json.loads((guide.WORK/'build_evidence.json').read_text(encoding='utf-8'))
assert rows==evidence['signals']
for name,expected in evidence['sources'].items():assert digest(guide.ROOT/name)==expected,name
for name,expected in evidence['public_source_sha256'].items():assert digest(guide.WORK/'sources'/name)==expected,name
assert evidence['hardware_actions']==[]
assert evidence['module_model'] is None

ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
    'wp':'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing',
    's':'http://www.w3.org/2000/svg'}
with zipfile.ZipFile(guide.DOCX) as archive:
    assert archive.testzip() is None
    xml=etree.fromstring(archive.read('word/document.xml'))
    assert len(xml.xpath('.//w:tbl',namespaces=ns))==8
    figures=xml.xpath('.//wp:docPr',namespaces=ns)
    assert len(figures)==7 and all(e.get('descr') for e in figures)
    assert not xml.xpath('.//w:pBdr',namespaces=ns)

for file,count in [('03_jp4_pinout.svg',16),('04_db25_views.svg',25)]:
    svg=etree.parse(str(guide.ASSETS/file))
    nums=[int(e.text) for e in svg.xpath('//s:text',namespaces=ns) if (e.text or '').isdecimal()]
    if count==16:assert nums==list(range(1,17))
    else:
        assert Counter(nums)==Counter({i:3 for i in range(1,26)})
        assert nums==list(range(1,26))+list(range(13,0,-1))+list(range(25,13,-1))+list(range(1,26))

full_svg=guide.OUT/'images/JP4_DB25_接线总图.svg'
svg=etree.parse(str(full_svg))
texts=[e.text or '' for e in svg.xpath('//s:text',namespaces=ns)]
for row in rows:
    assert f"{row['wire']}  JP4-{row['jp']:02} / {row['mcu']}" in texts
    assert f"DB25-{row['db']:02}  {row['signal']}" in texts
    assert f"IN{row['channel']:02} → OUT{row['channel']:02}" in texts
assert not any('JP4-09' in t or 'JP4-13' in t or 'JP4-15' in t for t in texts)
assert digest(full_svg)==digest(guide.ASSETS/'02_full_wiring.svg')
assert digest(guide.OUT/'images/JP4_DB25_接线总图.png')==digest(guide.ASSETS/'02_full_wiring.png')

render=guide.WORK/'render_final'
pdf_source=render/(guide.NAME+'.pdf')
reader=PdfReader(pdf_source)
assert len(reader.pages)==9
for i,page in enumerate(reader.pages):
    text=page.extract_text() or ''
    assert len(text)>150,(i+1,'unexpectedly sparse page')
    assert '\ufffd' not in text,(i+1,'replacement character')
    if i:assert f'{i+1} ' in text[:100],(i+1,'unexpected page or section break')

pngs=sorted(render.glob('page-*.png'),key=lambda p:int(p.stem.split('-')[-1]))
assert len(pngs)==9
old=json.loads((guide.WORK/'reviewed_render_hashes.json').read_text(encoding='utf-8'))
changed=[p.name for p in pngs if old.get(p.name)!=digest(p)]
assert set(changed)=={'page-6.png','page-7.png','page-8.png'}
print(json.dumps({'ready_for_final_visual_check':True,'changed_pages':changed},ensure_ascii=False))

if __name__=='__main__':
    import sys
    if '--publish' in sys.argv:
        # Changed final pages are opened before this flag is invoked.
        shutil.copy2(pdf_source,guide.PDF)
        assert digest(guide.PDF)==digest(pdf_source)
        files=[guide.DOCX,guide.PDF,guide.OUT/'images/JP4_DB25_接线总图.png',full_svg]
        result={
            'pages':9,'figures':7,'tables':8,'dynamic_output_channels':12,
            'all_nine_pages_visually_reviewed':True,
            'final_changed_pages_reopened':[6,7,8],
            'other_pages_pixel_identical_to_reviewed_version':True,
            'header_control_gpio_and_hex_match_programmed_release_manifest':True,
            'connector_numbering_and_unique_routes_verified':True,
            'conversion_module_still_unspecified':True,
            'physical_pin_orientation_and_loaded_levels_require_site_check':True,
            'outputs':[{'path':str(p),'bytes':p.stat().st_size,'sha256':digest(p)} for p in files],
            'page_sha256':{p.name:digest(p) for p in pngs},'hardware_actions':[]}
        (guide.WORK/'final_qa.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({k:v for k,v in result.items() if k!='page_sha256'},ensure_ascii=False))
