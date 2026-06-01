# Low-Device Gripper Grasp Judgement

This repository packages the ARX X5 gripper-only SDK extraction and the
grasp success/failure judgement workflow validated on the server.

The intended deployment path is deliberately low-compute:

- ARX X5 gripper feedback from SDK joint index `6`.
- Intel RealSense D435 color images.
- OpenCV ROI comparison with two calibration images.
- Optional fusion with gripper opening and current.

No VLM, GPU detector, YOLO, SAM, or GroundingDINO is required for the first
usable version.

## Contents

```text
gripper_sdk/
  gripper_tool.py                 # ARX feedback, motion, rigid-object check
  low_device_grasp_judge.py       # OpenCV + gripper feedback judgement
  auto_find_low_device_rois.py    # ROI search from success/failure examples
  visual_grasp_judge.py           # Optional bbox-based visual judge
  realsense_capture.py            # Capture D435 image by serial number
  README.md                       # SDK details and safety notes
  DESIGN.md                       # Judgement design
  VISUAL_JUDGEMENT.md             # Visual judgement workflow
  EXPERIMENT_RESULTS.md           # Server validation data
  SERVER_COMMANDS.md              # Step-by-step server commands
```

## Validated Result

The current validated low-device visual parameters for the left D435
`254522074492` are:

```text
source_bbox = 100,225,60,60
gripper_bbox = 280,345,60,60
clear_mean_threshold = 0.10
clear_ratio_threshold = 0.40
gripper_mean_threshold = 0.32
gripper_ratio_threshold = 0.85
```

See `gripper_sdk/EXPERIMENT_RESULTS.md` for the measured gripper opening,
current, and visual success/failure trials.

