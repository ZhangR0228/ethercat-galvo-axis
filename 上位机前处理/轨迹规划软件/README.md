# IFOV 轨迹规划工作台

Windows 桌面工具：导入 SVG → 毫米坐标转换 → 速度规划 → 固定周期采样 → 调用现有 MPC → 导出每个 EtherCAT 周期的序列点。全程不经过 G 代码。

## 启动和使用

直接双击 [发布/IFOV轨迹规划工作台.exe](发布/IFOV轨迹规划工作台.exe)，无需安装 Python。该文件是 Windows x64 单文件程序，内置 Python、NumPy、Matplotlib、Tcl/Tk、现有 MPC 和默认 SVG；可单独复制到可写文件夹使用。

EXE 默认将结果写到 **EXE 所在文件夹的 `输出结果/最新结果`**，不使用临时解压目录保存结果。首次启动需解压内置运行库，启动耗时可能长于源码版。界面中可另选输出目录。程序仍为离线规划工具，不发送 EtherCAT 报文。

[EXE 使用说明](发布/使用说明.txt) · [打包验证记录](发布/打包验证.json) · [构建信息和 SHA-256](发布/build_manifest.json)

源码运行方式继续保留：[启动轨迹规划软件.cmd](启动轨迹规划软件.cmd) 会优先启动 EXE；没有 EXE 时使用本机 Python。源码模式需要 Python 3.10+（带 Tkinter）、NumPy 和 Matplotlib。

源码模式缺少依赖时，在此目录执行：

```powershell
python -m pip install -r requirements.txt
```

1. 点击“导入 SVG”，也可直接使用默认的 `07_纯线_折角圆弧测试.svg`。
2. 设置加工宽度、加工/空移速度上限、目标合加速度上限、EtherCAT 周期和曲线误差。默认宽度是实际路径的横向跨度，不是包含空白边缘的 SVG 画布宽度。
3. 在“分解参数”设置长轴速度/加速度、振镜速度/视场、MPC 预瞄时长。默认数值沿用现有算法，仅代表本次离线计算配置。
4. 点击“生成周期序列”。计算在后台线程运行，可取消；成功后查看速度规划、分解结果与可翻页的周期点表。
5. 点击“打开报告”或“输出目录”。默认写入启动目录的 `输出结果/最新结果`（EXE 模式为 EXE 同级目录，源码模式为软件源码目录），只替换本软件生成的同名文件。参数可单独保存/载入 JSON。

默认将路径最左侧映射到 X 偏移，将路径包围盒中心映射到 Y 偏移；勾选“翻转 Y 轴”时，SVG 向下的方向转换为加工坐标向上。

## 规划方式

- 解析直线、圆弧、二次/三次贝塞尔曲线及多个子路径。保留 SVG 的路径顺序，不优化多轮廓加工顺序。
- 在毫米坐标中自适应建立弧长表；使用五点 Gauss-Legendre 积分和单调三次 Hermite 反查弧长，采样位置仍在原始参数曲线上。
- 对每段连续切向路径按曲率限速，再前向、反向约束切向加减速。切向与法向分别分配合加速度预算的 `1/√2`。
- 非切向连接采用精确停止：在转角处速度为零，不做倒圆角。每个停止点对齐到采样周期，因周期量化只会放慢相应段。
- 子路径间插入关光空移；静止点、首尾保持段不请求出光。
- 对采样后的位置二阶差分、速度一阶差分再次检查合加速度，超限时整体放慢并重新采样。超过采样点上限或仍无法满足时停止计算并提示原因。
- MPC 后检查末端收敛；必要时按 500 ms 增量延长关光保持。默认末 20 ms 内长轴速度与振镜 X 速度均不超过 `0.01 mm/s`，振镜 X 偏移不超过 `0.01 mm`；最多额外保持 5 s。未收敛会在报告中标为不通过。
- 当前实现限制速度与加速度，**不限制加加速度 jerk**，不是七段 S 曲线规划器。

