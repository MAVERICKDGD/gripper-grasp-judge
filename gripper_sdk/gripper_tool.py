#!/usr/bin/env python3
"""Minimal ARX X5 gripper feedback and position-command utility."""

from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
import platform
import statistics
import sys
import time
from typing import Any, Iterator


ROOT = Path(__file__).resolve().parent
PYTHON_DIR = ROOT / "vendor" / "python"
MODEL_DIR = ROOT / "vendor" / "model"
MODELS = {
    "x5": (0, MODEL_DIR / "x5.urdf"),
    "x5_master": (1, MODEL_DIR / "x5_master.urdf"),
    "x5_2025": (2, MODEL_DIR / "x5_2025.urdf"),
}
FIELDS = ("time_s", "gripper_pos", "gripper_vel", "gripper_current")


def runtime_library_dir() -> Path:
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        return ROOT / "vendor" / "runtime" / "x86_64"
    if machine in ("aarch64", "arm64"):
        return ROOT / "vendor" / "runtime" / "aarch64"
    raise SystemExit(f"Unsupported CPU architecture for bundled vendor library: {machine}")


def ensure_vendor_library_path() -> None:
    """Re-exec once so the extension loader can resolve libarx_x5_src.so."""
    lib_dir = str(runtime_library_dir())
    paths = os.environ.get("LD_LIBRARY_PATH", "").split(":")
    if lib_dir in paths:
        return
    env = dict(os.environ)
    old_path = env.get("LD_LIBRARY_PATH", "")
    env["LD_LIBRARY_PATH"] = lib_dir if not old_path else f"{lib_dir}:{old_path}"
    os.execvpe(sys.executable, [sys.executable, *sys.argv], env)


def load_sdk() -> Any:
    ensure_vendor_library_path()
    sys.path.insert(0, str(PYTHON_DIR))
    try:
        import arx_x5_python as sdk
    except ImportError as exc:
        raise SystemExit(
            "Cannot import the ARX Python binding. The bundled binary is for "
            "x86_64 CPython 3.10. On another Python/CPU, run "
            "`scripts/build_binding.sh` after installing the SDK dependencies. "
            f"Original error: {exc}"
        ) from exc
    return sdk


def connect(args: argparse.Namespace) -> Any:
    if not args.acknowledge_home_motion:
        raise SystemExit(
            "Connection refused. On tested hardware, creating InterfacesPy moves "
            "the arm to its zero pose. Re-run with `--acknowledge-home-motion` "
            "only when that motion is safe."
        )
    sdk = load_sdk()
    end_type, urdf_path = MODELS[args.model]
    print(
        f"# connecting can={args.can} model={args.model} urdf={urdf_path.name}",
        file=sys.stderr,
    )
    arm = sdk.InterfacesPy(str(urdf_path), args.can, end_type)
    arm.arx_x(500, 2000, 10)
    return arm


def samples(arm: Any, seconds: float, hz: float) -> Iterator[dict[str, float]]:
    start = time.monotonic()
    sample_count = 0
    while seconds <= 0 or time.monotonic() - start < seconds:
        joint_pos = arm.get_joint_positions()
        joint_vel = arm.get_joint_velocities()
        joint_current = arm.get_joint_currents()
        if min(len(joint_pos), len(joint_vel), len(joint_current)) < 7:
            raise RuntimeError("SDK returned fewer than 7 joint feedback values")
        elapsed = time.monotonic() - start
        yield {
            "time_s": elapsed,
            "gripper_pos": float(joint_pos[6]),
            "gripper_vel": float(joint_vel[6]),
            "gripper_current": float(joint_current[6]),
        }
        sample_count += 1
        delay = start + sample_count / hz - time.monotonic()
        if delay > 0:
            time.sleep(delay)


