# 低设备要求夹爪抓取成功/失败判定

本仓库打包了 ARX X5 夹爪相关 SDK 提取内容，以及已经在服务器实机验证过的
抓取成功/失败判定流程。

方案目标是设备要求低、部署简单：

- 通过 ARX X5 SDK 读取第 `6` 个关节的夹爪开度、速度、电流。
- 使用 Intel RealSense D435 彩色图像。
- 使用 OpenCV 对小 ROI 和两张基准图做差分判断。
- 将夹爪开度、电流与视觉结果融合。

第一版不依赖 VLM、大模型、GPU 检测器、YOLO、SAM 或 GroundingDINO。

## 目录结构

```text
gripper_sdk/
  gripper_tool.py                 # ARX 夹爪反馈、运动、刚性物体阈值检查
  low_device_grasp_judge.py       # OpenCV + 夹爪反馈融合判定
  auto_find_low_device_rois.py    # 根据成功/失败样本自动搜索视觉 ROI
  visual_grasp_judge.py           # 可选：基于目标 bbox 的视觉判定
  realsense_capture.py            # 按 RealSense 序列号拍单帧图像
  README.md                       # SDK 细节与安全说明
  DESIGN.md                       # 抓取判定设计方案
  VISUAL_JUDGEMENT.md             # 视觉判定流程
  EXPERIMENT_RESULTS.md           # 服务器实机验证数据
  SERVER_COMMANDS.md              # 服务器逐步操作命令
```

## 已验证结果

当前左侧 D435 相机序列号为 `254522074492`。实测可用的低设备视觉参数为：

```text
source_bbox = 100,225,60,60
gripper_bbox = 280,345,60,60
clear_mean_threshold = 0.10
clear_ratio_threshold = 0.40
gripper_mean_threshold = 0.32
gripper_ratio_threshold = 0.85
```

验证结果：

```text
成功样本 trial_001:
  source_clear=true
  gripper_extra=true
  decision=success

失败样本 trial_002_fail:
  source_clear=false
  gripper_extra=false
  decision=failure
```

## 判定逻辑

刚性物体：

```text
闭合后 gripper_pos > 0.5 -> success
否则 -> failure
```

薄物体/柔性物体：

```text
视觉判定 success -> success
视觉判定 failure -> failure
视觉 uncertain 时：
  gripper_current < -0.9 -> maybe_success
  否则 -> failure/uncertain
```

服务器实测中：

```text
空夹闭合：pos ≈ -0.03, current ≈ -0.51
刚性物体夹住：pos ≈ 1.12~1.42, current ≈ -2.00
薄软物体夹住：pos ≈ 0.03~0.05, current ≈ -1.05~-1.24
```

详细数据见 `gripper_sdk/EXPERIMENT_RESULTS.md`。

## 低设备视觉命令示例

```bash
python gripper_sdk/low_device_grasp_judge.py \
  --empty-source calib_low_device/empty_source.jpg \
  --empty-gripper calib_low_device/empty_gripper_lifted.jpg \
  --before trial_001/before.jpg \
  --lifted trial_001/lifted.jpg \
  --source-bbox 100,225,60,60 \
  --gripper-bbox 280,345,60,60 \
  --object-type unknown \
  --clear-mean-threshold 0.10 \
  --clear-ratio-threshold 0.40 \
  --gripper-mean-threshold 0.32 \
  --gripper-ratio-threshold 0.85
```

## 安全注意

服务器实测发现，仅创建 ARX SDK 的 `InterfacesPy(...)` 连接就可能使机械臂回到
SDK 零位；程序退出时还会禁用电机。因此实机部署时应使用常驻控制进程，避免频繁
连接/断开，并在运行前确认运动空间和急停可用。
