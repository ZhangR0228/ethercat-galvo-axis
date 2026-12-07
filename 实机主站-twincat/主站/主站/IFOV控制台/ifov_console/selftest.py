"""Executable smoke checks use the demonstration transport exclusively."""
import ctypes as C
import json,time
from pathlib import Path
from .protocol import Request,Status,validate_request,set_path
from .demo import DemoTransport


class Clock:
    def __init__(self):self.now=10.
    def __call__(self):return self.now
    def advance(self,dt=.01):self.now+=dt


def run():
    results=[]
    def check(condition,name):
        if not condition:raise AssertionError(name)
        results.append(name)
    clock=Clock();demo=DemoTransport(clock);r=Request.new();s=demo.connect()
    def frame(command=None,mode=None,dt=.01,**values):
        clock.advance(dt)
        if command is not None:r.udiCommandId=(r.udiCommandId+1)&0xffffffff or 1;r.uiCommand=command
        if mode is not None:r.uiMode=mode
        for k,v in values.items():setattr(r,k,v)
        r.udiHeartbeat=(r.udiHeartbeat+1)&0xffffffff
        demo.write_request(r);return demo.read_status()
    frame();frame();s=frame(1,10);check(s.uiMode==10,'axis ownership')
    s=frame(13,10,lrPosition=.2,lrVelocity=2);check(s.uiResult==101,'disabled axis rejects positioning')
    s=frame(10,10);check(s.has(5),'axis enable')
    frame(13,10,lrPosition=.2,lrVelocity=2);s=frame(dt=.15);check(abs(s.lrAxisPos-.2)<1e-6,'axis bounded movement')
    s=frame(13,10,lrPosition=1000);check(s.uiResult==102,'axis out-of-range rejection')
    s=frame(1,20);check(s.uiResult==4 and s.uiMode==10,'exclusive mode ownership')
    frame(2,10);frame(1,20);s=frame(21,20);check(s.uiResult==202,'galvo target required before enable')
    frame(20,20,lrGalvoX=1,lrGalvoY=2);s=frame(21,20);check(s.has(7) and s.lrGalvoY==2,'galvo target and enable')
    s=frame(20,20,lrGalvoX=999);check(s.uiResult==201,'galvo out-of-range rejection')
    frame(2,20);frame(1,30);frame(30,30);s=frame(31,30,uiPower=0);check(s.uiResult==301,'zero power rejected')
    frame(31,30,uiPower=20,uiFlags=1);s=frame();check(not s.has(10),'hold before ready does not fire')
    frame(uiFlags=0);s=frame(uiFlags=1);check(s.has(10),'explicit new hold produces test request')
    s=frame(dt=.12);check(not s.has(10),'test request limited to 100 ms')
    s=frame(dt=.1);check(not s.has(10),'continued hold cannot retrigger')
    clock.advance(.6);s=demo.read_status();check(not s.has(1) and not s.has(10),'lost heartbeat removes ownership and request')
    for invalid in (float('nan'),float('inf'),1e20):
        copy=r.copy();copy.lrPosition=invalid
        try:validate_request(copy)
        except ValueError:check(True,'invalid numeric rejection '+str(invalid))
        else:check(False,'invalid numeric accepted')
    try:set_path(r,'中文.ifov')
    except ValueError:check(True,'runtime path encoding checked')
    check(C.sizeof(Request)==324,'request wire length')
    check(C.sizeof(Status)==144,'status wire length')
    from .job_format import Job
    return dict(successful=True,checks=len(results),tests=results,request_bytes=C.sizeof(Request),status_bytes=C.sizeof(Status),hardware_accessed=False)


def install_ui_test(root,app,output):
    started=time.monotonic();stage=[0];errors=[]
    def finish(success,error=None):
        result=dict(successful=success,mode='demo',hardware_accessed=False,axis_button_workflow=success,
            laser_hold_button_workflow=success,
            page_count=len(app.pages),requested_width=root.winfo_reqwidth(),requested_height=root.winfo_reqheight(),error=error)
        if output:Path(output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        app.close()
    def step():
        try:
            if time.monotonic()-started>15:raise AssertionError('UI demo workflow timed out: '+str(stage[0]))
            s=app.status
            if stage[0]==0:
                app.connect();stage[0]=1
            elif stage[0]==1 and s and s.has(0):
                app.select_page('axis');app.claim_buttons[0].invoke();stage[0]=2
            elif stage[0]==2 and app.owns(10):
                app.enable_axis.invoke();stage[0]=3
            elif stage[0]==3 and s.has(5):
                app.axis_pos.set('.3');app.axis_v.set('2');app.move_axis.invoke();stage[0]=4
            elif stage[0]==4 and abs(s.lrAxisPos-.3)<1e-5:
                for key in app.pages:app.select_page(key);root.update_idletasks()
                app.axis_pos.set('not-a-number');app.axis_command(13)
                if '必须是数字' not in app.notice.get():raise AssertionError('Invalid input was not handled')
                app.stop_all();stage[0]=5
            elif stage[0]==5 and not s.has(1):
                app.select_page('laser');app.power.set('20');stage[0]=6
            elif stage[0]==6:
                app.fire_button.event_generate('<ButtonPress-1>',x=12,y=12);stage[0]=7
            elif stage[0]==7 and app.controller.laser_hold_state()[0]=='spent' and not s.has(10) and not s.has(1):
                if not any('已请求单次出光' in line for line in app.log_lines):raise AssertionError('No simulated pulse was requested')
                app.fire_button.event_generate('<ButtonRelease-1>',x=12,y=12);stage[0]=8
            elif stage[0]==8 and app.controller.laser_hold_state()[0]=='idle':
                # Same-turn release must cancel even before the worker runs.
                app.fire_button.event_generate('<ButtonPress-1>',x=12,y=12)
                app.fire_button.event_generate('<ButtonRelease-1>',x=12,y=12);stage[0]=9
            elif stage[0]==9 and app.controller.laser_hold_state()[0]=='idle' and not s.has(1):finish(True);return
            root.after(50,step)
        except Exception as error:finish(False,str(error))
    root.after(20,step)
