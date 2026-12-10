# Vendored gait asset

`single_steps_v2.npz` is a one-time, pickle-free conversion of the official
FlyGym single-step recording used by the 2.1.0 locomotion demo.

| Field | Value |
|---|---|
| Upstream file | `src/flygym_demo/complex_terrain/assets/single_steps_untethered.pkl` |
| Upstream version | FlyGym tag `v2.1.0` |
| Upstream URL | https://raw.githubusercontent.com/NeLy-EPFL/flygym/v2.1.0/src/flygym_demo/complex_terrain/assets/single_steps_untethered.pkl |
| Upstream license | Apache-2.0 (FlyGym repository) |
| Source size / sha256 | 18,024 bytes / `1e5b28bb6b3f50ac95a04773ea37af28d05e26d03bd90fdba57fa1b3eacfaf8c` |
| Committed `.npz` size / sha256 | 8,584 bytes / `f063cbdef6c4b6ffa406fe412331eed97ec3f8ae5313ee74a2892f7577165843` |

The `.npz` is produced by `scripts/convert_gait_asset.py`. It contains no
pickled objects, so `np.load` runs with its default `allow_pickle=False`.

## Contents

| Key | Shape / type | Meaning |
|---|---|---|
| `joint_angles` | `(6, 7, 45)` float64 | Joint angles in radians, legs LF, LM, LH, RF, RM, RH; DoFs `Coxa`, `Coxa_roll`, `Coxa_yaw`, `Femur`, `Femur_roll`, `Tibia`, `Tarsus1` |
| `swing_fraction` | `(6,)` float64 | Stance duration divided by one step duration; `swing_end = 2*pi*value`, `swing_start = 0` |
| `phase` | `(45,)` float64 | `linspace(0, 2*pi, 45)`, matching the upstream cubic-spline grid |
| `timestep` | scalar float64 | Source sampling interval, seconds (`0.003`) |
| `duration` | scalar float64 | One recorded step, seconds (`0.135`) |

Right-leg roll and yaw are sign-flipped relative to the legacy v1 data, exactly
as `flygym_demo.complex_terrain.preprogrammed.PreprogrammedSteps` does. This is
FlyGym v2's anatomical convention, so the arrays can be fed straight into the
semantic 6 x 7 joint order used by `multifly`.

## Regenerating

```powershell
python scripts/convert_gait_asset.py `
    path\to\single_steps_untethered.pkl `
    multifly\adapters\assets\single_steps_v2.npz
```

The conversion is deterministic in content. The `.npz` container itself embeds
zip timestamps, so a regenerated file can differ byte-for-byte; compare the
arrays (`np.load(...)[key]`) rather than the container hash. Refresh this asset
only when the pinned FlyGym version changes, and update this README in the same
commit.