"""Windows desktop controls. The GUI never writes raw PDOs or runs a 1 ms loop."""
from datetime import datetime
from pathlib import Path
import math,queue,threading,time,tkinter as tk
from tkinter import ttk,filedialog,simpledialog
from .controller import Controller
from .isolated_panel import IsolatedBenchPanel
from .isolation_plan_panel import IsolationPlanPanel
from .protocol import HAS_INDEPENDENT_AXIS_POWER,GALVO_CODE_TEST,HAS_GALVO_CODE_TEST,HAS_NUMERIC_CONFIG_STATUS,HAS_OPERATOR_AXIS_LIMITS,HAS_WORK_AREA,HAS_XY_WORK_TRAVEL,MODES,RESULTS,Request,set_path
from .planner import plan_svg
from .job_format import Job
from .laser_diagnostics import summary as laser_check_summary
from .ethercat import al_state,drive_enable_label,isolated_station_problem
from .startup_settings import load_settings,save_settings,settings_path,validate_area,validate_axis_limits,validate_settings
from .work_travel import command_target,work_motion_problem

DEMO_BANNER = '演示模式：不会控制实际设备'


class ConsoleApp:
    def __init__(self,root):
        self.root=root;self.controller=Controller();self.status=None;self.link_kind='demo';self.closing=False
        self.buttons=[];self.claim_buttons=[];self.log_lines=[]
        self.motion_buttons=set()
        self.raw_job=None
        self.settings_dialog=None
        self.startup_path=settings_path()
        root.title('IFOV 四从站控制台');root.geometry('1180x820');root.minsize(1040,740)
        root.configure(bg='#F2F5F8')
        style=ttk.Style(root);style.theme_use('clam')
        style.configure('.',font=('Microsoft YaHei UI',10))
        style.configure('TFrame',background='#F2F5F8');style.configure('TLabel',background='#F2F5F8',foreground='#203344')
        style.configure('Title.TLabel',font=('Microsoft YaHei UI',18,'bold'))
        style.configure('Head.TLabel',font=('Microsoft YaHei UI',13,'bold'))
        style.configure('TButton',padding=(12,7));style.configure('TNotebook.Tab',padding=(16,9))
        style.configure('TLabelframe',background='#F2F5F8');style.configure('TLabelframe.Label',background='#F2F5F8',font=('Microsoft YaHei UI',11,'bold'))
        style.configure('Stop.TButton',background='#B73838',foreground='white',font=('Microsoft YaHei UI',11,'bold'))
        style.map('Stop.TButton',background=[('active','#962A2A')])
        self.mode=tk.StringVar(value='演示（无硬件连接）');self.netid=tk.StringVar();self.port=tk.StringVar(value='851')
        self.banner=tk.StringVar(value=DEMO_BANNER+' · 数据来自模拟器')
        self.connection=tk.StringVar(value='未连接');self.owner=tk.StringVar(value='控制权：未取得');self.notice=tk.StringVar(value='选择连接方式后点击连接。演示模式不会打开 ADS。')
        self.axis_pos=tk.StringVar(value='0');self.axis_v=tk.StringVar(value='1');self.axis_step=tk.StringVar(value='0.1')
        self.y_pos=tk.StringVar(value='0');self.y_v=tk.StringVar(value='1');self.y_step=tk.StringVar(value='0.1')
        self.galvo_x=tk.StringVar(value='0');self.galvo_y=tk.StringVar(value='0');self.power=tk.StringVar(value='0')
        self.jobfile=tk.StringVar(value='E:\\IFOV\\agent\\jobs\\console_sample.ifov')
        self.laser_mode=tk.BooleanVar(value=False);self.laser_permit=tk.BooleanVar(value=False)
        self.laser_checks=tk.StringVar(value=laser_check_summary(None))
        self.laser_action=tk.StringVar(value='设置功率后按住按钮；准备完成才请求出光，松开取消。')
        self.mode_status=tk.StringVar(value='当前模式：待机（尚未连接）')
        self._runtime_mode='idle';self._mode_switching=False;self._disconnecting=False
        self.values={key:tk.StringVar(value='—') for key in ('axis','axis_y','galvo','laser','axis_detail','galvo_detail','laser_detail','job','progress','scan','gates')}
        self.dc_state=tk.StringVar(value='DC · 未连接')
        self.master_state=tk.StringVar(value='EtherCAT 主站 · 未连接')
        self.station_state={key:tk.StringVar(value='等待反馈') for key in ('laser','axis_y','axis','galvo')}
        self._build()
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.bind_all('<ButtonRelease-1>',lambda e:self.release_mark(),add='+')
        root.bind('<FocusOut>',lambda e:root.after_idle(self._focus_check),add='+')
        root.bind_all('<MouseWheel>',self._mousewheel,add='+')
        root.after(80,self.pump)

    def _build(self):
        outer=ttk.Frame(self.root,padding=18);outer.pack(fill='both',expand=True)
        top=ttk.Frame(outer);top.pack(fill='x')
        ttk.Label(top,text='IFOV 四从站控制台',style='Title.TLabel').pack(side='left')
        self.stop_button=ttk.Button(top,text='停止全部（软件）',style='Stop.TButton',command=self.stop_all)
        self.stop_button.pack(side='right')
        ttk.Button(top,text='激光控制',command=lambda:self.select_page('laser')).pack(side='right',padx=8)
        ttk.Button(top,text='开机设置',command=self.open_settings).pack(side='right',padx=8)
        tk.Label(outer,textvariable=self.banner,anchor='w',bg='#FFF0CF',fg='#714C13',font=('Microsoft YaHei UI',11,'bold'),padx=12,pady=8).pack(fill='x',pady=(10,12))
        conn=ttk.Frame(outer);conn.pack(fill='x')
        self.kindbox=ttk.Combobox(conn,textvariable=self.mode,values=['演示（无硬件连接）','真实 ADS'],state='readonly',width=23);self.kindbox.pack(side='left',padx=(0,8))
        ttk.Label(conn,text='AMS Net ID').pack(side='left');ttk.Entry(conn,textvariable=self.netid,width=22).pack(side='left',padx=6)
        ttk.Label(conn,text='端口').pack(side='left');ttk.Entry(conn,textvariable=self.port,width=6).pack(side='left',padx=6)
        self.connect_button=ttk.Button(conn,text='连接',command=self.connect);self.connect_button.pack(side='left',padx=4)
        self.disconnect_button=ttk.Button(conn,text='断开',command=self.disconnect);self.disconnect_button.pack(side='left',padx=4)
        ttk.Label(conn,textvariable=self.connection).pack(side='right')
        line=ttk.Frame(outer);line.pack(fill='x',pady=(10,8))
        ttk.Label(line,textvariable=self.owner).pack(side='left');ttk.Label(line,text='单站调试与轨迹播放互斥；模式切换会停止、归零并释放控制权').pack(side='right')
        navigation=ttk.Frame(outer)
        navigation.pack(fill='x',pady=(0,8))
        for key,label in [('home','设备状态'),('work','加工幅面'),('job','联动轨迹'),
                          ('isolation','隔离联动'),('axis','X / Y 轴'),('galvo','振镜'),('laser','激光'),('diag','总线诊断')]:
            ttk.Button(navigation,text=label,command=lambda k=key:self.select_page(k)).pack(side='left',padx=(0,5))
        scroll_host=ttk.Frame(outer)
        scroll_host.pack(fill='both',expand=True)
        scrollbar=ttk.Scrollbar(scroll_host,orient='vertical',command=self._scroll_dashboard)
        scrollbar.pack(side='right',fill='y')
        self.dashboard=tk.Canvas(scroll_host,height=390,bg='#F2F5F8',highlightthickness=0,yscrollcommand=scrollbar.set)
        self.dashboard.pack(side='left',fill='both',expand=True)
        self.sections=ttk.Frame(self.dashboard)
        self.sections.columnconfigure((0,1),weight=1,uniform='section')
        item=self.dashboard.create_window((0,0),window=self.sections,anchor='nw')
        self.sections.bind('<Configure>',lambda event:self.dashboard.configure(scrollregion=self.dashboard.bbox('all')))
        self.dashboard.bind('<Configure>',lambda event:self.dashboard.itemconfigure(item,width=event.width))
        self.pages={}
        for key,title,row,column,span in [
            ('home','设备状态',0,0,2),('work','自动原点与加工幅面',1,0,2),('job','联动轨迹',2,0,2),
            ('isolation','隔离联动',3,0,2),('axis','X 飞行轴 · EC507',4,0,1),('axis_y','Y 普通轴 · EC522',4,1,1),
            ('galvo','振镜',5,0,2),('laser','独立激光从站',6,0,2),('diag','EtherCAT 与 DC',7,0,2),
        ]:
            page=ttk.LabelFrame(self.sections,text=title,padding=12)
            page.grid(row=row,column=column,columnspan=span,sticky='nsew',padx=(0,8),pady=(0,10))
            self.pages[key]=page
        self._home();self._axis();self._axis_y();self._galvo();self._work_view();self._laser();self._job()
        self._isolation();self._diag()
        tk.Label(outer,textvariable=self.notice,anchor='w',justify='left',wraplength=1080,bg='#E7EEF5',fg='#203344',padx=10,pady=8).pack(fill='x',pady=(10,0))
        ttk.Label(outer,text='前端约 100 ms 刷新；1 ms 控制周期在 PLC 内执行。软件停止不替代独立硬件关断。',font=('Microsoft YaHei UI',9)).pack(anchor='w',pady=(7,0))
        self.update_controls()

    def _home(self):
        p=self.pages['home']
        top=ttk.Frame(p);top.pack(fill='x',pady=(0,8))
        ttk.Label(top,textvariable=self.dc_state,style='Head.TLabel').pack(side='left')
        ttk.Button(top,text='EtherCAT 诊断',command=lambda:self.select_page('diag')).pack(side='right')
        cards=ttk.Frame(p);cards.pack(fill='x')
        cards.columnconfigure((0,1),weight=1,uniform='station')
        for index,(key,title) in enumerate([('axis','X 飞行轴 · EC507'),('axis_y','Y 普通轴 · EC522'),('galvo','振镜从站'),('laser','独立激光从站')]):
            row=ttk.LabelFrame(cards,text=title,padding=7)
            row.grid(row=index//2,column=index%2,sticky='nsew',padx=4,pady=3)
            readout=ttk.Frame(row);readout.pack(side='left')
            ttk.Label(readout,textvariable=self.station_state[key]).pack(anchor='w')
            ttk.Label(readout,textvariable=self.values[key],font=('Microsoft YaHei UI',10,'bold'),wraplength=375).pack(anchor='w')
            ttk.Button(row,text='打开调试',command=lambda t=key:self.select_page(t)).pack(side='right')
        ttk.Label(p,textvariable=self.values['scan']).pack(anchor='w',pady=(20,8))
        ttk.Label(p,textvariable=self.values['gates'],wraplength=1000,justify='left').pack(anchor='w')

    def toolbar(self,p,mode):
        row=ttk.Frame(p);row.pack(fill='x',pady=(0,14))
        b=ttk.Button(row,text='取得控制权',command=lambda:self.command(1,mode));b.pack(side='left');self.claim_buttons.append(b)
        b=ttk.Button(row,text='停止并释放控制权',command=lambda:self.command(2,mode));b.pack(side='left',padx=8);self.buttons.append((b,mode,False))
        return row

    def select_page(self,key):
        if key in ('axis','axis_y','galvo','job') and (self.isolation_selected() or self.runtime_switching()):
            self.error('隔离模式或模式切换期间，轴、振镜和轨迹作业不可用');return
        self.release_mark()
        self.root.update_idletasks()
        height=self.sections.winfo_height()
        if height>1:
            self.dashboard.yview_moveto(self.pages[key].winfo_y()/height)

    def _scroll_dashboard(self,*args):
        self.release_mark()
        self.dashboard.yview(*args)

    def _mousewheel(self,event):
        widget=event.widget
        while widget is not None and widget is not self.dashboard:
            if isinstance(widget,(tk.Text,ttk.Treeview,ttk.Combobox)):
                return
            widget=getattr(widget,'master',None)
        if widget is self.dashboard:
            self._scroll_dashboard('scroll',-int(event.delta/120),'units')
            return 'break'

    def restore_settings(self):
        try:
            settings=load_settings(self.startup_path)
        except (OSError,ValueError,TypeError,KeyError) as error:
            self.error(f'读取开机设置失败：{error}')
            return
        if settings:
            self.use_settings(settings)

    def use_settings(self,settings):
        self.mode.set(settings['mode'])
        self.netid.set(settings['netid'])
        self.port.set(str(settings['port']))
        for fields,values in ((self.work_inputs,settings['area']), (self.axis_limit_inputs,settings['axis_limits'])):
            for field,value in zip(fields,values or ('',)*4):
                field.set(str(value))
        self.isolation_plan.use_work_area(settings['area'])

    def open_settings(self):
        if self.settings_dialog is not None and self.settings_dialog.winfo_exists():
            self.settings_dialog.lift()
            return
        self.release_mark()
        dialog=tk.Toplevel(self.root)
        self.settings_dialog=dialog
        dialog.title('开机设置')
        dialog.transient(self.root)
        dialog.resizable(False,False)
        body=ttk.Frame(dialog,padding=18)
        body.pack(fill='both',expand=True)
        ttk.Label(body,text='开机设置',style='Head.TLabel').pack(anchor='w',pady=(0,8))
        connection=ttk.LabelFrame(body,text='连接 TwinCAT',padding=10)
        connection.pack(fill='x')
        mode=tk.StringVar(dialog,value=self.mode.get())
        netid=tk.StringVar(dialog,value=self.netid.get())
        port=tk.StringVar(dialog,value=self.port.get())
        active=self.connection_active()
        ttk.Label(connection,text='连接方式').grid(row=0,column=0,sticky='w')
        ttk.Combobox(connection,textvariable=mode,values=('演示（无硬件连接）','真实 ADS'),
                     state='disabled' if active else 'readonly',width=23).grid(row=0,column=1,sticky='w')
        for row,(label,value) in enumerate((('AMS Net ID（本机留空）',netid),('ADS 端口',port)),1):
            self.field(connection,label,value,row).configure(state='disabled' if active else 'normal')
        area=ttk.LabelFrame(body,text='加工幅面 · 相对自动原点',padding=10)
        area.pack(fill='x',pady=10)
        bounds=[tk.StringVar(dialog,value=field.get()) for field in self.work_inputs]
        for index,(label,value) in enumerate(zip(('X 下限 / mm','X 上限 / mm','Y 下限 / mm','Y 上限 / mm'),bounds)):
            self.field(area,label,value,index//2,(index%2)*2)
        axis=ttk.LabelFrame(body,text='轴行程限位 · TwinCAT 机床坐标',padding=10)
        axis.pack(fill='x',pady=(0,10))
        axis_limits=[tk.StringVar(dialog,value=field.get()) for field in self.axis_limit_inputs]
        for index,(label,value) in enumerate(zip(('X 下限 / mm','X 上限 / mm','Y 下限 / mm','Y 上限 / mm'),axis_limits)):
            self.field(axis,label,value,index//2,(index%2)*2)
        ttk.Label(body,text='保存后可在工作台应用到本次 PLC 运行。应用轴限位时两轴须停稳并关闭使能。',
                  wraplength=480).pack(anchor='w')
        feedback=tk.StringVar(dialog)
        ttk.Label(body,textvariable=feedback,foreground='#A33030',wraplength=480).pack(anchor='w',pady=(6,0))

        def commit():
            try:
                data=validate_settings(mode.get(),netid.get(),port.get(),[value.get() for value in bounds],
                                       [value.get() for value in axis_limits])
                save_settings(self.startup_path,data)
            except (OSError,ValueError) as error:
                feedback.set(str(error))
                return
            self.use_settings(data)
            self.notice.set('开机设置已保存。连接 PLC 后可应用加工幅面和轴行程限位。')
            dialog.destroy()

        actions=ttk.Frame(body)
        actions.pack(fill='x',pady=(8,0))
        ttk.Button(actions,text='保存设置',command=commit).pack(side='right')
        ttk.Button(actions,text='稍后',command=dialog.destroy).pack(side='right',padx=8)
        dialog.bind('<Escape>',lambda event:dialog.destroy())
        dialog.update_idletasks()
        x=max(0,self.root.winfo_rootx()+(self.root.winfo_width()-dialog.winfo_reqwidth())//2)
        y=max(0,self.root.winfo_rooty()+(self.root.winfo_height()-dialog.winfo_reqheight())//2)
        dialog.geometry(f'+{x}+{y}')
        dialog.grab_set()


    @staticmethod
    def field(parent,label,variable,row,column=0):
        ttk.Label(parent,text=label).grid(row=row,column=column,sticky='w',padx=(0,10),pady=7)
        entry=ttk.Entry(parent,textvariable=variable,width=18);entry.grid(row=row,column=column+1,sticky='w',pady=7)
        return entry

    def button(self,p,label,command,mode,callback=None,fire=False):
        b=ttk.Button(p,text=label,command=callback or (lambda:self.command(command,mode)))
        b.pack(side='left',padx=(0,8),pady=5);self.buttons.append((b,mode,fire))
        if mode in (10,11,40) and command in (10,13,14,15,42):
            self.motion_buttons.add(b)
        return b

    def _axis(self):
        p=self.pages['axis'];self.toolbar(p,10)
        ttk.Label(p,textvariable=self.values['axis_detail'],style='Head.TLabel',wraplength=420).pack(anchor='w',pady=(0,12))
        self.enable_axis,self.move_axis=self.axis_buttons(p,10,(self.axis_pos,self.axis_v,self.axis_step))
        ttk.Button(p,text='查看工作幅面',command=lambda:self.select_page('work')).pack(anchor='w',pady=6)
        self.axis_bar=tk.Canvas(p,height=100,bg='white',highlightthickness=0);self.axis_bar.pack(fill='x',pady=8)

    def _axis_y(self):
        p=self.pages['axis_y'];self.toolbar(p,11)
        self.claim_y=self.claim_buttons[-1]
        ttk.Label(p,textvariable=self.values['axis_y'],style='Head.TLabel',wraplength=420).pack(anchor='w',pady=(0,12))
        self.axis_buttons(p,11,(self.y_pos,self.y_v,self.y_step))
        ttk.Label(p,text='EC522 通过 Axis_Y 执行独立定位。轨迹作业使用 X 飞行轴与振镜。').pack(anchor='w',pady=16)

    def axis_buttons(self,p,mode,inputs):
        form=ttk.Frame(p);form.pack(anchor='w')
        for row,(label,value) in enumerate(zip(('目标工件坐标 / mm','定位速度 / mm/s','步距 / mm'),inputs)):
            self.field(form,label,value,row)
        row=ttk.Frame(p);row.pack(fill='x',pady=10)
        enable=self.button(row,'使能',10,mode)
        self.button(row,'停止并禁用',11,mode);self.button(row,'轴错误复位',12,mode)
        row=ttk.Frame(p);row.pack(fill='x')
        move=self.button(row,'执行绝对定位',13,mode,lambda:self.axis_command(13,mode))
        self.button(row,'步进 +',14,mode,lambda:self.axis_command(14,mode))
        self.button(row,'步进 −',15,mode,lambda:self.axis_command(15,mode))
        return enable,move

    def _galvo(self):
        p=self.pages['galvo'];self.toolbar(p,20)
        ttk.Label(p,textvariable=self.values['galvo_detail'],style='Head.TLabel').pack(anchor='w',pady=(0,12))
        body=ttk.Frame(p);body.pack(fill='both',expand=True)
        left=ttk.Frame(body);left.pack(side='left',anchor='n',padx=(0,24))
        form=ttk.Frame(left);form.pack(anchor='w');self.field(form,'局部 X / mm',self.galvo_x,0);self.field(form,'局部 Y / mm',self.galvo_y,1)
        row=ttk.Frame(left);row.pack(anchor='w',pady=10)
        self.galvo_target_button=self.button(row,'写入目标',20,20,self.galvo_command)
        row=ttk.Frame(left);row.pack(anchor='w')
        self.galvo_enable_button=self.button(row,'启用输出',21,20)
        self.button(row,'禁用输出',22,20)
        ttk.Label(left,text='先写入目标，再启用输出。\nX/Y 按设备比例换算为码值，超出限幅时拒绝。\n右图显示振镜指令位置。',wraplength=440,justify='left').pack(anchor='w',pady=16)
        row=ttk.Frame(left);row.pack(anchor='w')
        self.galvo_test_button=self.button(row,'原码摆动 · 100 步',GALVO_CODE_TEST,20)
        ttk.Label(left,text='X 从 0 走到 +50 码、回到 0、走到 −50 码再回到 0。Y 保持 0。\n每段 25 步，每步 2 码，约 10 秒。结束后 PLC 禁用振镜输出。',
                  wraplength=420,justify='left').pack(anchor='w')
        self.galvo_canvas=tk.Canvas(body,width=380,height=320,bg='white',highlightthickness=0);self.galvo_canvas.pack(side='left',fill='both',expand=True)

    def _laser(self):
        p=self.pages['laser']
        ttk.Label(p,textvariable=self.mode_status).pack(anchor='w',pady=(0,12))
        self.idle_laser_panel=ttk.Frame(p);self.idle_laser_panel.pack(fill='x')
        ttk.Label(self.idle_laser_panel,text='激光板隔离测试在「隔离联动」区。手动出光在 PLC 确认真实模式后启用。',
                  wraplength=980).pack(anchor='w',pady=(0,8))
        ttk.Button(self.idle_laser_panel,text='打开隔离联动',command=lambda:self.select_page('isolation')).pack(anchor='w')
        self.live_laser_panel=ttk.Frame(p)
        self._live_laser(self.live_laser_panel)

    def _live_laser(self,p):
        ttk.Label(p,textvariable=self.values['laser_detail'],style='Head.TLabel').pack(anchor='w',pady=(0,16))
        form=ttk.Frame(p);form.pack(anchor='w');self.field(form,'测试功率给定 / ‰',self.power,0)
        ttk.Label(form,text='单次时长上限：5 秒（PLC 执行，松开提前停止）').grid(row=1,column=0,columnspan=2,sticky='w',pady=7)
        ttk.Label(p,text='功率范围 2..1000 ‰，按下时锁存；这是并行功率给定，不是实测光功率。',wraplength=980).pack(anchor='w',pady=8)
        row=ttk.Frame(p);row.pack(fill='x',pady=12)
        self.fire_button=ttk.Button(row,text='鼠标按住出光 · 松开关光',command=lambda:None)
        self.fire_button.pack(side='left',padx=(0,12))
        self.laser_stop_button=ttk.Button(row,text='关光 / 取消准备',style='Stop.TButton',command=self.stop_manual_laser)
        self.laser_stop_button.pack(side='left')
        self.fire_button.bind('<ButtonPress-1>',self.press_mark);self.fire_button.bind('<ButtonRelease-1>',lambda e:self.release_mark())
        self.fire_button.bind('<Leave>',lambda e:self.release_mark())
        ttk.Label(p,textvariable=self.laser_action,wraplength=980,justify='left').pack(anchor='w',pady=8)
        ttk.Label(p,text='自动取得激光控制权 → 确认关光 → 准备 MO → 单次出光。\n松开、移出按钮、切页或窗口失焦均取消；到时停止，必须松开再按。\n准备被 PLC 拒绝时不会出光，也不会自动重试。EMITTING 是固件反馈，非实测光功率。',wraplength=1000,justify='left').pack(anchor='w',pady=10)
        ttk.Label(p,textvariable=self.laser_checks,wraplength=980,justify='left').pack(anchor='w',pady=(0,8))
        details=ttk.Frame(p)
        def toggle_details():
            if details.winfo_manager():details.pack_forget();toggle.configure(text='展开手动诊断')
            else:details.pack(fill='x',pady=8);toggle.configure(text='收起手动诊断')
        toggle=ttk.Button(p,text='展开手动诊断',command=toggle_details);toggle.pack(anchor='w',pady=4)
        self.toolbar(p,30)
        axes=ttk.Frame(p);axes.pack(anchor='w')
        self.independent_axis_buttons={}
        for cmd,label in ((50,'使能 X'),(51,'禁能 X'),(52,'使能 Y'),(53,'禁能 Y')):
            button=self.button(axes,label,cmd,30)
            self.independent_axis_buttons[button]=cmd
            if cmd in (50,52):self.motion_buttons.add(button)
        row=ttk.Frame(details);row.pack(fill='x',pady=6)
        self.button(row,'故障排除后复位',30,30);self.button(row,'手动准备 MO',31,30,self.laser_prepare)
        self.button(row,'关光并退出 MO',32,30)

    def _job(self):
        p=self.pages['job'];self.toolbar(p,40)
        ttk.Label(p,textvariable=self.values['job'],style='Head.TLabel').pack(anchor='w',pady=(0,10))
        ttk.Label(p,text='运行时本地 .ifov 文件路径（英文路径）').pack(anchor='w')
        ttk.Entry(p,textvariable=self.jobfile,width=100).pack(fill='x',pady=8)
        row=ttk.Frame(p);row.pack(fill='x')
        self.import_button=ttk.Button(row,text='导入 CSV 并生成作业',command=self.import_csv);self.import_button.pack(side='left',padx=(0,8))
        ttk.Button(row,text='选择已有 .ifov',command=self.choose_job).pack(side='left')
        self.plan_button=ttk.Button(row,text='SVG 轨迹分解',command=self.plan_job)
        self.plan_button.pack(side='left',padx=8)
        row=ttk.Frame(p);row.pack(fill='x',pady=12)
        self.button(row,'装载',40,40,self.load_job);self.button(row,'整轨预检',41,40,self.preflight_job)
        self.button(row,'复位',43,40);self.button(row,'X 飞行轴使能',10,40)
        options=ttk.Frame(p);options.pack(fill='x',pady=8)
        ttk.Checkbutton(options,text='加工模式包含激光',variable=self.laser_mode).pack(side='left',padx=(0,16))
        ttk.Checkbutton(options,text='操作者允许激光请求',variable=self.laser_permit).pack(side='left')
        ttk.Label(options,text='功率 / ‰').pack(side='left',padx=(16,6));ttk.Entry(options,textvariable=self.power,width=8).pack(side='left')
        row=ttk.Frame(p);row.pack(fill='x',pady=8)
        self.button(row,'人工开始轨迹',42,40,self.start_job);self.button(row,'停止并禁用 X 飞行轴',11,40)
        self.progress=ttk.Progressbar(p,maximum=100);self.progress.pack(fill='x',pady=12)
        ttk.Label(p,textvariable=self.values['progress']).pack(anchor='w')
        ttk.Button(p,text='设置加工幅面',command=lambda:self.select_page('work')).pack(anchor='w',pady=8)

    def _isolation(self):
        page = self.pages['isolation']
        self.isolation_plan = IsolationPlanPanel(page, self.startup_path.with_name('isolation_plan.json'), (
            ('X', 'X 飞行轴 · EC507', -100.0, 100.0),
            ('Y', 'Y 普通轴 · EC522', -10.0, 10.0),
        ))
        self.isolation_plan.pack(fill='x')

        ttk.Separator(page).pack(fill='x', pady=12)
        row = ttk.Frame(page)
        row.pack(fill='x', pady=(0, 8))
        self.isolation_mode_button = ttk.Button(row, text='进入板端隔离', command=self.toggle_isolation)
        self.isolation_mode_button.pack(side='left', padx=(0, 9))
        self.isolation_check_text = tk.StringVar(value='等待本机 ADS 连接')
        ttk.Label(row, textvariable=self.isolation_check_text, wraplength=710).pack(side='left', fill='x')
        self.isolated_bench = IsolatedBenchPanel(page, self, station_problem=self.isolation_problem)
        self.isolated_bench.pack(fill='x')

    def isolation_problem(self):
        c = self.controller
        if not (c.connected and c.kind == 'ads' and c.unified and c.target_is_local):
            return '连接本机统一 PLC 后可做板端实测'
        if self.runtime_switching() or self.closing:
            return '等待 PLC 模式切换'
        if time.monotonic() - c.status_received_at > 0.6:
            return '四站回读已过期'
        return isolated_station_problem(c.status)

    def toggle_isolation(self):
        try:
            c = self.controller
            if not (c.connected and c.kind == 'ads' and c.unified and c.target_is_local
                    and not self.runtime_switching() and not self.closing):
                raise RuntimeError('请等待本机统一 PLC 连接和模式回执')
            self.release_mark()
            if self.isolation_selected():
                c.request_runtime_mode('real')
                self.isolated_bench.clear_confirmation()
            else:
                issue = self.isolation_problem()
                if issue:
                    raise RuntimeError(issue)
                if not self.isolated_bench.confirmed.get():
                    raise RuntimeError('请勾选下方的物理隔离确认')
                c.request_runtime_mode('isolated', isolation_confirmed=True)
            self.notice.set('正在等待 PLC 确认模式和输出归零。')
        except RuntimeError as error:
            self.error(error)
        self.update_controls()

    def _work_view(self):
        page=self.pages['work']
        self.work_inputs=[tk.StringVar() for _ in range(4)]
        self.work_origin_text=tk.StringVar(value='等待 PLC 自动取原点')
        self.work_travel_text=tk.StringVar(value='等待 PLC 幅面和行程反馈')
        ttk.Label(page,textvariable=self.work_origin_text).pack(anchor='w')
        ttk.Label(page,textvariable=self.work_travel_text,wraplength=950).pack(anchor='w',pady=(3,5))
        form=ttk.Frame(page)
        form.pack(anchor='w')
        for index,(label,variable) in enumerate(zip(('X 下限 / mm','X 上限 / mm','Y 下限 / mm','Y 上限 / mm'),self.work_inputs)):
            self.field(form,label,variable,index//2,(index%2)*2)
        row=self.toolbar(page,40)
        self.button(row,'保存并应用幅面',44,40,self.set_work_area)
        limits=ttk.LabelFrame(page,text='附加轴限位 · TwinCAT 机床坐标',padding=10)
        limits.pack(fill='x',pady=8)
        self.axis_limit_inputs=[tk.StringVar() for _ in range(4)]
        for index,(label,variable) in enumerate(zip(('X 下限 / mm','X 上限 / mm','Y 下限 / mm','Y 上限 / mm'),self.axis_limit_inputs)):
            self.field(limits,label,variable,index//2,(index%2)*2)
        self.axis_limit_readout=tk.StringVar(value='等待 PLC 回读有效轴限位')
        ttk.Label(limits,textvariable=self.axis_limit_readout).grid(row=2,column=0,columnspan=4,sticky='w',pady=5)
        action=ttk.Frame(limits)
        action.grid(row=3,column=0,columnspan=4,sticky='w')
        self.button(action,'保存并应用轴限位',45,40,self.set_axis_limits)
        self.work_readout=tk.StringVar()
        ttk.Label(page,textvariable=self.work_readout,justify='left').pack(anchor='w',pady=(0,8))
        self.work_canvas=tk.Canvas(page,height=360,bg='white',highlightthickness=0)
        self.work_canvas.pack(fill='x')
        self.work_canvas.bind('<Configure>',lambda event:self.draw_work_view())

    def draw_work_view(self):
        canvas=self.work_canvas
        canvas.delete('all')
        s=self.status
        if not (self.controller.connected and s and time.monotonic()-self.controller.status_received_at<=1):
            self.work_origin_text.set('等待 PLC 反馈')
            self.work_readout.set('')
            return
        origin=s.work_origin
        if origin is None:
            if s.udiCapabilities & HAS_WORK_AREA:
                self.work_origin_text.set('等待上电位置反馈有效并停稳，PLC 将自动取原点')
            else:
                self.work_origin_text.set('当前 PLC 版本缺少自动原点接口，请更新 IFOV_4slave PLC')
            self.work_readout.set('')
            return
        if s.work_origin_y is None:
            self.work_origin_text.set(f'自动原点  X 机床坐标 {origin:.4f} mm')
        else:
            self.work_origin_text.set(f'上电工件原点对应的机床坐标  X {origin:+.4f} mm   Y {s.work_origin_y:+.4f} mm')
        if s.work_area is None:
            self.work_readout.set('设置包含原点的 X/Y 下限和上限，保存后才可预检及联动。')
            return
        xmin,xmax,ymin,ymax=s.work_area
        width,height=xmax-xmin,ymax-ymin
        w,h=canvas.winfo_width(),canvas.winfo_height()
        if w<120 or h<120:
            return
        scale=min((w-110)/width,(h-95)/height)
        left=(w-width*scale)/2
        right=w-left
        center=h/2+(ymin+ymax)*scale/2
        half=height*scale/2
        canvas.create_rectangle(left,h/2-half,right,h/2+half,fill='#F1F7FA',outline='#597E91',width=2)
        canvas.create_line(left,center,right,center,fill='#A4B7C4',dash=(4,4))
        canvas.create_text(left,h/2+half+18,text=f'X = {xmin:g} mm',anchor='w')
        canvas.create_text(right,h/2+half+18,text=f'X = {xmax:g} mm',anchor='e')
        canvas.create_text(left,h/2-half-14,text=f'Y {ymin:g} 至 {ymax:g} mm',anchor='w')
        summary=f'工件幅面 {width:g} × {height:g} mm'
        s=self.status
        if not (self.controller.connected and s and s.has(2) and
                time.monotonic()-self.controller.status_received_at<=1 and math.isfinite(s.lrAxisPos)):
            self.work_readout.set(summary+'    等待 X 飞行轴反馈')
            return
        head_x=s.lrAxisPos-origin
        summary+=f'    振镜基座工件 X {head_x:.3f} mm'
        if xmin<=head_x<=xmax:
            x=left+(head_x-xmin)*scale
            canvas.create_line(x,h/2-half,x,h/2+half,fill='#157A87',width=2)
        if s.galvo_code_running:
            self.work_readout.set(summary+f'\n原码指令 X {s.galvo_code_target_x} / Y 0 码')
            return
        summary+=f'\n振镜局部指令 X {s.lrGalvoX:.3f} / Y {s.lrGalvoY:.3f} mm'
        if s.has(7) and math.isfinite(s.lrGalvoX) and math.isfinite(s.lrGalvoY):
            spot_x,spot_y=head_x+s.lrGalvoX,s.lrGalvoY
            summary+=f'    预计光斑 X {spot_x:.3f} / Y {spot_y:.3f} mm'
            if xmin<=spot_x<=xmax and ymin<=spot_y<=ymax:
                x,y=left+(spot_x-xmin)*scale,center-spot_y*scale
                canvas.create_oval(x-6,y-6,x+6,y+6,fill='#B85222',outline='')
            else:
                summary+='（超出幅面）'
        else:
            summary+='    振镜输出关闭'
        self.work_readout.set(summary)

    def _diag(self):
        p=self.pages['diag']
        ttk.Label(p,textvariable=self.dc_state,style='Head.TLabel').pack(anchor='w')
        ttk.Label(p,textvariable=self.master_state).pack(anchor='w',pady=(3,8))
        ttk.Label(p,text='DC 报警来自主站 DevState 位 12。同步窗口和参考时钟设置可在 TwinCAT 主站 DC 页核对。').pack(anchor='w',pady=(0,8))
        self.bus_table=ttk.Treeview(p,columns=('state','wc','detail'),show='tree headings',height=4)
        for column,label,width,stretch in (
            ('#0','从站',220,False),('state','EtherCAT 状态',130,False),
            ('wc','WcState',115,False),('detail','设备回读',470,True),
        ):
            self.bus_table.heading(column,text=label)
            self.bus_table.column(column,width=width,stretch=stretch)
        for key,label in (('laser','独立激光从站'),('axis_y','Y 普通轴 · EC522'),
                          ('axis','X 飞行轴 · EC507'),('galvo','振镜从站')):
            self.bus_table.insert('','end',iid=key,text=label,values=('—','—','—'))
        self.bus_table.pack(fill='x',pady=(0,14))
        details=ttk.Frame(p);details.pack(fill='x',pady=(0,10))
        scrollbar=ttk.Scrollbar(details,orient='vertical');scrollbar.pack(side='right',fill='y')
        self.diag=ttk.Treeview(details,columns=('value',),show='tree headings',height=5,yscrollcommand=scrollbar.set)
        scrollbar.configure(command=self.diag.yview)
        self.diag.heading('#0',text='诊断项');self.diag.heading('value',text='当前值');self.diag.column('#0',width=340);self.diag.column('value',width=600)
        self.diag.pack(side='left',fill='x',expand=True)
        for key in ('uiCoordinatorState','uiCoordinatorFault','uiLaserState','uiLaserFault','udiNcError','udiLoadError','uiPreflightError','uiGalvoAck','uiGalvoFrames','uiLaserAck','uiLaserFrames','uiGateReject'):
            self.diag.insert('','end',iid=key,text=key,values=('—',))
        row=ttk.Frame(p);row.pack(fill='x');ttk.Label(row,text='命令与连接日志').pack(side='left');ttk.Button(row,text='导出日志',command=self.export_log).pack(side='right')
        self.log_box=tk.Text(p,height=6,wrap='word',font=('Consolas',10),bg='white',fg='#263A4B',relief='flat');self.log_box.pack(fill='both',expand=True,pady=6)
        self.log_box.configure(state='disabled')

    def display_message(self,text):
        text=str(text)
        return '[演示] '+text if self.controller.kind=='demo' and not text.startswith('[演示] ') else text

    def log(self,text):
        text=datetime.now().strftime('%H:%M:%S')+'  '+self.display_message(text);self.log_lines.append(text);self.log_lines=self.log_lines[-300:]
        self.log_box.configure(state='normal');self.log_box.delete('1.0','end');self.log_box.insert('end','\n'.join(self.log_lines));self.log_box.see('end');self.log_box.configure(state='disabled')

    def error(self,error):self.notice.set(self.display_message(error));self.log(str(error))

    def connection_active(self):
        worker=self.controller.thread
        return bool(self.controller.connected or (worker and worker.is_alive()))

    def production_connection_active(self):return self.connection_active()

    def runtime_switching(self):return self._mode_switching or self.controller.mode_switching or self._disconnecting

    def isolation_selected(self):return self._runtime_mode=='isolated'

    def real_mode_ready(self):
        return bool(self.controller.connected and self._runtime_mode=='real'
                    and self.controller.runtime_mode=='real' and not self.runtime_switching() and not self.closing)

    def _enter_real_after_connect(self, data):
        c=self.controller
        if (c.kind!='ads' or not c.connected or not c.unified or c.runtime_mode!='idle'
                or data.get('mode')!='idle' or not data.get('confirmed') or data.get('requested')
                or self.runtime_switching() or self.closing):
            return
        try:
            c.request_runtime_mode('real')
            self._mode_switching=True
            self.mode_status.set('正在申请真实控制，等待 PLC 确认')
            self.notice.set('真实 ADS 已连接，正在等待 PLC 确认真实控制。')
        except Exception as error:
            self._mode_switching=c.mode_switching
            self.error(error)
        self.update_controls()

    def apply_runtime_mode(self,data):
        actual=data.get('mode','idle');switching=bool(data.get('switching'))
        if actual not in ('idle','real','isolated'):actual='idle'
        self._mode_switching=switching
        if switching:
            self.mode_status.set('正在切换：等待停止、归零和 PLC 模式确认')
            self.banner.set(DEMO_BANNER if self.controller.kind=='demo' else '模式切换中 · 正在停止、归零并等待 PLC 确认；启动操作已禁用')
        else:
            self._runtime_mode=actual
            mode_label={'idle':'待机','real':'真实控制','isolated':'隔离测试'}[actual]
            identity='统一工程已识别' if self.controller.unified else ('离线演示' if self.controller.kind=='demo' else '生产工程')
            self.mode_status.set((DEMO_BANNER+' · 模拟器已连接' if self.controller.kind=='demo' else identity+' · PLC 当前模式：'+mode_label) if self.controller.connected else '当前模式：待机（尚未连接）')
            for panel in (self.idle_laser_panel,self.live_laser_panel):panel.pack_forget()
            panel=self.live_laser_panel if actual=='real' else self.idle_laser_panel
            panel.pack(fill='both',expand=True)
            if self.controller.kind=='demo':
                self.banner.set(DEMO_BANNER+' · 命令和回执均来自模拟器')
            elif actual=='isolated':
                self.banner.set('统一工程 · 板端隔离测试 · X/Y 保持禁能')
            elif self.controller.unified:
                self.banner.set('统一工程 · '+mode_label+' · 所有操作使用同一 ADS 连接')
            else:
                self.banner.set('生产工程 · 仅真实模式；在线模式切换需要统一工程')
            if self.controller.connected and not data.get('error'):
                self.notice.set(DEMO_BANNER+'；模拟器已就绪。' if self.controller.kind=='demo' else 'PLC 已确认'+mode_label+'；等待人工操作，不会自动启动。')
        if data.get('error'):self.error(data['error'])
        if self.status is not None:self.values['scan'].set(self.scan_text(self.status))
        self.update_controls()

    def connect(self):
        try:
            if self.connection_active():raise RuntimeError('当前连接仍在运行')
            self._disconnecting=False
            self.link_kind='demo' if self.mode.get().startswith('演示') else 'ads'
            self.controller.connect(self.link_kind,self.netid.get(),int(self.port.get()))
            self.connection.set('正在连接…');self.connect_button.configure(state='disabled')
        except Exception as error:self.error(error)
        self.update_controls()

    def disconnect(self):
        self._disconnecting=True
        self.release_mark();self.controller.disconnect();self.notice.set('正在停止并断开统一连接；等待工作线程结束。')
        self.update_controls()

    def command(self,cmd,mode,**values):
        try:
            if not self.real_mode_ready():raise RuntimeError('PLC 尚未确认真实模式，或正在切换；不能发送生产控制命令')
            if self.controller.kind=='ads' and mode in (10,11,40) and cmd in (10,13,14,15,42):
                problem=work_motion_problem(self.controller.status)
                if problem:raise RuntimeError(problem)
            self.controller.submit(cmd,mode,**values);self.notice.set(self.display_message('已提交：'+str(cmd)+'，等待'+('模拟器' if self.controller.kind=='demo' else ' PLC ')+'回执'))
            return True
        except Exception as error:self.error(error);return False

    def axis_command(self,command,mode=10):
        pos,vel,step=(self.y_pos,self.y_v,self.y_step) if mode==11 else (self.axis_pos,self.axis_v,self.axis_step)
        try:
            position,velocity,distance=float(pos.get()),float(vel.get()),float(step.get())
        except ValueError:
            self.error('位置、速度和步距必须是数字')
            return
        try:
            if self.controller.kind=='ads':
                target=command_target(self.controller.status,mode,command,position,distance)
                if command==13:position=target
            self.command(command,mode,lrPosition=position,lrVelocity=velocity,lrStep=distance)
        except (RuntimeError,ValueError) as error:
            self.error(error)

    def start_job(self):
        try:
            self.check_loaded_job(start=True)
            flags=(2 if self.laser_mode.get() else 0)|(4 if self.laser_permit.get() else 0)
            power=int(self.power.get())
        except ValueError:self.error('功率必须是 0..1000 的整数')
        except RuntimeError as error:self.error(error)
        else:self.command(42,40,uiFlags=flags,uiPower=power)

    def set_work_area(self):
        try:
            area=validate_area([field.get() for field in self.work_inputs])
            self.save_current_settings(area,[field.get() for field in self.axis_limit_inputs])
            if not self.controller.connected or not self.status or self.status.work_area is None:
                self.isolation_plan.use_work_area(area)
        except (OSError,ValueError) as error:
            self.error(error)
            return
        xmin,xmax,ymin,ymax=area
        self.command(44,40,lrPosition=xmin,lrVelocity=xmax,lrGalvoX=ymin,lrGalvoY=ymax)

    def save_current_settings(self,area,axis_limits):
        settings=validate_settings(self.mode.get(),self.netid.get(),self.port.get(),area,axis_limits)
        save_settings(self.startup_path,settings)

    def set_axis_limits(self):
        if self.status is None or not self.status.udiCapabilities & HAS_OPERATOR_AXIS_LIMITS:
            self.error('当前 PLC 版本不支持从控制台应用轴限位')
            return
        try:
            bounds=validate_axis_limits([field.get() for field in self.axis_limit_inputs])
            self.save_current_settings([field.get() for field in self.work_inputs],bounds)
        except (OSError,ValueError) as error:
            self.error(error)
            return
        xmin,xmax,ymin,ymax=bounds
        self.command(45,40,lrPosition=xmin,lrVelocity=xmax,lrGalvoX=ymin,lrGalvoY=ymax)

    def load_job(self):
        if self.command(40,40,sJobFile=self.jobfile.get().strip()):
            self.raw_job=None

    def check_loaded_job(self,start=False):
        c=self.controller
        s=c.status
        if s is None or s.work_origin is None or s.work_area is None:
            raise RuntimeError('请等待自动原点并保存加工幅面')
        if not c.request or self.raw_job!=(self.jobfile.get().strip(),c.request.udiSession):
            raise RuntimeError('请先装载当前路径的作业')
        if not self.owns(40) or not s.has(11) or s.udiLoadError:
            raise RuntimeError('请等待 PLC 成功装载作业')
        if start:
            try:
                matching=tuple(float(field.get()) for field in self.work_inputs)==s.work_area
            except ValueError:
                matching=False
            if not matching:
                raise RuntimeError('加工幅面已编辑，请保存并重新预检')
            if not s.has(12):
                raise RuntimeError('请等待 PLC 整轨预检通过')

    def preflight_job(self):
        try:self.check_loaded_job()
        except RuntimeError as error:self.error(error)
        else:self.command(41,40)

    def galvo_command(self):
        try:self.command(20,20,lrGalvoX=float(self.galvo_x.get()),lrGalvoY=float(self.galvo_y.get()))
        except ValueError:self.error('振镜 X/Y 必须是数字')

    def laser_prepare(self):
        try:self.command(31,30,uiPower=int(self.power.get()))
        except ValueError:self.error('功率必须是 0..1000 的整数')

    def press_mark(self,event=None):
        try:
            if not self.real_mode_ready():raise RuntimeError('请等待 PLC 确认真实模式；切换期间不能出光')
            self.controller.begin_laser_hold(int(self.power.get()))
        except (ValueError,RuntimeError) as error:
            message='测试功率须为 2..1000 的整数' if isinstance(error,ValueError) else str(error)
            self.laser_action.set(message);self.error(message)
        return 'break'

    def release_mark(self):self.controller.release_laser_hold()
    def _focus_check(self):
        try:focused=self.root.focus_displayof()
        except (KeyError,tk.TclError):
            # A ttk combobox popdown has no matching Python widget. If focus
            # cannot be resolved, release the hold request conservatively.
            focused=None
        if focused is None:self.release_mark()
    def stop_manual_laser(self):
        phase,_=self.controller.laser_hold_state()
        self.release_mark()
        if phase in ('idle','spent') and self.owns(30):
            self.command(32,30)

    def stop_all(self):
        self.release_mark()
        self.isolation_plan.stop()
        if not self.controller.connected:self.error('当前未连接，无法发送软件停止请求');return
        self.controller.stop_all();self.notice.set('已提交软件停止请求；等待 PLC 处理和状态回执。')

    def choose_job(self):
        path=filedialog.askopenfilename(title='选择目标运行时上的作业文件',filetypes=[('IFOV 作业','*.ifov')])
        if path:self.jobfile.set(path)

    def import_csv(self):
        if self.status and self.status.has(13):self.error('请先停止轨迹，再生成新作业');return
        source=filedialog.askopenfilename(title='选择轨迹规划软件输出的周期序列 CSV',filetypes=[('周期序列','*.csv')])
        if not source:return
        output=filedialog.asksaveasfilename(title='保存为运行时可读的英文路径',defaultextension='.ifov',filetypes=[('IFOV 作业','*.ifov')],initialfile='job_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.ifov')
        if not output:return
        try:output.encode('ascii')
        except UnicodeEncodeError:self.error('请使用英文目录保存 .ifov，CSV 原文件可以使用中文路径');return
        def work():
            try:
                from .job_format import prepare_file
                result=prepare_file(source,output)
                self.controller.events.put(('job_file',(output,result)))
            except Exception as error:self.controller.events.put(('error','CSV 转换失败：'+str(error)))
        threading.Thread(target=work,daemon=True).start();self.notice.set('正在转换 CSV；转换完成后仍需人工装载、预检和开始。')

    def plan_job(self):
        if self.status and self.status.has(13):
            self.error('请先停止轨迹，再生成新作业')
            return
        source = filedialog.askopenfilename(title='选择加工轨迹 SVG',filetypes=[('SVG 轨迹','*.svg')])
        if not source:
            return
        settings = filedialog.askopenfilename(title='选择工作台参数 JSON（取消则使用默认参数）',
            filetypes=[('轨迹规划参数','*.json')])
        width = None
        if not settings:
            width = simpledialog.askfloat('轨迹宽度','实际轨迹宽度（mm）',
                parent=self.root,initialvalue=112.0,minvalue=0.001)
            if width is None:
                return
        output = filedialog.asksaveasfilename(title='保存插补作业到 PLC 可读路径',
            defaultextension='.ifov',filetypes=[('IFOV 作业','*.ifov')],
            initialfile='planned_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.ifov')
        if not output:
            return
        try:
            set_path(Request.new(), output)
        except ValueError as error:
            self.error(error)
            return
        self.plan_button.state(['disabled'])
        self.notice.set('正在规划 SVG 并执行 MPC 轨迹分解。')

        def work():
            try:
                job = plan_svg(source, width, settings)
                data = job.pack()
                Job.unpack(data)
                with Path(output).open('xb') as stream:
                    stream.write(data)
                self.controller.events.put(('job_file',(output,dict(points=len(job.points),
                    laser_request_points=sum(point.laser for point in job.points)))))
            except Exception as error:
                self.controller.events.put(('error',f'轨迹分解失败：{error}'))
            finally:
                self.controller.events.put(('plan_finished',None))

        threading.Thread(target=work,daemon=True).start()

    def export_log(self):
        path=filedialog.asksaveasfilename(title='导出调试日志',defaultextension='.txt',filetypes=[('文本','*.txt')])
        if path:Path(path).write_text('\n'.join(self.log_lines),encoding='utf-8')

    def owns(self,mode):
        s=self.status;r=self.controller.request
        return bool(self.real_mode_ready() and s and r and s.has(1) and s.uiMode==mode and s.udiOwnerSession==r.udiSession and s.has(0))

    def update_controls(self):
        connected=self.controller.connected;s=self.status
        if not connected:
            self.axis_limit_readout.set('等待 PLC 回读有效轴限位')
        isolated=self.isolation_selected();switching=self.runtime_switching();active=self.connection_active()
        real=self.real_mode_ready()
        motion_problem=work_motion_problem(s) if self.controller.kind=='ads' else None
        if self.controller.kind=='demo':
            work_travel_text='工件坐标从上电原点计。实机行程以 PLC 生效的幅面和有效轴限位为准。'
        else:
            work_travel_text=motion_problem or '两轴有效行程取加工幅面与轴限位的交集。'
        self.work_travel_text.set(work_travel_text)
        self.connect_button.configure(text='连接',state='disabled' if active or self.closing else 'normal')
        self.stop_button.configure(text='停止全部（软件）',state='normal' if connected else 'disabled')
        phase,pressed=self.controller.laser_hold_state()
        self.laser_stop_button.configure(state='normal' if real and (self.owns(30) or pressed or phase not in ('idle','spent')) else 'disabled')
        y=s.axis_y if s else None
        y_moving=bool(y and y.has(2))
        available=bool(real and s and s.has(0) and (not s.has(1) or self.owns(30)) and not s.has(6) and not y_moving and not s.has(13))
        self.fire_button.configure(state='normal' if available else 'disabled',text='本次已结束 · 请松开' if pressed and phase in ('stopping','spent') else '鼠标按住模拟出光 · 不控制设备' if self.controller.kind=='demo' else '鼠标按住出光 · 松开关光')
        self.disconnect_button.configure(state='normal' if active and not self.closing and not self._disconnecting else 'disabled')
        self.kindbox.configure(state='disabled' if active else 'readonly')
        for b,mode,fire in self.buttons:
            enabled=real and self.owns(mode) and phase in ('idle','spent') and not pressed
            if b in self.motion_buttons and motion_problem:enabled=False
            if fire:enabled=enabled and s.has(9) and bool(s.udiCapabilities&8)
            if b in getattr(self,'independent_axis_buttons',{}):
                enabled=enabled and bool(s.udiCapabilities & HAS_INDEPENDENT_AXIS_POWER)
            if b is self.galvo_test_button:
                enabled=enabled and bool(s.udiCapabilities & HAS_GALVO_CODE_TEST) and s.has(3) and not s.has(7) and not s.galvo_code_running
            elif b in (self.galvo_target_button,self.galvo_enable_button) and s and s.galvo_code_running:
                enabled=False
            b.configure(state='normal' if enabled else 'disabled')
        for b in self.claim_buttons:
            enabled=real and s and s.has(0) and not s.has(1) and not s.has(6) and not y_moving and not s.has(13) and phase=='idle'
            if b is self.claim_y:enabled=enabled and y is not None
            b.configure(state='normal' if enabled else 'disabled')
        self.import_button.configure(state='disabled' if isolated or switching or (s and s.has(13)) else 'normal')
        issue = self.isolation_problem()
        self.isolation_check_text.set(issue or '四站 OP，X/Y 禁能')
        exit_ready = isolated and connected and not switching and not self.closing
        enter_ready = not isolated and issue is None and self.isolated_bench.confirmed.get()
        self.isolation_mode_button.configure(text='退出隔离并返回真实模式' if isolated else '进入板端隔离',
                                             state='normal' if (exit_ready or enter_ready) else 'disabled')
        self.isolated_bench.refresh()
        self.update_bus_diagnostics()
        work=self.pages['work']
        top=self.dashboard.canvasy(0)
        if work.winfo_y()<top+self.dashboard.winfo_height() and work.winfo_y()+work.winfo_height()>top:
            self.draw_work_view()

    def scan_text(self,s):
        if not self.controller.connected:
            return f'上次扫描计数 {s.udiScan}   未连接；当前状态未知'
        if self.controller.kind=='demo':
            return f'模拟扫描计数 {s.udiScan}   模拟 HMI 心跳 '+('正常' if s.has(0) else '未建立 / 已过期')
        prefix=f'PLC 扫描计数 {s.udiScan}   '
        if self.controller.unified:
            if self.runtime_switching():return prefix+'模式切换中；生产控制会话暂停'
            if self._runtime_mode=='idle':return prefix+'统一待机；生产控制会话未启动'
            if self._runtime_mode=='isolated':return prefix+'隔离测试模式；生产控制会话未启动'
        return prefix+'生产 HMI 心跳 '+('正常' if s.has(0) else '未建立 / 已过期')

    def update_status(self,s):
        if s.work_area and not any(field.get() for field in self.work_inputs):
            for field,value in zip(self.work_inputs,s.work_area):
                field.set(f'{value:g}')
        self.status=s;mine=bool(self.controller.request and s.udiOwnerSession==self.controller.request.udiSession)
        if s.work_area is not None:
            self.isolation_plan.use_work_area(s.work_area)
        if s.axis_limits is not None:
            xmin,xmax,ymin,ymax=s.axis_limits
            x_limits=f'{xmin:g} 至 {xmax:g} mm' if xmin<xmax else '待设置'
            y_limits=f'{ymin:g} 至 {ymax:g} mm' if ymin<ymax else '待设置'
            self.axis_limit_readout.set(f'PLC 有效限位   X {x_limits}   ·   Y {y_limits}')
        else:
            self.axis_limit_readout.set('等待 PLC 回读有效轴限位' if s.udiCapabilities & HAS_OPERATOR_AXIS_LIMITS else '当前 PLC 版本需更新')
        self.owner.set('控制权：'+MODES.get(s.uiMode,str(s.uiMode))+('（本会话）' if mine and s.has(1) else ('（其他会话）' if s.has(1) else '')))
        self.values['axis'].set(f'位置 {s.lrAxisPos:.4f} mm   '+('NC 已使能' if s.has(5) else 'NC 未使能')+f'   EtherCAT {al_state(s.uiAxisEcState)}')
        y=s.axis_y
        diag=s.ethercat
        x_word,y_word=s.drive_words or (None,None)
        x_drive=drive_enable_label(x_word,s.uiAxisEcState,diag.x_wc_invalid if diag else None)
        y_drive=drive_enable_label(y_word,y.uiEcState,diag.y_wc_invalid if diag else None) if y else ''
        work_y=f'工件 Y {y.lrPosition-s.work_origin_y:+.4f} mm    ' if y and s.work_origin_y is not None else ''
        self.values['axis_y'].set(
            f'{work_y}机床 {y.lrPosition:.4f} mm    速度 {y.lrVelocity:.3f} mm/s    '
            f'EtherCAT {y.uiEcState}    NC 诊断 {y.udiNcError}    '
            +('NC 已使能' if y.has(1) else 'NC 未使能')+'    '+y_drive
            if y else '当前 PLC 未报告 Y 普通轴状态')
        galvo_target=(f'原码指令 X {s.galvo_code_target_x} / Y 0 码' if s.galvo_code_running
                      else f'指令 X {s.lrGalvoX:.3f} / Y {s.lrGalvoY:.3f} mm')
        self.values['galvo'].set(galvo_target+'   '+('输出已启用' if s.has(7) else '输出已禁用'))
        self.values['laser'].set('请求 '+('ON' if s.has(10) else 'OFF')+f'   固件状态 0x{s.uiLaserStatus:04X}   '+('MO 就绪' if s.has(9) else 'MO 未就绪'))
        work_x=f'工件 X {s.lrAxisPos-s.work_origin:+.4f} mm    ' if s.work_origin is not None else ''
        self.values['axis_detail'].set(f'{work_x}机床 {s.lrAxisPos:.4f} mm    实际速度 {s.lrAxisVel:.3f} mm/s    '
            f'{al_state(s.uiAxisEcState)}    NC 0x{s.udiNcError:X}\n{x_drive}')
        galvo_test=''
        if not s.udiCapabilities & HAS_GALVO_CODE_TEST:
            galvo_test='当前 PLC 未提供原码测试'
        elif s.galvo_code_running:
            galvo_test=f'原码测试运行中 · 当前指令第 {s.galvo_code_step}/100 步'
        elif s.has(18):
            galvo_test=f'上轮原码测试已中止 · 中止时指令步号 {s.galvo_code_step}/100'
        elif s.has(17):
            galvo_test='上轮原码测试已完成 · 100 步，已回中并禁用'
        self.values['galvo_detail'].set(f'ACK {s.uiGalvoAck}     帧计数 {s.uiGalvoFrames}     {galvo_target}'+('\n'+galvo_test if galvo_test else ''))
        laser_ec='OP' if s.uiLaserEcState==8 else f'状态 {s.uiLaserEcState}'
        self.values['laser_detail'].set(f'EtherCAT {laser_ec}    固件 0x{s.uiLaserStatus:04X}    ACK {s.uiLaserAck}    帧 {s.uiLaserFrames}    测试功率 {s.uiPower} ‰')
        self.values['scan'].set(self.scan_text(s))
        caps=s.udiCapabilities
        checks = [f'X 飞行轴 {al_state(s.uiAxisEcState)}', f'振镜 {al_state(s.uiGalvoEcState)}']
        if caps & HAS_NUMERIC_CONFIG_STATUS:
            if not caps & 1:
                checks.append('X 轴运动参数缺失或无效')
            if y and diag and y.uiEcState == 8 and not diag.y_wc_invalid and not diag.dev_state and not y.has(0):
                checks.append('Y 轴运动参数缺失或无效')
            if not caps & 2:
                checks.append('振镜换算参数缺失或无效')
            if s.uiGalvoEcState == 8 and not s.has(3):
                checks.append('振镜周期回执未就绪')
        elif self.controller.kind != 'demo':
            checks.append('当前 PLC 版本需更新')
        checks.extend((f'激光 {al_state(s.uiLaserEcState)}', '激光失联关断与时序 '+('已验证' if caps&8 else '未验证')))
        self.values['gates'].set('  ·  '.join(checks))
        self.values['job'].set(f'作业 {s.udiPointCount} 点 / 计划出光 {s.udiLaserPointCount} 点    '+('预检通过' if s.has(12) else '尚未预检'))
        progress=100*(s.udiPointIndex+1)/s.udiPointCount if s.udiPointCount and (s.has(13) or s.has(14)) else 0
        preflight = '    整轨预检：轴或振镜设备参数无效' if s.uiPreflightError == 2 else ''
        self.progress['value']=progress;self.values['progress'].set(f'索引 {s.udiPointIndex} / {max(0,s.udiPointCount-1)}    协调状态 {s.uiCoordinatorState}    故障 {s.uiCoordinatorFault}{preflight}')
        for key in self.diag.get_children():self.diag.set(key,'value',str(getattr(s,key)))
        self.draw_plots(s);self.update_controls()

    def update_bus_diagnostics(self):
        diag=None
        if not self.controller.connected or self.status is None:
            dc_text,master_text='DC · 未连接','EtherCAT 主站 · 未取得状态'
            rows={}
        elif time.monotonic()-self.controller.status_received_at>1:
            dc_text,master_text='DC · 读数已过期','EtherCAT 主站 · 等待新反馈'
            rows={}
        else:
            s=self.status
            y,diag=s.axis_y,s.ethercat
            rows={
                'axis':(s.uiAxisEcState, f'{s.lrAxisPos:.4f} mm  ·  {s.lrAxisVel:.3f} mm/s  ·  NC 0x{s.udiNcError:X}'),
                'galvo':(s.uiGalvoEcState, f'状态 0x{s.uiGalvoStatus:04X}  ·  ACK {s.uiGalvoAck}  ·  帧 {s.uiGalvoFrames}'),
                'laser':(s.uiLaserEcState, f'状态 0x{s.uiLaserStatus:04X}  ·  ACK {s.uiLaserAck}  ·  帧 {s.uiLaserFrames}'),
            }
            if y:
                rows['axis_y']=(y.uiEcState, f'{y.lrPosition:.4f} mm  ·  {y.lrVelocity:.3f} mm/s  ·  NC 0x{y.udiNcError:X}')
            if self.controller.kind=='demo':
                dc_text,master_text='DC · 演示数据','EtherCAT 主站 · 模拟器'
            elif diag is None:
                dc_text,master_text='DC · PLC 未提供诊断','EtherCAT 主站 · 等待 IFOV_4slave 诊断帧'
            else:
                dc_text='DC · 主站报告超出同步窗口' if diag.dc_alarm else 'DC · 未报告同步报警'
                phase='已确认' if diag.task_phasing_verified else '待确认'
                master_text=f'主站 DevState 0x{diag.dev_state:04X}    ·    带光联动任务相位 {phase}'
                if not diag.dc_alarm:
                    master_text+='    ·    同步窗口监测以 XAE 配置为准'
        self.dc_state.set(dc_text)
        self.master_state.set(master_text)
        for key,wc_field in (
            ('laser','laser_wc_invalid'),('axis_y','y_wc_invalid'),
            ('axis','x_wc_invalid'),('galvo','galvo_wc_invalid'),
        ):
            if key in rows:
                state,detail=rows[key]
                invalid=getattr(diag,wc_field,None)
                wc='未知' if invalid is None else '无效' if invalid else '有效'
                values=(al_state(state),wc,detail)
            else:
                values=('—','—','—')
                if not rows:self.values[key].set('等待设备反馈')
            self.station_state[key].set(f'EtherCAT {values[0]}    ·    WcState {values[1]}')
            if tuple(self.bus_table.item(key,'values'))!=values:
                self.bus_table.item(key,values=values)

    def draw_plots(self,s):
        c=self.axis_bar;c.delete('all');w=max(c.winfo_width(),500)
        c.create_line(35,48,w-35,48,fill='#8097A6',width=3)
        span=s.lrAxisMax-s.lrAxisMin
        if span>0:
            x=35+(w-70)*max(0,min(1,(s.lrAxisPos-s.lrAxisMin)/span))
            c.create_oval(x-8,40,x+8,56,fill='#157A87',outline='')
        c.create_text(35,80,text=f'{s.lrAxisMin:g} mm',anchor='w',font=('Microsoft YaHei UI',10))
        c.create_text(w-35,80,text=f'{s.lrAxisMax:g} mm',anchor='e',font=('Microsoft YaHei UI',10))
        c=self.galvo_canvas;c.delete('all');w=max(c.winfo_width(),350);h=max(c.winfo_height(),250);cx=w/2;cy=h/2
        c.create_line(30,cy,w-30,cy,fill='#B9C8D1');c.create_line(cx,25,cx,h-30,fill='#B9C8D1')
        extent=min(w,h)/2-45
        if s.galvo_code_running:
            x=cx+s.galvo_code_target_x/50*extent;y=cy;label='原码指令范围 ±50 码'
        else:
            x=cx+max(-25,min(25,s.lrGalvoX))/25*extent;y=cy-max(-25,min(25,s.lrGalvoY))/25*extent;label='指令显示范围 ±25 mm'
        c.create_oval(x-6,y-6,x+6,y+6,fill='#157A87',outline='');c.create_text(12,12,text=label,anchor='nw',font=('Microsoft YaHei UI',10))

    def pump(self):
        latest_status=None
        deadline=time.monotonic()+.008
        destroyed=False
        try:
            for _ in range(128):
                if time.monotonic()>=deadline:break
                try:kind,data=self.controller.events.get_nowait()
                except queue.Empty:break
                if kind=='connected':
                    latest_status=None
                    self.status=None
                    self.raw_job=None
                    self.laser_checks.set('离线演示：模拟条件不代表真实硬件验收。' if data=='demo' else laser_check_summary(None))
                    self.connection.set('演示已连接' if data=='demo' else ('统一 ADS 已连接' if self.controller.unified else 'ADS 已连接（仅真实模式）'));self.log(self.connection.get())
                    self.apply_runtime_mode(dict(mode=self.controller.runtime_mode,switching=self.controller.mode_switching))
                elif kind=='runtime_mode':
                    latest_status=None
                    self.apply_runtime_mode(data)
                    self._enter_real_after_connect(data)
                elif kind=='status':
                    # Retain the newest state for decisions; render only once.
                    self.status=data;latest_status=data
                elif kind=='laser_checks':
                    self.laser_checks.set(laser_check_summary(data['values'])+('\n诊断读取失败：'+data['error'] if data['error'] else ''))
                elif kind=='laser_hold':self.laser_action.set(self.display_message(data));self.notice.set(self.display_message(data));self.log(data)
                elif kind=='ack':
                    if data['command']==40:
                        self.raw_job=data.get('job') if data['result']==0 else None
                    self.notice.set(self.display_message(data['message']));self.log(f"命令 {data['command']} 回执 {data['result']}：{data['message']}")
                elif kind=='error':self.error(data)
                elif kind=='disconnected':
                    latest_status=None
                    self._disconnecting=False
                    self.laser_action.set('连接已断开，本次按压已取消；重连后需重新按下。')
                    self.laser_checks.set('连接已断开，准备条件未知；重连后重新读取。')
                    self.apply_runtime_mode(dict(mode='idle',switching=False))
                    self.connection.set('未连接');self.release_mark();self.log('统一连接已断开，待执行命令已丢弃')
                elif kind=='job_file':
                    path,info=data
                    self.jobfile.set(path)
                    self.laser_permit.set(False)
                    self.notice.set(f"已生成 {info['points']} 点作业，其中 {info['laser_request_points']} 点带出光标志。请装载并整轨预检。")
                    self.log(self.notice.get())
                elif kind=='plan_finished':
                    self.plan_button.state(['!disabled'])
            self.isolated_bench.pump(refresh=False)
            if latest_status is not None:self.update_status(latest_status)
            else:self.update_controls()
            if self.closing and not self.connection_active():
                destroyed=True
                self.root.destroy()
        finally:
            # Always yield to Tk input, including when an event handler fails.
            if not destroyed:self.root.after(80,self.pump)

    def close(self):
        if self.closing:return
        self.closing=True
        self.isolation_plan.stop()
        self.release_mark();self.controller.disconnect()
        if not self.connection_active():self.root.destroy()
        else:
            self.notice.set('正在请求停止并断开连接…');self.update_controls()
