#!/usr/bin/env python3
"""Visual grasp confirmation from pre-grasp and lifted images.

The strongest signal is a target detection in the lifted image overlapping the
gripper ROI. Image differencing is kept as weak evidence because the arm or
camera may move between frames.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

try:
    import cv2  # type: ignore
except ImportError:  # pragma: no cover - exercised on systems without OpenCV
    cv2 = None
    from PIL import Image


BBox = tuple[int, int, int, int]


def parse_bbox(value: str) -> BBox:
    parts = [int(float(part.strip())) for part in value.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("bbox must be x,y,w,h")
    x, y, w, h = parts
    if w <= 0 or h <= 0:
        raise argparse.ArgumentTypeError("bbox width and height must be positive")
    return x, y, w, h


def bbox_to_xyxy(box: BBox) -> tuple[int, int, int, int]:
    x, y, w, h = box
    return x, y, x + w, y + h


def clip_bbox(box: BBox, width: int, height: int) -> BBox:
    x1, y1, x2, y2 = bbox_to_xyxy(box)
    x1 = max(0, min(width, x1))
    y1 = max(0, min(height, y1))
    x2 = max(0, min(width, x2))
    y2 = max(0, min(height, y2))
    if x2 <= x1 or y2 <= y1:
        raise ValueError(f"bbox {box} is outside image bounds {width}x{height}")
    return x1, y1, x2 - x1, y2 - y1


def bbox_area(box: BBox) -> int:
    return max(0, box[2]) * max(0, box[3])


def intersection_area(a: BBox, b: BBox) -> int:
    ax1, ay1, ax2, ay2 = bbox_to_xyxy(a)
    bx1, by1, bx2, by2 = bbox_to_xyxy(b)
    x1 = max(ax1, bx1)
    y1 = max(ay1, by1)
    x2 = min(ax2, bx2)
    y2 = min(ay2, by2)
    return max(0, x2 - x1) * max(0, y2 - y1)


def target_inside_ratio(target: BBox, container: BBox) -> float:
    area = bbox_area(target)
    if area == 0:
        return 0.0
    return intersection_area(target, container) / area


def load_gray(path: str) -> np.ndarray:
    if cv2 is not None:
        image = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        if image is None:
            raise SystemExit(f"Cannot read image: {path}")
        return image
    try:
        return np.asarray(Image.open(path).convert("L"))
    except Exception as exc:
        raise SystemExit(f"Cannot read image: {path}: {exc}") from exc


def diff_metrics(before: np.ndarray, after: np.ndarray, box: BBox, pixel_threshold: int) -> dict[str, float]:
    if before.shape != after.shape:
        raise SystemExit(
            f"Image sizes differ: before={before.shape[::-1]} after={after.shape[::-1]}"
        )
    h, w = before.shape[:2]
    x, y, bw, bh = clip_bbox(box, w, h)
    before_roi = before[y : y + bh, x : x + bw]
    after_roi = after[y : y + bh, x : x + bw]
    if cv2 is not None:
        diff = cv2.absdiff(before_roi, after_roi)
    else:
        diff = np.abs(before_roi.astype(np.int16) - after_roi.astype(np.int16)).astype(np.uint8)
    return {
        "mean_absdiff": float(np.mean(diff) / 255.0),
        "changed_pixel_ratio": float(np.mean(diff >= pixel_threshold)),
    }


def box_to_list(box: BBox | None) -> list[int] | None:
    if box is None:
        return None
    return [int(v) for v in box]


def judge(args: argparse.Namespace) -> dict[str, Any]:
    before = load_gray(args.before)
    after = load_gray(args.after)
    source_metrics = diff_metrics(before, after, args.source_bbox, args.pixel_threshold)
    gripper_metrics = diff_metrics(before, after, args.gripper_bbox, args.pixel_threshold)

    source_changed = (
        source_metrics["mean_absdiff"] >= args.source_mean_threshold
        or source_metrics["changed_pixel_ratio"] >= args.source_ratio_threshold
    )
    gripper_changed = (
        gripper_metrics["mean_absdiff"] >= args.gripper_mean_threshold
        or gripper_metrics["changed_pixel_ratio"] >= args.gripper_ratio_threshold
    )

    after_target_ratio = 0.0
    target_in_gripper = False
    if args.target_after_bbox is not None:
        after_target_ratio = target_inside_ratio(args.target_after_bbox, args.gripper_bbox)
        target_in_gripper = (
            args.target_after_conf >= args.min_target_conf
            and after_target_ratio >= args.min_target_in_gripper_ratio
        )

    source_still_present = False
    source_after_ratio = 0.0
    if args.source_after_target_bbox is not None:
        source_after_ratio = target_inside_ratio(args.source_after_target_bbox, args.source_bbox)
        source_still_present = (
            args.source_after_conf >= args.min_target_conf
            and source_after_ratio >= args.min_source_still_present_ratio
        )

    if target_in_gripper and (source_changed or not source_still_present):
        decision = "success"
        reason = "target_detected_in_gripper_roi_after_lift"
    elif source_still_present and not target_in_gripper:
        decision = "failure"
        reason = "target_still_detected_at_source_after_lift"
    elif source_changed and gripper_changed and args.allow_diff_only_success:
        decision = "success"
        reason = "diff_only_success_source_changed_and_gripper_roi_changed"
    elif not source_changed and not target_in_gripper:
        decision = "failure"
        reason = "source_region_not_changed_and_no_target_in_gripper"
    else:
        decision = "uncertain"
        reason = "visual_evidence_incomplete"

    return {
        "decision": decision,
        "reason": reason,
        "inputs": {
            "before": str(Path(args.before)),
            "after": str(Path(args.after)),
            "source_bbox_xywh": box_to_list(args.source_bbox),
            "gripper_bbox_xywh": box_to_list(args.gripper_bbox),
            "target_after_bbox_xywh": box_to_list(args.target_after_bbox),
            "target_after_conf": args.target_after_conf,
            "source_after_target_bbox_xywh": box_to_list(args.source_after_target_bbox),
            "source_after_conf": args.source_after_conf,
        },
        "metrics": {
            "source": source_metrics,
            "gripper": gripper_metrics,
            "source_changed": source_changed,
            "gripper_changed": gripper_changed,
            "target_after_inside_gripper_ratio": after_target_ratio,
            "target_in_gripper": target_in_gripper,
            "source_after_inside_source_ratio": source_after_ratio,
            "source_still_present": source_still_present,
        },
        "thresholds": {
            "pixel_threshold": args.pixel_threshold,
            "source_mean_threshold": args.source_mean_threshold,
            "source_ratio_threshold": args.source_ratio_threshold,
            "gripper_mean_threshold": args.gripper_mean_threshold,
            "gripper_ratio_threshold": args.gripper_ratio_threshold,
            "min_target_conf": args.min_target_conf,
            "min_target_in_gripper_ratio": args.min_target_in_gripper_ratio,
            "min_source_still_present_ratio": args.min_source_still_present_ratio,
            "allow_diff_only_success": args.allow_diff_only_success,
        },
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Confirm grasp visually using before/lifted images, source ROI, "
            "gripper ROI, and optional VLM/detector boxes."
        )
    )
    parser.add_argument("--before", required=True, help="Image before grasp")
    parser.add_argument("--after", required=True, help="Image after close and lift")
    parser.add_argument(
        "--source-bbox",
        required=True,
        type=parse_bbox,
        help="Target/source ROI in before image as x,y,w,h",
    )
    parser.add_argument(
        "--gripper-bbox",
        required=True,
        type=parse_bbox,
        help="ROI around lifted gripper in after image as x,y,w,h",
    )
    parser.add_argument(
        "--target-after-bbox",
        type=parse_bbox,
        help="Optional VLM/detector target bbox in lifted image as x,y,w,h",
    )
    parser.add_argument(
        "--target-after-conf",
        type=float,
        default=1.0,
        help="Confidence for target-after-bbox",
    )
    parser.add_argument(
        "--source-after-target-bbox",
        type=parse_bbox,
        help="Optional target bbox still detected at source after lift as x,y,w,h",
    )
    parser.add_argument(
        "--source-after-conf",
        type=float,
        default=1.0,
        help="Confidence for source-after-target-bbox",
    )
    parser.add_argument("--pixel-threshold", type=int, default=25)
    parser.add_argument("--source-mean-threshold", type=float, default=0.08)
    parser.add_argument("--source-ratio-threshold", type=float, default=0.20)
    parser.add_argument("--gripper-mean-threshold", type=float, default=0.08)
    parser.add_argument("--gripper-ratio-threshold", type=float, default=0.15)
    parser.add_argument("--min-target-conf", type=float, default=0.50)
    parser.add_argument("--min-target-in-gripper-ratio", type=float, default=0.40)
    parser.add_argument("--min-source-still-present-ratio", type=float, default=0.40)
    parser.add_argument(
        "--allow-diff-only-success",
        action="store_true",
        help="Allow success without target-after-bbox when image differencing is strong",
    )
    parser.add_argument("--output", help="Optional JSON output file")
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
