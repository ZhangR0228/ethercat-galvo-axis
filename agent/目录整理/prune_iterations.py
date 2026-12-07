from pathlib import Path
import subprocess,hashlib,json,sys,os,stat

ROOT=Path(r'E:\IFOV').resolve(); AUDIT=ROOT/'agent'/'目录整理'
TAG='before-latest-cleanup-20261113'
def git(*args):return subprocess.check_output(['git','-c','safe.directory='+ROOT.as_posix(),'-C',str(ROOT),*args])
def safe(rel):
    p=(ROOT/rel).resolve()
    if p==ROOT or not p.is_relative_to(ROOT) or p.is_symlink():raise ValueError(rel)
    return p
def tracked():
    d={}
    for entry in git('ls-tree','-r','-z',TAG).split(b'\0'):
        if not entry:continue
        meta,path=entry.split(b'\t',1); d[path.decode('utf-8')]=meta.split()[2].decode()
    return d

SELECT={
 '历史版本/报告文档/docx/研究生中期报告_标准流程图与论文风格版.docx':'历史版本/文档最新稿/学位论文中期报告.docx',
 '历史版本/报告文档/docx/标准流程图论文风格_render2/研究生中期报告_标准流程图与论文风格版.pdf':'历史版本/文档最新稿/学位论文中期报告_最近导出.pdf',
 '历史版本/报告源稿/midterm/中期报告_张瑞松.docx':'历史版本/文档最新稿/中期考核报告.docx',
 '历史版本/报告源稿/internship/研究生专业实践总结报告_张瑞松_10页扩充版.docx':'历史版本/文档最新稿/专业实践总结报告.docx',
}
REMOVE_PREFIXES=['历史版本/报告文档/','历史版本/报告源稿/','历史版本/报告素材/','历史版本/从站源码/','历史版本/电气图交付包/','从站/激光/固件/历史固件/','从站/振镜/固件/历史固件/']
DIAGRAM='多从站联合调试/实验硬件布置图/电气图/系统布置示意/'
APPROVED=DIAGRAM+'laser_galvo_system_3d_v1_2.png'

def make_plan():
    baseline=tracked();ops=[];mismatch=[]
    for rel,oid in baseline.items():
        action=None;dest=None
        if rel in SELECT:action='move_latest';dest=SELECT[rel]
        elif any(rel.startswith(p) for p in REMOVE_PREFIXES):action='remove_git_backed'
        elif rel.startswith(DIAGRAM) and rel!=APPROVED:action='remove_git_backed'
        if not action:continue
        p=safe(rel);b=p.read_bytes()
        raw=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
        if raw!=oid:
            mismatch.append(rel);continue
        if dest:
            q=safe(dest)
            if q.exists():raise RuntimeError('Destination exists: '+dest)
        ops.append({'action':action,'src':rel,'dst':dest,'git_blob':oid,'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b)})
    out={'baseline_tag':TAG,'baseline_commit':git('rev-parse',TAG).decode().strip(),'operations':ops,'retained_due_to_git_byte_difference':mismatch,'selection_notes':{'学位论文中期报告':'最新明确论文式DOCX；PDF仅为最近一次已有导出，未宣称与DOCX同步','中期考核报告':'独立用途；保留报告源稿midterm中已填姓名的较新稿','专业实践总结报告':'独立用途；保留10页扩充DOCX','三维接线示意':'用户明确认可V1.2，故保留V1.2而非更高编号'}}
    (AUDIT/'latest_only_plan.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'move_latest':sum(o['action']=='move_latest' for o in ops),'remove_git_backed':sum(o['action']=='remove_git_backed' for o in ops),'removed_worktree_MiB':round(sum(o['bytes'] for o in ops if o['action']=='remove_git_backed')/1048576,2),'git_byte_mismatch':mismatch},ensure_ascii=False))

def apply():
    plan=json.loads((AUDIT/'latest_only_plan.json').read_text(encoding='utf-8'))
    assert git('rev-parse',TAG).decode().strip()==plan['baseline_commit']
    for op in plan['operations']:
        p=safe(op['src'])
        if not p.exists():
            if op['action']=='move_latest':
                assert hashlib.sha256(safe(op['dst']).read_bytes()).hexdigest()==op['sha256']
            continue
        if hashlib.sha256(p.read_bytes()).hexdigest()!=op['sha256']:raise RuntimeError('Changed file: '+op['src'])
    for op in plan['operations']:
        p=safe(op['src'])
        if not p.exists():continue
        if op['action']=='move_latest':
            d=safe(op['dst']);d.parent.mkdir(parents=True,exist_ok=True);p.replace(d)
        else:
            if not os.access(p,os.W_OK):p.chmod(stat.S_IWRITE|stat.S_IREAD)
            try:p.unlink()
            except PermissionError:
                p.chmod(stat.S_IWRITE|stat.S_IREAD);p.unlink()
    for folder,ds,fs in os.walk(ROOT,topdown=False):
        p=Path(folder)
        if p==ROOT or '.git' in p.parts:continue
        safe(p.relative_to(ROOT))
        try:p.rmdir()
        except OSError:pass
    # Historical categories remain in the outline; use Git rather than duplicate files.
    for kind in ('激光','振镜'):(ROOT/'从站'/kind/'固件'/'历史固件').mkdir(parents=True,exist_ok=True)
    log={'baseline_tag':TAG,'baseline_commit':plan['baseline_commit'],'removed_count':sum(o['action']=='remove_git_backed' for o in plan['operations']),'retained_latest':[o['dst'] for o in plan['operations'] if o['action']=='move_latest'],'retained_due_to_git_byte_difference':plan['retained_due_to_git_byte_difference']}
    (AUDIT/'latest_only_result.json').write_text(json.dumps(log,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(log,ensure_ascii=False))

if __name__=='__main__':
    if sys.argv[-1]=='plan':make_plan()
    elif sys.argv[-1]=='apply':apply()
