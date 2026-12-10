"""Run a recorded/there-and-back multi-fly demo.

Examples
--------
python -m multifly.cli.demo --config configs/default.yaml --duration 1.0
python -m multifly.cli.demo --config configs/default.yaml --viewer off
python -m multifly.cli.demo --replay runs/20261210_1430_m0_demo
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import NoReturn

from multifly.core.build import build, build_replay
from multifly.core.config import SIM_TIMESTEP, Config, load_config
from multifly.core.contracts import RunMeta
from multifly.core.loop import Loop
from multifly.metrics.basic import BasicMetrics
from multifly.records.jsonl_npz import (
    CommandLog,
    JsonlNpzRecorder,
    RecordingSteeringPolicy,
    load_states,
    make_run_dir,
    make_run_meta,
)
from multifly.viewers.replay import ReplayViewer

_DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "configs" / "default.yaml"
_DEFAULT_RUNS = Path("runs")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Multi-fly NeuroMechFly demo")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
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
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help=f"root directory for recorded runs (default: {_DEFAULT_RUNS})",
    )
    parser.add_argument(
        "--no-record",
        action="store_true",
        help="skip writing a run directory, even if logging.enabled is true",
    )
    parser.add_argument(
        "--replay",
        type=Path,
        default=None,
        metavar="RUN_DIR",
        help="replay RUN_DIR/states.npz in a passive viewer instead of simulating",
    )
    args = parser.parse_args(argv)

    if args.replay is not None:
        overrides = [
            name
            for name, value in (
                ("--duration", args.duration),
                ("--seed", args.seed),
                ("--viewer", args.viewer),
                ("--out", args.out),
            )
            if value is not None
        ]
        if args.no_record:
            overrides.append("--no-record")
        if overrides:
            _die(f"{', '.join(overrides)} cannot be combined with --replay")
        return _replay(args.replay, args.config)

    cfg = load_config(args.config or _DEFAULT_CONFIG)
    if args.duration is not None:
        cfg.run.duration = args.duration
    if args.seed is not None:
        cfg.run.seed = args.seed
    if args.viewer is not None:
        cfg.viewer.enabled = args.viewer != "off"
        cfg.viewer.mode = args.viewer
    if cfg.viewer.mode == "replay":
        _die("viewer.mode='replay' needs --replay RUN_DIR; use --viewer live or off")
    if cfg.logging.video and cfg.logging.enabled and not args.no_record:
        _die("logging.video is not implemented; set logging.video: false")

    return _run(
        cfg,
        out=args.out or _DEFAULT_RUNS,
        record=cfg.logging.enabled and not args.no_record,
    )


def _run(cfg: Config, *, out: Path, record: bool) -> int:
    print(
        f"multifly: {cfg.flies.n} flies, {cfg.controller.type} controller, "
        f"{cfg.steering.type} steering, {cfg.run.duration:g} s, viewer={cfg.viewer.mode}"
    )
    print("Building simulation (first run loads the MuJoCo model)...")
    stack = build(cfg)

    recorder: JsonlNpzRecorder | None = None
    metrics: BasicMetrics | None = None
    run_dir: Path | None = None
    try:
        steering = stack.steering
        recorders = None
        metric_list = None
        record_every = 1
        meta: RunMeta | None = None
        if record:
            run_dir = make_run_dir(out, cfg.run.name)
            meta = make_run_meta(cfg, seed=cfg.run.seed, run_dir=run_dir)
            command_log = CommandLog()
            steering = {
                name: RecordingSteeringPolicy(policy, command_log)
                for name, policy in stack.steering.items()
            }
            recorder = JsonlNpzRecorder(
                run_dir,
                cfg,
                fly_names=stack.env.fly_names,
                command_log=command_log,
            )
            metrics = BasicMetrics(cfg.metrics.success_radius)
            recorders = [recorder]
            metric_list = [metrics]
            # The config guarantees one cadence divides the other; the finer
            # one hits both the JSONL interval and the state cadence exactly.
            record_every = min(cfg.logging.interval_steps, cfg.logging.states_every)
            print(f"multifly: recording to {run_dir}")

        loop = Loop(
            stack.env,
            stack.controllers,
            stack.viewer,
            timestep=SIM_TIMESTEP,
            duration=cfg.run.duration,
            sync_every=cfg.viewer.sync_every,
            steering=steering,
            decision_every=cfg.controller.decision_steps,
            recorders=recorders,
            metrics=metric_list,
            record_every=record_every,
        )

        try:
            result = loop.run(seed=cfg.run.seed, meta=meta)
            final_obs = stack.env.snapshot().obs
        except Exception as exc:
            if recorder is not None:
                try:
                    recorder.log_event("physics_error", {"error": f"{type(exc).__name__}: {exc}"})
                except Exception:
                    pass
            raise
        else:
            if recorder is not None and result.stopped_by_viewer:
                recorder.log_event("viewer_close", {"steps": result.steps})
        finally:
            if recorder is not None:
                recorder.close()
    finally:
        stack.env.close()

    reason = "viewer closed" if result.stopped_by_viewer else "finished"
    print(f"multifly: {reason} after {result.steps} steps ({result.sim_time:.4f} s simulated)")
    for name in stack.env.fly_names:
        fly = final_obs.fly(name)
        pos = ", ".join(f"{value:.2f}" for value in fly.pos)
        print(f"multifly: {name} at [{pos}] mm, heading {_heading_deg(fly.quat):+.1f} deg")
    if run_dir is not None and metrics is not None:
        summary = metrics.result()
        rate = summary["success_rate"]
        rate_text = f"{rate:.2f}" if math.isfinite(rate) else "n/a"
        print(f"multifly: success rate {rate_text}; summary in {run_dir / 'summary.json'}")
    return 0


def _replay(run_dir: Path, config_path: Path | None) -> int:
    states_path = run_dir / "states.npz"
    if not states_path.exists():
        return _die(f"{run_dir} has no states.npz", code=2)
    config_path = config_path or run_dir / "config.yaml"
    if not config_path.exists():
        config_path = _DEFAULT_CONFIG
    try:
        cfg = load_config(config_path)
        states = load_states(states_path)
    except (OSError, ValueError) as exc:
        return _die(f"replay failed: {exc}", code=2)

    # Replay always opens a window and never records.
    cfg.viewer.enabled = True
    cfg.viewer.mode = "replay"
    print(
        f"multifly: replaying {len(states['t'])} states "
        f"({states['t'][-1] - states['t'][0]:.3f} s) from {states_path}"
    )
    env, scene = build_replay(cfg)
    viewer = ReplayViewer(states)
    try:
        viewer.open(scene)  # type: ignore[arg-type]
        frames = viewer.play()
    finally:
        viewer.close()
        env.close()
    print(f"multifly: replay finished after {frames} frames")
    return 0


def _heading_deg(quat) -> float:
    """Yaw angle from a wxyz quaternion, in degrees."""

    w, x, y, z = quat
    return math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))


def _die(message: str, *, code: int = 2) -> NoReturn:
    print(f"multifly: {message}", file=sys.stderr)
    raise SystemExit(code)


if __name__ == "__main__":
    raise SystemExit(main())
