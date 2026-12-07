"""Windows desktop controls. The GUI never writes raw PDOs or runs a 1 ms loop."""
from datetime import datetime
from pathlib import Path
import os,queue,threading,time,tkinter as tk
from tkinter import ttk,filedialog
from .controller import Controller
from .protocol import MODES,RESULTS
from .laser_diagnostics import summary as laser_check_summary


class ConsoleApp:
    def __init__(self,root):
        self.root=root;self.controller=Controller();self.status=None;self.link_kind='demo';self.closing=False
        self.buttons=[];self.claim_buttons=[];self.log_lines=[]
        root.title('IFOV 设备控制台 1.0.3 · 按住出光版');root.geometry('1180x820');root.minsize(1040,740)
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
        self.banner=tk.StringVar(value='离线演示 · 数据来自设备模型，不代表真实硬件状态')
        self.connection=tk.StringVar(value='未连接');self.owner=tk.StringVar(value='控制权：未取得');self.notice=tk.StringVar(value='选择连接方式后点击连接。演示模式不会打开 ADS。')
        self.axis_pos=tk.StringVar(value='0');self.axis_v=tk.StringVar(value='1');self.axis_step=tk.StringVar(value='0.1')
        self.galvo_x=tk.StringVar(value='0');self.galvo_y=tk.StringVar(value='0');self.power=tk.StringVar(value='0')
        self.jobfile=tk.StringVar(value='E:\\IFOV\\agent\\jobs\\console_sample.ifov')
        self.laser_mode=tk.BooleanVar(value=False);self.laser_permit=tk.BooleanVar(value=False)
        self.laser_checks=tk.StringVar(value=laser_check_summary(None))
        self.laser_action=tk.StringVar(value='设置功率后按住按钮；准备完成才请求出光，松开取消。')
        self.values={key:tk.StringVar(value='—') for key in ('axis','galvo','laser','axis_detail','galvo_detail','laser_detail','job','progress','scan','gates')}
        self._build()
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.bind_all('<ButtonRelease-1>',lambda e:self.release_mark(),add='+')
        root.bind('<FocusOut>',lambda e:root.after_idle(self._focus_check),add='+')
        self.tabs.bind('<<NotebookTabChanged>>',lambda e:self.release_mark(),add='+')
        root.after(80,self.pump)

    def _build(self):
        outer=ttk.Frame(self.root,padding=18);outer.pack(fill='both',expand=True)
        top=ttk.Frame(outer);top.pack(fill='x')
        ttk.Label(top,text='IFOV 设备控制台',style='Title.TLabel').pack(side='left')
        self.stop_button=ttk.Button(top,text='停止全部（软件）',style='Stop.TButton',command=self.stop_all)
        self.stop_button.pack(side='right')
        tk.Label(outer,textvariable=self.banner,anchor='w',bg='#FFF0CF',fg='#714C13',font=('Microsoft YaHei UI',10),padx=12,pady=8).pack(fill='x',pady=(10,12))
        conn=ttk.Frame(outer);conn.pack(fill='x')
        self.kindbox=ttk.Combobox(conn,textvariable=self.mode,values=['演示（无硬件连接）','真实 ADS'],state='readonly',width=23);self.kindbox.pack(side='left',padx=(0,8))
        ttk.Label(conn,text='AMS Net ID').pack(side='left');ttk.Entry(conn,textvariable=self.netid,width=22).pack(side='left',padx=6)
        ttk.Label(conn,text='端口').pack(side='left');ttk.Entry(conn,textvariable=self.port,width=6).pack(side='left',padx=6)
        self.connect_button=ttk.Button(conn,text='连接',command=self.connect);self.connect_button.pack(side='left',padx=4)
        self.disconnect_button=ttk.Button(conn,text='断开',command=self.disconnect);self.disconnect_button.pack(side='left',padx=4)
        ttk.Label(conn,textvariable=self.connection).pack(side='right')
        line=ttk.Frame(outer);line.pack(fill='x',pady=(10,8))
        ttk.Label(line,textvariable=self.owner).pack(side='left');ttk.Label(line,text='单站调试与轨迹播放互斥；切换前先停止并释放控制权').pack(side='right')
        self.tabs=ttk.Notebook(outer);self.tabs.pack(fill='both',expand=True)
        self.pages={};self.tab_containers={}
        for key,title in [('home','总览'),('axis','长轴 Axis_X'),('galvo','振镜'),('laser','激光'),('job','轨迹作业'),('diag','诊断')]:
            container=ttk.Frame(self.tabs)
            scroll=ttk.Scrollbar(container,orient='vertical');scroll.pack(side='right',fill='y')
            canvas=tk.Canvas(container,height=385,bg='#F2F5F8',highlightthickness=0,yscrollcommand=scroll.set)
            canvas.pack(side='left',fill='both',expand=True);scroll.configure(command=canvas.yview)
            page=ttk.Frame(canvas,padding=16);item=canvas.create_window((0,0),window=page,anchor='nw')
            page.bind('<Configure>',lambda event,c=canvas:c.configure(scrollregion=c.bbox('all')))
            canvas.bind('<Configure>',lambda event,c=canvas,i=item:c.itemconfigure(i,width=event.width))
            self.tabs.add(container,text=title);self.pages[key]=page;self.tab_containers[key]=container
        self._home();self._axis();self._galvo();self._laser();self._job();self._diag()
        tk.Label(outer,textvariable=self.notice,anchor='w',justify='left',wraplength=1080,bg='#E7EEF5',fg='#203344',padx=10,pady=8).pack(fill='x',pady=(10,0))
        ttk.Label(outer,text='前端约 100 ms 刷新；1 ms 控制周期在 PLC 内执行。软件停止不替代独立硬件关断。',font=('Microsoft YaHei UI',9)).pack(anchor='w',pady=(7,0))
        self.update_controls()

    def _home(self):
        p=self.pages['home'];ttk.Label(p,text='连接后查看各设备状态，再进入相应调试页面',style='Head.TLabel').pack(anchor='w',pady=(0,14))
        for key,title,tab in [('axis','长轴 Axis_X','axis'),('galvo','振镜从站','galvo'),('laser','激光从站','laser')]:
            row=ttk.LabelFrame(p,text=title,padding=14);row.pack(fill='x',pady=7)
            ttk.Label(row,textvariable=self.values[key],font=('Microsoft YaHei UI',12,'bold')).pack(side='left')
            ttk.Button(row,text='打开调试',command=lambda t=tab:self.select_page(t)).pack(side='right')
        ttk.Label(p,textvariable=self.values['scan']).pack(anchor='w',pady=(20,8))
        ttk.Label(p,textvariable=self.values['gates'],wraplength=1000,justify='left').pack(anchor='w')
        ttk.Label(p,text='第二根轴未纳入本版。设备“就绪”取决于 PLC 工程接入标志、OP 状态和相应回执。',wraplength=1000).pack(anchor='w',pady=12)

    def toolbar(self,p,mode):
        row=ttk.Frame(p);row.pack(fill='x',pady=(0,14))
        b=ttk.Button(row,text='取得本页控制权',command=lambda:self.command(1,mode));b.pack(side='left');self.claim_buttons.append(b)
        b=ttk.Button(row,text='停止并释放控制权',command=lambda:self.command(2,mode));b.pack(side='left',padx=8);self.buttons.append((b,mode,False))
        return row

    def select_page(self,key):self.tabs.select(self.tab_containers[key])

    @staticmethod
    def field(parent,label,variable,row,column=0):
        ttk.Label(parent,text=label).grid(row=row,column=column,sticky='w',padx=(0,10),pady=7)
        entry=ttk.Entry(parent,textvariable=variable,width=18);entry.grid(row=row,column=column+1,sticky='w',pady=7)
        return entry

    def button(self,p,label,command,mode,callback=None,fire=False):
        b=ttk.Button(p,text=label,command=callback or (lambda:self.command(command,mode)))
        b.pack(side='left',padx=(0,8),pady=5);self.buttons.append((b,mode,fire));return b

    def _axis(self):
        p=self.pages['axis'];self.toolbar(p,10)
        ttk.Label(p,textvariable=self.values['axis_detail'],style='Head.TLabel').pack(anchor='w',pady=(0,12))
        form=ttk.Frame(p);form.pack(anchor='w')
        self.field(form,'绝对目标位置 / mm',self.axis_pos,0);self.field(form,'定位速度 / mm/s',self.axis_v,1);self.field(form,'步距 / mm',self.axis_step,2)
        row=ttk.Frame(p);row.pack(fill='x',pady=10)
        self.enable_axis=self.button(row,'使能',10,10);self.button(row,'停止并禁用',11,10);self.button(row,'轴错误复位',12,10)
        row=ttk.Frame(p);row.pack(fill='x')
        self.move_axis=self.button(row,'执行绝对定位',13,10,lambda:self.axis_command(13));self.button(row,'步进 +',14,10,lambda:self.axis_command(14));self.button(row,'步进 −',15,10,lambda:self.axis_command(15))
        ttk.Label(p,text='行程、最大速度和动态参数由 PLC 的实测标定约束。每次步进为一条定位命令，运动未完成时不叠加新命令。',wraplength=970).pack(anchor='w',pady=16)
        self.axis_bar=tk.Canvas(p,height=100,bg='white',highlightthickness=0);self.axis_bar.pack(fill='x',pady=8)

    def _galvo(self):
        p=self.pages['galvo'];self.toolbar(p,20)
        ttk.Label(p,textvariable=self.values['galvo_detail'],style='Head.TLabel').pack(anchor='w',pady=(0,12))
        body=ttk.Frame(p);body.pack(fill='both',expand=True)
        left=ttk.Frame(body);left.pack(side='left',anchor='n',padx=(0,24))
        form=ttk.Frame(left);form.pack(anchor='w');self.field(form,'局部 X / mm',self.galvo_x,0);self.field(form,'局部 Y / mm',self.galvo_y,1)
        row=ttk.Frame(left);row.pack(anchor='w',pady=10)
        self.button(row,'写入目标',20,20,self.galvo_command)
        row=ttk.Frame(left);row.pack(anchor='w');self.button(row,'启用输出',21,20);self.button(row,'禁用输出',22,20)
        ttk.Label(left,text='先写入目标，再启用输出。\nX/Y 按工程标定换算为码值，越界拒绝。\n右图表示指令位置，非实测光斑反馈。',wraplength=440,justify='left').pack(anchor='w',pady=16)
        self.galvo_canvas=tk.Canvas(body,width=380,height=320,bg='white',highlightthickness=0);self.galvo_canvas.pack(side='left',fill='both',expand=True)

    def _laser(self):
        p=self.pages['laser']
        ttk.Label(p,textvariable=self.values['laser_detail'],style='Head.TLabel').pack(anchor='w',pady=(0,16))
        form=ttk.Frame(p);form.pack(anchor='w');self.field(form,'测试功率给定 / ‰',self.power,0)
        ttk.Label(form,text='单次时长上限：100 ms（PLC 执行）').grid(row=1,column=0,columnspan=2,sticky='w',pady=7)
        ttk.Label(p,text='功率范围 2..1000 ‰，按下时锁存；这是并行功率给定，不是实测光功率。',wraplength=980).pack(anchor='w',pady=8)
        row=ttk.Frame(p);row.pack(fill='x',pady=12)
        self.fire_button=ttk.Button(row,text='鼠标按住出光 · 松开关光',command=lambda:None)
        self.fire_button.pack(side='left',padx=(0,12))
        self.laser_stop_button=ttk.Button(row,text='关光 / 取消准备',style='Stop.TButton',command=self.stop_all)
        self.laser_stop_button.pack(side='left')
        self.fire_button.bind('<ButtonPress-1>',self.press_mark);self.fire_button.bind('<ButtonRelease-1>',lambda e:self.release_mark())
        self.fire_button.bind('<Leave>',lambda e:self.release_mark())
        ttk.Label(p,textvariable=self.laser_action,wraplength=980,justify='left').pack(anchor='w',pady=8)
        ttk.Label(p,text='自动取得激光控制权 → 确认关光 → 准备 MO → 单次出光。\n松开、移出按钮、切页或窗口失焦均取消；到时停止，必须松开再按。\n准备被 PLC 拒绝时不会出光，也不会自动重试。EMITTING 是固件反馈，非实测光功率。',wraplength=1000,justify='left').pack(anchor='w',pady=10)
        details=ttk.Frame(p)
        def toggle_details():
            if details.winfo_manager():details.pack_forget();toggle.configure(text='展开准备条件 / 手动诊断')
            else:details.pack(fill='x',pady=8);toggle.configure(text='收起准备条件 / 手动诊断')
        toggle=ttk.Button(p,text='展开准备条件 / 手动诊断',command=toggle_details);toggle.pack(anchor='w',pady=4)
        self.toolbar(details,30)
        ttk.Label(details,textvariable=self.laser_checks,wraplength=980,justify='left').pack(anchor='w')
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
        row=ttk.Frame(p);row.pack(fill='x',pady=12)
        self.button(row,'装载',40,40,lambda:self.command(40,40,sJobFile=self.jobfile.get()));self.button(row,'整轨预检',41,40)
        self.button(row,'复位',43,40);self.button(row,'长轴使能',10,40)
        options=ttk.Frame(p);options.pack(fill='x',pady=8)
        ttk.Checkbutton(options,text='加工模式包含激光',variable=self.laser_mode).pack(side='left',padx=(0,16))
        ttk.Checkbutton(options,text='操作者允许激光请求',variable=self.laser_permit).pack(side='left')
        ttk.Label(options,text='功率 / ‰').pack(side='left',padx=(16,6));ttk.Entry(options,textvariable=self.power,width=8).pack(side='left')
        row=ttk.Frame(p);row.pack(fill='x',pady=8)
        self.button(row,'人工开始轨迹',42,40,self.start_job);self.button(row,'停止并禁用长轴',11,40)
        self.progress=ttk.Progressbar(p,maximum=100);self.progress.pack(fill='x',pady=12)
        ttk.Label(p,textvariable=self.values['progress']).pack(anchor='w')
        ttk.Label(p,text='导入 CSV 只生成文件，不启动设备。远程 ADS 目标需要先把文件复制到目标机；本版不提供远程文件上传。\n关闭两个激光选项即可先做运动模式联动。',wraplength=1000,justify='left').pack(anchor='w',pady=14)

    def _diag(self):
        p=self.pages['diag'];self.diag=ttk.Treeview(p,columns=('value',),show='tree headings',height=9)
        self.diag.heading('#0',text='诊断项');self.diag.heading('value',text='当前值');self.diag.column('#0',width=340);self.diag.column('value',width=600)
        self.diag.pack(fill='x',pady=(0,10))
        for key in ('uiCoordinatorState','uiCoordinatorFault','uiLaserState','uiLaserFault','udiNcError','udiLoadError','uiPreflightError','uiGalvoAck','uiGalvoFrames','uiLaserAck','uiLaserFrames','uiGateReject'):
            self.diag.insert('','end',iid=key,text=key,values=('—',))
        row=ttk.Frame(p);row.pack(fill='x');ttk.Label(row,text='命令与连接日志').pack(side='left');ttk.Button(row,text='导出日志',command=self.export_log).pack(side='right')
        self.log_box=tk.Text(p,height=6,wrap='word',font=('Consolas',10),bg='white',fg='#263A4B',relief='flat');self.log_box.pack(fill='both',expand=True,pady=6)
        self.log_box.configure(state='disabled')

    def log(self,text):
        text=datetime.now().strftime('%H:%M:%S')+'  '+str(text);self.log_lines.append(text);self.log_lines=self.log_lines[-300:]
        self.log_box.configure(state='normal');self.log_box.delete('1.0','end');self.log_box.insert('end','\n'.join(self.log_lines));self.log_box.see('end');self.log_box.configure(state='disabled')

    def error(self,error):self.notice.set(str(error));self.log(str(error))

    def connect(self):
        try:
            self.link_kind='demo' if self.mode.get().startswith('演示') else 'ads'
            self.controller.connect(self.link_kind,self.netid.get(),int(self.port.get()))
            self.connection.set('正在连接…');self.connect_button.configure(state='disabled')
        except Exception as error:self.error(error)

    def disconnect(self):self.release_mark();self.controller.disconnect();self.notice.set('正在断开；本会话持有控制权时先请求停止。')

    def command(self,cmd,mode,**values):
        try:
            self.controller.submit(cmd,mode,**values);self.notice.set('已提交：'+str(cmd)+'，等待 PLC 回执')
        except Exception as error:self.error(error)

    def axis_command(self,command):
        try:self.command(command,10,lrPosition=float(self.axis_pos.get()),lrVelocity=float(self.axis_v.get()),lrStep=float(self.axis_step.get()))
        except ValueError:self.error('位置、速度和步距必须是数字')

    def start_job(self):
        try:
            flags=(2 if self.laser_mode.get() else 0)|(4 if self.laser_permit.get() else 0)
            self.command(42,40,uiFlags=flags,uiPower=int(self.power.get()))
        except ValueError:self.error('功率必须是 0..1000 的整数')

    def galvo_command(self):
        try:self.command(20,20,lrGalvoX=float(self.galvo_x.get()),lrGalvoY=float(self.galvo_y.get()))
        except ValueError:self.error('振镜 X/Y 必须是数字')

    def laser_prepare(self):
        try:self.command(31,30,uiPower=int(self.power.get()))
        except ValueError:self.error('功率必须是 0..1000 的整数')

    def press_mark(self,event=None):
        try:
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
    def stop_all(self):
        self.release_mark()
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

    def export_log(self):
        path=filedialog.asksaveasfilename(title='导出调试日志',defaultextension='.txt',filetypes=[('文本','*.txt')])
        if path:Path(path).write_text('\n'.join(self.log_lines),encoding='utf-8')

    def owns(self,mode):
        s=self.status;r=self.controller.request
        return bool(self.controller.connected and s and r and s.has(1) and s.uiMode==mode and s.udiOwnerSession==r.udiSession and s.has(0))

    def update_controls(self):
        connected=self.controller.connected;s=self.status
        self.stop_button.configure(state='normal' if connected else 'disabled')
        self.laser_stop_button.configure(state='normal' if connected else 'disabled')
        phase,pressed=self.controller.laser_hold_state()
        available=bool(connected and s and s.has(0) and (not s.has(1) or self.owns(30)) and not s.has(6) and not s.has(13))
        self.fire_button.configure(state='normal' if available else 'disabled',text='本次已结束 · 请松开' if pressed and phase in ('stopping','spent') else '鼠标按住出光 · 松开关光')
        self.disconnect_button.configure(state='normal' if connected else 'disabled')
        self.kindbox.configure(state='disabled' if connected else 'readonly')
        for b,mode,fire in self.buttons:
            enabled=self.owns(mode) and phase in ('idle','spent') and not pressed
            if fire:enabled=enabled and s.has(9) and bool(s.udiCapabilities&8)
            b.configure(state='normal' if enabled else 'disabled')
        for b in self.claim_buttons:
            b.configure(state='normal' if connected and s and s.has(0) and not s.has(1) and not s.has(6) and not s.has(13) and phase=='idle' else 'disabled')
        self.import_button.configure(state='disabled' if s and s.has(13) else 'normal')

    def update_status(self,s):
        self.status=s;mine=bool(self.controller.request and s.udiOwnerSession==self.controller.request.udiSession)
        self.owner.set('控制权：'+MODES.get(s.uiMode,str(s.uiMode))+('（本会话）' if mine and s.has(1) else ('（其他会话）' if s.has(1) else '')))
        self.values['axis'].set(f'位置 {s.lrAxisPos:.4f} mm   '+('已使能' if s.has(5) else '未使能')+'   '+('OP / 工程已确认' if s.has(2) else '未就绪或未标定'))
        self.values['galvo'].set(f'指令 X {s.lrGalvoX:.3f} / Y {s.lrGalvoY:.3f} mm   '+('输出已启用' if s.has(7) else '输出已禁用'))
        self.values['laser'].set('请求 '+('ON' if s.has(10) else 'OFF')+f'   固件状态 0x{s.uiLaserStatus:04X}   '+('MO 就绪' if s.has(9) else 'MO 未就绪'))
        self.values['axis_detail'].set(f'实际位置 {s.lrAxisPos:.4f} mm     实际速度 {s.lrAxisVel:.3f} mm/s')
        self.values['galvo_detail'].set(f'ACK {s.uiGalvoAck}     帧计数 {s.uiGalvoFrames}     指令 X/Y {s.lrGalvoX:.3f} / {s.lrGalvoY:.3f} mm')
        laser_ec='OP' if s.uiLaserEcState==8 else f'状态 {s.uiLaserEcState}'
        self.values['laser_detail'].set(f'EtherCAT {laser_ec}    固件 0x{s.uiLaserStatus:04X}    ACK {s.uiLaserAck}    帧 {s.uiLaserFrames}    测试功率 {s.uiPower} ‰')
        self.values['scan'].set(f'PLC 扫描计数 {s.udiScan}   HMI 心跳 '+('正常' if s.has(0) else '未建立 / 已过期'))
        caps=s.udiCapabilities
        self.values['gates'].set('工程确认：轴 '+('已完成' if caps&1 else '未完成')+'；振镜 '+('已完成' if caps&2 else '未完成')+'；激光 '+('已完成' if caps&4 else '未完成')+'；激光独立心跳与时序 '+('已完成' if caps&8 else '未完成'))
        self.values['job'].set(f'作业 {s.udiPointCount} 点 / 计划出光 {s.udiLaserPointCount} 点    '+('预检通过' if s.has(12) else '尚未预检'))
        progress=100*(s.udiPointIndex+1)/s.udiPointCount if s.udiPointCount and (s.has(13) or s.has(14)) else 0
        self.progress['value']=progress;self.values['progress'].set(f'索引 {s.udiPointIndex} / {max(0,s.udiPointCount-1)}    协调状态 {s.uiCoordinatorState}    故障 {s.uiCoordinatorFault}')
        for key in self.diag.get_children():self.diag.set(key,'value',str(getattr(s,key)))
        self.draw_plots(s);self.update_controls()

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
        extent=min(w,h)/2-45;x=cx+max(-25,min(25,s.lrGalvoX))/25*extent;y=cy-max(-25,min(25,s.lrGalvoY))/25*extent
        c.create_oval(x-6,y-6,x+6,y+6,fill='#157A87',outline='');c.create_text(12,12,text='指令显示范围 ±25 mm',anchor='nw',font=('Microsoft YaHei UI',10))

    def pump(self):
        try:
            while True:
                kind,data=self.controller.events.get_nowait()
                if kind=='connected':
                    self.laser_checks.set('离线演示：模拟条件不代表真实硬件验收。' if data=='demo' else laser_check_summary(None))
                    self.banner.set('离线演示 · 数据来自设备模型，不代表真实硬件状态' if data=='demo' else '真实 ADS · 控制命令由配套 PLC 接口校验后执行')
                    self.connection.set('演示已连接' if data=='demo' else 'ADS 已连接');self.log(self.connection.get());self.notice.set('连接成功；等待心跳后取得所需页面的控制权。')
                elif kind=='status':self.update_status(data)
                elif kind=='laser_checks':
                    self.laser_checks.set(laser_check_summary(data['values'])+('\n诊断读取失败：'+data['error'] if data['error'] else ''))
                elif kind=='laser_hold':self.laser_action.set(data);self.notice.set(data);self.log(data)
                elif kind=='ack':self.notice.set(data['message']);self.log(f"命令 {data['command']} 回执 {data['result']}：{data['message']}")
                elif kind=='error':self.error(data)
                elif kind=='disconnected':
                    self.laser_action.set('连接已断开，本次按压已取消；重连后需重新按下。')
                    self.laser_checks.set('连接已断开，准备条件未知；重连后重新读取。')
                    self.connection.set('未连接');self.connect_button.configure(state='normal');self.release_mark();self.update_controls();self.log('连接已断开，待执行命令已丢弃')
                elif kind=='job_file':
                    path,info=data;self.jobfile.set(path);self.notice.set(f"已生成 {info['points']} 点作业；下一步取得轨迹控制权并装载");self.log(self.notice.get())
        except queue.Empty:pass
        if self.closing and not self.controller.connected:self.root.destroy();return
        self.root.after(80,self.pump)

    def close(self):
        self.closing=True;self.release_mark();self.controller.disconnect()
        if not self.controller.thread or not self.controller.thread.is_alive():self.root.destroy()
        else:self.notice.set('正在请求停止并断开连接…')
