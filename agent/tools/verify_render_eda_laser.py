"""Independent connectivity checks and previews from the serialized EPRO2 copy."""
from pathlib import Path
from collections import defaultdict,Counter
import copy
import hashlib
import json
import math
import zipfile
from PIL import Image,ImageDraw,ImageFont
from inspect_eda_epro2 import parse
import wire_eda_laser_project as source

PREVIEW=source.BASE/'激光接口板接线预览'
FONTPATH='C:/Windows/Fonts/msyh.ttc'


def attrs(doc):
    byparent=defaultdict(dict)
    for h,v in doc['records']:
        if h['type']=='ATTR':byparent[v.get('parentId')][v['key']]=v
    return byparent


def point_on(p,line):
    x,y=p;ax,ay,bx,by=(line[k] for k in ['startX','startY','endX','endY'])
    return (abs(ax-bx)<1e-8 and abs(x-ax)<1e-8 and min(ay,by)-1e-8<=y<=max(ay,by)+1e-8) or \
           (abs(ay-by)<1e-8 and abs(y-ay)<1e-8 and min(ax,bx)-1e-8<=x<=max(ax,bx)+1e-8)


def load():
    with zipfile.ZipFile(source.OUTPUT) as z:
        assert z.testzip() is None
        data=z.read(next(n for n in z.namelist() if n.endswith('.epru')))
    ds=parse(data.decode('utf-8'))
    index={d['meta']['uuid']:d for d in ds}
    return ds,index


def instances(doc,index):
    a=attrs(doc);out=[]
    for h,c in doc['records']:
        if h['type']!='COMPONENT':continue
        ca=a.get(h['id'],{})
        sym=ca.get('Symbol',{}).get('value')
        if not sym:continue
        assert sym in index,sym
        sd=index[sym];sa=attrs(sd)
        sm=next(v for hh,v in sd['records'] if hh['type']=='META')
        pinlist={}
        for ph,p in sd['records']:
            if ph['type']=='PIN' and p.get('partId')==c['partId']:
                num=sa[ph['id']]['Pin Number']['value']
                assert c['rotation']==0 and not c['isMirror']
                pinlist[str(num)]=(c['x']+p['x'],c['y']+p['y'])
        kind=sm.get('docType',2)
        out.append({'id':h['id'],'component':c,'attrs':ca,'symbol':sd,'symbol_attrs':sa,'symbol_meta':sm,'pins':pinlist,'netflag':kind in [18,19],
                    'reference':ca.get('Designator',{}).get('value'),'page':doc['meta']['uuid']})
    return out


