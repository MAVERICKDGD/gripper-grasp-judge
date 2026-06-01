# 服务器实机验证记录（2026-05-27）

## 环境

- Ubuntu 22.04.5, `x86_64`, ROS2 Humble。
- 左侧 ARX X5 连接于 `can1`，末端类型 `x5` / `arm_end_type:=0`。
- SDK 使用 `/usr/bin/python3` (`Python 3.10.12`) 加载厂商 pybind 模块。

## 关键安全发现

- 创建 `arx.InterfacesPy("bimanual/script/x5.urdf", "can1", 0)` 即使不调用
  `arx_x()` 或任何设定命令，也会使左臂回到 SDK 零位。
- SDK 程序退出时输出 `DisableMotor`，不能假设退出后仍保持姿态。
- 夹爪控制需先进入关节位置控制模式：先保持 6 个臂关节，再调用
  `set_arm_status(5)`，之后 `set_catch()` 才在本次试验中明显生效。
- 后续采集/部署应采用单一常驻控制进程，保持观察/工作姿态，避免反复连接。

## 实测反馈

采样信号均为 SDK 原始量，夹爪索引为 `6`。

| 场景 | 稳定 `gripper_pos` | 稳定 `gripper_current` | 观察结果 |
| --- | ---: | ---: | --- |
| 完全张开，目标 `4.0` | `3.885329` | `0.109890` | 可放入测试物体 |
| 空夹闭合，第 1 次 | `-0.019455` | `-0.652015` | 完全闭合 |
| 空夹闭合，第 2 次 | `-0.036621` | `-0.515263` | 完全闭合 |
| 空夹闭合，第 3 次 | `-0.036621` 至 `-0.037003` | `-0.510379` 至 `-0.515263` | 完全闭合 |
| 刚性物体，第 1 次 | `1.123446` | `-2.000000` 至 `-2.004884` | 夹住 |
| 刚性物体，第 2 次 | `1.415275` | `-2.000000` 至 `-2.004884` | 夹住 |
| 薄软物体，第 1 次 | `0.054170` | `-1.242979` | 夹住 |
| 薄软物体，第 2 次 | `0.030900` | `-1.052503` | 夹住 |

## 初步结论

- `gripper_pos` 会随实际夹爪张开和抓住刚性物体明显变化，满足刚性物体
  “闭合后剩余开度大于标定阈值即抓住”的接口前提。
- 当前刚性样本与空夹基准间隔很大；部署阈值仍需使用更多物体、更多次重复标定。
- 薄软物体的 `gripper_pos` 接近空夹，仅靠开度容易受噪声和厚度影响。
- 薄软物体的电流绝对值在本轮试验中高于空夹，可作为辅助特征；主判据仍建议使用
  抬起后的视觉确认。

## 低设备视觉判定（2026-06-01）

左侧 D435 `254522074492` 完成无 VLM 视觉验证：

- 使用 `empty_source.jpg` 和 `empty_gripper_lifted.jpg` 两张基准图。
- 使用小 ROI 而不是整物体大 ROI：
  - `source_bbox = 100,225,60,60`
  - `gripper_bbox = 280,345,60,60`
- 调整阈值：
  - `clear_mean_threshold = 0.10`
  - `clear_ratio_threshold = 0.40`
  - `gripper_mean_threshold = 0.32`
  - `gripper_ratio_threshold = 0.85`

验证结果：

```text
trial_001:
  initial_present=true
  source_clear=true
  gripper_extra=true
  decision=success

trial_002_fail:
  initial_present=true
  source_clear=false
  gripper_extra=false
  decision=failure
```

结论：项目默认方案不需要 VLM/GPU；RealSense + OpenCV 小 ROI + 夹爪开度/电流
即可完成第一版抓取成功/失败判定。
