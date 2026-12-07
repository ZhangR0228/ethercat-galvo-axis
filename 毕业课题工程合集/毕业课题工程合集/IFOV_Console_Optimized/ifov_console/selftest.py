"""Executable smoke checks use the demonstration transport exclusively."""
import ctypes as C
import json,tempfile,time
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
    for _ in range(49):s=frame(dt=.1)
    check(s.has(10) and 0<s.uiPulseRemainingMs<=101,'test request remains active before 5 s with heartbeat')
    s=frame(dt=.11);check(not s.has(10),'test request limited to 5 s')
    s=frame(dt=.1);check(not s.has(10),'continued hold cannot retrigger')
    frame(uiFlags=0);frame(uiFlags=1);s=frame(uiFlags=0)
    check(not s.has(10) and s.uiPulseRemainingMs==0,'release stops the test request before its limit')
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
    from .job_format import Job,JobPoint
    from .startup_settings import load_settings
    # The withdrawn test window has no desktop focus. Focus-loss behavior has its own unit test.
    root.unbind('<FocusOut>')
    started=time.monotonic();stage=[0]
    files=tempfile.TemporaryDirectory(prefix='ifov_ui_')
    app.startup_path=Path(files.name)/'startup.json'
    app.isolation_plan.path=Path(files.name)/'isolation_plan.json'
    source=Path(files.name)/'sample.ifov'
    source.write_bytes(Job(1000,[JobPoint(0,0,0,0,0,0,0,1,0),
                                 JobPoint(1,0,0,.5,1,0,0,1,1)]).pack())
    def finish(success,error=None):
        result=dict(successful=success,mode='demo',hardware_accessed=False,axis_button_workflow=success,
            laser_hold_button_workflow=success,automatic_origin_and_work_area=success,axis_limits_workflow=success,dc_and_station_diagnostics=success,
            isolation_plan_workflow=success,page_count=len(app.pages),requested_width=root.winfo_reqwidth(),
            requested_height=root.winfo_reqheight(),error=error)
        if output:Path(output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        files.cleanup()
        app.close()
    def step():
        try:
            if time.monotonic()-started>25:
                raise AssertionError(f'UI demo workflow timed out at {stage[0]}: {app.laser_action.get()}')
            s=app.status
            if stage[0]==0:
                preview=app.isolation_plan
                preview.axes['X'][0].set(False)
                preview.axes['Y'][0].set(True)
                preview.preview_button.invoke()
                if tuple(preview.plan.sample_at(100).positions) != ('Y',):
                    raise AssertionError('Y-only isolation plan has a second axis')
                preview.axes['X'][0].set(True)
                preview.preview_button.invoke()
                forward=preview.plan.sample_at(100)
                reverse=preview.plan.sample_at(5400)
                if tuple(forward.positions) != ('X', 'Y') or forward.power_permille != 200 or reverse.power_permille:
                    raise AssertionError('Isolation preview has an incorrect shared gate window')
                preview.save_button.invoke()
                if not preview.path.is_file():
                    raise AssertionError('Isolation plan was not saved')
                preview.start_button.invoke()
                preview.stop_button.invoke()
                if (preview.started_at is not None or app.connection_active()
                        or app.isolated_bench.start_button.instate(['!disabled'])):
                    raise AssertionError('Isolation simulation affected a real connection or left playback active')
                preview.use_work_area((-20.,20.,-10.,10.))
                preview.start_button.invoke()
                if preview.started_at is not None or preview.plan is not None:
                    raise AssertionError('Isolation simulation accepted a target outside the work area')
                preview.use_work_area(None)
                app.connect();stage[0]=1
            elif stage[0]==1 and app.controller.connected:
                app.controller.request_runtime_mode('real');stage[0]=101
            elif stage[0]==101 and app.real_mode_ready() and s and s.has(0) and 'disabled' not in app.claim_buttons[0].state():
                if app.dc_state.get()!='DC · 演示数据':
                    raise AssertionError('DC diagnostics did not identify the simulator')
                for key in ('laser','axis_y','axis','galvo'):
                    if tuple(app.bus_table.item(key,'values')[:2])!=('OP','有效'):
                        raise AssertionError('Missing EtherCAT row for '+key)
                app.select_page('axis');app.claim_buttons[0].invoke();stage[0]=2
            elif stage[0]==2 and app.owns(10):
                app.enable_axis.invoke();stage[0]=3
            elif stage[0]==3 and s.has(5):
                app.axis_pos.set('.3');app.axis_v.set('2');app.move_axis.invoke();stage[0]=4
            elif stage[0]==4 and abs(s.lrAxisPos-.3)<1e-5:
                if s.work_origin!=0:raise AssertionError('X movement changed the startup origin')
                for key in app.pages:app.select_page(key);root.update_idletasks()
                app.axis_pos.set('not-a-number');app.axis_command(13)
                if '必须是数字' not in app.notice.get():raise AssertionError('Invalid input was not handled')
                app.stop_all();stage[0]=5
            elif stage[0]==5 and not s.has(1):
                app.select_page('laser');app.power.set('20');stage[0]=6
            elif stage[0]==6 and app.fire_button.instate(['!disabled']) and not app.controller.command_pending:
                app.fire_button.event_generate('<ButtonPress-1>',x=12,y=12);stage[0]=7
            elif stage[0]==7 and app.controller.laser_hold_state()[0]=='spent' and not s.has(10) and app.owns(30):
                if not any('已请求单次出光' in line for line in app.log_lines):raise AssertionError('No simulated pulse was requested')
                app.fire_button.event_generate('<ButtonRelease-1>',x=12,y=12);stage[0]=8
            elif stage[0]==8 and app.controller.laser_hold_state()[0]=='idle':
                # Same-turn release must cancel even before the worker runs.
                app.fire_button.event_generate('<ButtonPress-1>',x=12,y=12)
                app.fire_button.event_generate('<ButtonRelease-1>',x=12,y=12);stage[0]=9
            elif stage[0]==9 and app.controller.laser_hold_state()[0]=='idle' and app.owns(30):
                app.command(2,30);stage[0]=91
            elif stage[0]==91 and not s.has(1):
                app.select_page('job');app.claim_buttons[-1].invoke();stage[0]=10
            elif stage[0]==10 and app.owns(40):
                for field,value in zip(app.axis_limit_inputs,('-2','3','-4','5')):field.set(value)
                app.set_axis_limits();stage[0]=100
            elif stage[0]==100 and s.axis_limits==(-2,3,-4,5):
                if load_settings(app.startup_path)['axis_limits']!=(-2,3,-4,5):
                    raise AssertionError('Axis limits were not saved for the next launch')
                if 'X -2 至 3 mm' not in app.axis_limit_readout.get():
                    raise AssertionError('Applied axis limits not shown')
                app.jobfile.set(str(source));app.load_job()
                stage[0]=11
            elif stage[0]==11 and app.raw_job and s.has(11):
                app.preflight_job()
                if '保存加工幅面' not in app.notice.get():raise AssertionError('Missing area did not block preflight')
                for field,value in zip(app.work_inputs,('-1','1','-2','2')):field.set(value)
                app.set_work_area();stage[0]=12
            elif stage[0]==12 and s.work_area==(-1,1,-2,2):
                app.preflight_job();stage[0]=13
            elif stage[0]==13 and s.uiPreflightError==5:
                app.work_inputs[1].set('2')
                app.set_work_area();stage[0]=14
            elif stage[0]==14 and s.work_area==(-1,2,-2,2):
                if load_settings(app.startup_path)['area']!=(-1,2,-2,2):
                    raise AssertionError('Work area settings were not saved for the next launch')
                app.preflight_job();stage[0]=15
            elif stage[0]==15 and s.has(12):
                app.work_inputs[1].set('3')
                app.start_job()
                if '加工幅面已编辑' not in app.notice.get():raise AssertionError('Unsaved area did not block start')
                finish(True);return
            root.after(50,step)
        except Exception as error:finish(False,str(error))
    root.after(20,step)
