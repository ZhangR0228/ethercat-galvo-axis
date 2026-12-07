"""Use the packaged DOCX rasterizer with Windows Word as PDF converter.

The selected Windows runtime has no bundled LibreOffice. No installed
LibreOffice is used. Word exports the actual DOCX; render_docx.py rasterizes it.
"""
from pathlib import Path
import importlib.util
import os
import subprocess
import sys

RUNTIME=Path('C:/Users/zhangruisong/.cache/codex-runtimes/codex-primary-runtime')
SKILL=Path('C:/Users/zhangruisong/.codex/plugins/cache/openai-primary-runtime/documents/26.1104.22356/skills/documents')
spec=importlib.util.spec_from_file_location('packaged_render_docx',SKILL/'render_docx.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
poppler=RUNTIME/'dependencies'/'native'/'poppler'/'Library'/'bin'
os.environ['PATH']=str(poppler)+os.pathsep+os.environ.get('PATH','')


def convert_with_word(doc_path,user_profile,convert_tmp_dir,stem,verbose=False):
    target=Path(convert_tmp_dir)/(stem+'.pdf')
    helper=Path(__file__).with_name('export_docx_with_word.ps1')
    result=subprocess.run(['powershell.exe','-STA','-NoProfile','-ExecutionPolicy','Bypass','-File',str(helper),
                           '-InputDocx',str(doc_path),'-OutputPdf',str(target)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=120)
    log=result.stdout+'\n'+result.stderr
    if verbose:print(log)
    if result.returncode or not target.exists():return '',log
    return str(target),log


module.convert_to_pdf=convert_with_word
module.main()
