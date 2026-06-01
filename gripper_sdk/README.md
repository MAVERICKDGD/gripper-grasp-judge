# ARX X5 夹爪最小 SDK 与抓取判定实验

本目录由完整 `ARX_X5-main` 提取，仅保留夹爪反馈/位置控制实验所需部分。原 SDK
并不存在独立的“夹爪设备”接口：夹爪由 X5 接口作为第 7 个执行器返回。

## 已确认的 SDK 能力

- Python 绑定提供 `set_catch()`、`get_joint_positions()`、
  `get_joint_velocities()` 和 `get_joint_currents()`。
- 底层状态数组长度为 7；`joint_pos[6]`、`joint_vel[6]` 与
  `joint_current[6]` 对应夹爪。
- ROS2 原控制器以 10 ms 定时器发布上述 7 维反馈，说明 SDK 设计支持实时读取。
- 2026-05-27 服务器实测确认夹爪反馈会随开合实时变化；实验数据见
  `EXPERIMENT_RESULTS.md`。

注意：`joint_pos[6]` 是 SDK 原始关节量，不应在标定前直接称为毫米开度。
更重要的是，服务器实测中仅创建 `InterfacesPy(...)` 连接就会使左臂运动至
SDK 零位，程序退出还会禁用电机；本工具的任何硬件连接都不是无动作查询。

## 目录

```text
gripper_tool.py                 # 只读反馈、发送夹爪位置、刚性阈值检查
visual_grasp_judge.py           # 抬起后视觉确认抓取是否成功
low_device_grasp_judge.py       # 无 VLM/GPU 的开度、电流、OpenCV 基准图融合判定
auto_find_low_device_rois.py    # 用成功/失败样本自动搜索轻量视觉 ROI
realsense_capture.py            # 按 RealSense 序列号拍单帧彩色图
scripts/run_gripper_tool.sh     # 设置动态库路径并运行工具
scripts/build_binding.sh        # Python/架构不匹配时重编译绑定
vendor/python/                  # x86_64 CPython 3.10 预编译绑定
vendor/lib/                     # 厂商重编译头文件
vendor/runtime/{x86_64,aarch64} # 按服务器架构选择的厂商底层库
vendor/model/                   # 厂商接口初始化需要的 URDF
vendor/can/arx_can.rules        # 原 SDK 的 CAN udev 规则参考
vendor/ros2_reference/          # 夹爪状态发布/力矩路径的原控制器源码证据
DESIGN.md                       # 抓取成功/失败判定方案
VISUAL_JUDGEMENT.md             # 视觉判定输入、命令与融合策略
SERVER_COMMANDS.md              # 服务器检测和实机操作步骤
```

## 工具原则

`monitor` 不调用夹爪命令，但 SDK 初始化仍会使机械臂回零，因此必须确认该动作安全：

```bash
./scripts/run_gripper_tool.sh monitor --can can1 --model x5 --seconds 5 \
  --acknowledge-home-motion
```

不要与正在访问同一 CAN 口的 ROS2/其他控制程序同时运行；连接前清空运动范围并
保持急停可用。

`move` 和 `rigid-check` 必须显式加入 `--enable-motion` 才发送夹爪命令。
所有会连接硬件的子命令还必须加入 `--acknowledge-home-motion`。
首次运动前必须确认 CAN 口、末端型号、闭合方向和安全空间，具体按
`SERVER_COMMANDS.md` 分阶段执行。
