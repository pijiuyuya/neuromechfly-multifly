"""Run a headless or live multi-fly demo.

Examples
--------
python -m multifly.cli.demo --config configs/default.yaml --duration 1.0
python -m multifly.cli.demo --config configs/default.yaml --viewer off
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from multifly.core.build import build
from multifly.core.config import SIM_TIMESTEP, load_config
from multifly.core.loop import Loop

_DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "configs" / "default.yaml"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Multi-fly NeuroMechFly demo")
    parser.add_argument(
        "--config",
        type=Path,
        default=_DEFAULT_CONFIG,
        help=f"YAML config (default: {_DEFAULT_CONFIG})",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=None,
        help="override run.duration in simulated seconds",
    )
    parser.add_argument("--seed", type=int, default=None, help="override run.seed")
    parser.add_argument(
        "--viewer",
        choices=("live", "off"),
        default=None,
        help="override viewer mode; 'off' runs headless",
    )
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    if args.duration is not None:
        cfg.run.duration = args.duration
    if args.seed is not None:
        cfg.run.seed = args.seed
    if args.viewer is not None:
        cfg.viewer.enabled = args.viewer != "off"
        cfg.viewer.mode = args.viewer

    print(
        f"multifly: {cfg.flies.n} flies, {cfg.controller.type} controller, "
        f"{cfg.steering.type} steering, {cfg.run.duration:g} s, viewer={cfg.viewer.mode}"
    )
    print("Building simulation (first run loads the MuJoCo model)...")
    stack = build(cfg)
    loop = Loop(
        stack.env,
        stack.controllers,
        stack.viewer,
        timestep=SIM_TIMESTEP,
        duration=cfg.run.duration,
        sync_every=cfg.viewer.sync_every,
        steering=stack.steering,
        decision_every=cfg.controller.decision_steps,
    )

    try:
        result = loop.run(seed=cfg.run.seed)
        final_obs = stack.env.snapshot().obs
    finally:
        stack.env.close()

    reason = "viewer closed" if result.stopped_by_viewer else "finished"
    print(f"multifly: {reason} after {result.steps} steps ({result.sim_time:.4f} s simulated)")
    for name in stack.env.fly_names:
        fly = final_obs.fly(name)
        pos = ", ".join(f"{value:.2f}" for value in fly.pos)
        print(f"multifly: {name} at [{pos}] mm, heading {_heading_deg(fly.quat):+.1f} deg")
    return 0


def _heading_deg(quat) -> float:
    """Yaw angle from a wxyz quaternion, in degrees."""

    w, x, y, z = quat
    return math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))


if __name__ == "__main__":
    raise SystemExit(main())