圆弧端点参数换算参考 [SVG 2 附录 B](https://www.w3.org/TR/SVG/implnote.html#ArcImplementationNotes)。

## 复用现有算法

直接加载 [现有 MPC 源码](../轨迹分解算法/源代码/position_velocity_joint_mpc_split_demo.py)。新增 `simulate_target()` 数组入口，输入：

```text
(t, target_x, target_y, target_vx, target_vy, laser_command)
```

六个等长一维数组，时间间距必须等于 `Config.Ts`，位置为 mm，速度为 mm/s，激光状态为 0/1。原有 `simulate(cfg, nc_path)` 继续可用；MPC 求解、轴限幅与激光门控逻辑未改变。

## 输出文件

| 文件 | 内容 |
| --- | --- |
| [周期序列.csv](输出结果/最新结果/周期序列.csv) | 每个 EtherCAT 周期的目标、长轴、振镜及门控状态 |
| [目标采样.csv](输出结果/最新结果/目标采样.csv) | 规划后的目标位置、速度与激光请求 |
| [轨迹数据.npz](输出结果/最新结果/轨迹数据.npz) | 完整双精度数组；使用 `numpy.load(..., allow_pickle=False)` 读取 |
| [规划信息.json](输出结果/最新结果/规划信息.json) | 周期、单位、参数、检查结果、源码与输入/输出 SHA-256 |
| [规划图.png](输出结果/最新结果/规划图.png) | 目标路径、速度、长轴分解、振镜视场 |
| [规划报告.html](输出结果/最新结果/规划报告.html) | 可直接打开的离线报告 |

`周期序列.csv` 主要字段：

| 字段 | 含义 |
| --- | --- |
| `cycle_index` | 从 0 开始的周期索引；不预设 PDO 序号协议 |
| `time_us`、`cycle_us`、`time_s` | 整数微秒时间戳、固定周期、秒时间戳 |
| `target_x_mm`、`target_y_mm` | 世界坐标中的目标位置 |
| `target_vx_mm_s`、`target_vy_mm_s` | 对应时刻的目标切向速度分量 |
| `axis_x_mm`、`axis_vx_mm_s`、`axis_ax_mm_s2` | 长轴位置、速度、加速度 |
| `galvo_x_mm`、`galvo_y_mm` | 振镜相对位置 |
| `galvo_vx_mm_s`、`galvo_vy_mm_s` | 振镜速度 |
| `laser_request` | 规划的加工请求 |
| `laser_on` | 现有 MPC 按视场、振镜速度与长轴约束门控后的出光指令 |
| `galvo_in_field`、`galvo_speed_ok`、`axis_ok` | 各项逐周期约束标志 |
| `valid` | 本周期三项运动约束均通过；整份结果还需查看 JSON 中的末端收敛检查 |

每行严格对应一个周期：`time_us = cycle_index × cycle_us`。`x_target = x_axis + x_galvo`，`y_target = y_galvo`。起止目标保持点也包含在序列中。

这些是物理单位的离线序列，**尚未打包为驱动器计数或振镜码值，尚未发送 EtherCAT 报文**。现有 SOEM 联调程序使用内置测试轨迹，还需增加 CSV/数组回放入口，并匹配周期、坐标方向、零点、长轴计数及振镜标定。CSV 的 `valid` 和代数重构误差不代表实机跟随精度，也不替代硬件联锁。

## SVG 支持范围

支持 `M/L/H/V/C/S/Q/T/A/Z` 的绝对/相对写法、组变换、局部 `use` 引用、line/polyline/polygon、普通矩形、圆和椭圆。支持多个开放/闭合子路径。填充图形只沿已有矢量路径处理，不生成填充扫描或自动提取中心线。

图片、文字、样式表/class、裁剪/蒙版/滤镜、嵌套 SVG 视口、未展开的圆角矩形和内部退化尖点目前会明确报错，需先在矢量软件中转成普通路径。不会静默忽略这些效果。

## 命令行与验证

在软件目录运行默认示例：

```powershell
python trajectory_studio.py --cli
```

指定输入和参数：

```powershell
python trajectory_studio.py --cli --svg "..\输入轨迹SVG图\07_纯线_折角圆弧测试.svg" --width 112 --speed 40 --acceleration 500 --cycle-us 1000 --output "输出结果\最新结果"
```

完整参数可用 `--settings 参数.json` 载入；采用参数文件时，以其中数值为准。

```powershell
python -m unittest discover -s tests -v
```

测试覆盖 SVG 几何/变换/弧线、精确停角、曲率与离散加速度、周期对齐、空移关光、MPC 输入校验与约束门控、末端收敛、CSV/NPZ 回读及哈希、取消导出不覆盖旧结果、原 NC 入口和桌面后台计算/分页。GUI 测试创建隐藏的真实 Tk 窗口；缺少图形环境时该项跳过。

## 代码结构

| 路径 | 作用 |
| --- | --- |
| `trajectory_studio.py` | 桌面与命令行入口 |
| `ifov_planner/geometry.py` | SVG 解析与参数曲线 |
| `ifov_planner/planning.py` | 弧长速度规划与周期采样 |
| `ifov_planner/pipeline.py` | 调用现有 MPC、末端收敛与导出 |
| `ifov_planner/gui.py` | 桌面界面、后台任务与预览 |
| `tests/test_planner.py` | 数值与界面功能验证 |

## EXE 构建与自检

构建工具使用独立环境，缓存位于项目 `agent/build`，不修改全局 Python。PyInstaller 版本固定在 `requirements-build.txt`。在项目根目录执行：

```powershell
python -m venv --system-site-packages agent/build/trajectory-exe-venv
agent/build/trajectory-exe-venv/Scripts/python.exe -m pip install -r 上位机前处理/轨迹规划软件/requirements.txt -r 上位机前处理/轨迹规划软件/requirements-build.txt
agent/build/trajectory-exe-venv/Scripts/python.exe agent/tools/build_trajectory_exe.py --release-date 2026-11-14
agent/build/trajectory-exe-venv/Scripts/python.exe agent/tools/verify_trajectory_exe.py --validation-date 2026-11-14
```

发布目录只保留当前 EXE，构建与验证清单记录版本、依赖、源码/资源哈希和 EXE 哈希。验证将 EXE 单独复制到含中文和空格的目录，从空工作目录运行，移除 PATH 中的 Python，并将 PYTHONHOME/PYTHONPATH 指向不存在的位置；同时检查 Python DLL、数值库、Tk 和算法文件均从包内加载。这是本机隔离目录验证，未声称完成全新虚拟机或其他 Windows 版本的验收。

EXE 自检命令（不弹出主窗口、不操作硬件）：

```powershell
发布/IFOV轨迹规划工作台.exe --self-check --output 发布/自检结果 --summary-json 发布/自检摘要.json
```

命令行计算可使用 `--cli`；窗口版 EXE 不向终端输出，需通过 `--summary-json` 查看结果或错误原因。
