from pathlib import Path
import json,hashlib,collections,zipfile,re,os,subprocess
ROOT=Path(r'E:\IFOV');A=ROOT/'agent'/'目录整理'
rows=json.loads((A/'plan.json').read_text(encoding='utf-8'))
byold={r['src']:r for r in rows}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
changed=[];checked=0;git_checked=0
for c in json.loads((A/'critical_hashes_before.json').read_text(encoding='utf-8')):
    r=byold[c['src']]
    if r['action'] not in {'keep','move'}:continue
    p=ROOT/r['dst']
    if p.suffix.lower()=='.md':continue
    checked+=1
    if not p.exists():
        try:
            b=subprocess.check_output(['git','-c','safe.directory='+ROOT.as_posix(),'-C',str(ROOT),'show','before-latest-cleanup-20261113:'+r['dst']])
            assert hashlib.sha256(b).hexdigest()==c['sha256']
            git_checked+=1
        except Exception:changed.append(str(p))
    elif sha(p)!=c['sha256']:changed.append(str(p))
assert not changed,changed
assert sha(ROOT/'文件目录大纲')==(A/'outline_original.sha256').read_text().strip()
unexpected=[p.name for p in ROOT.iterdir() if p.name not in {'文件目录大纲','主站','从站','上位机前处理','多从站联合调试','agent','历史版本','.git','.gitignore','.gitattributes'}]
assert not unexpected,unexpected
for base,allowed in [('主站',{'主站开源工具'}),('多从站联合调试',{'实验硬件布置图','硬件清单','测试日志'}),('多从站联合调试/实验硬件布置图',{'电路图','电气图'})]:
    assert {p.name for p in (ROOT/base).iterdir() if p.is_dir()}<=allowed
projects=[ROOT/'主站'/'主站开源工具'/'单站主站'/'galvo'/'master-galvo.vcxproj',ROOT/'主站'/'主站开源工具'/'单站主站'/'laser'/'master-laser.vcxproj']
missing=[]
for p in projects:
    t=p.read_text(encoding='utf-8-sig')
    for field in re.findall(r'<(?:AdditionalIncludeDirectories|AdditionalLibraryDirectories)>(.*?)</',t):
        for val in field.split(';'):
            if not val or '$(' in val or '%(' in val:continue
            q=p.parent/val.replace('\\','/')
            if not q.exists():missing.append(str(q))
assert not missing,missing
out={'critical_binary_and_TwinCAT_files_checked':checked,'historical_critical_files_verified_in_git':git_checked,'critical_hashes_unchanged':not changed,'outline_bytes_unchanged':True,'top_level_layout_matches':True,'single_slave_project_dependencies_valid':True,'archive_bytes':(ROOT/'历史版本'/'整理前辅助资料_20261113.zip').stat().st_size}
(A/'layout_verification.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(out,ensure_ascii=False))
