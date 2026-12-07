# CiA402 轴跟随误差补偿到振镜的思路

## 目标

在联动系统中，机械轴通常由 CiA402 伺服驱动器闭环控制，振镜由 EtherCAT 从站或本地 MCU 输出 XY2-100 / 模拟量等高速指令。两者的动态特性差异很大：机械轴惯量大、响应慢，振镜带宽高、行程小。如果主站只按理论轨迹同时下发机械轴位置和振镜位置，机械轴实际位置会滞后于目标位置，工件坐标系相对光斑坐标系产生偏差。

CiA402 的跟随误差可以用来估计这种偏差，并把偏差补偿到振镜指令里，使光斑相对工件的位置尽量接近规划轨迹。

## 跟随误差的来源

CiA402 轴通常可以通过对象字典获得以下量：

- `0x607A Target position`：目标位置。
- `0x6064 Position actual value`：实际位置。
- `0x60F4 Following error actual value`：驱动器内部计算的跟随误差。
- `0x606C Velocity actual value`：实际速度，可用于预测和滤波。
- `0x6041 Statusword`：轴状态和故障状态。

跟随误差本质上表示：

```text
following_error = target_position - actual_position
```

有些驱动器的 `0x60F4` 符号方向、单位和内部延迟不完全一致，实际接入时必须用低速单轴运动验证：给机械轴正向阶跃或斜坡，观察 `target - actual` 与 `0x60F4` 的符号是否一致。

## 补偿的核心关系

假设机械轴为平台轴，振镜负责在平台坐标系上叠加小范围高速扫描。规划期望的光斑位置为：

```text
spot_world_cmd = axis_target + galvo_nominal
```

机械轴实际位置为：

```text
axis_actual = axis_target - following_error
```

如果振镜仍输出 `galvo_nominal`，实际光斑相对世界坐标为：

```text
spot_world_actual = axis_actual + galvo_nominal
                  = axis_target - following_error + galvo_nominal
```

为了让实际光斑回到规划位置，需要把机械轴少走的部分补到振镜上：

```text
galvo_cmd = galvo_nominal + following_error
```

所以最基础的补偿原则是：机械轴正向落后多少，振镜在同一物理方向上补多少。

如果系统中振镜坐标和机械轴坐标方向相反，或者经过旋转、缩放、镜像，则需要矩阵变换：

```text
galvo_comp = K_axis_to_galvo * following_error_axis
galvo_cmd  = galvo_nominal + galvo_comp
```

其中 `K_axis_to_galvo` 至少包含：

- 轴编码器单位到毫米的比例。
- 机械坐标到振镜坐标的方向符号。
- X/Y 轴之间的安装旋转或耦合。
- 振镜毫米坐标到 DAC、XY2-100 或内部定点单位的比例。

## 多轴补偿模型

对于二维平台轴 `X/Y` 和二维振镜 `Gx/Gy`，推荐统一成矩阵形式：

```text
e_axis = [e_x, e_y]^T
g_nom  = [g_x_nom, g_y_nom]^T

g_cmd = g_nom + M * e_axis
```

`M` 是 2x2 标定矩阵：

```text
M = [ mx_x  mx_y
      my_x  my_y ]
```

理想正交安装时，`M` 接近对角矩阵：

```text
M = [ kx   0
      0    ky ]
```

如果振镜坐标系相对平台坐标系有旋转角 `theta`，则可以写成：

```text
M = S_galvo * R(theta) * S_axis
```

其中 `S_axis` 把 CiA402 轴单位转换为毫米，`R(theta)` 表示坐标旋转，`S_galvo` 把毫米转换为振镜输出单位。

## 实时数据流

推荐的数据流如下：

```text
主站轨迹规划
  -> CiA402 目标位置 PDO
  -> 机械轴驱动器
  -> CiA402 实际位置 / 跟随误差 PDO
  -> 主站或振镜从站补偿计算
  -> 振镜目标位置 PDO
  -> 振镜输出
```

补偿可以放在两个位置：

1. 主站侧补偿  
   主站读取机械轴跟随误差，计算补偿后的振镜目标，再通过 PDO 发给振镜从站。优点是逻辑集中，调试方便。缺点是补偿多经过一个 EtherCAT 周期，延迟更大。

2. 振镜从站侧补偿  
   主站把机械轴跟随误差或实际位置通过 PDO 发给振镜从站，振镜从站在本地实时计算 `galvo_cmd`。优点是可控延迟低，适合高速振镜。缺点是从站对象字典和固件逻辑更复杂。

对于振镜控制，优先建议从站侧补偿：主站周期性发送 `galvo_nominal` 和机械轴误差，STM32 从站在同一个控制周期内完成滤波、限幅、单位转换和输出更新。

## 延迟补偿

直接使用 `0x60F4` 会遇到一个问题：读到的跟随误差对应的是过去某个 EtherCAT 周期的状态，而振镜输出作用在未来。机械轴速度越高，这个延迟造成的误差越明显。

可以加入一阶预测：

```text
e_pred = e_now + v_error * T_delay
```

如果没有可靠的误差速度，可以用机械轴实际速度与目标速度估计：

```text
v_error = v_target - v_actual
e_pred  = e_now + v_error * T_delay
```

`T_delay` 包括：

- CiA402 驱动器采样和对象更新延迟。
- EtherCAT 主站周期。
- 振镜从站接收 PDO 到实际输出的延迟。
- 振镜自身响应延迟。

初期可以先设置：

```text
T_delay = 1 到 2 个 EtherCAT 周期
```

