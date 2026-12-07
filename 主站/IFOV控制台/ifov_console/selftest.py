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
    frame(2,20);frame(1,50);s=frame(53,50)
    check(s.udiWorkspaceFlags&64,'workpiece direction signs confirmed')
    frame(20,50,lrGalvoX=1,lrGalvoY=2);frame(21,50);frame(dt=.06)
    before=demo.read_status();s=frame(50,50)
    check(s.udiWorkspaceFlags&1 and s.lrWorkX==0 and s.lrWorkY==0,'work origin established at current combined position')
    check((s.lrAxisPos,s.lrGalvoX,s.lrGalvoY)==(before.lrAxisPos,before.lrGalvoX,before.lrGalvoY),'setting origin does not move devices')
    s=frame(51,50,lrWorkXMin=0,lrWorkYMin=-5,lrWorkXMax=100,lrWorkYMax=5)
    check(s.udiWorkspaceFlags&2,'whole workpiece field applied')
    s=frame(20,50,uiCoordinateFrame=1,lrGalvoX=2,lrGalvoY=1)
    check(s.lrGalvoX==3 and s.lrGalvoY==3 and abs(s.lrWorkX-2)<1e-9,'manual work component offset converted once')
    s=frame(20,50,lrGalvoX=-1)
    check(s.uiResult==506 and s.lrGalvoX==3,'work field rejects manual target without moving')
    frame(2,50);frame(1,30);frame(30,30);s=frame(31,30,uiPower=1);check(s.uiResult==301,'unrepresentable power rejected')
    frame(31,30,uiPower=20,uiFlags=1);s=frame();check(not s.has(10),'hold before ready does not fire')
    frame(uiFlags=0);s=frame(uiFlags=1);check(s.has(10),'explicit new hold produces test request')
    s=frame(dt=.12);check(not s.has(10),'test request limited to 100 ms')
    s=frame(dt=.1);check(not s.has(10),'continued hold cannot retrigger')
    frame(uiFlags=0)
    s=frame(33,30,uiPower=100,udiLaserOnMs=350);check(s.has(10) and s.has(16),'timed click starts without holding')
    s=frame(34,30,uiPower=200,udiLaserOnMs=5000);check(s.uiPower==200 and s.uiPulseDurationMs==350,'power can change without extending captured duration')
    s=frame(34,30,uiPower=0);check(not s.has(10) and s.has(16),'zero power blanks active timed window')
    s=frame(34,30,uiPower=100);check(s.has(10),'power restored during remaining window')
    s=frame(dt=.4);check(not s.has(10) and s.uiPulseState==20,'timed window finishes automatically')
    frame(33,30,uiPower=100,udiLaserOnMs=1000);s=frame(32,30);check(not s.has(10) and not s.has(9) and s.uiPulseState==30,'explicit off cancels timed window and MO')
    clock.advance(.6);s=demo.read_status();check(not s.has(1) and not s.has(10),'lost heartbeat removes ownership and request')
    for invalid in (float('nan'),float('inf'),1e20):
        copy=r.copy();copy.lrPosition=invalid
        try:validate_request(copy)
        except ValueError:check(True,'invalid numeric rejection '+str(invalid))
        else:check(False,'invalid numeric accepted')
    try:set_path(r,'中文.ifov')
    except ValueError:check(True,'runtime path encoding checked')
    check(C.sizeof(Request)==368,'request wire length')
    check(C.sizeof(Status)==270,'status wire length')
    from .job_format import Job
    return dict(successful=True,checks=len(results),tests=results,request_bytes=C.sizeof(Request),status_bytes=C.sizeof(Status),hardware_accessed=False)