def verify(ds,index):
    physical={};membership=defaultdict(set);wire_count=0;label_count=0;pages=[]
    groups_by_page={}
    for doc in ds:
        ids=[h['id'] for h,v in doc['records'] if 'id' in h]
        assert len(ids)==len(set(ids)),doc['meta']['uuid']
        if doc['meta']['docType']!='SCH_PAGE':continue
        pages.append(doc)
        a=attrs(doc);lines=defaultdict(list)
        for h,v in doc['records']:
            if h['type']=='LINE':lines[v['lineGroup']].append(v)
        groups={h['id']:a[h['id']]['NET']['value'] for h,v in doc['records'] if h['type']=='WIRE'}
        assert set(groups)==set(lines)
        ins=instances(doc,index)
        flag_positions=[]
        for inst in ins:
            if inst['netflag']:
                label_count+=1
                name=inst['attrs']['Name']['value']
                assert inst['attrs']['Global Net Name']['value']==name
                flag_positions.append((next(iter(inst['pins'].values())),name))
            elif inst['reference']:
                ref=inst['reference'];assert ref not in physical,ref
                physical[ref]=inst
                fp=inst['attrs'].get('Footprint',{}).get('value')
                if not fp:
                    dev=inst['attrs'].get('Device',{}).get('value')
                    dm=next(v for h,v in index[dev]['records'] if h['type']=='META')
                    fp=dm['attributes']['Footprint']
                assert fp in index
                padnums={str(v['num']) for h,v in index[fp]['records'] if h['type']=='PAD'}
                assert set(inst['pins'])<=padnums,(ref,set(inst['pins'])-padnums)
        for gid,segs in lines.items():
            wire_count+=1
            # Every line in one WIRE group must be part of the same physical connected group.
            touched={0};changed=True
            while changed:
                changed=False
                for i,s in enumerate(segs):
                    if i in touched:continue
                    end1=(s['startX'],s['startY']);end2=(s['endX'],s['endY'])
                    if any(point_on(end1,segs[j]) or point_on(end2,segs[j]) or point_on((segs[j]['startX'],segs[j]['startY']),s) or point_on((segs[j]['endX'],segs[j]['endY']),s) for j in touched):
                        touched.add(i);changed=True
            assert len(touched)==len(segs),(gid,'disconnected WIRE')
            attached=[name for p,name in flag_positions if any(point_on(p,s) for s in segs)]
            assert attached and set(attached)=={groups[gid]},(gid,attached,groups[gid])
        for inst in ins:
            if not inst['reference']:continue
            for num,p in inst['pins'].items():
                joined={groups[gid] for gid,segs in lines.items() if any(point_on(p,s) for s in segs)}
                assert len(joined)<=1,(inst['reference'],num,'shorted net names',joined)
                for net in joined:membership[net].add(f'{inst["reference"]}.{num}')
        groups_by_page[doc['meta']['uuid']]=(lines,groups)
    assert len(pages)==3 and len(physical)==61
    expected=[(1,2,18,1,'IP0'),(2,3,17,2,'IP1'),(3,4,16,3,'IP2'),(4,5,15,4,'IP3'),
              (5,6,14,5,'IP4'),(6,7,13,6,'IP5'),(7,8,12,7,'IP6'),(8,9,11,8,'IP7'),
              (10,2,18,9,'LOCK'),(11,3,17,18,'MO'),(14,4,16,19,'PA'),(12,5,15,20,'PRR')]
    for i,(cn,ain,yout,db,sig) in enumerate(expected):
        buf='U2' if i<8 else 'U3';n=f'{i+1:02}'
        assert membership[sig+'_3V3']=={f'CN1.{cn}',f'R_IN{n}.1'}
        assert membership[sig+'_A']=={f'{buf}.{ain}',f'R_IN{n}.2',f'R_IPD{n}.1'}
        assert membership[sig+'_BUF']=={f'{buf}.{yout}',f'R_OUT{n}.1'}
        assert membership[sig+'_5V']=={f'U1.{db}',f'R_OUT{n}.2',f'R_OPD{n}.1'}
    assert membership['5V_BOARD']=={'J2.1','U2.20','U3.20','C1.1','C2.1','R_OE.1'}
    assert membership['OE_N']=={'U2.1','U2.19','U3.1','U3.19','J3.1','R_OE.2'}
    assert membership['CHASSIS']=={'U1.26','U1.27'}
    assert membership['PIN22_LOW']=={'U1.22','R_P22.1'}
    assert membership['STOP_LASER']=={'U1.23','R_STOP.2','R_SPD.1'}
    assert membership['STOP_EXT_5V']=={'J4.1','R_STOP.1'}
    for ref,nums in [('CN1',[9,13,15]),('U3',[11,12,13,14]),('U1',[17,24,25])]:
        assert not any(f'{ref}.{n}' in pins for n in nums for pins in membership.values())
    ground_expected={'CN1.16','U2.10','U2.21','U3.10','U3.21','U3.6','U3.7','U3.8','U3.9',
                     'C1.2','C2.2','J2.2','J3.2','J4.2','R_SPD.2','R_P22.2'}
    ground_expected|={f'U1.{n}' for n in range(10,16)}
    ground_expected|={f'R_{kind}{i:02}.2' for i in range(1,13) for kind in ['IPD','OPD']}
    assert membership['GND']==ground_expected
    assert source.hashfile(source.SOURCE)=='53b0f72acfc9173f61001742aeafd1e1f5d7fd02ef61ba348927bcf264a102fb'
    return {'physical_components':61,'pages':3,'wire_groups':wire_count,'global_labels':label_count,
            'nets':{net:sorted(pins) for net,pins in membership.items()},'native_erc_run':False,
            'format_check':'passed','independent_pin_and_network_check':'passed','source_unchanged':True}


