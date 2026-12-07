from pathlib import Path
import os, json, collections, hashlib

ROOT=Path(r'E:\IFOV')
OUT=ROOT/'agent'/'目录整理'
OUT.mkdir(parents=True,exist_ok=True)
items=[]
for folder,ds,fs in os.walk(ROOT,followlinks=False):
    for name in fs:
        p=Path(folder)/name
        st=p.stat()
        items.append({'path':p.relative_to(ROOT).as_posix(),'bytes':st.st_size,'mtime_ns':st.st_mtime_ns,'symlink':p.is_symlink()})
(OUT/'before_inventory.json').write_text(json.dumps(items,ensure_ascii=False,indent=2),encoding='utf-8')
outline=ROOT/'文件目录大纲'
raw=outline.read_bytes()
for enc in ('utf-8-sig','gb18030','utf-16'):
    try: text=raw.decode(enc);break
    except UnicodeError:pass
(OUT/'outline_snapshot.txt').write_text(text,encoding='utf-8')
(OUT/'outline_original.sha256').write_text(hashlib.sha256(raw).hexdigest(),encoding='ascii')
print(json.dumps({'files':len(items),'MiB':round(sum(i['bytes'] for i in items)/1048576,2),'reparse_points':[str(p) for p in ROOT.rglob('*') if p.is_symlink()]},ensure_ascii=False))
for prefix in ['主站/','从站/','多从站联合调试/','output/','tmp/']:
    counts=collections.defaultdict(lambda:[0,0])
    for i in items:
        if not i['path'].startswith(prefix):continue
        parts=i['path'].split('/')
        depth=3 if prefix=='从站/' else 2
        key='/'.join(parts[:depth])
        counts[key][0]+=1;counts[key][1]+=i['bytes']
    print(json.dumps({'prefix':prefix,'folders':[{'path':k,'files':v[0],'MiB':round(v[1]/1048576,2)} for k,v in sorted(counts.items(),key=lambda x:-x[1][1])[:35]]},ensure_ascii=False))
