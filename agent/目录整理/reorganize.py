from pathlib import Path
from urllib.parse import unquote, quote
import os, sys, re, json, csv, hashlib, collections, zipfile, shutil, posixpath, ntpath, ast

ROOT=Path(r'E:\IFOV').resolve()
AUDIT=ROOT/'agent'/'目录整理'
ARCHIVE=ROOT/'历史版本'/'整理前辅助资料_20261113.zip'
ALLOWED={'主站','从站','上位机前处理','多从站联合调试','agent','历史版本'}
BUILD_NAMES={'.vs','__pycache__','CMakeFiles'}
CACHE_EXT={'.pyc','.pyo','.obj','.o','.d','.crf','.ilk','.pdb','.ipdb','.iobj','.lastbuildstate','.recipe','.idb','.pch','.tlog'}
TEXT_EXT={'.md','.txt','.ps1','.py','.json','.xml','.vcxproj','.filters','.sln','.yml','.yaml','.tex','.cmake','.code-workspace','.html'}
PREFIXES={
 '主站/galvo':'主站/主站开源工具/单站主站/galvo',
 '主站/laser':'主站/主站开源工具/单站主站/laser',
 '主站/XPLC516e':'主站/主站开源工具/XPLC516e',
 '多从站联合调试/commissioning-tests':'主站/主站开源工具/联合调试主站/commissioning-tests',
 '多从站联合调试/galvo+laser':'主站/主站开源工具/联合调试主站/galvo+laser',
 '多从站联合调试/实验硬件布置图/标准电气接线图':'多从站联合调试/实验硬件布置图/电气图/标准电气接线图',
 '多从站联合调试/实验硬件布置图/系统布置示意':'多从站联合调试/实验硬件布置图/电气图/系统布置示意',
 '从站/激光/STM32源代码/control-test/legacy':'历史版本/从站源码/激光/control-test_legacy',
 '从站/激光/STM32源代码/legacy':'历史版本/从站源码/激光/legacy',
 '从站/振镜/STM32源代码/legacy':'历史版本/从站源码/振镜/legacy',
 '从站/振镜/STM32源代码/galvo-control-system':'历史版本/从站源码/振镜/galvo-control-system',
 'assets':'历史版本/报告素材',
 'report':'历史版本/报告源稿',
 'docs/system':'历史版本/项目技术总结',
 '.agents/skills':'agent/skills',
}

def safe(rel):
    p=ROOT/rel
    resolved=p.resolve()
    if resolved==ROOT or not resolved.is_relative_to(ROOT): raise ValueError('Unsafe workspace path: '+str(p))
    if p.is_symlink(): raise ValueError('Symlink operation refused: '+str(p))
    return p

def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def decode(data):
    for enc in ('utf-8-sig','gb18030','utf-16'):
        try:return data.decode(enc),enc
        except UnicodeError:pass
    return None,None

def remap_prefix(rel):
    for a,b in sorted(PREFIXES.items(),key=lambda kv:-len(kv[0])):
        if rel==a or rel.startswith(a+'/'):return b+rel[len(a):]
    return rel

