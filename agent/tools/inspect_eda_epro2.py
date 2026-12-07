from pathlib import Path
import collections
import json
import zipfile
import sys


def parse(text):
    docs=[];current=None
    for line in text.splitlines():
        if not line.strip():continue
        a,b=line.split('||',1)
        h=json.loads(a)
        v=json.loads(b[:-1] if b.endswith('|') else b)
        if h['type']=='DOCHEAD':
            current={'meta':v,'records':[]};docs.append(current)
        if current is None:raise ValueError('Record outside document')
        current['records'].append([h,v])
    return docs


if __name__=='__main__':
    source=Path(sys.argv[1])
    with zipfile.ZipFile(source) as z:
        n=next(n for n in z.namelist() if n.endswith('.epru'))
        docs=parse(z.read(n).decode('utf-8'))
    for i,doc in enumerate(docs):
        print(json.dumps({'i':i,'meta':doc['meta'],'types':dict(collections.Counter(h['type'] for h,v in doc['records']))},ensure_ascii=False))
    for doc in docs:
        if '--pins' in sys.argv:
            if doc['meta']['docType']=='SYMBOL':
                title=next((v.get('title') for h,v in doc['records'] if h['type']=='META'),'')
                attrs={}
                for h,v in doc['records']:
                    if h['type']=='ATTR':attrs.setdefault(v.get('parentId'),{})[v['key']]=v.get('value')
                pins=[dict(id=h['id'],**v,attrs=attrs.get(h['id'],{})) for h,v in doc['records'] if h['type']=='PIN']
                print(json.dumps({'symbol':doc['meta']['uuid'],'title':title,'pins':pins},ensure_ascii=False))
        elif '--symbols' in sys.argv:
            if doc['meta']['docType'] in ['SYMBOL','DEVICE']:
                print('\nLIBRARY',doc['meta'])
                for h,v in doc['records']:
                    if h['type'] in ['PIN','RECT','PART','META'] or (h['type']=='ATTR' and v.get('key') in ['NUMBER','NAME','Name','Number','Pin Number','Pin Name']):
                        print(json.dumps(h,ensure_ascii=False)+'||'+json.dumps(v,ensure_ascii=False))
        elif doc['meta'].get('docType') not in ['FOOTPRINT','SYMBOL','DEVICE','MODEL_3D']:
            print('\nDOCUMENT',doc['meta'])
            for h,v in doc['records']:
                print(json.dumps(h,ensure_ascii=False)+'||'+json.dumps(v,ensure_ascii=False))