def render(doc,index,n):
    scale=3;im=Image.new('RGB',(1170*scale,825*scale),'white');draw=ImageDraw.Draw(im)
    def xy(x,y):return (int(x*scale),int((y+825)*scale))
    def ln(pts,color='#17714D',width=1):draw.line([xy(*p) for p in pts],fill=color,width=max(1,int(width*scale)))
    def txt(value,x,y,size=7,color='#000000',align='LEFT_BOTTOM',rotation=0):
        if value is None or value=='':return
        if size is None:size=7
        anchor={'LEFT_BOTTOM':'ls','CENTER_BOTTOM':'ms','RIGHT_BOTTOM':'rs',
                'LEFT_MIDDLE':'lm','CENTER_MIDDLE':'mm','RIGHT_MIDDLE':'rm',
                'LEFT_TOP':'lt','CENTER_TOP':'mt','RIGHT_TOP':'rt'}.get(align,'ls')
        face=ImageFont.truetype(FONTPATH,max(8,round(size*scale)))
        if rotation:
            overlay=Image.new('RGBA',(600,600),(0,0,0,0))
            ImageDraw.Draw(overlay).text((300,300),str(value),font=face,fill=color,anchor=anchor)
            overlay=overlay.rotate(rotation,resample=Image.Resampling.BICUBIC)
            xx,yy=xy(x,y);im.paste(overlay,(xx-300,yy-300),overlay)
        else:draw.text(xy(x,y),str(value),font=face,fill=color,anchor=anchor)
    draw.rectangle((12,12,im.width-13,im.height-13),outline='#B8BEC2',width=2)
    txt('源文件解析预览  非 EDA 截图',15,-813,7,'#66717B','LEFT_TOP')
    txt(f'2026-11-16   P{n}',1155,-813,7,'#66717B','RIGHT_TOP')
    lines=defaultdict(list)
    for h,v in doc['records']:
        if h['type']=='LINE':
            ln([(v['startX'],v['startY']),(v['endX'],v['endY'])])
            lines[v['lineGroup']].append(v)
    for segs in lines.values():
        ct=Counter((s[k+'X'],s[k+'Y']) for s in segs for k in ['start','end'])
        for p,c in ct.items():
            if c>=3:
                x,y=xy(*p);draw.ellipse((x-4,y-4,x+4,y+4),fill='#17714D')
    for inst in instances(doc,index):
        if inst['symbol_meta']['title']=='Drawing-Symbol_A4':continue
        p=inst['component'];px,py=p['x'],p['y']
        for h,v in inst['symbol']['records']:
            typ=h['type']
            if v.get('partId') and v['partId']!=p['partId']:continue
            if typ=='PIN':
                x=px+v['x'];y=py+v['y'];a=math.radians(v['rotation'])
                ln([(x,y),(x+v['length']*math.cos(a),y-v['length']*math.sin(a))],'#555555',.6)
                for av in inst['symbol_attrs'].get(h['id'],{}).values():
                    if av.get('valueVisible') and av.get('x') is not None:
                        txt(av['value'],px+av['x'],py+av['y'],av.get('fontSize',7),'#1D2830',av.get('align'),av.get('rotation') or 0)
            elif typ=='RECT':
                x1,y1=xy(px+v['dotX1'],py+v['dotY1']);x2,y2=xy(px+v['dotX2'],py+v['dotY2'])
                draw.rectangle((min(x1,x2),min(y1,y2),max(x1,x2),max(y1,y2)),outline='#B6342F',width=2)
            elif typ=='POLY':
                pp=[(px+d['x'],py+d['y']) for d in v['points']]
                if v['closed']:pp.append(pp[0])
                ln(pp,'#B6342F',.8)
            elif typ=='TEXT':txt(v['value'],px+v['x'],py+v['y'],v.get('fontSize',7),v.get('color') or '#000000',v.get('align'))
        for av in inst['attrs'].values():
            if av.get('valueVisible') and av.get('x') is not None:
                txt(av['value'],av['x'],av['y'],av.get('fontSize',7),'#15588A' if inst['netflag'] else '#000000',av.get('align'))
    for h,v in doc['records']:
        if h['type']=='TEXT':txt(v['value'],v['x'],v['y'],v.get('fontSize',8),v.get('color') or '#000000',v.get('align'))
    txt('接线副本已生成  需在嘉立创 EDA 导入检查 ERC 与封装后投板',25,-45,8,'#66717B','LEFT_TOP')
    PREVIEW.mkdir(parents=True,exist_ok=True)
    path=PREVIEW/f'P{n}_接线预览.png';im.save(path)
    return path


def main():
    ds,index=load();qa=verify(ds,index)
    pages=[d for d in ds if d['meta']['docType']=='SCH_PAGE']
    pictures=[str(render(d,index,n)) for n,d in enumerate(pages,1)]
    qa.update(output=str(source.OUTPUT),output_sha256=source.hashfile(source.OUTPUT),preview_images=pictures)
    (source.WORK/'connectivity_verification.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:qa[k] for k in ['physical_components','pages','wire_groups','global_labels','independent_pin_and_network_check','source_unchanged','preview_images']},ensure_ascii=False))


if __name__=='__main__':main()