def install_ui_test(root,app,output):
    started=time.monotonic();stage=[0];errors=[]
    def finish(success,error=None):
        result=dict(successful=success,mode='demo',hardware_accessed=False,axis_button_workflow=success,
            laser_timed_button_workflow=success,
            workspace_origin_field_workflow=success,
            workspace_direction_teaching_workflow=success,
            page_count=len(app.pages),requested_width=root.winfo_reqwidth(),requested_height=root.winfo_reqheight(),error=error)
        if output:Path(output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        app.close()
    def step():
        try:
            if time.monotonic()-started>28:raise AssertionError('UI demo workflow timed out: '+str(stage[0]))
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
                app.select_page('laser');app.claim_buttons[2].invoke();stage[0]=6
            elif stage[0]==6 and app.owns(30):
                app.laser_reset_button.invoke();stage[0]=7
            elif stage[0]==7 and s.has(8):
                app.power.set('100');app.laser_prepare_button.invoke();stage[0]=8
            elif stage[0]==8 and s.has(9):
                app.laser_on_ms.set('600');app.fire_button.invoke();stage[0]=9
            elif stage[0]==9 and s.has(10):
                app.power.set('250');app.power_button.invoke();stage[0]=10
            elif stage[0]==10 and s.uiPower==250:
                if s.uiPulseDurationMs!=600:raise AssertionError('Pulse duration changed with power')
                stage[0]=11
            elif stage[0]==11 and not s.has(10) and s.uiPulseState==20:
                app.laser_on_ms.set('1000');app.fire_button.invoke();stage[0]=12
            elif stage[0]==12 and s.has(10):
                app.laser_off_button.invoke();stage[0]=13
            elif stage[0]==13 and not s.has(9) and not s.has(10):
                if s.uiPulseState!=30:raise AssertionError('Off did not abort the timed window')
                app.stop_all();stage[0]=14
            elif stage[0]==14 and not s.has(1):
                app.select_page('workspace');app.claim_buttons[4].invoke();stage[0]=15
            elif stage[0]==15 and app.owns(50):
                app.coordinate_frame.set('机械标定坐标');app.galvo_x.set('1');app.galvo_y.set('2')
                app.workspace_galvo_target.invoke();stage[0]=16
            elif stage[0]==16 and s.lrGalvoX==1 and s.lrGalvoY==2:
                app.workspace_galvo_enable.invoke();stage[0]=17
            elif stage[0]==17 and s.has(7):
                app.direction_source.set('振镜 X');app.direction_step.set('.1');app.direction_trial_button.invoke();stage[0]=23
            elif stage[0]==23 and app.direction_trial_ready():
                app.direction_negative_button.invoke();app.direction_apply_button.invoke();stage[0]=24
            elif stage[0]==24 and s.udiWorkspaceFlags&64 and s.udiWorkspaceFlags&4:
                if s.iGalvoDirectionX!=-1:raise AssertionError('Observed negative direction was not applied')
                app.origin_button.invoke();stage[0]=18
            elif stage[0]==18 and s.udiWorkspaceFlags&1:
                if abs(s.lrWorkX)>1e-6 or abs(s.lrWorkY)>1e-6:raise AssertionError('Origin did not zero work coordinates')
                if app.frame_id()!=1:raise AssertionError('UI did not select work coordinates after capture')
                app.field_width.set('80');app.field_height.set('10');app.field_button.invoke();stage[0]=19
            elif stage[0]==19 and s.udiWorkspaceFlags&2:
                if (s.lrWorkXMin,s.lrWorkXMax,s.lrWorkYMin,s.lrWorkYMax)!=(0,80,-5,5):raise AssertionError('Wrong workpiece field')
                app.galvo_step.set('.1');app.galvo_jog(1,0);stage[0]=20
            elif stage[0]==20 and abs(s.lrWorkX-.1)<1e-6:
                app.galvo_x.set('-1');app.galvo_command(50);stage[0]=21
            elif stage[0]==21 and s.uiResult==506:
                if abs(s.lrWorkX-.1)>1e-6:raise AssertionError('Rejected move changed the target')
                import tempfile
                with tempfile.TemporaryDirectory() as directory:
                    path=Path(directory)/'workspace.json';app.save_workspace(path);app.load_workspace(path)
                    if app.draft_field().xmax!=80:raise AssertionError('Field profile roundtrip failed')
                app.stop_all();stage[0]=22
            elif stage[0]==22 and not s.has(1):finish(True);return
            root.after(50,step)
        except Exception as error:finish(False,str(error))
    root.after(20,step)
