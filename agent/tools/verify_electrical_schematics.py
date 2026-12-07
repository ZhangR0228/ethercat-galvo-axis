from pathlib import Path
import ast, csv, json, zipfile, hashlib
import pymupdf as fitz

root=Path(r'E:\IFOV')
src=root/'多从站联合调试'/'实验硬件布置图'/'电气图'/'标准电气接线图'
pdf=src/'laser_galvo_electrical_schematics_R0.pdf'
script=root/'agent'/'tools'/'draw_electrical_schematics.py'
tree=ast.parse(script.read_text(encoding='utf-8'))
f=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='page3')
assigned=next(n for n in f.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='entries' for t in n.targets))
drawn=ast.literal_eval(assigned.value)
with (root/'从站'/'激光'/'电路图、资料'/'JP4接线图'/'signal_wiring.csv').open(encoding='utf-8-sig',newline='') as fh:
    source=list(csv.DictReader(fh))[:12]
for d,r in zip(drawn,source):
    assert d[:3]==(int(r['JP4脚号']),r['MCU IO'],int(r['DB25脚号'])), (d,r)
assert len(drawn)==len(source)==12
with (src/'wire_list.csv').open(encoding='utf-8-sig',newline='') as fh: wires=list(csv.DictReader(fh))
ids=[r['线号'] for r in wires]
assert len(ids)==len(set(ids)), 'Duplicate wire IDs'
doc=fitz.open(pdf)
assert len(doc)==6
for i,p in enumerate(doc):
    assert abs(p.rect.width-420*72/25.4)<1 and abs(p.rect.height-297*72/25.4)<1
    assert f'IFOV-EL-{i+1:03d}' in p.get_text()
    assert '\ufffd' not in p.get_text()
    assert len(p.get_drawings())>50
assert 'JP4-14' in doc[2].get_text() and 'PC2' in doc[2].get_text()
assert 'PG2' in doc[3].get_text() and 'PG5' in doc[3].get_text()
report={'status':'passed','pages':6,'format':'A3 landscape vector PDF','laser_mappings_checked_against_project_csv':12,'unique_wire_and_cable_ids':len(ids),'svg_sheets':len(list(src.glob('IFOV_EL_*.svg'))),'pdf_sha256':hashlib.sha256(pdf.read_bytes()).hexdigest(),'physical_pin_and_protection_review':'pending as annotated'}
(src/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
bundle=src/'laser_galvo_electrical_schematics_R0.zip'
with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
    z.write(pdf,pdf.name)
    for p in sorted(src.iterdir()):
        if p.is_file() and p.resolve()!=bundle.resolve(): z.write(p,p.name)
    z.write(script,script.name)
print(json.dumps({'checks':report,'bundle':str(bundle),'pdf_bytes':pdf.stat().st_size,'bundle_bytes':bundle.stat().st_size},ensure_ascii=False))
