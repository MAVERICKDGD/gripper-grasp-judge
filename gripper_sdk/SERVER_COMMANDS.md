# 服务器检查与夹爪操作命令

以下命令在连接夹爪的服务器终端执行，并把输出发回。不要同时启动 ROS2 控制器和
Python 工具访问同一个 CAN 口。

先把本目录在服务器上的路径记为：

```bash
export GRIPPER_DIR=/path/to/gripper_sdk
cd "$GRIPPER_DIR"
```

## A. 只检查环境，不运动

```bash
date
uname -m
cat /etc/os-release | sed -n '1,8p'
python3 --version
ls -l /dev/arxcan* /dev/ttyACM* /dev/ttyUSB* 2>/dev/null || true
ip -details link show type can 2>/dev/null || true
ps -ef | grep -E 'slcand|ros2|X5Controller|arx' | grep -v grep || true
ls -l "$GRIPPER_DIR/vendor/python" "$GRIPPER_DIR/vendor/runtime/"*
```

如果已有 ROS2 控制器在运行，先只查状态话题，不运行 Python SDK：

```bash
source /opt/ros/humble/setup.bash 2>/dev/null || true
ros2 topic list | grep -E 'arm_status|arm_cmd' || true
ros2 topic echo --once /arm_status
ros2 topic hz /arm_status
```

在 `/arm_status` 输出中，请关注 `joint_pos`、`joint_vel`、`joint_cur` 数组的第
7 项；它就是夹爪反馈。`ros2 topic hz` 看到频率后按 `Ctrl-C` 停止。

## B. 未运行控制器时配置 CAN

先依据 A 段输出确定设备名和要使用的接口名。原单臂示例通常使用
`/dev/arxcan1` 对应 `can1`；不要盲猜设备。

```bash
sudo apt-get install -y can-utils
sudo slcand -o -c -s8 /dev/arxcan1 can1
sudo ip link set can1 up
ip -details -statistics link show can1
```

若接口已经存在且为 `UP`，不要重复运行 `slcand`。确认总线有数据但不解码：

```bash
timeout 3 candump can1
```

## C. 验证 Python 绑定可加载

预编译绑定要求 `x86_64` 和 Python `3.10`。先仅导入，不连接、不运动：

```bash
cd "$GRIPPER_DIR"
export LD_LIBRARY_PATH="$GRIPPER_DIR/vendor/runtime/x86_64:${LD_LIBRARY_PATH:-}"
export PYTHONPATH="$GRIPPER_DIR/vendor/python:${PYTHONPATH:-}"
python3 -c 'import arx_x5_python as a; print("binding_ok", hasattr(a.InterfacesPy, "set_catch"), hasattr(a.InterfacesPy, "get_joint_positions"), hasattr(a.InterfacesPy, "get_joint_currents"))'
```

若 Python 或 CPU 架构不匹配，需要服务器已有 ROS/KDL 与 pybind11 开发环境后重编译：

```bash
cd "$GRIPPER_DIR"
./scripts/build_binding.sh
```

## D. 夹爪反馈采集（初始化会运动）

服务器实测确认：即使工具不调用运动命令，厂商 SDK 初始化也会驱动机械臂回到其
零位，退出时还可能禁用电机。确保没有其他进程占用同一 CAN 接口，零位路径安全，
且保持急停可用。`--model` 按实际末端选用
`x5`、`x5_master` 或 `x5_2025`：

```bash
cd "$GRIPPER_DIR"
./scripts/run_gripper_tool.sh monitor --can can1 --model x5 --seconds 5 --hz 20 \
  --output idle.csv --acknowledge-home-motion
```

请发回终端输出与 `idle.csv` 前几行：

```bash
head -n 10 idle.csv
```

## E. 小步动作确认开闭方向

只有在急停可用、夹爪周围无障碍且 D 段反馈正常后执行。厂商示例中负方向为闭合、
正方向为张开，但仍须实机确认。下面目标是原始 SDK 单位：

```bash
./scripts/run_gripper_tool.sh move --can can1 --model x5 --target 0.2 --seconds 2 --hz 20 --output target_pos_0p2.csv --acknowledge-home-motion --enable-motion
./scripts/run_gripper_tool.sh move --can can1 --model x5 --target 0.0 --seconds 2 --hz 20 --output target_zero.csv --acknowledge-home-motion --enable-motion
```

观察实际开闭方向后，再逐步测试闭合目标，例如：

```bash
./scripts/run_gripper_tool.sh move --can can1 --model x5 --target -0.2 --seconds 2 --hz 20 --output target_neg_0p2.csv --acknowledge-home-motion --enable-motion
```

不要直接发送大幅度未知目标。

## F. 刚性物体阈值试验

先用空夹闭合和已知宽度刚性块获得稳定位置分布，确定闭合目标
`CLOSE_TARGET` 和开度阈值 `OPEN_THRESHOLD`。如果验证为数值越大代表物理开度越大：

```bash
./scripts/run_gripper_tool.sh rigid-check --can can1 --model x5 \
  --close-target CLOSE_TARGET --threshold OPEN_THRESHOLD \
  --seconds 2 --settle 0.8 --hz 50 --output rigid_trial.csv \
  --acknowledge-home-motion --enable-motion
```

若实际方向相反，加入：

```bash
--open-direction less
```

柔性/薄物体阶段先用 `move` 或上层抓取程序记录同样的 CSV，并同时保存抬起后的相机
图像；在视觉链路接入前，不应把开度阈值结果当作柔性物体成功标签。