def classify(rel):
    p=Path(rel); parts=rel.split('/'); name=p.name; low=rel.lower(); suf=p.suffix.lower()
    if rel.startswith('agent/'):return 'keep',rel,'整理记录或已归类工具'
    if name=='文件目录大纲' and len(parts)==1:return 'keep',rel,'用户目录规范，保留原始字节'
    if any(x in BUILD_NAMES or x.endswith('.tlog') for x in parts[:-1]) or suf in CACHE_EXT:
        return 'delete_cache',None,'可再生的编译/解释器/IDE中间文件'
    if any(x.lower().startswith('lo_profile') or x in {'miktex-appdata','miktex-local','lo_template_profile'} for x in parts):
        return 'delete_cache',None,'文档渲染器运行配置缓存'
    if parts[0] in {'tmp','output'}:
        if suf in {'.aux','.out','.toc','.synctex','.fls','.fdb_latexmk'}:return 'delete_cache',None,'LaTeX中间文件'
        if suf in {'.png','.jpg','.jpeg'} and (any(('render' in x.lower() or 'pages' in x.lower() or 'contact' in x.lower()) for x in parts[1:-1]) or low.startswith('tmp/pdfs/')):
            return 'delete_cache',None,'可由保留的PDF/文档重建的渲染预览页'
        if any(x in {'innovation_template_unzip','body','target_work','ppt25'} for x in parts[1:-1]) and suf in {'.xml','.rels'}:
            return 'delete_cache',None,'Office解包中间数据'
    if name in {'CMakeCache.txt','cmake_install.cmake','CTestTestfile.cmake','install_manifest.txt'}:return 'delete_cache',None,'可重建的CMake运行数据'
    if ('build' in parts or any(x.startswith('build-') for x in parts)) and suf in {'.vcxproj','.filters','.sln','.cmake','.rule'}:
        return 'delete_cache',None,'已失效的CMake生成工程；保留源码/库/生成头文件'
    if rel=='README.md':return 'move','agent/项目导航.md','项目入口移入大纲agent目录'
    if rel=='IFOV.code-workspace':return 'move','agent/IFOV.code-workspace','工作区配置集中保存'
    if rel.startswith('.vscode/'):
        return 'move','agent/工作区配置/'+rel.split('/',1)[1],'VS Code配置归类并并入工作区'
    if rel=='tools/New-Stm32BuildWorkspace.ps1' or rel=='tools/draw_electrical_schematics.py':
        return 'move','agent/tools/'+name,'当前构建/电气图生成工具'
    if rel.startswith('tools/'):return 'archive',None,'历史报告处理工具保留于压缩归档'
    if parts[0] in {'.deps','.pydeps'}:return 'archive',None,'旧文档生成依赖保留于压缩归档'
    if rel=='tmp/export_laser_jp4_wiring.py' or rel=='tmp/verify_electrical_schematics.py':
        return 'move','agent/tools/'+name,'接线图生成或校验工具'
    if rel.startswith('tmp/'):
        if len(parts)==2 and name.startswith(('laser_','laser-','jlink_')):
            if suf in {'.cpp','.vcxproj','.py'}:return 'move','主站/主站开源工具/激光诊断工具/'+name,'激光诊断主站工具'
            if suf=='.bin':return 'move','从站/激光/固件/历史固件/2026-11-12_调试读回/'+name,'硬件读回数据不能按临时文件删除'
            return 'move','从站/激光/测试结果/历史调试/'+name,'烧录/通信日志与截图'
        return 'archive',None,'未判定为缓存的临时源稿/脚本/资料保留归档'
    if rel.startswith('output/'):
        if name=='laser_galvo_electrical_schematics_R0.pdf':return 'move','多从站联合调试/实验硬件布置图/电气图/标准电气接线图/'+name,'当前标准电气图'
        if name=='laser_galvo_electrical_schematics_R0.zip':return 'move','历史版本/电气图交付包/'+name,'R0交付快照'
        if name.startswith('laser_'):
            return 'move','从站/激光/电路图、资料/说明文档/'+name,'激光说明文档'
        if name.startswith('galvo_'):
            return 'move','从站/振镜/电路图、资料/说明文档/'+name,'振镜说明文档'
        return 'move','历史版本/报告文档/'+rel.split('/',1)[1],'报告及导出结果归档'
    if rel.startswith('多从站联合调试/实验硬件布置图/') and len(parts)==3:
        return 'move','多从站联合调试/实验硬件布置图/电路图/'+name,'硬件设计资料'
    if parts[0]=='多从站联合调试' and len(parts)==2:
        return 'move','多从站联合调试/测试日志/试验方案/'+name,'试验方案与执行说明'
    dest=remap_prefix(rel)
    if dest!=rel:return 'move',dest,'按大纲归类工程或历史资料'
    if parts[0] in ALLOWED:return 'keep',rel,'已在大纲目录内'
    raise ValueError('Unclassified file: '+rel)

