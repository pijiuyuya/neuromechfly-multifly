# ADR-0002: Steering command as a typed contract

- Status: proposed (waiting for maintainer review in PR #6)
- Date: 2026-12-10
- Deciders: project maintainers
- Related: issue #5, PR #6, `multifly/core/contracts.py`, `docs/contracts.md`

## Context

M0 has one controller (`StraightWalkController`) and its `act(obs)` takes no
steering input. M1 needs each fly to turn independently, so the loop must
hand a per-fly steering signal from a `SteeringPolicy` to a `Controller`.

The M0 `SteeringPolicy` protocol returned a raw `np.ndarray` of shape `(2,)`.
That leaves three things implicit and easy to get wrong once two people work
on the same interface:

1. element order (`left`, `right`);
2. units and valid range;
3. what a missing command means.

FlyGym's `HybridTurningNMF` already defines the intended signal: a 2-D
descending-nerve drive in `[-0.5, 1.5]`, where each side's magnitude is the
CPG amplitude and its sign selects forward or backward phase progression
(`flygym/examples/turning_controller.py:260-272`). We port that control law,
so the contract should name the same object instead of passing an anonymous
array.

## Decision

1. Add a frozen dataclass:

   ```python
   @dataclass(frozen=True)
   class SteeringCommand:
       left: float
       right: float
   ```

   Both fields must be finite and inside `[-0.5, 1.5]`, matching FlyGym's
   `HybridTurningNMF.action_space = Box(-0.5, 1.5, shape=(2,))`. A positive
   value drives that side forward; a non-positive value reverses its phase
   progression, exactly as the official controller does.

2. Change the controller protocol to:

   ```python
   def act(
       self,
       obs: FlyObservation,
       command: SteeringCommand | None = None,
   ) -> FlyAction: ...
   ```

   `None` means “no steering command”; a controller that cannot turn (the M0
   straight walker) ignores it. Turning controllers interpret `None` as the
   neutral straight drive `(1.0, 1.0)`.

3. Change the steering protocol to return the typed value:

   ```python
   def command(self, obs: FlyObservation) -> SteeringCommand: ...
   ```

4. The loop evaluates every steering policy at step 0 and every
   `decision_every` physics steps, caches the results, and passes the cached
   command to `Controller.act` on every step. `decision_every` comes from
   `controller.decision_interval / 1e-4` (an integer by config validation).

5. The loop derives independent child seeds with
   `np.random.SeedSequence(master).spawn(2 * n_flies)`: the first half for
   controllers, the second half for steering policies, in `env.fly_names`
   order. No module touches the global NumPy RNG.

6. Bump `CONTRACT_VERSION` from `0.1.0` to `0.2.0`.

## Alternatives considered

| Alternative | Why not |
|---|---|
| Keep returning `np.ndarray` | Order/range/units stay implicit; a swapped pair silently turns the wrong way |
| Return a plain `(left, right)` tuple | No validation, no discoverable field names, easy to pass to the wrong argument |
| Make the controller own the steering policy | Couples “how to walk” with “where to go” and prevents reusing one policy across controller types |
| Evaluate the policy every physics step | The policy reads odor, which changes slowly; 10 kHz policy calls waste time and make the decision cadence untestable |
| Store the command inside `FlyObservation` | Observation is state, command is intent; mixing them makes recording/replay ambiguous |

## Consequences

### Positive

- The left/right order and the official range are checked at construction.
- `Controller` and `SteeringPolicy` remain independently replaceable; the
  loop is the only place that knows both.
- Decision cadence and per-fly determinism become explicit and testable.
- A future odor-taxis policy (M2) only has to return `SteeringCommand`; it
  does not need to know which controller consumes it.

### Negative / risks

- Every existing `Controller` implementation and fake must accept the new
  argument. This is a one-line change for `StraightWalkController`, but it is
  still a breaking interface change.
- `[-0.5, 1.5]` is FlyGym-specific. If a later policy needs a wider drive,
  widening the range is another contract change + ADR.
- Per-fly seed derivation changes the reset seeds controllers receive. M0
  controllers ignore seeds, so no M0 trajectory changes.

### Follow-up

- [x] Code change: contracts, loop, straight controller, fakes
- [x] Contract version bump: `0.2.0`
- [x] Docs update: `docs/contracts.md`
- [x] Tests: `SteeringCommand` validation, command caching, seed derivation,
  protocol satisfaction
- [ ] M1 implementation PR uses the command in `TurningController`
- [ ] M2 `odor_taxis` policy returns `SteeringCommand`

## Notes

Spike (2026-12-10, official `HybridTurningNMF`, flat ground, `1e-4 s`,
0.5 s runs, yaw rate measured over the second half):

| command (left, right) | steady yaw rate |
|---|---|
| (1.0, 1.0) | +4.8 deg/s (residual drift) |
| (1.2, 0.4) | -162 deg/s |
| (0.4, 1.2) | +171 deg/s |
| (1.5, 0.5) | -205 deg/s |
| (0.5, 1.5) | +215 deg/s |

The official controller's retraction/stumbling corrections decayed to zero in
steady state on flat ground, which supports leaving them out of M1. The sign
convention is also confirmed: a larger left drive turns clockwise (negative
yaw).

Reference implementation (Apache-2.0):
`flygym/examples/turning_controller.py`, `flygym/examples/cpg_controller.py`,
`flygym/examples/common.py`.