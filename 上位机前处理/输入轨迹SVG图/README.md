# 长条形 SVG 轨迹测试素材

从网上选取的 6 张横向长条纯矢量图，下载日期：2026-11-13。打开 [预览.html](预览.html) 可集中查看，点击文件名可打开原始 SVG。

| 文件 | 原始宽高比 | 特征 | 作者 / 来源 |
| --- | ---: | --- | --- |
| [01_菱形折线长条.svg](01_菱形折线长条.svg) | 8.47:1 | 直线、尖角、对称轮廓；建议首先转换此图。 | [kobes · Ornamental Divider](https://openclipart.org/detail/226338/ornamental-divider) |
| [02_细菱形超长条.svg](02_细菱形超长条.svg) | 21.19:1 | 很窄的折线长条，可用于大横向跨度轨迹。 | [kobes · Slim ornamental divider](https://openclipart.org/detail/226339/slim-ornamental-divider) |
| [03_圆弧中环超长条.svg](03_圆弧中环超长条.svg) | 23.88:1 | 两端渐细、中央圆环，包含直线和曲线。 | [IceHand · Ornamental Divider / Englische Linie](https://openclipart.org/detail/201868/ornamental-divider-englische-linie-fix) |
| [04_连续卷草长条.svg](04_连续卷草长条.svg) | 8.64:1 | 重复回环曲线，可用于连续曲率变化的轨迹。 | [molumen · filigree](https://openclipart.org/detail/1530/filigree) |
| [05_对称复合花纹长条.svg](05_对称复合花纹长条.svg) | 11.68:1 | 多组独立轮廓、直线和曲线组合。 | [GDJ · Fancy Decorative Divider](https://openclipart.org/detail/309004/fancy-decorative-divider) |
| [06_凯尔特编织长条.svg](06_凯尔特编织长条.svg) | 4.08:1 | 复杂密集轮廓，含裁剪定义；适合后续复杂轨迹测试。 | [j4p4n · Decorative Divider](https://openclipart.org/detail/342191/decorative-divider) |

## 来源和授权

图形均下载自 Openclipart，保留下载所得 SVG 原始字节，没有拉伸、重画或转为位图。
Openclipart 的[授权说明](https://openclipart.org/share)将站内作品发布为公共领域 / [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)。
每张图的原作品页面、作者、实际下载地址、下载日期和 SHA-256 校验值保存在 [sources.json](sources.json)。

## 用于本项目

- 这些图主要使用黑色填充的闭合轮廓，不是单线连续走笔轨迹。一个 SVG `<path>` 也可能包含多个不连续子路径。
- 当前 `../轨迹分解算法/源代码/position_velocity_joint_mpc_split_demo.py` 读取 NC/G-code，尚不直接导入 SVG。
- 转换时先选择轮廓描边或填充扫描，展开变换和裁剪，将曲线按精度离散为直线，再生成 G0/G1 轨迹及出光状态。描边加工应沿矢量轮廓走线；黑色区域不会自动变成填充扫描线。
- 宽高比来自原始画布尺寸，不是毫米尺寸。加工前应按实际行程等比缩放并设置原点，确认空移段与加工段。
- 建议先用 `01`、`02` 检查折线，再用 `03`、`04` 检查曲线，最后用 `05`、`06` 检查多轮廓和复杂图形。

## 重新下载

在项目根目录执行 `python agent/tools/collect_strip_svg.py`，需要 `pymupdf`。脚本会检查 SVG XML、外部资源及渲染结果；如果目标 SVG 已被本地修改，会停止覆盖。
