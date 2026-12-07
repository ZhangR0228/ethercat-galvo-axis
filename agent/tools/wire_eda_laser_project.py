"""Create a native EasyEDA Pro wiring copy; never operate the cloud or hardware."""
from pathlib import Path
import copy
import hashlib
import json
import math
import subprocess
import uuid
import zipfile
from inspect_eda_epro2 import parse
import build_laser_wiring_guide as firmware

ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'多从站联合调试'
SOURCE=BASE/'ProPrj_DB25母转单片机_2026-11-16.epro2'
OUTPUT=BASE/'DB25母转单片机_已接线.epro2'
WORK=ROOT/'agent/build/laser_eda_connections_20261116/native'
NODE=Path('C:/Users/zhangruisong/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe')
STAMP=1794787200000
CLIENT='91a24516ac6f8300'
CHANGED=[]
SERIAL=10000
NETWORKS={}
INSTANCES={}
LIBS={}
DOCS=[]


def ident(tag):return uuid.uuid5(uuid.NAMESPACE_URL,'IFOV-20261116-LASER-'+tag).hex[:16]
def js(v):return json.dumps(v,ensure_ascii=False,separators=(',',':'))
def hashfile(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def record(doc,typ,value,key=None):
    global SERIAL
    SERIAL+=1
    h={'type':typ,'ticket':SERIAL,'id':key or ident(f'{doc["meta"]["uuid"]}/{typ}/{SERIAL}')}
    if typ=='DOCHEAD':h.pop('id')
    doc['records'].append([h,value])
    CHANGED.append({'docType':doc['meta']['docType'],'header':h,'value':value})
    return h['id'] if 'id' in h else None


def newdoc(typ,tag):
    meta={'docType':typ,'client':CLIENT,'uuid':ident(tag),'updateTime':STAMP,'version':str(STAMP),'editVersion':'4.1.100'}
    d={'meta':meta,'records':[]};record(d,'DOCHEAD',meta)
    if typ in ['SYMBOL','SCH_PAGE']:record(d,'CANVAS',{'originX':0,'originY':0},'CANVAS')
    return d


def attr(doc,parent,key,value,x=None,y=None,visible=False,align='LEFT_BOTTOM',size=6.75):
    return record(doc,'ATTR',{'groupId':'','locked':False,'zIndex':100,'parentId':parent,
                'key':key,'value':str(value),'keyVisible':False,'valueVisible':visible,
                'x':x,'y':y,'rotation':0,'color':None,'fillColor':None,'fontFamily':None,
                'fontSize':size if visible else None,'strikeout':False,'underline':False,
                'italic':False,'fontWeight':False,'align':align})


def text(doc,value,x,y,size=9,color='#000000'):
    return record(doc,'TEXT',{'groupId':'','locked':False,'zIndex':200,'x':x,'y':y,
                  'rotation':0,'value':value,'color':color,'fillColor':None,
                  'fontFamily':None,'fontSize':size,'strikeout':False,'underline':False,
                  'italic':False,'fontWeight':False,'align':'LEFT_TOP'})


def shape(doc,points,part=None):
    v={'groupId':'','locked':False,'zIndex':1,'points':[{'x':x,'y':y} for x,y in points],
       'closed':False,'startShape':None,'endShape':None,'strokeColor':None,
       'strokeStyle':None,'fillColor':None,'strokeWidth':1,'fillStyle':None}
    if part:v['partId']=part
    record(doc,'POLY',v)


def rect(doc,x1,y1,x2,y2,part=None):
    v={'groupId':'','locked':False,'zIndex':1,'dotX1':x1,'dotY1':y1,'dotX2':x2,'dotY2':y2,
       'radiusX':0,'radiusY':0,'rotation':0,'strokeColor':None,'strokeStyle':None,
       'fillColor':None,'strokeWidth':1,'fillStyle':None}
    if part:v['partId']=part
    record(doc,'RECT',v)


def pin(doc,part,num,x,y,rotation,length=5,name=None):
    pid=record(doc,'PIN',{'groupId':'','locked':False,'zIndex':2,'partId':part,
             'display':True,'x':x,'y':y,'length':length,'rotation':rotation,'color':None,'pinShape':'NONE'})
    attr(doc,pid,'Pin Number',str(num))
    attr(doc,pid,'Pin Name',name or str(num))
    attr(doc,pid,'Pin Type','Passive')
    return pid


def make_symbol(kind):
    d=newdoc('SYMBOL','symbol/'+kind);part=ident('part/'+kind)
    record(d,'PART',{'title':kind},part)
    if kind in ['R_H','R_V']:
        if kind=='R_H':
            pin(d,part,1,-15,0,0);pin(d,part,2,15,0,180);rect(d,-10,-3,10,3,part)
        else:
            pin(d,part,1,0,-15,270);pin(d,part,2,0,15,90);rect(d,-3,-10,3,10,part)
    elif kind=='C_V':
        pin(d,part,1,0,-15,270,13);pin(d,part,2,0,15,90,13)
        shape(d,[(-8,-2),(8,-2)],part);shape(d,[(-8,2),(8,2)],part)
    elif kind=='H2':
        pin(d,part,1,-20,-5,0,10);pin(d,part,2,-20,5,0,10);rect(d,-10,-13,12,13,part)
        text(d,'1',-7,-10,7);text(d,'2',-7,0,7)
    elif kind=='NET':pin(d,part,1,0,0,0,0)
    else:raise ValueError(kind)
    attr(d,part,'Name',kind)
    record(d,'META',{'title':kind,'description':'IFOV 本工程自建符号','tags':['IFOV'],'source':'','docType':18 if kind=='NET' else 2},'META')
    DOCS.append(d);LIBS[kind]={'symbol':d['meta']['uuid'],'part':part,'kind':kind,'doc':d}


def make_footprint(tag,template,padtemplate,through=False):
    # Local generic land patterns. Exact purchased part/assembly rules still require review.
    d=newdoc('FOOTPRINT','footprint/'+tag)
    for h,v in template['records']:
        if h['type'] in ['LAYER','ACTIVE_LAYER','CANVAS']:
            q=copy.deepcopy(v)
            if h['type']=='CANVAS':q.update(altSnapXSize=.1,altSnapYSize=.1,multiGridRatio=10)
            record(d,h['type'],q,h.get('id'))
    canvas_index=next(i for i,(h,v) in enumerate(d['records']) if h['type']=='CANVAS')
    d['records'].insert(1,d['records'].pop(canvas_index))
    pads=[]
    for n in [1,2]:
        v=copy.deepcopy(padtemplate)
        v.update(groupId='',num=str(n),netName='',padAngle=0,relativeAngle=0,padOffsetX=0,padOffsetY=0,zIndex=n,propagationDelay=0)
        if through:
            v.update(centerX=(n-1)*100,centerY=0,layerId=12,hole={'holeType':'ROUND','width':39.37,'height':39.37})
            v['defaultPad']={'padType':'RECT' if n==1 else 'ELLIPSE','width':70.866,'height':70.866,'radius':0}
        else:
            v.update(centerX=-31.496 if n==1 else 31.496,centerY=0,layerId=1,hole=None)
            v['defaultPad']={'padType':'RECT','width':35.433,'height':37.402,'radius':0}
        record(d,'PAD',v);pads.append(v)
    record(d,'META',{'title':tag,'description':'通用打样封装，投板前按实物和工艺复核','tags':['IFOV'],'source':''},'META')
    DOCS.append(d)
    return d['meta']['uuid']


def device(kind,footprint):
    lib=LIBS[kind];d=newdoc('DEVICE','device/'+kind)
    attrs={'Symbol':lib['symbol'],'Name':kind,'Designator':'J?' if kind=='H2' else ('C?' if kind=='C_V' else 'R?'),
           'Add into BOM':'yes','Convert to PCB':'yes','Description':'通用器件，准确料号待采购确认'}
    if footprint:attrs['Footprint']=footprint
    record(d,'META',{'title':kind,'tags':['IFOV'],'source':'','images':[],'attributes':attrs},'META')
    DOCS.append(d);lib.update(device=d['meta']['uuid'],footprint=footprint)


def component(doc,ref,kind,x,y,value,rotation=0):
    lib=LIBS[kind]
    def named(u,n):return js({'uuid':u or '','name':n,'source':''})
    p={'groupId':'','locked':False,'partId':lib['part'],'x':x,'y':y,'rotation':rotation,
       'isMirror':False,'zIndex':50,'attrs':{'DeviceName':named(lib.get('device'),kind),
       'Devices':'[]','SymbolName':named(lib['symbol'],kind),'Symbols':'[]',
       'FootprintName':named(lib.get('footprint'),'Header-1x2-P2.54' if kind=='H2' else 'Generic-0603'),'Footprints':'[]'}}
    cid=record(doc,'COMPONENT',p)
    attr(doc,cid,'Symbol',lib['symbol'])
    if lib.get('device'):attr(doc,cid,'Device',lib['device'])
    if lib.get('footprint'):attr(doc,cid,'Footprint',lib['footprint'])
    if kind=='H2':
        attr(doc,cid,'Designator',ref,x+20,y-10,True)
        attr(doc,cid,'Name',value,x+20,y+3,True)
    elif kind.endswith('_V'):
        attr(doc,cid,'Designator',ref,x+12,y-10,True)
        attr(doc,cid,'Name',value,x+12,y,True)
    else:
        attr(doc,cid,'Designator',ref,x-12,y-10,True)
        attr(doc,cid,'Name',value,x-12,y+13,True)
    attr(doc,cid,'Unique ID','gge'+cid)
    INSTANCES[ref]={'doc':doc,'id':cid,'value':p,'kind':kind,'symbol':lib['symbol'],'attrs':{'Name':value}}
    return cid


def wire(doc,net,paths,label=None):
    # Every physical group is connected; global flags join separate labeled groups explicitly.
    wid=record(doc,'WIRE',{'groupId':'','locked':False,'zIndex':20})
    for path in paths:
        for a,b in zip(path,path[1:]):
            assert a!=b and (a[0]==b[0] or a[1]==b[1]),(a,b)
            record(doc,'LINE',{'lineGroup':wid,'startX':a[0],'startY':a[1],'endX':b[0],'endY':b[1],
                   'strokeColor':None,'strokeStyle':None,'fillColor':None,'strokeWidth':None,'fillStyle':None})
    attr(doc,wid,'NET',net)
    NETWORKS[wid]={'doc':doc,'net':net,'paths':paths}
    if label is not None:flag(doc,net,*label)
    return wid


def flag(doc,net,x,y,side='right'):
    lib=LIBS['NET']
    v={'groupId':'','locked':False,'partId':lib['part'],'x':x,'y':y,'rotation':0,'isMirror':False,'zIndex':60,
       'attrs':{'DeviceName':js({'uuid':'','name':'','source':''}),'Devices':'[]',
       'SymbolName':js({'uuid':lib['symbol'],'name':'NET','source':''}),'Symbols':'[]',
       'FootprintName':js({'uuid':'','name':'','source':''}),'Footprints':'[]'}}
    cid=record(doc,'COMPONENT',v)
    attr(doc,cid,'Symbol',lib['symbol'])
    attr(doc,cid,'Name',net,x-2 if side=='left' else x+2,y-1,True,'RIGHT_BOTTOM' if side=='left' else 'LEFT_BOTTOM')
    attr(doc,cid,'Global Net Name',net)
    attr(doc,cid,'Add into BOM','no');attr(doc,cid,'Convert to PCB','no')
    return cid


def pinpos(ref,num):
    inst=INSTANCES[ref];sym=next(d for d in DOCS if d['meta']['uuid']==inst['symbol'])
    attrs={}
    for h,v in sym['records']:
        if h['type']=='ATTR':attrs.setdefault(v.get('parentId'),{})[v['key']]=v['value']
    p=next(v for h,v in sym['records'] if h['type']=='PIN' and str(attrs.get(h['id'],{}).get('Pin Number'))==str(num))
    assert inst['value']['rotation']==0 and not inst['value']['isMirror']
    return (inst['value']['x']+p['x'],inst['value']['y']+p['y'])


def stub(doc,ref,num,net,side='left',length=30):
    x,y=pinpos(ref,num)
    end=(x-length,y) if side=='left' else ((x+length,y) if side=='right' else (x,y+length))
    wire(doc,net,[[(x,y),end]],(*end,'right' if side=='down' else side))


def newpage(title,number,schematic,frame_records):
    d=newdoc('SCH_PAGE','page/'+str(number))
    record(d,'META',{'title':title,'schematic':schematic,'source':'','zIndex':number},'META')
    # Copy the original title block and keep its library references.
    oldid=next(h['id'] for h,v in frame_records if h['type']=='COMPONENT')
    newid=ident('frame/'+str(number))
    for h,v in frame_records:
        q=copy.deepcopy(v)
        if h['type']=='COMPONENT':
            q=normal_component(q,'Drawing-Symbol_A4','4d7671cc29677ef2','17e47ceab818c229',None)
            record(d,'COMPONENT',q,newid)
        else:
            q=normal_attr(q);q['parentId']=newid
            if q['key']=='@Page No':q['value']=str(number)
            if q['key']=='@Page Count':q['value']='3'
            if q['key']=='@Page Name':q['value']=title
            record(d,'ATTR',q)
    return d


def normal_attr(v):
    q=copy.deepcopy(v)
    q.update(groupId=q.get('groupId') or '',locked=False,zIndex=q.get('zIndex'),
             rotation=q.get('rotation') or 0,value=str(q.get('value') or ''),
             keyVisible=bool(q.get('keyVisible')),valueVisible=bool(q.get('valueVisible')))
    for k in ['color','fillColor','fontFamily','fontSize','strikeout','underline','italic','fontWeight']:
        q.setdefault(k,None)
    q['align']=q.get('align') or 'LEFT_BOTTOM'
    return q


def normal_component(v,name,sym,dev,fp):
    q=copy.deepcopy(v);q.update(groupId='',locked=False)
    q['attrs']={'DeviceName':js({'uuid':dev or '','name':name,'source':''}),'Devices':'[]',
                'SymbolName':js({'uuid':sym,'name':name,'source':''}),'Symbols':'[]',
                'FootprintName':js({'uuid':fp or '','name':'','source':''}),'Footprints':'[]'}
    return q


def original_core(page):
    attrs={}
    for h,v in page['records']:
        if h['type']=='ATTR':attrs.setdefault(v.get('parentId'),{})[v['key']]=v
    refs={v['Designator']['value']:k for k,v in attrs.items() if 'Designator' in v}
    desired={'CN1':(180,-535),'U1':(910,-535),'U2':(535,-660),'U3':(535,-390)}
    for ref,pos in desired.items():
        cid=refs[ref];a=attrs[cid]
        h,p=next((h,v) for h,v in page['records'] if h['type']=='COMPONENT' and h['id']==cid)
        sym=a['Symbol']['value'];dev=a['Device']['value']
        dm=next(v for d in DOCS if d['meta']['uuid']==dev for hh,v in d['records'] if hh['type']=='META')
        old=(p['x'],p['y']);new=normal_component(p,dm['title'],sym,dev,dm['attributes'].get('Footprint'))
        new.update(x=pos[0],y=pos[1]);p.clear();p.update(new)
        CHANGED.append({'docType':'SCH_PAGE','header':h,'value':p})
        for hh,v in page['records']:
            if hh['type']=='ATTR' and v.get('parentId')==cid:
                q=normal_attr(v)
                if q['x'] is not None:q['x']+=pos[0]-old[0]
                if q['y'] is not None:q['y']+=pos[1]-old[1]
                if q['key']=='Name':q.update(value=dm['title'],x=pos[0]-35,y=pos[1]-(175 if ref=='U1' else 75),valueVisible=True,fontSize=7.5)
                if q['key']=='Designator':q.update(x=pos[0]-35,y=pos[1]-(155 if ref=='U1' else 60),fontSize=8)
                if q['key']=='Footprint':q['value']=dm['attributes'].get('Footprint','')
                v.clear();v.update(q);CHANGED.append({'docType':'SCH_PAGE','header':hh,'value':v})
        INSTANCES[ref]={'id':cid,'doc':page,'value':p,'symbol':sym,'kind':ref,'attrs':{k:v['value'] for k,v in a.items()}}
    frameid=next(h['id'] for h,v in page['records'] if h['type']=='COMPONENT' and h['id'] not in refs.values())
    frame_records=[[h,v] for h,v in page['records'] if (h['type']=='COMPONENT' and h['id']==frameid) or (h['type']=='ATTR' and v.get('parentId')==frameid)]
    for h,v in page['records']:
        if h['type']=='ATTR' and v.get('parentId')==frameid and v['key'] in ['@Page Count','@Update Date','@Project Name']:
            q=normal_attr(v);q['value']={'@Page Count':'3','@Update Date':'2026-11-16','@Project Name':'DB25母转单片机 已接线'}[v['key']]
            v.clear();v.update(q);CHANGED.append({'docType':'SCH_PAGE','header':h,'value':v})
    return frame_records


def build():
    global DOCS,STAMP
    WORK.mkdir(parents=True,exist_ok=True)
    rows,_,_=firmware.read_evidence()
    before=hashfile(SOURCE)
    with zipfile.ZipFile(SOURCE) as z:
        contents={i.filename:(copy.copy(i),z.read(i.filename)) for i in z.infolist()}
    entry=next(n for n in contents if n.endswith('.epru'))
    DOCS=parse(contents[entry][1].decode('utf-8'))
    STAMP=max(STAMP,max(d['meta'].get('updateTime',0) for d in DOCS))+1
    page=next(d for d in DOCS if d['meta']['docType']=='SCH_PAGE')
    frame=original_core(page)
    if not any(h['type']=='CANVAS' for h,v in page['records']):
        record(page,'CANVAS',{'originX':0,'originY':0},'CANVAS')
        page['records'].insert(1,page['records'].pop())
    for k in ['R_H','R_V','C_V','H2','NET']:make_symbol(k)
    qfn=next(d for d in DOCS if d['meta']['uuid']=='cbd779cbbd8fe0a1')
    idc=next(d for d in DOCS if d['meta']['uuid']=='cabdb12127cb7fab')
    qpad=next(v for h,v in qfn['records'] if h['type']=='PAD')
    ipad=next(v for h,v in idc['records'] if h['type']=='PAD')
    fp0603=make_footprint('IFOV-0603',qfn,qpad)
    fph2=make_footprint('IFOV-Header1x2-P2.54',idc,ipad,True)
    for k in ['R_H','R_V','C_V']:device(k,fp0603)
    device('H2',fph2)
    sch=next(d for d in DOCS if d['meta']['docType']=='SCH')['meta']['uuid']
    page2=newpage('P2_通道电阻',2,sch,frame);DOCS.append(page2)
    page3=newpage('P3_电源使能急停',3,sch,frame);DOCS.append(page3)
    text(page,'激光接口板 12 路连接',70,-790,15)
    text(page,'串阻及下拉见 P2；5V/OE/STOP 接口见 P3。同名全局标签相连。',70,-765,10)
    for i,r in enumerate(rows):
        buf='U2' if i<8 else 'U3';ch=i if i<8 else i-8;s=r['signal']
        stub(page,'CN1',r['jp'],s+'_3V3','left' if r['jp']%2 else 'right')
        stub(page,buf,ch+2,s+'_A','left')
        stub(page,buf,18-ch,s+'_BUF','right')
        stub(page,'U1',r['db'],s+'_5V','left')
    stub(page,'CN1',16,'GND','right')
    for ref in ['U2','U3']:
        stub(page,ref,1,'OE_N','left');stub(page,ref,19,'OE_N','right')
        stub(page,ref,20,'5V_BOARD','right');stub(page,ref,10,'GND','left');stub(page,ref,21,'GND','down',15)
    for n in [6,7,8,9]:stub(page,'U3',n,'GND','left')
    for n in range(10,16):stub(page,'U1',n,'GND','left')
    for n in [16,21]:stub(page,'U1',n,f'ALARM{n}_5V','left')
    stub(page,'U1',22,'PIN22_LOW','left');stub(page,'U1',23,'STOP_LASER','left')
    stub(page,'U1',26,'CHASSIS','left');stub(page,'U1',27,'CHASSIS','right')
    for ref,numbers in [('CN1',[9,13,15]),('U1',[17,24,25]),('U3',[11,12,13,14])]:
        for n in numbers:
            x,y=pinpos(ref,n);text(page,'NC',x+6 if ref=='U3' else x-20,y-3,6.75,'#777777')
    text(page,'CN1-9/13/15 不接；21 EP 接地；DB25 26/27 为壳体焊脚网络 CHASSIS。',70,-220,10)
    text(page,'此接线版 OE_N 默认上拉禁用，需外部低有效许可；不自动产生激光使能。',70,-195,10)
    text(page,'准确器件、封装、带载电平和独立急停回路仍需定型核验。PCB 尚未布局。',70,-170,10)
    text(page,'LOCK 对应 JPT Pin9Lock 功能；首次联调先撤销出光请求并核对该设置。',70,-145,10)
    text(page2,'十二路串阻与下拉',55,-790,15)
    text(page2,'数值为打样初值：输入 100R / 47k，下拉 10k，输出串阻 33R。',55,-765,10)
    for i,r in enumerate(rows):
        s=r['signal'];idx=f'{i+1:02}';x=65 if i<6 else 625;y=-710+(i%6)*105
        text(page2,f'{idx}  {s}',x,y-29,10)
        component(page2,'R_IN'+idx,'R_H',x+50,y,'100R')
        component(page2,'R_IPD'+idx,'R_V',x+110,y+35,'47k')
        component(page2,'R_OUT'+idx,'R_H',x+300,y,'33R')
        component(page2,'R_OPD'+idx,'R_V',x+360,y+35,'10k')
        wire(page2,s+'_3V3',[[(x,y),(x+35,y)]],(x,y,'left'))
        wire(page2,s+'_A',[[(x+65,y),(x+110,y),(x+150,y)],[(x+110,y),(x+110,y+20)]],(x+150,y,'right'))
        wire(page2,'GND',[[(x+110,y+50),(x+110,y+65)]],(x+110,y+65,'right'))
        wire(page2,s+'_BUF',[[(x+240,y),(x+285,y)]],(x+240,y,'left'))
        wire(page2,s+'_5V',[[(x+315,y),(x+360,y),(x+400,y)],[(x+360,y),(x+360,y+20)]],(x+400,y,'right'))
        wire(page2,'GND',[[(x+360,y+50),(x+360,y+65)]],(x+360,y+65,'right'))
    text(page3,'5V 电源 OE 许可及急停接口',55,-790,15)
    text(page3,'本页为基础接口接线；5V 应由外部稳压保护电源提供。OE 许可由外部回路拉低。',55,-765,10)
    component(page3,'J2','H2',150,-650,'5V / GND')
    stub(page3,'J2',1,'5V_BOARD','left');stub(page3,'J2',2,'GND','left')
    for n,x in [(1,300),(2,450)]:
        component(page3,f'C{n}','C_V',x,-635,'100nF')
        stub(page3,f'C{n}',1,'5V_BOARD','left');stub(page3,f'C{n}',2,'GND','left')
    text(page3,'C1 靠近 U2-20/10；C2 靠近 U3-20/10。',80,-560,10)
    component(page3,'J3','H2',160,-425,'OE_N / GND')
    stub(page3,'J3',1,'OE_N','left');stub(page3,'J3',2,'GND','left')
    component(page3,'R_OE','R_V',375,-445,'10k')
    stub(page3,'R_OE',1,'5V_BOARD','left');stub(page3,'R_OE',2,'OE_N','left')
    text(page3,'OE_N 高或不接：输出禁用；OE_N 低：允许信号通过。',80,-355,10)
    text(page3,'该端口不是急停安全回路，不回读 MCU 或 EtherCAT 心跳。',80,-325,10)
    component(page3,'J4','H2',760,-650,'STOP_5V / GND')
    stub(page3,'J4',1,'STOP_EXT_5V','left');stub(page3,'J4',2,'GND','left')
    component(page3,'R_STOP','R_H',940,-655,'33R')
    stub(page3,'R_STOP',1,'STOP_EXT_5V','left');stub(page3,'R_STOP',2,'STOP_LASER','right')
    component(page3,'R_SPD','R_V',960,-565,'10k')
    stub(page3,'R_SPD',1,'STOP_LASER','left');stub(page3,'R_SPD',2,'GND','left')
    text(page3,'STOP_5V 禁止接 24V；启用 Pin23Stop。',660,-495,10)
    text(page3,'高电平正常，低电平急停；须验证实际偏置。',660,-470,10)
    component(page3,'R_P22','R_H',790,-355,'0R')
    stub(page3,'R_P22',1,'PIN22_LOW','left');stub(page3,'R_P22',2,'GND','right')
    text(page3,'DB25-22 固定低，不控制红光或外部脉宽。',660,-300,10)
    text(page3,'CHASSIS 与 GND 不在本图直接短接；按机箱接地方案处理。',80,-225,10)
    text(page3,'J2/J3/J4 使用通用 1x2 2.54mm 封装；改用螺钉端子须更换准确封装。',80,-195,10)
    text(page3,'通用 0603 焊盘需按最终电阻电容料号和装配工艺复核，尚未进行投板验收。',80,-165,10)
    changedfile=WORK/'generated_records.json'
    changedfile.write_text(json.dumps(CHANGED,ensure_ascii=False),encoding='utf-8')
    # Official validator is called immediately after generation, before publishing the archive.
    check=subprocess.run([str(NODE),str(Path(__file__).with_name('validate_eda_records.cjs')),str(changedfile)],capture_output=True,text=True,encoding='utf-8')
    (WORK/'format_validation.json').write_text(check.stdout,encoding='utf-8')
    if check.returncode:raise RuntimeError(check.stdout+'\n'+check.stderr)
    encoded=''.join(js(h)+'||'+js(v)+'|\n' for d in DOCS for h,v in d['records']).encode('utf-8')
    reloaded=parse(encoded.decode('utf-8'));assert len(reloaded)==len(DOCS)
    project=json.loads(contents['project2.json'][1]);project['title']='DB25母转单片机_已接线'
    project['description']='12路信号转换、串阻下拉、5V/GND、外部OE及STOP接口。未完成PCB布局及硬件验收。'
    with zipfile.ZipFile(OUTPUT,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name,(info,data) in contents.items():
            if name==entry:
                info.filename=project['title']+'.epru';info.orig_filename=info.filename
            z.writestr(info,encoded if name==entry else (json.dumps(project,ensure_ascii=False,indent=2).encode('utf-8') if name=='project2.json' else data))
    assert hashfile(SOURCE)==before
    pinmap={f'{ref}.{n}':pinpos(ref,n) for ref in INSTANCES for n in range(1,3) if ref not in ['CN1','U1','U2','U3']}
    for ref in ['CN1','U1','U2','U3']:
        for n in range(1,{'CN1':16,'U1':27,'U2':21,'U3':21}[ref]+1):pinmap[f'{ref}.{n}']=pinpos(ref,n)
    report={'source':str(SOURCE),'source_sha256':before,'output':str(OUTPUT),'output_sha256':hashfile(OUTPUT),
            'physical_components':len(INSTANCES),'pages':3,'format_validation':json.loads(check.stdout),
            'native_gui_import_verified':False,'pcb_routed':False,'hardware_actions':[],
            'cloud_modified':False,'pin_positions':pinmap,'channel_map':rows,
            'known_limits':['native GUI import and ERC pending','generic passive and header footprints require final review',
                            'external active-low OE permission required','laser loaded voltage validation pending']}
    (WORK/'build_manifest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:report[k] for k in ['output','physical_components','pages','format_validation','native_gui_import_verified']},ensure_ascii=False))


if __name__=='__main__':build()
