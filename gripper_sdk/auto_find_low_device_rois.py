#!/usr/bin/env python3
"""Find low-compute source/gripper ROIs from one success and one failure trial."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import cv2  # type: ignore
import numpy as np


BBox = tuple[int, int, int, int]


def parse_sizes(value: str) -> list[tuple[int, int]]:
    sizes: list[tuple[int, int]] = []
    for item in value.split(";"):
        item = item.strip()
        if not item:
            continue
        w_text, h_text = item.lower().split("x", 1)
        w, h = int(w_text), int(h_text)
        if w <= 0 or h <= 0:
            raise argparse.ArgumentTypeError("window sizes must be positive")
        sizes.append((w, h))
    if not sizes:
        raise argparse.ArgumentTypeError("at least one window size is required")
    return sizes


def load_gray(path: str) -> np.ndarray:
    image = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise SystemExit(f"cannot read image: {path}")
    return image


def metric(a: np.ndarray, b: np.ndarray, box: BBox, pixel_threshold: int) -> float:
    x, y, w, h = box
    diff = cv2.absdiff(a[y : y + h, x : x + w], b[y : y + h, x : x + w])
    mean = float(np.mean(diff) / 255.0)
    ratio = float(np.mean(diff >= pixel_threshold))
    return mean + 0.25 * ratio


def bbox_iou(a: BBox, b: BBox) -> float:
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    ax2, ay2 = ax1 + aw, ay1 + ah
    bx2, by2 = bx1 + bw, by1 + bh
    x1, y1 = max(ax1, bx1), max(ay1, by1)
    x2, y2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    union = aw * ah + bw * bh - inter
    return 0.0 if union <= 0 else inter / union


def scan_boxes(width: int, height: int, sizes: list[tuple[int, int]], stride: int, ignore_top: int) -> list[BBox]:
    boxes: list[BBox] = []
    for w, h in sizes:
        if w > width or h > height:
            continue
        for y in range(ignore_top, height - h + 1, stride):
            for x in range(0, width - w + 1, stride):
                boxes.append((x, y, w, h))
    return boxes


def keep_diverse(rows: list[dict[str, Any]], top: int, iou_threshold: float) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda item: item["score"], reverse=True):
        box = tuple(row["bbox_xywh"])
        if all(bbox_iou(box, tuple(prev["bbox_xywh"])) < iou_threshold for prev in kept):
            kept.append(row)
        if len(kept) >= top:
            break
    return kept


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-find ROIs for low-device visual grasp judgement")
    parser.add_argument("--empty-source", required=True)
    parser.add_argument("--empty-gripper", required=True)
    parser.add_argument("--success-before", required=True)
    parser.add_argument("--success-lifted", required=True)
    parser.add_argument("--fail-before", required=True)
    parser.add_argument("--fail-lifted", required=True)
    parser.add_argument("--sizes", type=parse_sizes, default=parse_sizes("60x60;80x80;100x80;120x100;160x120"))
    parser.add_argument("--stride", type=int, default=20)
    parser.add_argument("--ignore-top", type=int, default=45)
    parser.add_argument("--pixel-threshold", type=int, default=25)
    parser.add_argument("--top", type=int, default=8)
    parser.add_argument("--iou-threshold", type=float, default=0.35)
    parser.add_argument("--output")
    args = parser.parse_args()

    empty_source = load_gray(args.empty_source)
    empty_gripper = load_gray(args.empty_gripper)
    success_before = load_gray(args.success_before)
    success_lifted = load_gray(args.success_lifted)
    fail_before = load_gray(args.fail_before)
    fail_lifted = load_gray(args.fail_lifted)

    images = [empty_source, empty_gripper, success_before, success_lifted, fail_before, fail_lifted]
    shapes = {image.shape for image in images}
    if len(shapes) != 1:
        raise SystemExit(f"image sizes differ: {sorted(shapes)}")

    height, width = empty_source.shape
    boxes = scan_boxes(width, height, args.sizes, args.stride, args.ignore_top)
    if not boxes:
        raise SystemExit("no candidate boxes; check sizes/stride/image dimensions")

    source_rows: list[dict[str, Any]] = []
    gripper_rows: list[dict[str, Any]] = []
    for box in boxes:
        source_success_before = metric(empty_source, success_before, box, args.pixel_threshold)
        source_fail_before = metric(empty_source, fail_before, box, args.pixel_threshold)
        source_success_lifted = metric(empty_source, success_lifted, box, args.pixel_threshold)
        source_fail_lifted = metric(empty_source, fail_lifted, box, args.pixel_threshold)
        source_present = min(source_success_before, source_fail_before)
        source_separation = source_fail_lifted - source_success_lifted
        source_score = source_separation + 0.6 * source_present - 0.2 * source_success_lifted
        source_rows.append(
            {
                "bbox_xywh": list(box),
                "score": source_score,
                "success_before_vs_empty": source_success_before,
                "fail_before_vs_empty": source_fail_before,
                "success_lifted_vs_empty": source_success_lifted,
                "fail_lifted_vs_empty": source_fail_lifted,
                "interpretation": "good source ROI has high before/fail_lifted and low success_lifted",
            }
        )

        gripper_success = metric(empty_gripper, success_lifted, box, args.pixel_threshold)
        gripper_fail = metric(empty_gripper, fail_lifted, box, args.pixel_threshold)
        gripper_score = gripper_success - gripper_fail
        gripper_rows.append(
            {
                "bbox_xywh": list(box),
                "score": gripper_score,
                "success_lifted_vs_empty_gripper": gripper_success,
                "fail_lifted_vs_empty_gripper": gripper_fail,
                "interpretation": "good gripper ROI has high success_lifted and low fail_lifted",
            }
        )

    result = {
        "image_size": [width, height],
        "top_source_bboxes": keep_diverse(source_rows, args.top, args.iou_threshold),
        "top_gripper_bboxes": keep_diverse(gripper_rows, args.top, args.iou_threshold),
        "notes": [
            "Use one source bbox and one gripper bbox that are physically meaningful and do not overlap too much.",
            "If all scores are weak, recapture empty_gripper with the same lifted pose used in trials.",
        ],
    }
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    print(payload)
    if args.output:
        Path(args.output).write_text(payload + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
