"""Record the completed proposal review and publish its reviewed PDF."""
from pathlib import Path
import json
import hashlib
import shutil
import zipfile
from lxml import etree
from docx import Document
from pypdf import PdfReader
import build_laser_pcb_proposal as proposal


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    work=proposal.WORK
    rendered=work/'render_reviewed'
    pdf=rendered/(proposal.NAME+'.pdf')
    doc=Document(proposal.DOCX)
    spec=json.loads((work/'design_spec.json').read_text(encoding='utf-8'))
    rows, manifest, record=proposal.wiring.read_evidence()
    expected=[(1,'PC11',1,'IP0'),(2,'PC10',2,'IP1'),(3,'PA10',3,'IP2'),
              (4,'PC12',4,'IP3'),(5,'PD2',5,'IP4'),(6,'PD3',6,'IP5'),
              (7,'PD6',7,'IP6'),(8,'PD7',8,'IP7'),(10,'PB3',9,'LOCK'),
              (11,'PA1',18,'MO'),(14,'PC2',19,'PA'),(12,'PB5',20,'PRR')]
    assert [(r['jp'],r['mcu'],r['db'],r['signal']) for r in rows]==expected
    for r,c in zip(rows,spec['channels']):
        for key in ('jp','mcu','db','signal'):
            assert r[key]==c[key]
    for i,r in enumerate(spec['channels']):
        ch=i if i<8 else i-8
        assert r['ic']==('U1' if i<8 else 'U2')
        assert (r['a_pin'],r['y_pin'])==(ch+2,18-ch)
    assert len(doc.inline_shapes)==5 and len(doc.tables)==8
    assert len(doc.tables[1].rows)==13
    for tr,r in zip(doc.tables[1].rows[1:],spec['channels']):
        assert [c.text for c in tr.cells]==[
            str(r['jp']),r['mcu'],f"{r['ic']}.{r['a']} ({r['a_pin']})",
            f"{r['ic']}.{r['y']} ({r['y_pin']})",str(r['db']),r['signal']]
    reader=PdfReader(pdf)
    assert len(reader.pages)==8
    for n,pg in enumerate(reader.pages,1):
        assert abs(float(pg.mediabox.width)-612)<1
        assert abs(float(pg.mediabox.height)-792)<1
        assert len(pg.extract_text() or '')>250
        assert f'第 {n} 页' in pg.extract_text()
    text='\n'.join(p.text for p in doc.paragraphs)
    for token in ('YDFLP-E-20-M7-S-R','74AHCT541APW','4.779','4.6','50 μA',
                  'prepare 与 emit','尚未完成电路仿真','硬件测量'):
        assert token in text
    assert not spec['manufacturing_ready'] and not spec['actual_hardware_measurements']
    assert abs(spec['vtrip_nominal']-4.779)<1e-9
    ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
        'wp':'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'}
    with zipfile.ZipFile(proposal.DOCX) as archive:
        xml=etree.fromstring(archive.read('word/document.xml'))
        assert len(xml.xpath('//wp:docPr[@descr]',namespaces=ns))==5
        assert len(xml.xpath('//w:tbl/w:tr[1]/w:trPr/w:tblHeader',namespaces=ns))==8
        assert not xml.xpath('//w:trHeight[@w:hRule="exact"]',namespaces=ns)
    reviewed=[]
    for n in range(1,9):
        path=rendered/f'page-{n}.png'
        if n!=4:
            assert sha(path)==sha(work/'render_final'/f'page-{n}.png')
        reviewed.append({'page':n,'sha256':sha(path),'visual_review':'clean',
                         'review_basis':'opened full page' if n==4 else 'identical to opened full page in render_final'})
    proposal.PDF.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(pdf,proposal.PDF)
    report={'date':'2026-11-15','stage':'reviewed design proposal','pages':8,
            'figures':5,'tables':8,'channels':12,'source_mapping_check':'passed',
            'firmware_fingerprint_check':'passed','page_layout_review':reviewed,
            'actual_hardware_actions':[],'manufacturing_ready':False,
            'outputs':[{'path':str(f),'bytes':f.stat().st_size,'sha256':sha(f)}
                       for f in (proposal.DOCX,proposal.PDF)]}
    (work/'final_qa.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'pages':8,'figures':5,'tables':8,'channels':12,
                      'mapping_and_layout':'passed','outputs':report['outputs']},ensure_ascii=False))


if __name__=='__main__':
    main()