def plan():
    files=[]
    for folder,ds,fs in os.walk(ROOT,followlinks=False):
        for name in fs:
            p=Path(folder)/name; rel=p.relative_to(ROOT).as_posix()
            if rel.startswith('agent/目录整理/'):continue
            action,dest,reason=classify(rel)
            st=p.stat();safe(rel)
            if dest:safe(dest)
            files.append(dict(src=rel,action=action,dst=dest,reason=reason,bytes=st.st_size,mtime=st.st_mtime_ns))
    used={}
    for row in files:
        if row['action'] not in {'move','keep'}:continue
        dst=row['dst'];key=dst.casefold()
        if key in used:
            a=used[key]
            if sha(safe(a['src']))==sha(safe(row['src'])):
                row['action']='duplicate';row['duplicate_of']=a['dst'];row['reason']='与保留目标逐字节SHA256一致'
            else:
                p=Path(dst);row['dst']=str(p.with_name(p.stem+'__'+sha(safe(row['src']))[:8]+p.suffix)).replace('\\','/')
                used[row['dst'].casefold()]=row
        else:used[key]=row
    # Deduplicate only report exports/temp archives. Never deduplicate source trees.
    docs={}
    candidates=[r for r in files if r['action'] in {'move','archive'} and (r['src'].startswith('output/') or r['src'].startswith('tmp/')) and Path(r['src']).suffix.lower() in {'.pdf','.docx','.png','.jpg'}]
    candidates.sort(key=lambda r:(r['action']=='archive',len(r['src'])))
    for r in candidates:
        h=sha(safe(r['src']));r['sha256']=h
        if h in docs:
            k=docs[h];r['action']='duplicate';r['duplicate_of']=k['dst'] if k['action']=='move' else '@archive:'+k['src'];r['dst']=None;r['reason']='与已保留文档SHA256相同'
        else:docs[h]=r
    critical=[]
    for r in files:
        p=safe(r['src'])
        if (r['src'].startswith('从站/') and any(t in r['src'] for t in ['/固件/','/ESI文件、EEPROM烧录/','/twincat测试脚本/'])) or p.name=='文件目录大纲':
            critical.append({'src':r['src'],'sha256':sha(p),'action':r['action'],'dst':r['dst']})
    links=[]
    for r in files:
        if r['action'] not in {'move','keep'} or Path(r['src']).suffix.lower()!='.md':continue
        text,enc=decode(safe(r['src']).read_bytes())
        if text is None:continue
        for m in re.finditer(r'\]\((<[^>]+>|[^\)\n]+)\)',text):
            value=m.group(1);target=value.strip('<>');path=unquote(target.split('#')[0])
            if not path or re.match(r'^[a-z]+:',path,re.I) or path.startswith('#'):continue
            old=(safe(r['src']).parent/path).resolve()
            if old.is_relative_to(ROOT):links.append({'doc':r['src'],'raw':value,'target':old.relative_to(ROOT).as_posix(),'existed':old.exists()})
    (AUDIT/'plan.json').write_text(json.dumps(files,ensure_ascii=False,indent=2),encoding='utf-8')
    (AUDIT/'critical_hashes_before.json').write_text(json.dumps(critical,ensure_ascii=False,indent=2),encoding='utf-8')
    (AUDIT/'markdown_links_before.json').write_text(json.dumps(links,ensure_ascii=False,indent=2),encoding='utf-8')
    counts=collections.Counter(r['action'] for r in files)
    sizes={k:round(sum(r['bytes'] for r in files if r['action']==k)/1048576,2) for k in counts}
    print(json.dumps({'actions':counts,'MiB':sizes,'critical_files':len(critical),'outline_sha':sha(ROOT/'文件目录大纲'),'root_after':['文件目录大纲']+sorted(ALLOWED)},ensure_ascii=False))
    for r in files:
        if r['action']=='move' and any(n in r['src'] for n in ['New-Stm32','draw_electrical','master-galvo.vcxproj','master-laser.vcxproj','CMakeLists.txt','_R0.pdf']):print(json.dumps(r,ensure_ascii=False))

