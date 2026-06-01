#!/usr/bin/env python3
"""Low-compute grasp judgement using gripper feedback and OpenCV baselines."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

try:
    import cv2  # type: ignore
except ImportError as exc:  # pragma: no cover
    raise SystemExit("OpenCV is required: install python package 'opencv-python' or use the ACT env") from exc


BBox = tuple[int, int, int, int]


def parse_bbox(value: str) -> BBox:
    parts = [int(float(item.strip())) for item in value.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("bbox must be x,y,w,h")
    x, y, w, h = parts
    if w <= 0 or h <= 0:
        raise argparse.ArgumentTypeError("bbox width and height must be positive")
    return x, y, w, h


def clip_bbox(box: BBox, width: int, height: int) -> BBox:
    x, y, w, h = box
    x1 = max(0, min(width, x))
    y1 = max(0, min(height, y))
    x2 = max(0, min(width, x + w))
    y2 = max(0, min(height, y + h))
    if x2 <= x1 or y2 <= y1:
        raise SystemExit(f"bbox {box} is outside image bounds {width}x{height}")
    return x1, y1, x2 - x1, y2 - y1


def load_color(path: str) -> np.ndarray:
    image = cv2.imread(path, cv2.IMREAD_COLOR)
    if image is None:
        raise SystemExit(f"cannot read image: {path}")
    return image


def crop(image: np.ndarray, box: BBox) -> np.ndarray:
    h, w = image.shape[:2]
    x, y, bw, bh = clip_bbox(box, w, h)
    return image[y : y + bh, x : x + bw]


def prepare_roi(image: np.ndarray, box: BBox) -> np.ndarray:
    roi = crop(image, box)
    lab = cv2.cvtColor(roi, cv2.COLOR_BGR2LAB)
    lab = cv2.GaussianBlur(lab, (5, 5), 0)
    return lab


def diff_metrics(reference: np.ndarray, observed: np.ndarray, box: BBox, pixel_threshold: int) -> dict[str, float]:
    if reference.shape[:2] != observed.shape[:2]:
        raise SystemExit(
            f"image sizes differ: reference={reference.shape[1]}x{reference.shape[0]} "
            f"observed={observed.shape[1]}x{observed.shape[0]}"
        )
    ref_roi = prepare_roi(reference, box)
    obs_roi = prepare_roi(observed, box)
    diff = cv2.absdiff(ref_roi, obs_roi)
    per_pixel = np.mean(diff, axis=2)
    return {
        "mean_absdiff": float(np.mean(per_pixel) / 255.0),
        "changed_pixel_ratio": float(np.mean(per_pixel >= pixel_threshold)),
        "p95_absdiff": float(np.percentile(per_pixel, 95) / 255.0),
    }


def is_changed(metrics: dict[str, float], mean_threshold: float, ratio_threshold: float) -> bool:
    return (
        metrics["mean_absdiff"] >= mean_threshold
        or metrics["changed_pixel_ratio"] >= ratio_threshold
    )


def is_clear(metrics: dict[str, float], mean_threshold: float, ratio_threshold: float) -> bool:
    return (
        metrics["mean_absdiff"] <= mean_threshold
        and metrics["changed_pixel_ratio"] <= ratio_threshold
    )


def current_supports_thin_grasp(args: argparse.Namespace) -> bool | None:
    if args.gripper_current is None:
        return None
    absolute = args.gripper_current <= args.thin_current_threshold
    delta = False
    if args.empty_close_current is not None:
        delta = (
            args.gripper_current < args.empty_close_current
            and abs(args.gripper_current - args.empty_close_current) >= args.current_delta_threshold
        )
    return absolute or delta


def judge(args: argparse.Namespace) -> dict[str, Any]:
    empty_source = load_color(args.empty_source)
    empty_gripper = load_color(args.empty_gripper)
    before = load_color(args.before)
    lifted = load_color(args.lifted)

    initial_source = diff_metrics(empty_source, before, args.source_bbox, args.pixel_threshold)
    lifted_source = diff_metrics(empty_source, lifted, args.source_bbox, args.pixel_threshold)
    lifted_gripper = diff_metrics(empty_gripper, lifted, args.gripper_bbox, args.pixel_threshold)

    initial_present = is_changed(initial_source, args.initial_mean_threshold, args.initial_ratio_threshold)
    source_clear = is_clear(lifted_source, args.clear_mean_threshold, args.clear_ratio_threshold)
    gripper_extra = is_changed(lifted_gripper, args.gripper_mean_threshold, args.gripper_ratio_threshold)
    thin_current_ok = current_supports_thin_grasp(args)
    rigid_pos_ok = (
        args.gripper_pos is not None
        and args.gripper_pos >= args.rigid_pos_threshold
    )

    object_type = args.object_type
    if object_type == "rigid" and rigid_pos_ok:
        decision = "success"
        reason = "rigid_gripper_opening_above_threshold"
    elif object_type == "rigid" and args.gripper_pos is not None and not rigid_pos_ok:
        decision = "failure"
        reason = "rigid_gripper_opening_below_threshold"
    elif initial_present and source_clear and gripper_extra:
        decision = "success"
        reason = "source_cleared_and_gripper_differs_from_empty_lifted"
    elif initial_present and source_clear and thin_current_ok is True:
        decision = "success"
        reason = "source_cleared_and_current_supports_thin_grasp"
    elif initial_present and not source_clear and not gripper_extra:
        decision = "failure"
        reason = "source_not_cleared_and_gripper_matches_empty_lifted"
    elif thin_current_ok is False and not source_clear:
        decision = "failure"
        reason = "source_not_cleared_and_current_does_not_support_grasp"
    else:
        decision = "uncertain"
        reason = "low_compute_evidence_incomplete"

    return {
        "decision": decision,
        "reason": reason,
        "metrics": {
            "initial_source_vs_empty": initial_source,
            "lifted_source_vs_empty": lifted_source,
            "lifted_gripper_vs_empty": lifted_gripper,
            "initial_present": initial_present,
            "source_clear": source_clear,
            "gripper_extra": gripper_extra,
            "rigid_pos_ok": rigid_pos_ok,
            "thin_current_ok": thin_current_ok,
        },
        "inputs": {
            "object_type": object_type,
            "gripper_pos": args.gripper_pos,
            "gripper_current": args.gripper_current,
            "empty_close_current": args.empty_close_current,
            "source_bbox_xywh": list(args.source_bbox),
            "gripper_bbox_xywh": list(args.gripper_bbox),
        },
        "thresholds": {
            "pixel_threshold": args.pixel_threshold,
            "initial_mean_threshold": args.initial_mean_threshold,
            "initial_ratio_threshold": args.initial_ratio_threshold,
            "clear_mean_threshold": args.clear_mean_threshold,
            "clear_ratio_threshold": args.clear_ratio_threshold,
            "gripper_mean_threshold": args.gripper_mean_threshold,
            "gripper_ratio_threshold": args.gripper_ratio_threshold,
            "rigid_pos_threshold": args.rigid_pos_threshold,
            "thin_current_threshold": args.thin_current_threshold,
            "current_delta_threshold": args.current_delta_threshold,
        },
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Low-compute grasp success judgement")
    parser.add_argument("--empty-source", required=True, help="Source ROI with target removed")
    parser.add_argument("--empty-gripper", required=True, help="Lifted empty gripper reference image")
    parser.add_argument("--before", required=True, help="Image before grasp, target at source")
    parser.add_argument("--lifted", required=True, help="Image after close and lift")
    parser.add_argument("--source-bbox", required=True, type=parse_bbox, help="Source ROI as x,y,w,h")
    parser.add_argument("--gripper-bbox", required=True, type=parse_bbox, help="Lifted gripper ROI as x,y,w,h")
    parser.add_argument("--object-type", choices=["rigid", "thin", "unknown"], default="unknown")
    parser.add_argument("--gripper-pos", type=float, help="Closed gripper joint_pos[6]")
    parser.add_argument("--gripper-current", type=float, help="Closed gripper joint_current[6]")
    parser.add_argument("--empty-close-current", type=float, default=-0.52)
    parser.add_argument("--pixel-threshold", type=int, default=20)
    parser.add_argument("--initial-mean-threshold", type=float, default=0.06)
    parser.add_argument("--initial-ratio-threshold", type=float, default=0.12)
    parser.add_argument("--clear-mean-threshold", type=float, default=0.06)
    parser.add_argument("--clear-ratio-threshold", type=float, default=0.12)
    parser.add_argument("--gripper-mean-threshold", type=float, default=0.06)
    parser.add_argument("--gripper-ratio-threshold", type=float, default=0.12)
    parser.add_argument("--rigid-pos-threshold", type=float, default=0.5)
    parser.add_argument("--thin-current-threshold", type=float, default=-0.9)
    parser.add_argument("--current-delta-threshold", type=float, default=0.35)
    parser.add_argument("--output", help="Optional JSON output path")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    result = judge(args)
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    print(payload)
    if args.output:
        Path(args.output).write_text(payload + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
