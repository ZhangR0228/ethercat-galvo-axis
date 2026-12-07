"""Windows desktop controls. The GUI never writes raw PDOs or runs a 1 ms loop."""
from datetime import datetime
from pathlib import Path
import os,queue,threading,time,tkinter as tk
from tkinter import ttk,filedialog
from .controller import Controller
from .protocol import MODES,RESULTS,LASER_INHIBITS,PULSE_STATES
from .workspace import Field,ANCHORS,save_profile,load_profile


class ConsoleApp:
    def __init__(self,root):
        self.root=root;self.controller=Controller();self.status=None;self.link_kind='demo';self.closing=False
        self.buttons=[];self.claim_buttons=[];self.log_lines=[]
        root.title('IFOV 设备控制台 1.2.0');root.geometry('1220x900');root.minsize(1080,760)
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
        self.laser_on_ms=tk.StringVar(value='100')
        self.coordinate_frame=tk.StringVar(value='机械标定坐标')
        self.galvo_step=tk.StringVar(value='0.1')
        self.field_width=tk.StringVar(value='100');self.field_height=tk.StringVar(value='20')
        self.field_anchor=tk.StringVar(value=ANCHORS[0])
        self.field_vars={k:tk.StringVar(value=v) for k,v in dict(xmin='0',ymin='-10',xmax='100',ymax='10').items()}
        self.workspace_text=tk.StringVar(value='工作原点未建立 · 工件幅面未应用')
        self.workspace_position=tk.StringVar(value='工件位置：—')
        self.workspace_components=tk.StringVar(value='长轴与振镜分量：—')
        self.workspace_draft=tk.StringVar(value='前端参数尚未应用到 PLC')
        self.workspace_bounds=tk.StringVar(value='有效幅面：—')
        self.direction_source=tk.StringVar(value='振镜 X');self.direction_step=tk.StringVar(value='0.1')
        self.direction_vars={k:tk.StringVar(value='+1') for k in ('axis','galvo_x','galvo_y')}
        self.direction_text=tk.StringVar(value='方向待确认：以光斑相对工件的位移为准')
        self.direction_trial=None
        self.jobfile=tk.StringVar(value='E:\\IFOV\\agent\\jobs\\console_sample.ifov')
        self.laser_mode=tk.BooleanVar(value=False);self.laser_permit=tk.BooleanVar(value=False)
        self.values={key:tk.StringVar(value='—') for key in ('axis','galvo','laser','axis_detail','galvo_detail','laser_detail','laser_window','laser_blocks','job','progress','scan','gates')}
        self._build()
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.bind_all('<ButtonRelease-1>',lambda e:self.release_mark(),add='+')
        root.bind('<FocusOut>',lambda e:root.after_idle(self._focus_check),add='+')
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
        for key,title in [('home','总览'),('axis','长轴 Axis_X'),('galvo','振镜'),('laser','激光'),('job','轨迹作业'),('workspace','原点与幅面'),('diag','诊断')]:
            container=ttk.Frame(self.tabs)
            scroll=ttk.Scrollbar(container,orient='vertical');scroll.pack(side='right',fill='y')
            canvas=tk.Canvas(container,height=385,bg='#F2F5F8',highlightthickness=0,yscrollcommand=scroll.set)
            canvas.pack(side='left',fill='both',expand=True);scroll.configure(command=canvas.yview)
            page=ttk.Frame(canvas,padding=16);item=canvas.create_window((0,0),window=page,anchor='nw')
            page.bind('<Configure>',lambda event,c=canvas:c.configure(scrollregion=c.bbox('all')))
            canvas.bind('<Configure>',lambda event,c=canvas,i=item:c.itemconfigure(i,width=event.width))
            self.tabs.add(container,text=title);self.pages[key]=page;self.tab_containers[key]=container
        self._home();self._axis();self._galvo();self._laser();self._job();self._workspace();self._diag()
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
        self.frame_picker(p)
        ttk.Label(p,textvariable=self.values['axis_detail'],style='Head.TLabel').pack(anchor='w',pady=(0,12))
        form=ttk.Frame(p);form.pack(anchor='w')
        self.field(form,'长轴目标分量 / mm',self.axis_pos,0);self.field(form,'定位速度 / mm/s',self.axis_v,1);self.field(form,'步距 / mm',self.axis_step,2)
        row=ttk.Frame(p);row.pack(fill='x',pady=10)
        self.enable_axis=self.button(row,'使能',10,10);self.button(row,'停止并禁用',11,10);self.button(row,'轴错误复位',12,10)
        row=ttk.Frame(p);row.pack(fill='x')
        self.move_axis=self.button(row,'执行绝对定位',13,10,lambda:self.axis_command(13));self.button(row,'步进 +',14,10,lambda:self.axis_command(14));self.button(row,'步进 −',15,10,lambda:self.axis_command(15))
        ttk.Label(p,text='行程、最大速度和动态参数由 PLC 的实测标定约束。每次步进为一条定位命令，运动未完成时不叠加新命令。',wraplength=970).pack(anchor='w',pady=16)
        self.axis_bar=tk.Canvas(p,height=100,bg='white',highlightthickness=0);self.axis_bar.pack(fill='x',pady=8)

    def _galvo(self):
        p=self.pages['galvo'];self.toolbar(p,20)
        self.frame_picker(p)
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
        p=self.pages['laser'];self.toolbar(p,30)
        ttk.Label(p,textvariable=self.values['laser_detail'],style='Head.TLabel').pack(anchor='w',pady=(0,16))
        form=ttk.Frame(p);form.pack(anchor='w');self.field(form,'测试功率给定 / ‰',self.power,0)
        self.field(form,'本次出光持续时间 / ms',self.laser_on_ms,1)
        ttk.Label(p,text='功率 0..1000 ‰（100 ‰ = 10%），出光须至少 2 ‰；时长 10..60000 ms。PLC 在启动时锁定本次时长。',wraplength=980).pack(anchor='w',pady=8)
        row=ttk.Frame(p);row.pack(fill='x',pady=10)
        self.laser_reset_button=self.button(row,'复位并确认关光',30,30)
        self.laser_prepare_button=self.button(row,'准备 MO',31,30,self.laser_prepare)
        self.laser_off_button=self.button(row,'关光并退出 MO',32,30)
        row=ttk.Frame(p);row.pack(fill='x',pady=12)
        self.fire_button=self.button(row,'定时出光',33,30,self.laser_start,fire=True)
        self.power_button=self.button(row,'应用功率',34,30,self.laser_apply_power,fire=True)
        ttk.Label(p,textvariable=self.values['laser_window'],style='Head.TLabel').pack(anchor='w',pady=(4,8))
        ttk.Label(p,textvariable=self.values['laser_blocks'],wraplength=1000,justify='left').pack(anchor='w',pady=6)
        ttk.Label(p,text='取得控制权 → 复位关光 → 准备 MO → 定时出光。到时撤销 PA，MO 保留待命；关光按钮退出 MO。\n修改输入框不会立即改变输出；点击“应用功率”后生效。应用 0 会撤销 PA，不延长本次计时窗口。\nEMITTING 是从站软件状态；界面不能确认实际光功率。',wraplength=1000,justify='left').pack(anchor='w',pady=10)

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
        ttk.Label(p,textvariable=self.workspace_text).pack(anchor='w',pady=5)
        ttk.Label(p,text='CSV 坐标相对工作原点。先到“原点与幅面”完成设置，再整轨预检；原点或幅面改变后必须重新预检。',wraplength=1000).pack(anchor='w')

    def frame_picker(self,parent):
        row=ttk.Frame(parent);row.pack(fill='x',pady=(0,8))
        ttk.Label(row,text='手动目标坐标系').pack(side='left')
        ttk.Combobox(row,textvariable=self.coordinate_frame,values=['机械标定坐标','工作分量坐标'],state='readonly',width=20).pack(side='left',padx=8)
        ttk.Label(row,text='工作 X = 长轴分量 + 振镜 X；工作 Y = 振镜 Y').pack(side='left')

    def _workspace(self):
        p=self.pages['workspace'];self.toolbar(p,50)
        ttk.Label(p,textvariable=self.workspace_text,style='Head.TLabel').pack(anchor='w',pady=(0,8))
        ttk.Label(p,textvariable=self.workspace_position,font=('Microsoft YaHei UI',15,'bold')).pack(anchor='w',pady=4)
        ttk.Label(p,textvariable=self.workspace_components).pack(anchor='w',pady=(0,8))
        self.frame_picker(p)
        move=ttk.LabelFrame(p,text='1  移动到你选定的基准点（本页激光保持关闭）',padding=10);move.pack(fill='x',pady=6)
        form=ttk.Frame(move);form.pack(fill='x')
        self.field(form,'长轴目标 / mm',self.axis_pos,0);self.field(form,'速度 / mm/s',self.axis_v,0,2);self.field(form,'长轴步距 / mm',self.axis_step,0,4)
        row=ttk.Frame(move);row.pack(fill='x')
        self.workspace_axis_enable=self.button(row,'轴使能',10,50)
        self.button(row,'长轴定位',13,50,lambda:self.axis_command(13,50))
        self.button(row,'长轴 +',14,50,lambda:self.axis_command(14,50));self.button(row,'长轴 −',15,50,lambda:self.axis_command(15,50))
        self.button(row,'轴停止/禁用',11,50)
        form=ttk.Frame(move);form.pack(fill='x')
        self.field(form,'振镜 X / mm',self.galvo_x,0);self.field(form,'振镜 Y / mm',self.galvo_y,0,2);self.field(form,'振镜步距 / mm',self.galvo_step,0,4)
        row=ttk.Frame(move);row.pack(fill='x')
        self.workspace_galvo_target=self.button(row,'写入振镜目标',20,50,lambda:self.galvo_command(50))
        self.workspace_galvo_enable=self.button(row,'启用振镜',21,50);self.button(row,'禁用振镜',22,50)
        for label,dx,dy in [('X −',-1,0),('X +',1,0),('Y −',0,-1),('Y +',0,1)]:
            self.button(row,label,20,50,lambda x=dx,y=dy:self.galvo_jog(x,y))
        self._direction_panel(p)
        row=ttk.Frame(p);row.pack(fill='x',pady=5)
        self.origin_button=self.button(row,'2  当前位置设为工作原点',50,50)
        self.clear_origin_button=self.button(row,'清除原点，重新示教',52,50)
        ttk.Label(p,text='设原点只记录长轴实际位置和振镜当前输出指令，不移动设备、不修改机械零点。请先确认光斑基准已对准；振镜没有光斑位置反馈。\n工件幅面是软件坐标范围，毫米比例和长轴/振镜方向仍须工程标定。',wraplength=1080).pack(anchor='w',pady=4)
        lower=ttk.Frame(p);lower.pack(fill='both',expand=True,pady=8)
        formbox=ttk.LabelFrame(lower,text='3  设置整块工件幅面 / mm',padding=10);formbox.pack(side='left',anchor='n',padx=(0,16))
        form=ttk.Frame(formbox);form.pack(fill='x')
        self.field(form,'工件宽度 X',self.field_width,0);self.field(form,'工件高度 Y',self.field_height,1)
        ttk.Label(form,text='原点在幅面中的位置').grid(row=2,column=0,sticky='w',pady=7)
        ttk.Combobox(form,textvariable=self.field_anchor,values=ANCHORS,state='readonly',width=18).grid(row=2,column=1,sticky='w')
        for i,(name,title) in enumerate([('xmin','X 最小'),('xmax','X 最大'),('ymin','Y 最小'),('ymax','Y 最大')],3):
            entry=self.field(form,title,self.field_vars[name],i)
            entry.bind('<KeyRelease>',lambda event:self.field_anchor.set(ANCHORS[3]))
        row=ttk.Frame(formbox);row.pack(fill='x')
        ttk.Button(row,text='按宽高预览',command=self.preview_field).pack(side='left',padx=(0,8))
        self.corner_button=self.button(row,'取当前点为对角点',51,50,self.teach_corner)
        row=ttk.Frame(formbox);row.pack(fill='x')
        self.field_button=self.button(row,'应用工件幅面',51,50,self.apply_field)
        ttk.Button(row,text='保存配置',command=self.save_workspace).pack(side='left',padx=(0,8))
        ttk.Button(row,text='加载幅面',command=self.load_workspace).pack(side='left')
        ttk.Label(formbox,textvariable=self.workspace_draft,wraplength=460,justify='left').pack(anchor='w',pady=8)
        right=ttk.Frame(lower);right.pack(side='left',fill='both',expand=True)
        ttk.Label(right,textvariable=self.workspace_bounds,wraplength=530).pack(anchor='w',pady=4)
        self.workspace_canvas=tk.Canvas(right,width=480,height=335,bg='white',highlightthickness=0);self.workspace_canvas.pack(fill='both',expand=True)
        ttk.Label(right,text='蓝框：PLC 已应用幅面；灰虚线：前端草稿。\n圆点为长轴实际位置＋振镜指令推算值，非光斑实测反馈。\n加载配置不会自动恢复旧原点、应用参数或移动设备。',wraplength=530,justify='left').pack(anchor='w',pady=8)
        self.preview_field()

    def _direction_panel(self,p):
        panel=ttk.LabelFrame(p,text='正方向示教：观察光斑相对工件的移动方向',padding=10);panel.pack(fill='x',pady=8)
        ttk.Label(panel,text='先选定工件 +X / +Y 的物理方向。试走始终按机械标定坐标的正方向；判断台面移动时，要观察光斑相对工件的位移。',wraplength=1080).pack(anchor='w')
        row=ttk.Frame(panel);row.pack(fill='x',pady=4)
        ttk.Combobox(row,textvariable=self.direction_source,values=['长轴 Axis_X','振镜 X','振镜 Y'],state='readonly',width=17).pack(side='left',padx=(0,10))
        ttk.Label(row,text='试走步长 / mm').pack(side='left');ttk.Entry(row,textvariable=self.direction_step,width=9).pack(side='left',padx=8)
        self.direction_trial_button=self.button(row,'按标定 + 方向小步试走',14,50,self.direction_trial_move)
        self.direction_positive_button=self.button(row,'观察结果：工件正方向',53,50,lambda:self.record_direction(1))
        self.direction_negative_button=self.button(row,'观察结果：工件负方向',53,50,lambda:self.record_direction(-1))
        row=ttk.Frame(panel);row.pack(fill='x')
        for key,title in [('axis','长轴 → 工件 X'),('galvo_x','振镜 X → 工件 X'),('galvo_y','振镜 Y → 工件 Y')]:
            ttk.Label(row,text=title).pack(side='left',padx=(0,6))
            ttk.Combobox(row,textvariable=self.direction_vars[key],values=['+1','-1'],state='readonly',width=5).pack(side='left',padx=(0,14))
        self.direction_apply_button=self.button(row,'确认并应用三个方向',53,50,self.apply_directions)
        self.button(row,'取消试走并停止',3,50,self.stop_all)
        ttk.Label(panel,textvariable=self.direction_text,wraplength=1080).pack(anchor='w',pady=4)
        ttk.Label(panel,text='观察结果只填入方向草稿。点击应用后才提交 PLC，并使旧原点、幅面及轨迹预检失效。只处理正负翻转，不处理 X/Y 交换或安装旋转。',wraplength=1080).pack(anchor='w')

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
            self.controller.submit(cmd,mode,**values);self.notice.set('已提交：'+str(cmd)+'，等待 PLC 回执');return True
        except Exception as error:self.error(error);return False

    def axis_command(self,command,mode=10):
        try:self.command(command,mode,lrPosition=float(self.axis_pos.get()),lrVelocity=float(self.axis_v.get()),lrStep=float(self.axis_step.get()),uiCoordinateFrame=self.frame_id())
        except ValueError:self.error('位置、速度和步距必须是数字')

    def start_job(self):
        try:
            flags=(2 if self.laser_mode.get() else 0)|(4 if self.laser_permit.get() else 0)
            self.command(42,40,uiFlags=flags,uiPower=int(self.power.get()))
        except ValueError:self.error('功率必须是 0..1000 的整数')

    def galvo_command(self,mode=20):
        try:self.command(20,mode,lrGalvoX=float(self.galvo_x.get()),lrGalvoY=float(self.galvo_y.get()),uiCoordinateFrame=self.frame_id())
        except ValueError:self.error('振镜 X/Y 必须是数字')

    def frame_id(self):return int(self.coordinate_frame.get()=='工作分量坐标')

    def galvo_jog(self,dx,dy):
        try:
            if not self.status:raise ValueError('请先连接并读取位置')
            step=float(self.galvo_step.get())
            if not 0<step<=1000:raise ValueError('振镜步距须为 0..1000 mm 之间的正数')
            s=self.status;x=s.lrGalvoX;y=s.lrGalvoY
            if self.frame_id():x=(x-s.lrGalvoOriginX)*s.iGalvoDirectionX;y=(y-s.lrGalvoOriginY)*s.iGalvoDirectionY
            x+=dx*step;y+=dy*step
            self.galvo_x.set(f'{x:.6f}');self.galvo_y.set(f'{y:.6f}');self.galvo_command(50)
        except ValueError as error:self.error(error)

    def direction_trial_move(self):
        try:
            if not self.owns(50) or not self.status:raise ValueError('请先取得原点页控制权')
            if self.direction_trial:raise ValueError('请先确认或取消上一条试走，再开始下一次示教')
            s=self.status;step=float(self.direction_step.get())
            if not 0<step<=10:raise ValueError('试走步长须为 0..10 mm 之间的正数')
            if s.has(6):raise ValueError('请先等待长轴停止')
            key={'长轴 Axis_X':'axis','振镜 X':'galvo_x','振镜 Y':'galvo_y'}[self.direction_source.get()]
            self.direction_trial=dict(key=key,step=step,before=dict(axis=s.lrAxisPos,galvo_x=s.lrGalvoX,galvo_y=s.lrGalvoY),session=self.controller.request.udiSession,started=time.monotonic())
            if key=='axis':
                if not s.has(5):raise ValueError('请先使能长轴，再试走')
                accepted=self.command(14,50,lrPosition=s.lrAxisPos,lrVelocity=float(self.axis_v.get()),lrStep=step,uiCoordinateFrame=0)
            else:
                if not s.has(7):raise ValueError('请先写入目标并启用振镜输出，再试走')
                accepted=self.command(20,50,lrGalvoX=s.lrGalvoX+(step if key=='galvo_x' else 0),lrGalvoY=s.lrGalvoY+(step if key=='galvo_y' else 0),uiCoordinateFrame=0)
            if not accepted:self.direction_trial=None;return
            self.notice.set('已请求一次标定正向试走；等待停稳后，请观察光斑相对工件的实际方向。')
        except (ValueError,KeyError) as error:self.direction_trial=None;self.error(error)

    def direction_trial_ready(self):
        trial=self.direction_trial;s=self.status
        if not trial or not s or not self.owns(50) or self.controller.request.udiSession!=trial['session'] or s.has(6):return False
        if time.monotonic()-trial['started']<.05:return False
        positions=dict(axis=s.lrAxisPos,galvo_x=s.lrGalvoX,galvo_y=s.lrGalvoY)
        tolerance=max(.0001,trial['step']*.1)
        for key,before in trial['before'].items():
            expected=trial['step'] if key==trial['key'] else 0
            if abs(positions[key]-before-expected)>tolerance:return False
        return trial['key']=='axis' or bool(s.udiWorkspaceFlags&32)

    def record_direction(self,sign):
        if not self.direction_trial_ready():self.error('尚未完成对应试走；请先等待停稳和指令回执');return
        key=self.direction_trial['key'];self.direction_vars[key].set(f'{sign:+d}');self.direction_trial=None
        self.notice.set('已按你的观察记录方向草稿；完成三个方向确认后，点击“确认并应用三个方向”。')
        self.update_controls()

    def apply_directions(self):
        try:
            self.command(53,50,iAxisDirection=int(self.direction_vars['axis'].get()),iGalvoDirectionX=int(self.direction_vars['galvo_x'].get()),iGalvoDirectionY=int(self.direction_vars['galvo_y'].get()))
        except ValueError:self.error('三个方向只允许 +1 或 -1')

    def draft_field(self):
        if self.field_anchor.get()==ANCHORS[3]:return Field(**{k:v.get() for k,v in self.field_vars.items()})
        return Field.from_size(self.field_width.get(),self.field_height.get(),self.field_anchor.get())

    def display_field(self,field):
        for name,var in self.field_vars.items():var.set(f'{getattr(field,name):g}')
        self.field_width.set(f'{field.xmax-field.xmin:g}');self.field_height.set(f'{field.ymax-field.ymin:g}')

    def preview_field(self):
        try:
            field=self.draft_field();self.display_field(field)
            self.workspace_draft.set(f'草稿：X [{field.xmin:g}, {field.xmax:g}]，Y [{field.ymin:g}, {field.ymax:g}] mm；尚未提交。')
            self.draw_workspace()
        except ValueError as error:self.error(error)

    def apply_field(self):
        try:
            field=self.draft_field();self.display_field(field)
            self.command(51,50,**field.request_values())
        except ValueError as error:self.error(error)

    def teach_corner(self):
        try:
            if not self.status or not self.status.udiWorkspaceFlags&1:raise ValueError('请先建立工作原点')
            field=Field.from_corner(self.status.lrWorkX,self.status.lrWorkY)
            self.field_anchor.set(ANCHORS[3]);self.display_field(field);self.preview_field()
            self.notice.set('已把当前工件坐标取为对角点；检查边界后点击“应用工件幅面”。')
        except ValueError as error:self.error(error)

    def save_workspace(self,path=None):
        try:
            field=self.draft_field()
            if path is None:path=filedialog.asksaveasfilename(title='保存原点记录与幅面配置',defaultextension='.json',filetypes=[('IFOV 幅面配置','*.json')])
            if not path:return
            s=self.status
            record=None if not s else dict(valid=bool(s.udiWorkspaceFlags&1),axis=s.lrAxisOrigin,galvo_x=s.lrGalvoOriginX,galvo_y=s.lrGalvoOriginY,revision=s.udiWorkspaceRevision,directions=dict(axis=s.iAxisDirection,galvo_x=s.iGalvoDirectionX,galvo_y=s.iGalvoDirectionY))
            save_profile(path,field,self.field_anchor.get(),record,dict(kind=self.link_kind,netid=self.netid.get(),port=self.port.get()))
            self.notice.set('幅面配置已保存；原点记录仅供参考，加载时不会恢复旧原点。')
        except (ValueError,OSError) as error:self.error(error)

    def load_workspace(self,path=None):
        try:
            if path is None:path=filedialog.askopenfilename(title='加载工件幅面配置',filetypes=[('IFOV 幅面配置','*.json')])
            if not path:return
            field,record=load_profile(path);self.field_anchor.set(ANCHORS[3]);self.display_field(field);self.preview_field()
            origin_record=record.get('origin_record');signs=origin_record.get('directions',{}) if isinstance(origin_record,dict) else {}
            if isinstance(signs,dict) and all(signs.get(k) in (-1,1) for k in self.direction_vars):
                for key,var in self.direction_vars.items():var.set(f'{signs[key]:+d}')
            self.notice.set('仅已加载幅面草稿。请确认本次原点，再点击“应用工件幅面”；设备未移动。')
        except (ValueError,OSError) as error:self.error(error)

    def laser_prepare(self):
        try:self.command(31,30,uiPower=int(self.power.get()))
        except ValueError:self.error('功率必须是 0..1000 的整数')

    def laser_start(self):
        try:
            power=int(self.power.get());duration=int(self.laser_on_ms.get())
            if not 2<=power<=1000:raise ValueError('出光功率须为 2..1000 ‰')
            if not 10<=duration<=60000:raise ValueError('持续时间须为 10..60000 ms 的整数')
            self.command(33,30,uiPower=power,udiLaserOnMs=duration)
        except ValueError as error:self.error(str(error))

    def laser_apply_power(self):
        try:
            power=int(self.power.get())
            if power!=0 and not 2<=power<=1000:raise ValueError('功率须为 0 或 2..1000 ‰')
            self.command(34,30,uiPower=power)
        except ValueError as error:self.error(str(error))

    def press_mark(self,event=None):
        if self.owns(30) and self.status and self.status.has(9) and self.status.udiCapabilities&8:
            self.controller.hold(True);self.notice.set('已请求兼容按住测试；PLC 按本次时长计时，持续按住不重复触发。')

    def release_mark(self):self.controller.hold(False)
    def _focus_check(self):
        if self.root.focus_displayof() is None:self.release_mark()
    def stop_all(self):
        self.release_mark();self.direction_trial=None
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
        self.stop_button.configure(state='normal' if connected and s and s.has(0) else 'disabled')
        self.disconnect_button.configure(state='normal' if connected else 'disabled')
        self.kindbox.configure(state='disabled' if connected else 'readonly')
        for b,mode,fire in self.buttons:
            enabled=self.owns(mode)
            if mode==50 and enabled:
                if b is self.origin_button:enabled=bool(s.udiWorkspaceFlags&4)
                elif b is self.field_button:enabled=bool(s.udiWorkspaceFlags&1 and s.udiWorkspaceFlags&8)
                elif b is self.clear_origin_button:enabled=bool(s.udiWorkspaceFlags&8)
                elif b is self.corner_button:enabled=bool(s.udiWorkspaceFlags&1 and s.udiWorkspaceFlags&8)
                elif b is self.direction_apply_button:enabled=bool(s.udiWorkspaceFlags&8) and self.direction_trial is None
                elif b is self.direction_trial_button:enabled=bool(s.udiWorkspaceFlags&8) and self.direction_trial is None
                elif b in (self.direction_positive_button,self.direction_negative_button):enabled=self.direction_trial_ready()
            if fire:
                enabled=enabled and s.has(9) and bool(s.udiCapabilities&8) and not s.udiLaserInhibit
                if b is self.fire_button:enabled=enabled and not s.has(16)
            b.configure(state='normal' if enabled else 'disabled')
        for b in self.claim_buttons:
            b.configure(state='normal' if connected and s and s.has(0) and not s.has(1) and not s.has(6) and not s.has(13) else 'disabled')
        self.import_button.configure(state='disabled' if s and s.has(13) else 'normal')

    def update_status(self,s):
        self.status=s;mine=bool(self.controller.request and s.udiOwnerSession==self.controller.request.udiSession)
        self.owner.set('控制权：'+MODES.get(s.uiMode,str(s.uiMode))+('（本会话）' if mine and s.has(1) else ('（其他会话）' if s.has(1) else '')))
        self.values['axis'].set(f'位置 {s.lrAxisPos:.4f} mm   '+('已使能' if s.has(5) else '未使能')+'   '+('OP / 工程已确认' if s.has(2) else '未就绪或未标定'))
        self.values['galvo'].set(f'指令 X {s.lrGalvoX:.3f} / Y {s.lrGalvoY:.3f} mm   '+('输出已启用' if s.has(7) else '输出已禁用'))
        self.values['laser'].set('请求 '+('ON' if s.has(10) else 'OFF')+f'   固件状态 0x{s.uiLaserStatus:04X}   '+('MO 就绪' if s.has(9) else 'MO 未就绪'))
        self.values['axis_detail'].set(f'实际位置 {s.lrAxisPos:.4f} mm     实际速度 {s.lrAxisVel:.3f} mm/s')
        self.values['galvo_detail'].set(f'ACK {s.uiGalvoAck}     帧计数 {s.uiGalvoFrames}     指令 X/Y {s.lrGalvoX:.3f} / {s.lrGalvoY:.3f} mm')
        self.values['laser_detail'].set(f'请求 {"ON" if s.has(10) else "OFF"} / 固件 EMITTING {int(bool(s.uiLaserStatus&0x10))}    ACK {s.uiLaserAck}    功率 {s.uiPower} ‰（{s.uiPower/10:g}%）')
        self.values['laser_window'].set(f'{PULSE_STATES.get(s.uiPulseState,str(s.uiPulseState))}    本次 {s.uiPulseDurationMs} ms / 剩余 {s.uiPulseRemainingMs} ms')
        reasons=[label for mask,label in LASER_INHIBITS.items() if s.udiLaserInhibit&mask]
        self.values['laser_blocks'].set('未就绪原因：'+'；'.join(reasons) if reasons else '工程条件已满足；'+('MO 就绪，可人工出光。' if s.has(9) else '请按顺序复位关光、准备 MO。'))
        self.values['scan'].set(f'PLC 扫描计数 {s.udiScan}   HMI 心跳 '+('正常' if s.has(0) else '未建立 / 已过期'))
        caps=s.udiCapabilities
        self.values['gates'].set('工程确认：轴 '+('已完成' if caps&1 else '未完成')+'；振镜 '+('已完成' if caps&2 else '未完成')+'；激光 '+('已完成' if caps&4 else '未完成')+'；激光独立心跳与时序 '+('已完成' if caps&8 else '未完成'))
        self.values['job'].set(f'作业 {s.udiPointCount} 点 / 计划出光 {s.udiLaserPointCount} 点    '+('预检通过' if s.has(12) else '尚未预检'))
        wf=s.udiWorkspaceFlags
        self.direction_text.set(('PLC 方向已确认' if wf&64 else 'PLC 方向尚未确认')+f'：长轴 {s.iAxisDirection:+d}，振镜 X {s.iGalvoDirectionX:+d}，振镜 Y {s.iGalvoDirectionY:+d}；'+('试走完成，请观察并选择正/负方向。' if self.direction_trial_ready() else '试走中或等待回执。' if self.direction_trial else '可示教，或选择已知方向后人工确认。'))
        self.workspace_text.set(('工作原点有效' if wf&1 else '工作原点未建立')+' · '+('工件幅面已应用' if wf&2 else '工件幅面未应用')+f' · 版本 {s.udiWorkspaceRevision}')
        self.workspace_position.set(f'工件 X {s.lrWorkX:.4f} / Y {s.lrWorkY:.4f} mm' if wf&1 else '工件位置：请先移动到基准并设原点')
        if wf&1:
            self.workspace_components.set(f'长轴分量 {s.iAxisDirection*(s.lrAxisPos-s.lrAxisOrigin):.4f} + 振镜 X {s.iGalvoDirectionX*(s.lrGalvoX-s.lrGalvoOriginX):.4f}；振镜 Y {s.iGalvoDirectionY*(s.lrGalvoY-s.lrGalvoOriginY):.4f} mm')
        else:self.workspace_components.set(f'机械位置：轴 {s.lrAxisPos:.4f}；振镜指令 X/Y {s.lrGalvoX:.4f} / {s.lrGalvoY:.4f} mm')
        self.workspace_bounds.set(f'有效幅面：X [{s.lrWorkXMin:g}, {s.lrWorkXMax:g}] / Y [{s.lrWorkYMin:g}, {s.lrWorkYMax:g}] mm' if wf&2 else '有效幅面：尚未应用；宽高是整块工件范围')
        progress=100*(s.udiPointIndex+1)/s.udiPointCount if s.udiPointCount and (s.has(13) or s.has(14)) else 0
        self.progress['value']=progress;self.values['progress'].set(f'索引 {s.udiPointIndex} / {max(0,s.udiPointCount-1)}    协调状态 {s.uiCoordinatorState}    故障 {s.uiCoordinatorFault}')
        for key in self.diag.get_children():self.diag.set(key,'value',str(getattr(s,key)))
        self.draw_plots(s);self.draw_workspace();self.update_controls()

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
        xmin,xmax,ymin,ymax=s.lrGalvoMinX,s.lrGalvoMaxX,s.lrGalvoMinY,s.lrGalvoMaxY
        if xmax>xmin and ymax>ymin:
            x=30+(w-60)*(s.lrGalvoX-xmin)/(xmax-xmin);y=h-30-(h-60)*(s.lrGalvoY-ymin)/(ymax-ymin)
            c.create_oval(x-6,y-6,x+6,y+6,fill='#157A87',outline='')
            caption=f'标定范围 X [{xmin:g}, {xmax:g}] / Y [{ymin:g}, {ymax:g}] mm'
        else:caption='尚未读取有效振镜标定范围'
        c.create_text(12,12,text=caption,anchor='nw',font=('Microsoft YaHei UI',10))

    def draw_workspace(self):
        c=self.workspace_canvas;c.delete('all');w=max(c.winfo_width(),420);h=max(c.winfo_height(),300)
        try:draft=self.draft_field()
        except ValueError:draft=None
        s=self.status;live=None
        if s and s.udiWorkspaceFlags&2:live=Field(s.lrWorkXMin,s.lrWorkYMin,s.lrWorkXMax,s.lrWorkYMax)
        fields=[f for f in (draft,live) if f is not None]
        if not fields:return
        xmin=min(f.xmin for f in fields);xmax=max(f.xmax for f in fields)
        ymin=min(f.ymin for f in fields);ymax=max(f.ymax for f in fields)
        scale=min((w-100)/(xmax-xmin),(h-90)/(ymax-ymin))
        ox=(w-(xmax-xmin)*scale)/2-xmin*scale;oy=(h+(ymax-ymin)*scale)/2+ymin*scale
        def point(x,y):return ox+x*scale,oy-y*scale
        for field,color,dash in [(draft,'#9AABB6',(5,4)),(live,'#157A87',())]:
            if field is None:continue
            c.create_rectangle(*point(field.xmin,field.ymax),*point(field.xmax,field.ymin),outline=color,width=2,dash=dash)
        zx,zy=point(0,0);c.create_line(zx-7,zy,zx+7,zy,fill='#B73838',width=2);c.create_line(zx,zy-7,zx,zy+7,fill='#B73838',width=2)
        c.create_text(zx+8,zy+14,text='原点 (0, 0)',anchor='w',fill='#B73838')
        c.create_text(w-12,h-12,text='+X →   +Y ↑',anchor='se',fill='#536C7B')
        c.create_text(12,12,text=f'幅面显示：X [{xmin:g}, {xmax:g}] / Y [{ymin:g}, {ymax:g}] mm',anchor='nw',fill='#536C7B')
        if s and s.udiWorkspaceFlags&1:
            x,y=point(s.lrWorkX,s.lrWorkY);outside=live is not None and not live.contains(s.lrWorkX,s.lrWorkY)
            x=max(8,min(w-8,x));y=max(35,min(h-24,y))
            c.create_oval(x-6,y-6,x+6,y+6,fill='#B73838' if outside else '#157A87',outline='white')
            if outside:c.create_text(12,h-12,text='当前推算位置在已应用幅面之外',anchor='sw',fill='#B73838')

    def pump(self):
        try:
            while True:
                kind,data=self.controller.events.get_nowait()
                if kind=='connected':
                    self.banner.set('离线演示 · 数据来自设备模型，不代表真实硬件状态' if data=='demo' else '真实 ADS · 控制命令由配套 PLC 接口校验后执行')
                    self.connection.set('演示已连接' if data=='demo' else 'ADS 已连接');self.log(self.connection.get());self.notice.set('连接成功；等待心跳后取得所需页面的控制权。')
                elif kind=='status':self.update_status(data)
                elif kind=='ack':
                    self.notice.set(data['message']);self.log(f"命令 {data['command']} 回执 {data['result']}：{data['message']}")
                    if data['command']==50 and not data['result']:
                        self.coordinate_frame.set('工作分量坐标');self.axis_pos.set('0');self.galvo_x.set('0');self.galvo_y.set('0')
                        self.notice.set('工作原点已建立，已切换为工作分量坐标。请设置并应用工件幅面。')
                    elif data['command']==52 and not data['result']:
                        self.coordinate_frame.set('机械标定坐标');self.notice.set('原点已清除。使用机械标定坐标重新示教；轨迹须重新预检。')
                    elif data['command']==51 and not data['result']:
                        self.workspace_draft.set('幅面已提交并由 PLC 接受；蓝框显示实际应用范围。')
                        self.notice.set('工件幅面已应用。可继续定位；轨迹加工前请重新整轨预检。')
                    elif data['command']==53 and not data['result']:
                        self.direction_trial=None;self.coordinate_frame.set('机械标定坐标')
                        self.notice.set('正方向已应用；旧原点与幅面已清除，请对准基准后重新设原点。')
                elif kind=='error':self.error(data)
                elif kind=='disconnected':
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
