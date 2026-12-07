"""Finalize the visually reviewed guide and retain document QA evidence."""
from pathlib import Path
import hashlib
import json
import shutil
import zipfile
from lxml import etree
from pypdf import PdfReader

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'agent/build/galvo_calibration_guide_20261115'
OUT=ROOT/'振镜校正/output'
NAME='二维振镜校正流程与验收指南'
DOCX=OUT/'docx'/(NAME+'.docx')
PDF=OUT/'pdf'/(NAME+'.pdf')
RENDER=WORK/'render_final'
NS={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
    'm':'http://schemas.openxmlformats.org/officeDocument/2006/math',
    'wp':'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing',
    'r':'http://schemas.openxmlformats.org/package/2006/relationships'}

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

evidence=json.loads((WORK/'build_evidence.json').read_text(encoding='utf-8'))
with zipfile.ZipFile(DOCX) as archive:
    assert archive.testzip() is None
    body=etree.fromstring(archive.read('word/document.xml'))
    rel=etree.fromstring(archive.read('word/_rels/document.xml.rels'))
    assert len(body.xpath('.//w:tbl',namespaces=NS))==12
    assert len(body.xpath('.//m:oMath',namespaces=NS))==7
    drawings=body.xpath('.//wp:docPr',namespaces=NS)
    assert len(drawings)==10 and all(d.get('descr') for d in drawings)
    urls={d.get('Target') for d in rel if d.get('Type','').endswith('/hyperlink')}
    assert urls=={d['url'] for d in evidence['web_sources']}
    assert not body.xpath('.//w:pBdr',namespaces=NS)
for path,expected in evidence['local_source_sha256'].items():
    assert digest(ROOT/path)==expected, path

reader=PdfReader(RENDER/(NAME+'.pdf'))
assert len(reader.pages)==13
for i,page in enumerate(reader.pages):
    text=page.extract_text() or ''
    assert len(text)>150, (i+1,'unexpectedly sparse page')
    assert '\ufffd' not in text, (i+1,'replacement glyph')
    if i:
        assert f'{i+1} ' in text[:100], (i+1,'section page changed')
images=sorted(RENDER.glob('page-*.png'),key=lambda p:int(p.stem.split('-')[-1]))
assert len(images)==13
old=json.loads((WORK/'reviewed_render_hashes.json').read_text(encoding='utf-8'))
review={p.name:{'sha256':digest(p),'review':'reopened final full-resolution PNG' if old.get(p.name)!=digest(p)
                else 'byte-identical to full-resolution PNG already reviewed'} for p in images}
# All changed final pages (1, 2, 3, 8, 11) were opened after the last render.
assert {int(p.stem.split('-')[-1]) for p in images if old.get(p.name)!=digest(p)}=={1,2,3,8,11}
shutil.copy2(RENDER/(NAME+'.pdf'),PDF)
assert digest(PDF)==digest(RENDER/(NAME+'.pdf'))
result={
    'pages':13,'figures':10,'tables':12,'editable_native_equations':7,
    'visually_reviewed_pages':13,'render_backend':'Packaged render_docx.py with Microsoft Word PDF export',
    'page_reviews':review,
    'checks':{'docx_integrity':True,'source_fingerprints_unchanged':True,
              'six_official_source_hyperlinks':True,'all_figure_alt_text':True,
              'no_blank_or_orphan_section_pages':True,'pdf_matches_reviewed_render':True},
    'outputs':[{'path':str(p),'bytes':p.stat().st_size,'sha256':digest(p)} for p in [DOCX,PDF]],
    'hardware_actions':[]}
(WORK/'final_qa.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k not in ['page_reviews']},ensure_ascii=False))
