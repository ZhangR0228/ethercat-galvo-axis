from pathlib import Path
import subprocess,hashlib,json,sys
ROOT=Path(r'E:\IFOV').resolve();A=ROOT/'agent'/'目录整理'
old='历史版本/报告文档/docx/研究生中期报告_图表公式规范版.docx'
tag='before-latest-cleanup-20261113'
out=subprocess.check_output([sys.executable,'-X','utf8',str(ROOT/'agent'/'tools'/'restore_git_file.py'),tag,old],encoding='utf-8').strip()
restored=Path(out).resolve();allowed=(ROOT/'历史版本'/'恢复预览').resolve()
assert restored.is_relative_to(allowed) and restored!=allowed
content=restored.read_bytes()
expected=subprocess.check_output(['git','-c','safe.directory='+ROOT.as_posix(),'-C',str(ROOT),'show',tag+':'+old])
assert content==expected
result={'status':'passed','revision':tag,'old_file':old,'restored_bytes':len(content),'sha256':hashlib.sha256(content).hexdigest(),'current_files_overwritten':False}
(A/'git_recovery_verified.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
restored.unlink()
for parent in restored.parents:
    if parent==ROOT or not parent.is_relative_to(allowed):break
    try:parent.rmdir()
    except OSError:break
print(json.dumps(result,ensure_ascii=False))