def write_samples(
    rows: Iterator[dict[str, float]], output: str | None
) -> list[dict[str, float]]:
    saved: list[dict[str, float]] = []
    output_handle = open(output, "w", newline="", encoding="utf-8") if output else None
    output_writer = csv.DictWriter(output_handle, fieldnames=FIELDS) if output_handle else None
    terminal_writer = csv.DictWriter(sys.stdout, fieldnames=FIELDS)
    terminal_writer.writeheader()
    if output_writer:
        output_writer.writeheader()
    try:
        for row in rows:
            terminal_writer.writerow(row)
            sys.stdout.flush()
            if output_writer:
                output_writer.writerow(row)
                output_handle.flush()
            saved.append(row)
    except KeyboardInterrupt:
        print("# stopped", file=sys.stderr)
    finally:
        if output_handle:
            output_handle.close()
    return saved


def require_motion_enabled(args: argparse.Namespace) -> None:
    if not args.enable_motion:
        raise SystemExit(
            "Motion command refused. Re-run with `--enable-motion` only after "
            "the gripper workspace is clear and the raw target has been checked."
        )


def run_monitor(args: argparse.Namespace) -> None:
    arm = connect(args)
    write_samples(samples(arm, args.seconds, args.hz), args.output)


def run_command(args: argparse.Namespace) -> None:
    require_motion_enabled(args)
    arm = connect(args)
    print(f"# sending raw gripper target={args.target}", file=sys.stderr)
    arm.set_catch(args.target)
    write_samples(samples(arm, args.seconds, args.hz), args.output)


def run_rigid_check(args: argparse.Namespace) -> None:
    require_motion_enabled(args)
    if args.seconds <= args.settle:
        raise SystemExit("`--seconds` must be greater than `--settle`.")
    arm = connect(args)
    print(f"# sending raw close target={args.close_target}", file=sys.stderr)
    arm.set_catch(args.close_target)
    rows = write_samples(samples(arm, args.seconds, args.hz), args.output)
    settled = [row["gripper_pos"] for row in rows if row["time_s"] >= args.settle]
    if not settled:
        raise SystemExit("No settled samples were collected.")
    measured = statistics.median(settled)
    if args.open_direction == "greater":
        succeeded = measured > args.threshold
    else:
        succeeded = measured < args.threshold
    summary = {
        "decision": "success" if succeeded else "failure",
        "median_gripper_pos": measured,
        "threshold": args.threshold,
        "open_direction": args.open_direction,
        "settled_samples": len(settled),
    }
    print("# RESULT " + json.dumps(summary, ensure_ascii=True))


def add_connection_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--can", default="can1", help="CAN network interface")
    parser.add_argument(
        "--model",
        choices=MODELS,
        default="x5",
        help="End model/type expected by the vendor library",
    )
    parser.add_argument(
        "--seconds",
        type=float,
        default=5.0,
        help="Sampling duration; <= 0 monitors until Ctrl-C",
    )
    parser.add_argument("--hz", type=float, default=20.0, help="Sampling rate")
    parser.add_argument("--output", help="Optional CSV output file")
    parser.add_argument(
        "--acknowledge-home-motion",
        action="store_true",
        help="Acknowledge that vendor SDK initialization can move the arm to zero pose",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Read or command the ARX X5 gripper through vendor feedback index 6. "
            "Values are raw SDK units until physically calibrated."
        )
    )
    commands = parser.add_subparsers(dest="command", required=True)

    monitor = commands.add_parser(
        "monitor",
        help="Read feedback after vendor initialization (initialization can move arm)",
    )
    add_connection_options(monitor)
    monitor.set_defaults(func=run_monitor)

    command = commands.add_parser("move", help="Send one raw gripper position target")
    add_connection_options(command)
    command.add_argument("--target", required=True, type=float)
    command.add_argument("--enable-motion", action="store_true")
    command.set_defaults(func=run_command)

    check = commands.add_parser(
        "rigid-check", help="Close and apply a calibrated opening threshold"
    )
    add_connection_options(check)
    check.add_argument("--close-target", required=True, type=float)
    check.add_argument("--threshold", required=True, type=float)
    check.add_argument(
        "--open-direction",
        choices=("greater", "less"),
        default="greater",
        help="Which side of threshold represents larger physical opening",
    )
    check.add_argument(
        "--settle",
        default=0.8,
        type=float,
        help="Seconds discarded after commanding close",
    )
    check.add_argument("--enable-motion", action="store_true")
    check.set_defaults(func=run_rigid_check)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.hz <= 0:
        raise SystemExit("`--hz` must be positive.")
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
