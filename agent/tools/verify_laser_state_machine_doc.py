"""Record completed PDF rendering/visual review and check firmware stayed identical."""
from pathlib import Path
import hashlib
import json
import re
from pypdf import PdfReader

ROOT=Path(__file__).resolve().parents[2]
WORK=ROOT/'agent'/'build'/'laser_state_machine_20261117'
manifest=WORK/'manifest.json'
record=json.loads(manifest.read_text(encoding='utf-8'))
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
pdf=Path(record['pdf'])
assert sha(pdf)==record['pdf_sha256']
pages=PdfReader(str(pdf)).pages
assert len(pages)==4
text='\n'.join(page.extract_text() for page in pages)
for term in ('PREPARING','READY','EMITTING','UPDATE','FAULT','0x020D','TIMEOUT','38,512'):
    assert term in text,term
fw=ROOT/'从站'/'激光'/'STM32源代码'/'control-test'/'STM32F407 Ethercat'
for name,digest in record['source_files'].items():assert sha(fw/name)==digest,name
release=ROOT/'从站'/'激光'/'固件'/'最新固件'/'JP4'/'trajectory_laser_db25_jp4.hex'
assert sha(release)==record['hex_sha256']
readme=fw/'README.md'
block=readme.read_text(encoding='utf-8').split('## 激光从站状态机',1)[1].split('\n## ',1)[0]
for target in re.findall(r'\]\(([^)]+)\)',block):assert (readme.parent/target).resolve().is_file(),target
canonical=fw.parent/'docs'/'architecture'/'trajectory_segment_laser_binding.md'
mirror=ROOT/'从站'/'激光'/'电路图、资料'/'architecture'/'trajectory_segment_laser_binding.md'
assert canonical.read_bytes()==mirror.read_bytes()
canonical_text=canonical.read_text(encoding='utf-8')
assert canonical_text.count('PC9')==1 and '替代旧文档中的PC9使能' in canonical_text
record.update(page_count=4,visual_review_pending=False,
    visual_review='All four 120 dpi Poppler page images inspected; diagrams, tables, labels and footers readable with no clipping.',
    rendered_page_sha256={f'page-{n}.png':sha(WORK/f'page-{n}.png') for n in range(1,5)},
    linked_files_exist=True,source_and_programmed_hex_unchanged=True,
    documents={str(p.relative_to(ROOT)):sha(p) for p in (readme,canonical,mirror)})
manifest.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(dict(pdf=str(pdf),pages=4,visual_review_passed=True,firmware_unchanged=True),ensure_ascii=False))
