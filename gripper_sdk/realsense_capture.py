#!/usr/bin/env python3
"""Capture one color frame from a RealSense camera by serial number."""

from __future__ import annotations

import argparse
from pathlib import Path
import time

import cv2
import numpy as np
import pyrealsense2 as rs


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Capture a RealSense color frame")
    parser.add_argument("--serial", required=True, help="RealSense serial number")
    parser.add_argument("--output", required=True, help="Output image path")
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--warmup", type=int, default=30, help="Frames discarded before capture")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    output = Path(args.output).expanduser()
    output.parent.mkdir(parents=True, exist_ok=True)

    pipeline = rs.pipeline()
    config = rs.config()
    config.enable_device(args.serial)
    config.enable_stream(rs.stream.color, args.width, args.height, rs.format.bgr8, args.fps)

    try:
        pipeline.start(config)
        frames = None
        for _ in range(args.warmup):
            frames = pipeline.wait_for_frames(3000)
        color_frame = frames.get_color_frame() if frames else None
        if not color_frame:
            raise RuntimeError(f"No color frame from RealSense serial {args.serial}")
        image = np.asanyarray(color_frame.get_data())
        if not cv2.imwrite(str(output), image):
            raise RuntimeError(f"Failed to write {output}")
    finally:
        try:
            pipeline.stop()
        except Exception:
            pass
        time.sleep(0.2)

    print(f"saved={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
