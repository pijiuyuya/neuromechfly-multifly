"""Convert FlyGym's `single_steps_untethered.pkl` into our pickle-free `.npz`.

This is a maintainer tool, not part of the runtime package. It reads the
official FlyGym v2.1.0 asset (Apache-2.0), applies the same right-leg roll/yaw
sign flip as `flygym_demo.complex_terrain.preprogrammed.PreprogrammedSteps`, and
writes the arrays consumed by `multifly.adapters.gait`.

Usage (from the repository root):

    python scripts/convert_gait_asset.py \
        path/to/single_steps_untethered.pkl \
        multifly/adapters/assets/single_steps_v2.npz
"""

from __future__ import annotations

import argparse
import hashlib
import pickle
from pathlib import Path

import numpy as np

LEGS = ("lf", "lm", "lh", "rf", "rm", "rh")
DOF_NAMES = ("Coxa", "Coxa_roll", "Coxa_yaw", "Femur", "Femur_roll", "Tibia", "Tarsus1")
DOF_AXES = ("pitch", "roll", "yaw", "pitch", "roll", "pitch", "pitch")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def convert(source: Path, destination: Path) -> None:
    with source.open("rb") as f:
        data = pickle.load(f)

    length = len(data["joint_LFCoxa"])
    timestep = float(data["meta"]["timestep"])
    duration = length * timestep
    phase = np.linspace(0.0, 2.0 * np.pi, length)

    joint_angles = np.empty((len(LEGS), len(DOF_NAMES), length), dtype=np.float64)
    for leg_idx, leg in enumerate(LEGS):
        legacy_leg = leg.upper()
        angles = np.array(
            [data[f"joint_{legacy_leg}{dof}"] for dof in DOF_NAMES],
            dtype=np.float64,
        )
        if leg.startswith("r"):
            for dof_idx, axis in enumerate(DOF_AXES):
                if axis in ("roll", "yaw"):
                    angles[dof_idx] *= -1.0
        joint_angles[leg_idx] = angles

    stance_duration = np.array(
        [data["swing_stance_time"]["stance"][leg.upper()] for leg in LEGS],
        dtype=np.float64,
    )
    swing_fraction = stance_duration / duration

    destination.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        destination,
        joint_angles=joint_angles,
        swing_fraction=swing_fraction,
        phase=phase,
        timestep=timestep,
        duration=duration,
    )

    print(f"source: {source} ({source.stat().st_size} bytes, sha256 {sha256(source)})")
    print(f"wrote:  {destination} ({destination.stat().st_size} bytes)")
    print(f"joint_angles {joint_angles.shape}, swing_fraction {swing_fraction}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="path to single_steps_untethered.pkl")
    parser.add_argument("destination", type=Path, help="output .npz path")
    args = parser.parse_args()
    convert(args.source, args.destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