然后通过示波器、位置采样或加工轨迹误差逐步调参。

## 滤波与限幅

跟随误差不能无条件直接叠加到振镜。原因是 CiA402 误差中可能包含量化噪声、驱动器估计噪声、通讯抖动以及机械共振分量。振镜带宽高，如果直接跟随这些高频成分，可能引入振镜抖动。

推荐补偿链路：

```text
following_error
  -> 符号和单位转换
  -> 延迟预测
  -> 低通滤波
  -> 死区处理
  -> 限幅和斜率限制
  -> 叠加到 galvo_nominal
```

低通滤波可用一阶 IIR：

```text
e_filt[k] = e_filt[k-1] + alpha * (e_pred[k] - e_filt[k-1])
alpha = Ts / (tau + Ts)
```

其中 `Ts` 是 EtherCAT 周期，`tau` 是滤波时间常数。`tau` 不能太大，否则补偿滞后；也不能太小，否则振镜会吃进高频噪声。

限幅必须按振镜可用视场设置：

```text
galvo_comp = clamp(galvo_comp, -comp_max, +comp_max)
galvo_cmd  = clamp(galvo_nominal + galvo_comp, galvo_min, galvo_max)
```

如果补偿量长期接近限幅，说明机械轴跟随误差已经超出振镜可补范围，应该降低轨迹加速度、速度，或提高机械轴伺服性能，而不是继续放大振镜补偿。

## EtherCAT PDO 建议

机械轴到补偿逻辑至少需要：

- 机械轴实际位置。
- 机械轴跟随误差。
- 机械轴实际速度。
- CiA402 状态字。

振镜从站建议暴露：

- `galvo_nominal_x/y`：未补偿的规划振镜位置。
- `axis_following_error_x/y`：机械轴跟随误差。
- `axis_actual_velocity_x/y`：机械轴实际速度，可选。
- `comp_enable`：补偿使能。
- `comp_gain_x/y` 或 2x2 矩阵参数。
- `comp_limit_x/y`：最大补偿量。
- `galvo_cmd_x/y`：补偿后的实际输出，可作为 TxPDO 反馈。

这样调试时可以同时记录名义振镜位置、跟随误差、补偿量和最终振镜输出，便于判断符号、比例和延迟是否正确。

## 状态机与安全条件

只有在以下条件同时满足时才允许补偿：

- CiA402 机械轴处于 Operation Enabled。
- 机械轴没有 Following Error Fault。
- 振镜从站处于 OP。
- 振镜输出没有超限。
- 主站轨迹处于同步运行状态。

当机械轴报警、EtherCAT 丢帧、补偿输入超时或振镜输出超限时，补偿应平滑退出：

```text
galvo_comp -> 0
galvo_cmd  -> galvo_nominal
```

不要在故障瞬间把补偿量直接清零，否则振镜位置会产生跳变。应使用斜率限制或短时间淡出。

## 调试步骤

1. 单轴低速验证符号  
   让机械 X 轴正向运动，观察跟随误差为正时，振镜补偿是否让光斑向同一世界方向移动。

2. 验证单位比例  
   人为注入固定跟随误差，例如等效 `+0.1 mm`，检查振镜实际偏移是否为 `+0.1 mm`。

3. 关闭预测，只开低通和限幅  
   先验证静态和低速动态效果，避免预测参数掩盖基础符号错误。

4. 提高速度后加入延迟预测  
   比较轨迹前后沿误差，调整 `T_delay`。

5. 联动轨迹记录  
   同时记录 `axis_target`、`axis_actual`、`following_error`、`galvo_nominal`、`galvo_comp`、`galvo_cmd`。

6. 设置保护阈值  
   当跟随误差超过振镜可补偿范围或超过工艺允许范围时，停止补偿并报警。

## 对当前振镜从站固件的落点

在 STM32 振镜 EtherCAT 从站中，可以把补偿逻辑放在 PDO 数据解析之后、振镜输出刷新之前：

```text
PDO Rx 更新
  -> 读取 galvo_nominal
  -> 读取 axis_following_error
  -> compensation_update()
  -> galvo_set_target(galvo_cmd)
  -> XY2-100 / DAC 输出
```

建议在对象字典中增加补偿相关参数，默认关闭补偿。固件启动后保持 `comp_enable = false`，由主站确认轴状态、同步状态和标定参数后再打开。

核心伪代码：

```c
if (comp_enable && axis_ok && galvo_ok && pdo_fresh) {
    e_axis = read_following_error();
    e_mm = axis_unit_to_mm(e_axis);
    e_pred = e_mm + (v_target - v_actual) * delay_s;
    e_filt = low_pass(e_pred);
    comp = matrix_mul(M, e_filt);
    comp = clamp_and_slew_limit(comp);
    galvo_cmd = galvo_nominal + comp;
} else {
    comp = slew_to_zero(comp);
    galvo_cmd = galvo_nominal + comp;
}

galvo_cmd = clamp_to_field(galvo_cmd);
galvo_output(galvo_cmd);
```

## 结论

CiA402 跟随误差补偿到振镜的本质，是把机械轴未能及时完成的位移，按坐标变换和单位比例转成振镜的小范围快速偏移。基础公式很简单：

```text
galvo_cmd = galvo_nominal + M * following_error_axis
```

真正决定效果的是符号标定、单位换算、延迟预测、滤波限幅和故障退出策略。工程上应先做低速静态验证，再逐步加入动态预测，最后用联动轨迹数据闭环调整参数。
