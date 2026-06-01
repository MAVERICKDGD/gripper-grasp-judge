# 视觉抓取判定

视觉判定用于补足薄物体/柔性物体场景：这类物体闭合后 `gripper_pos` 可能接近空夹，
不能只靠开度阈值判定。

当前左侧抓取判定使用 Intel RealSense D435：

```text
left_camera_serial = 254522074492
```

## 输入

一次视觉复核至少需要：

- `before_image`：抓取前、目标仍在桌面上的图像。
- `lifted_image`：闭合并安全抬起后的图像。
- `source_bbox`：抓取前目标所在区域，格式 `x,y,w,h`。
- `gripper_bbox`：抬起后夹爪附近区域，格式 `x,y,w,h`。

推荐额外输入：

- `target_after_bbox`：VLM/检测器在抬起图像中找到的目标框。
- `target_after_conf`：该目标框置信度。
- `source_after_target_bbox`：抬起后目标仍在桌面源区域的检测框；若存在，通常判失败。

## 左侧相机拍图

服务器 ACT 环境已验证可导入 `pyrealsense2`。左侧相机拍单帧示例：

```bash
python gripper_sdk/realsense_capture.py \
  --serial 254522074492 \
  --output before.jpg
```

抓取动作前保存 `before.jpg`，闭合并抬起后保存 `lifted.jpg`，再调用视觉判定脚本。

## 判定原则

强成功证据：

```text
抬起后目标框与夹爪 ROI 明显重叠
并且源区域发生变化，或未再检测到目标留在源区域
```

强失败证据：

```text
抬起后目标仍在源区域
且夹爪 ROI 内没有目标检测框
```

仅图像差分属于弱证据，因为机械臂和夹爪本身运动也会造成变化。脚本默认不会仅凭差分
判成功；需要实验阶段临时使用时显式加 `--allow-diff-only-success`。

## 命令示例

有 VLM/检测框时：

```bash
python3 gripper_sdk/visual_grasp_judge.py \
  --before before.jpg \
  --after lifted.jpg \
  --source-bbox 320,240,90,70 \
  --gripper-bbox 260,120,220,180 \
  --target-after-bbox 310,150,75,60 \
  --target-after-conf 0.86
```

若抬起后检测器发现目标仍在桌面源区域：

```bash
python3 gripper_sdk/visual_grasp_judge.py \
  --before before.jpg \
  --after lifted.jpg \
  --source-bbox 320,240,90,70 \
  --gripper-bbox 260,120,220,180 \
  --source-after-target-bbox 318,242,92,68 \
  --source-after-conf 0.91
```

没有 VLM 框、只做差分探索时：

```bash
python3 gripper_sdk/visual_grasp_judge.py \
  --before before.jpg \
  --after lifted.jpg \
  --source-bbox 320,240,90,70 \
  --gripper-bbox 260,120,220,180 \
  --allow-diff-only-success
```

## 低设备要求版本

若服务器没有 VLM/检测器，使用 `low_device_grasp_judge.py`。该脚本只依赖 OpenCV，
通过两张基准图降低机械臂运动和光照变化造成的误判：

- `empty_source.jpg`：目标从桌面源区域移走后的空背景。
- `empty_gripper_lifted.jpg`：夹爪处在抬起观察姿态、但没有夹物体。

判定时比较三组 ROI：

```text
before source vs empty_source        -> 抓取前目标确实存在
lifted source vs empty_source        -> 抬起后源区域是否清空
lifted gripper vs empty_gripper      -> 抬起后夹爪区域是否多了物体
```

示例：

```bash
python3 gripper_sdk/low_device_grasp_judge.py \
  --empty-source calib_low_device/empty_source.jpg \
  --empty-gripper calib_low_device/empty_gripper_lifted.jpg \
  --before trial_001/before.jpg \
  --lifted trial_001/lifted.jpg \
  --source-bbox 170,55,360,410 \
  --gripper-bbox 150,50,410,430 \
  --object-type thin \
  --gripper-current -1.05
```

2026-06-01 左侧 D435 实测后，低设备版本首组可用参数为：

```text
source_bbox = 100,225,60,60
gripper_bbox = 280,345,60,60
clear_mean_threshold = 0.10
clear_ratio_threshold = 0.40
gripper_mean_threshold = 0.32
gripper_ratio_threshold = 0.85
```

验证样本：

```text
trial_001 success:
  source_clear=true, gripper_extra=true -> success

trial_002_fail:
  source_clear=false, gripper_extra=false -> failure
```

该版本不需要 GPU，适合作为项目默认落地方案；VLM 只作为后续增强。

脚本输出 JSON，核心字段为：

```json
{
  "decision": "success | failure | uncertain",
  "reason": "...",
  "metrics": {
    "source_changed": true,
    "target_in_gripper": true
  }
}
```

## 与夹爪反馈融合

推荐融合策略：

| VLM 物体类型 | 主判据 | 辅助判据 |
| --- | --- | --- |
| 刚性物体 | 闭合后 `gripper_pos > T_open` | 抬起后视觉确认是否掉落 |
| 薄/柔性物体 | 抬起后视觉确认 | `gripper_current` 相对空夹增大 |
| 未知/低置信度 | 抬起后视觉确认 | 开度、电流都只作日志 |

本轮服务器实测中，空夹电流约 `-0.51`，薄物体夹住时约 `-1.05 ~ -1.24`，
说明电流对薄物体有辅助价值；但阈值必须用更多样本重新标定。
