# ADR-0003: Migrate to FlyGym 2.1.0

- Status: proposed (waiting for maintainer approval in issue #9)
- Date: 2026-12-10
- Deciders: project maintainers
- Related: issue #9, `pyproject.toml`, `environment.yml`, `.github/workflows/`,
  `multifly/adapters/`, `docs/architecture.md`, `docs/contracts.md`

## Context

The project started on the frozen FlyGym 0.2.5 snapshot (Zenodo, Python 3.10,
MuJoCo 3.1.4, NumPy 1.26, `dm_control`). Upstream has since published FlyGym
2.1.0 on PyPI. It is a full rewrite of the model-composition layer:

- flies and worlds are assembled with MuJoCo's native `MjSpec` instead of
  `dm_control`/PyMJCF, so `dm_control` is no longer a dependency;
- the package requires Python `>=3.12,<3.15`, MuJoCo `>=3.9,<3.10` and
  NumPy `>=2,<3`;
- the old `flygym.Fly`, `flygym.arena.OdorArena`, `flygym.simulation.Simulation`
  and `flygym.examples.common` APIs are gone;
- the 2.1.0 wheel ships no example controllers; the official CPG/turning
  controllers live only in the FlyGym source repository under
  `src/flygym_demo/complex_terrain/`;
- there is no olfaction/odor API in 2.1.0. Vision exists (`add_vision`), odor
  does not.

The maintainer asked to migrate to 2.1.0 and explicitly allowed dropping the
M0/M1 implementation and the old conda environment. The migration is therefore
allowed to rewrite the FlyGym-bound code rather than keep it compatible.

A spike (issue #9) verified every API this project needs: multi-fly worlds,
42 position actuators, leg adhesion, 12 Hz tripod walking, turning, body poses,
per-segment contact forces, and a custom odor sensor model. The spike results
are recorded under "Notes".

## Decision

1. **Keep the backend-agnostic core; rewrite only the adapters.**
   `core/contracts.py`, `core/config.py`, `core/loop.py`, `core/build.py`,
   `controllers/`, `steering/`, `viewers/` and `cli/` stay as they are. The
   FlyGym-specific files (`adapters/flygym_env.py`, `adapters/gait.py`,
   `adapters/flygym_viewer.py`) are rewritten against 2.1.0. There is no
   compatibility layer for 0.2.5.

2. **The public contract does not change.** `CONTRACT_VERSION` stays `0.2.0`.
   All dataclass fields, shapes and semantics remain valid; only the
   implementation behind `FlyGymEnvironment` changes. `FlyAction.joints` stays
   in the semantic 6 x 7 order (legs LF, LM, LH, RF, RM, RH; DoFs pitch, roll,
   yaw, femur pitch, femur roll, tibia pitch, tarsus1 pitch). The adapter owns
   the mapping to FlyGym's actuator order (decision 6).

3. **Dependencies and environment.**
   - `requires-python = ">=3.12,<3.15"` to match FlyGym 2.1.0.
   - `flygym==2.1.0` from PyPI, exposed as the optional extra `sim`
     (`pip install -e ".[dev,sim]"`). MuJoCo `3.9.x` and SciPy `>=1.15,<2`
     arrive transitively; SciPy is also declared directly because
     `adapters/gait.py` imports `scipy.interpolate.CubicSpline`.
   - Base dependencies: `numpy>=2,<3`, `pydantic>=2.5,<3`, `PyYAML>=6.0`.
   - Conda environment renamed to `flygym2` (Python 3.12). The old
     `neuromechfly-v2` environment is retired after the new stack is verified.
   - CI uses Python 3.12. The PR workflow stays light (`.[dev]`, no physics);
     the weekly integration installs `.[dev,sim]` so the slow/sim tests and the
     headless demo actually run.

4. **Gait data is vendored as a pickle-free conversion.**
   The official 2.1.0 asset
   `src/flygym_demo/complex_terrain/assets/single_steps_untethered.pkl`
   (Apache-2.0, FlyGym v2.1.0 tag) is converted once into
   `multifly/adapters/assets/single_steps_v2.npz`:
   - `joint_angles` `(6, 7, 45)` in the v2 anatomical convention (right-leg
     roll/yaw already sign-flipped, same as upstream `PreprogrammedSteps`);
   - `swing_fraction` `(6,)` = stance duration / step duration;
   - `phase` = `linspace(0, 2*pi, 45)`;
   - `timestep` and `duration` copied from the source metadata.
   The adapter builds periodic cubic splines at load time and samples 720
   phases for `GaitCycle`, exactly reproducing upstream
   `PreprogrammedSteps.get_joint_angles` (endpoint difference 0.0). No pickle
   is loaded at runtime, and the 8.6 KB asset is checked into git with a
   `README.md` recording URL, license, sha256 of the source file, and the
   conversion recipe.

5. **Odor is implemented in our adapter.**
   FlyGym 2.1.0 has no odor API. We port the old `OdorArena.get_olfaction`
   model: `intensity = sum_sources peak_intensity * distance**-2`, evaluated at
   the four legacy sensor points `[LMax, RMax, LAntenna, RAntenna]`:
   - maxillary palps at `[-0.15, +0.15, -0.15]` and `[-0.15, -0.15, -0.15]` in
     `c_rostrum` frame;
   - antennae at `[0.02, 0.0, -0.10]` in `l_funiculus` / `r_funiculus` frame.
   These offsets are copied from the old `flygym/config.yaml` (lines 173-188).
   Only scalar odor dimensions are supported; `peak_intensity` rows with more
   than one value still raise `NotImplementedError`, as before. The world is
   `FlatGroundWorld` (an infinite ground plane), so the old 300 x 300 mm arena
   size limit is gone; this does not affect the contract.

6. **Actuator ordering is adapter-owned.**
   `fly.add_actuators(..., ActuatorType.POSITION, ...)` registers actuators in
   `fly.get_actuated_jointdofs_order(ActuatorType.POSITION)`, which is not the
   semantic 6 x 7 order (coxa DoFs are ordered yaw, pitch, roll). At
   construction the adapter builds, per fly, a permutation from the semantic
   order to the actuator order and applies it in `step()` before calling
   `sim.set_actuator_inputs`. `FlyAction` keeps its documented order.

7. **Adhesion and actuation.** Each fly is built with the official locomotion
   recipe (`flygym_demo/complex_terrain/common.py:make_locomotion_fly`):
   - `add_joints(skeleton, neutral_pose=NEUTRAL(YPR), stiffness=0.05,
     damping=0.06)`, with passive tarsus2-5 joints set to stiffness `7.5`,
     damping `1e-2`;
   - `add_actuators(..., POSITION, neutral_input=neutral_pose, kp=45.0,
     forcerange=(-65.0, 65.0))`;
   - `add_leg_adhesion(gain=40.0)` only when `flies.enable_adhesion` is true.
   `set_leg_adhesion_states` receives the 0/1 `FlyAction.adhesion` as floats
   and is skipped entirely when adhesion is disabled.

8. **Contact sensing uses per-segment queries.**
   `FlyObservation.contact` keeps its `(36, 3)` shape: 6 legs x (tibia,
   tarsus1-5). The adapter calls
   `sim.get_bodysegment_contact_forces(fly, segments, ground_only=True)` each
   step. Ground contact **sensors** are disabled (`add_ground_contact_sensors=
   False`) for every fly: FlyGym 2.1.0 names them `ground_contact_{leg}_leg`
   without the fly-name prefix (`compose/world/base_world.py:337`), so a second
   fly makes MuJoCo reject the duplicate name. The explicit ground-contact
   pairs are still added, so physics is unaffected; only the six-leg sensor
   shortcut is unavailable. This is an upstream bug and is recorded in the
   issue.

9. **Spawning.**
   `FlatGroundWorld.add_fly(fly, position, Rotation3D(format="quat",
   values=[cos(yaw/2), 0, 0, sin(yaw/2)]))` at `z = 0.7` mm. The identity
   quaternion makes the fly face world +x (verified in the spike). The adapter
   computes `yaw` so each fly faces the first odor source, same rule as before.
   FlyGym 2.1.0's `Simulation.reset()` takes no seed and always restores the
   compiled neutral keyframe; the adapter's `reset(seed=...)` therefore only
   returns the initial observation. Controller/policy seeds still come from
   `core/loop.py` and are unchanged.

10. **Viewer.**
    Keep `mujoco.viewer.launch_passive(env.mj_model, env.mj_data)`; the 2.1.0
    `Simulation` exposes the compiled `mj_model`/`mj_data` directly, so the
    adapter's accessors change from `.physics.model.ptr` to those attributes.
    FlyGym's own `launch_interactive_viewer` is blocking and returns no handle,
    so it cannot serve the existing `Viewer` protocol.

## Alternatives considered

| Alternative | Why not |
|---|---|
| Stay on FlyGym 0.2.5 | Frozen 2024 snapshot, Python 3.10, no upstream fixes; maintainer explicitly asked for 2.1.0 |
| Rewrite the whole project | The core, controllers, loop, config and viewers are backend-agnostic and already tested; only the adapters know FlyGym |
| Keep a 0.2.5 compatibility shim | Doubles the adapter surface and keeps `dm_control`/NumPy 1.x alive for no benefit; the maintainer allowed dropping old progress |
| Depend on `flygym_demo` from PyPI | It is not published; only the FlyGym source repo contains the demo controllers/assets |
| Load `single_steps_untethered.pkl` at runtime | Runtime pickle is an unnecessary deserialization risk; a one-time checked-in `.npz` is smaller and auditable |
| Reimplement the step data from the paper | The official asset is Apache-2.0 and is the exact data the upstream controller uses; regenerating it would drift |
| Use `get_ground_contact_info` for contact | The underlying sensors cannot be created for more than one fly in 2.1.0 (name collision), and it returns 6 x 16, not the contract's 36 x 3 |
| Use `mj_data.cfrc_ext` (cheap) | Includes adhesion forces and requires subtracting them; the per-segment ground query matches the contract's "contact" meaning |
| Add odor to FlyGym upstream first | Out of scope for this repo and would block the migration on an upstream feature |

## Consequences

### Positive

- The project runs on a maintained, PyPI-installable simulator with current
  Python, NumPy and MuJoCo; `dm_control` and the Zenodo snapshot are gone.
- The backend-agnostic core and all contract tests survive unchanged, which
  validates the original layering: only `adapters/` needed surgery.
- The gait asset becomes small, text-free of pickle, and reproducible from a
  pinned upstream tag.
- Multi-fly contact, adhesion, position actuation and turning are verified
  end-to-end in the spike, including determinism across resets.

### Negative / risks

- Ground contact **sensors** are unavailable for multi-fly worlds until the
  upstream naming bug is fixed. We work around it with per-segment queries; if
  upstream fixes it, the adapter can switch back and drop the workaround.
- Per-segment contact queries are not free: the spike measured about
  `0.2 ms` per fly per step, which is significant at `10 kHz` with 4 flies.
  No current consumer reads `FlyObservation.contact`, but the adapter still
  fills it every step to honour the contract. If M2 profiling shows this
  dominates, we will add a config switch (config change + ADR) rather than
  silently return stale data.
- Odor is now our code, not FlyGym's. The model is a straight port of the v1
  inverse-square field and is covered by a unit test, but it is our
  maintenance burden.
- The old conda environment `neuromechfly-v2` cannot run the new code and will
  be deleted; anyone with local scripts pinned to it must switch to `flygym2`.
- The vendored gait asset must be refreshed deliberately if upstream changes
  it; nothing auto-updates.

### Follow-up

- [ ] Maintainer approval of the dependency/CI changes (issue #9, T2)
- [x] Spike: verify 2.1.0 APIs and record measured behavior
- [ ] Rewrite `adapters/flygym_env.py`, `adapters/gait.py`, `adapters/flygym_viewer.py`
- [ ] Vendor `single_steps_v2.npz` + provenance README
- [ ] Update `pyproject.toml`, `environment.yml`, `.github/workflows/*`,
      `scripts/bootstrap.ps1`, `AGENTS.md`, `README.md`, `docs/*`
- [ ] Rewrite adapter tests; keep M1 turning integration test
- [ ] Run the M0/M1 vertical slices on the new stack and attach real output
- [ ] Delete the old `neuromechfly-v2` environment after verification

## Notes

Spike environment (2026-12-10): Python 3.12.16, flygym 2.1.0, mujoco 3.9.0,
numpy 2.5.5, scipy 1.18.1, Windows 11. All paths below refer to the installed
`flygym` 2.1.0 wheel.

API references used by the rewrite:

| Need | Symbol | Location |
|---|---|---|
| Fly model | `NeuroMechFly` | `compose/fly/neuromechfly.py:24` |
| Joints | `BaseFly.add_joints` | `compose/fly/base_fly.py:347` |
| Actuators | `BaseFly.add_actuators` | `compose/fly/base_fly.py:415` |
| Adhesion | `BaseFly.add_leg_adhesion` | `compose/fly/base_fly.py:511` |
| Actuator order | `BaseFly.get_actuated_jointdofs_order` | `compose/fly/base_fly.py:276` |
| World | `FlatGroundWorld` | `compose/world/flat_ground.py:9` |
| Spawn | `BaseWorld.add_fly` | `compose/world/base_world.py:125` |
| Contact sensors (bug) | `_add_ground_contact_sensors` | `compose/world/base_world.py:337` |
| Reset / step | `Simulation.reset`, `Simulation.step` | `simulation.py:70`, `simulation.py:87` |
| Body state | `get_body_positions`, `get_body_rotations` | `simulation.py:181`, `simulation.py:194` |
| Contact force | `get_bodysegment_contact_forces` | `simulation.py:261` |
| Controls | `set_actuator_inputs`, `set_leg_adhesion_states` | `simulation.py:343`, `simulation.py:365` |

Measured behavior:

- Two flies spawned at yaw 0 and pi/2 with identity/rotated quaternions face
  +x and +y respectively; spawn `z = 0.7` mm settles into a standing pose.
- 42 position actuators; the semantic-to-actuator permutation starts
  `[1, 2, 0, 3, 4, 5, 6, 8, 9, 7]` (pitch/roll/yaw -> yaw/pitch/roll for the
  coxa, then femur, tibia, tarsus1).
- Straight 12 Hz tripod walking for 0.5 s moves the fly forward along local +x
  (thorax `[7.75, 0.19, 0.95]` mm, t = 0.57 s including a 50 ms stand).
- M1 turning with `TurningController`: command `(1.2, 0.4)` gives -71.5 deg
  and `(0.4, 1.2)` gives +86.1 deg in 0.5 s; the left-negative/right-positive
  convention from ADR-0002 is preserved.
- The 36-segment contact query costs about 0.043 s for two flies x 100 calls
  (0.2 ms per fly-call) while contacts are present.
- The source gait asset sha256 is
  `1e5b28bb6b3f50ac95a04773ea37af28d05e26d03bd90fdba57fa1b3eacfaf8c`.

Upstream references (Apache-2.0): `src/flygym_demo/complex_terrain/
{common,preprogrammed,cpg_controller,turning_controller,hybrid_controller}.py`
at tag `v2.1.0`.