def apply():
    rows=json.loads((AUDIT/'plan.json').read_text(encoding='utf-8'))
    oldfiles={r['src'] for r in rows}
    olddirs={'.'}
    for f in oldfiles:
        p=Path(f)
        for d in p.parents:
            olddirs.add(d.as_posix())
    fmap={r['src']:r for r in rows}
    def target(rel):
        rel=rel.replace('\\','/').rstrip('/')
        if rel in fmap:
            r=fmap[rel]
            if r['action'] in {'keep','move'}:return r['dst']
            if r['action']=='archive':return ARCHIVE.relative_to(ROOT).as_posix()
            if r['action']=='duplicate':
                a=r['duplicate_of']
                return ARCHIVE.relative_to(ROOT).as_posix() if a.startswith('@archive:') else a
            return None
        moved=remap_prefix(rel)
        if moved!=rel:return moved
        if rel=='tools':return 'agent/tools'
        if rel in {'tmp','.deps','.pydeps'}:return ARCHIVE.relative_to(ROOT).as_posix()
        if rel=='output':return '历史版本/报告文档'
        if rel=='docs':return '历史版本/项目技术总结'
        if rel=='report':return '历史版本/报告源稿'
        return rel
    # Complete path preflight before ANY move or delete.
    for r in rows:
        p=safe(r['src'])
        if not p.exists() and r['action']=='move' and safe(r['dst']).exists():continue
        st=p.stat()
        if st.st_size!=r['bytes'] or st.st_mtime_ns!=r['mtime']:
            raise RuntimeError('File changed after planning: '+r['src'])
        if r['dst']:safe(r['dst'])
    print('PREFLIGHT_OK',len(rows),flush=True)
    ARCHIVE.parent.mkdir(parents=True,exist_ok=True)
    archive_rows=[r for r in rows if r['action']=='archive']
    archive_index=[]
    if not ARCHIVE.exists():
        with zipfile.ZipFile(ARCHIVE,'w',zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as z:
            for i,r in enumerate(archive_rows):
                z.write(safe(r['src']),r['src'])
                archive_index.append({'path':r['src'],'bytes':r['bytes']})
                if i and i%1000==0:print('ARCHIVE_FILES',i,flush=True)
            z.writestr('archive_index.json',json.dumps(archive_index,ensure_ascii=False,indent=2))
    with zipfile.ZipFile(ARCHIVE) as z:
        if not all(r['src'] in z.namelist() for r in archive_rows):raise RuntimeError('Existing archive is incomplete')
        bad=z.testzip()
        if bad:raise RuntimeError('Archive CRC failed: '+bad)
    print('ARCHIVE_CRC_OK',ARCHIVE.stat().st_size,flush=True)
    # Keep original plaintext for any path rewrite in a separate reversible patch backup.
    backup=zipfile.ZipFile(AUDIT/'path_edits_before.zip','a',zipfile.ZIP_DEFLATED)
    operations=[]; edits=[]; errors=[]
    for r in rows:
        if r['action']!='move':continue
        src=safe(r['src']);dst=safe(r['dst']);dst.parent.mkdir(parents=True,exist_ok=True)
        if not src.exists() and dst.exists():
            operations.append({'action':'move','from':r['src'],'to':r['dst']});continue
        if dst.exists():raise RuntimeError('Move collision: '+str(dst))
        src.replace(dst)
        operations.append({'action':'move','from':r['src'],'to':r['dst']})
    print('FILES_MOVED',len(operations),flush=True)
    def write_text(p,text,old,enc='utf-8'):
        if text==old:return
        rel=p.relative_to(ROOT).as_posix()
        backup.writestr(rel,p.read_bytes())
        # New path spelling may contain Chinese; normalize edited files to UTF-8.
        if p.suffix.lower()=='.ps1':p.write_bytes(b'\xef\xbb\xbf'+text.encode('utf-8'))
        else:p.write_text(text,encoding='utf-8',newline='')
        edits.append(rel)
    def rebase(oldsource,newsource,raw):
        if '$(' in raw or '%(' in raw or not raw or raw.startswith(('http:','https:')):return raw
        sep='\\' if '\\' in raw else '/'
        oldpath=(ROOT/oldsource).parent/raw.replace('\\','/')
        try:rel=oldpath.resolve().relative_to(ROOT).as_posix()
        except ValueError:return raw
        if rel not in oldfiles and rel not in olddirs:return raw
        newtarget=target(rel)
        if not newtarget:return raw
        result=os.path.relpath(ROOT/newtarget,(ROOT/newsource).parent)
        return result.replace('\\',sep).replace('/',sep)
    for r in rows:
        if r['action'] not in {'move','keep'}:continue
        p=safe(r['dst']);suf=p.suffix.lower()
        if suf not in TEXT_EXT and p.name!='CMakeLists.txt':continue
        # Do not mutate published hashes or device/import configuration records.
        if suf=='.json' and p.name!='IFOV.code-workspace':continue
        old,enc=decode(p.read_bytes())
        if old is None:continue
        new=old
        if suf=='.md':
            def mdlink(m):
                raw=m.group(1);wrapped=raw.startswith('<');v=raw.strip('<>')
                path,mark,frag=v.partition('#')
                if not path or re.match(r'^[a-z]+:',path,re.I):return m.group(0)
                rebased=rebase(r['src'],r['dst'],unquote(path))
                if rebased==unquote(path):return m.group(0)
                if '%20' in path:rebased=rebased.replace(' ','%20')
                if mark:rebased+='#'+frag
                if wrapped:rebased='<'+rebased+'>'
                return ']('+rebased+')'
            new=re.sub(r'\]\((<[^>]+>|[^\)\n]+)\)',mdlink,new)
        if suf in {'.vcxproj','.filters'}:
            def xmlvalue(m):
                a,value,b=m.groups()
                return a+';'.join(rebase(r['src'],r['dst'],v) for v in value.split(';'))+b
            new=re.sub(r'(<(?:AdditionalIncludeDirectories|AdditionalLibraryDirectories|OutDir|IntDir)>)([^<]+)(</[^>]+>)',xmlvalue,new)
            new=re.sub(r'(Include=")([^"]+)(")',lambda m:m.group(1)+rebase(r['src'],r['dst'],m.group(2))+m.group(3),new)
        if p.name=='CMakeLists.txt' and '联合调试主站/commissioning-tests/' in r['dst']:
            new=new.replace('${CMAKE_CURRENT_SOURCE_DIR}/../../主站/主站开源工具/SOEM-master/SOEM-master','${CMAKE_CURRENT_SOURCE_DIR}/../../SOEM-master/SOEM-master')
        if suf=='.ps1' and p.name in {'build_jp4.ps1','build_compensation.ps1'}:
            new=new.replace("'tools\\New-Stm32BuildWorkspace.ps1'","'agent\\tools\\New-Stm32BuildWorkspace.ps1'")
        if r['dst']=='agent/tools/New-Stm32BuildWorkspace.ps1':
            new=new.replace('"tmp\\$Name-', '"agent\\build\\$Name-')
        if r['dst']=='agent/tools/draw_electrical_schematics.py':
            new=new.replace("ROOT = Path(__file__).resolve().parents[1]", "ROOT = next(p for p in Path(__file__).resolve().parents if (p / '文件目录大纲').exists())")
            new=new.replace("OUT = ROOT / 'output' / 'pdf'", "OUT = ROOT / '多从站联合调试' / '实验硬件布置图' / '电气图' / '标准电气接线图'")
            new=new.replace("SRC = ROOT / '多从站联合调试' / '实验硬件布置图' / '标准电气接线图'",'SRC = OUT')
            new=new.replace("QA = ROOT / 'tmp' / 'pdfs' / 'electrical_schematics'", "QA = ROOT / 'agent' / 'tmp' / 'pdfs' / 'electrical_schematics'")
        if r['dst']=='agent/tools/export_laser_jp4_wiring.py':
            new=new.replace("ROOT = Path(r'E:\\IFOV')", "ROOT = next(p for p in Path(__file__).resolve().parents if (p / '文件目录大纲').exists())")
        if r['dst']=='agent/IFOV.code-workspace':
            data=json.loads(old);data['folders']=[{'path':'..'}]
            data['settings']={'cmake.sourceDirectory':'${workspaceFolder}/主站/主站开源工具/联合调试主站/commissioning-tests','cmake.buildDirectory':'${workspaceFolder}/agent/build/commissioning-tests'}
            new=json.dumps(data,ensure_ascii=False,indent=4)+'\n'
        write_text(p,new,old,enc)
    backup.close()
    # Source files are now relocated and auxiliary archive fully verified. Purge only planned items.
    removed=0
    for r in rows:
        if r['action'] not in {'archive','delete_cache','duplicate'}:continue
        p=safe(r['src'])
        if r['action']=='duplicate':
            d=r['duplicate_of']
            if not d.startswith('@archive:'):
                if sha(p)!=sha(safe(d)):raise RuntimeError('Duplicate verification changed: '+r['src'])
        try:
            p.unlink();removed+=1
            operations.append({'action':r['action'],'from':r['src'],'to':('@archive:'+r['src']) if r['action']=='archive' else r.get('duplicate_of')})
        except PermissionError as e:errors.append({'path':r['src'],'error':str(e)})
    # Resolve/check every directory before removing only if empty. No recursive deletion.
    for folder,ds,fs in os.walk(ROOT,topdown=False):
        p=Path(folder)
        if p==ROOT:continue
        safe(p.relative_to(ROOT))
        try:p.rmdir()
        except OSError:pass
    # Materialize exactly the headings listed by the user's outline, including empty categories.
    outline,enc=decode((ROOT/'文件目录大纲').read_bytes());stack=[]
    for line in outline.splitlines():
        m=re.match(r'^(#{2,5})\s+(.+?)\s*$',line)
        if not m:continue
        level=len(m.group(1));name=m.group(2)
        while stack and stack[-1][0]>=level:stack.pop()
        rel='/'.join([x[1] for x in stack]+[name]);safe(rel).mkdir(parents=True,exist_ok=True);stack.append((level,name))
    (AUDIT/'operations.json').write_text(json.dumps(operations,ensure_ascii=False,indent=2),encoding='utf-8')
    (AUDIT/'path_edits.json').write_text(json.dumps(edits,ensure_ascii=False,indent=2),encoding='utf-8')
    (AUDIT/'errors.json').write_text(json.dumps(errors,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'moved':len([x for x in operations if x['action']=='move']),'removed_original_files':removed,'edited_paths':len(edits),'errors':errors,'root':[p.name for p in ROOT.iterdir()]},ensure_ascii=False),flush=True)

if __name__=='__main__':
    if sys.argv[-1]=='plan':plan()
    elif sys.argv[-1]=='apply':apply()
