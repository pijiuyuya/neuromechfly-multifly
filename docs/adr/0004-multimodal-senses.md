# ADR-0004: A multi-modal `senses` container for `FlyObservation`

- Status: accepted (approved by the maintainer in issue #14, 2026-12-11)
- Date: 2026-12-11
- Deciders: project maintainers
- Related: issue #14, `multifly/core/contracts.py`,
  `multifly/adapters/flygym_env.py`, `multifly/steering/odor_taxis.py`,
  `docs/contracts.md`, `docs/data_format.md`, `docs/architecture.md`

## Context

`FlyObservation` currently has two fixed sensory fields:

```python
odor: np.ndarray  # (4,), [LMax, RMax, LAntenna, RAntenna]
contact: np.ndarray  # (n, 3), or None
```

The next milestones may add temperature, airflow, and vision. Every new
modality would otherwise require a new dataclass field, changes to the
adapter, changes to every fake and test, and a new access path for policies.
Vision is the hard case: it is a high-dimensional array, not a scalar per
sensor.

The maintainer chose to generalize the observation into a `senses` container
(`Mapping[str, np.ndarray]`) and asked for an interface that does not need to
be redesigned if more modalities are added later. Not every modality is
guaranteed to be implemented; the interface should leave room for them
without committing to them now.

The NeuroMechFly v2 paper's observation space (Supplementary Note 1,
"Observation space (for each fly)") is the reference inventory:

| Observation | Paper shape | Notes |
|---|---|---|
| Joint states: angle, velocity, force per actuated DoF | `3 × n`, `n = 42` by default | leg DoFs only in this project |
| Fly state: linear position/velocity, angular position/velocity of the thorax base | `4 × 3` | global frame |
| Fly orientation: unit vector along the anterior-posterior axis | `3` | global frame |
| Ground reaction forces on `m` body segments | `m × 3`, `m = 36` by default | tibia + tarsus1-5 of all legs |
| Visual input (if vision enabled) | `2 × 721 × 2` | left/right eye × ommatidia × yellow/pale channel |
| Olfactory input (if olfaction enabled) | `k × 4` | `k` odor dimensions × 4 sensors |

Temperature and airflow are **not** in the paper's observation space. The
paper's plume simulation advects odor with a wind velocity field, but the
fly's observation is odor concentration, not airflow. If this project adds
temperature or airflow, they are custom modalities, not FlyGym APIs.

A bare `Mapping[str, np.ndarray]` can hold every row in the table: ndarrays
already support scalars, vectors, matrices, images, and time series. What a
bare mapping loses is the metadata that makes the contract safe: shape,
dtype, unit, coordinate frame, and sensor/axis order. The project's contract
philosophy (see ADR-0002) is to make those explicit and validated at
construction, so the container needs a companion specification.

## Decision

1. **Replace the fixed sensory fields with one container.** `FlyObservation`
   becomes:

   ```python
   @dataclass(frozen=True)
   class FlyObservation:
       name: str
       pos: np.ndarray  # (3,) mm
       quat: np.ndarray  # (4,) wxyz
       senses: Mapping[str, np.ndarray]
   ```

   `pos` and `quat` stay top-level: they are the fly's base pose and are
   always present. `senses` holds every sensory reading. `odor` and `contact`
   move into `senses`; no compatibility properties are kept (the project is
   pre-1.0 and has no external consumers).

2. **A `SenseSpec` registry is part of the contract.**

   ```python
   @dataclass(frozen=True)
   class SenseSpec:
       key: str
       shape: tuple[int | None, ...]  # None matches any length
       dtype: np.dtype
       unit: str
       frame: str  # "world", "sensor", "eye", "joint", ...
       axis_labels: tuple[tuple[str, ...] | None, ...]
       sample_period_s: float | None = None
       description: str = ""
   ```

   `SENSE_SPECS: Mapping[str, SenseSpec]` is a read-only registry. It is the
   single source of truth for shape, dtype, unit, frame, and axis order.
   `SenseSpec` validates its own metadata at construction; the registry
   validates unique keys and `spec.key == registry_key` at import time.

3. **`FlyObservation` validates every sense and freezes it.**

   - Keys must exist in `SENSE_SPECS`; an unknown key raises `ValueError`
     listing the known keys (typos do not pass silently).
   - Each value is converted to `spec.dtype`, shape-checked against
     `spec.shape` (`None` matches any length), and checked for NaN/Inf when
     the dtype is floating point.
   - A writable array is copied and marked read-only. An already read-only
     array is kept by reference, so a cached vision readout is not copied on
     every physics step. Producers must never mutate an array after passing
     it to an observation.
   - The mapping is wrapped in `types.MappingProxyType`, so it cannot be
     mutated after construction.
   - An absent key means the sense is disabled. Values are never `None`.
     An empty mapping is allowed; `pos`/`quat` are always present.

4. **Initial registry entries.**

   | key | shape | dtype | unit | frame | axis order |
   |---|---|---|---|---|---|
   | `odor` | `(4,)` | float64 | a.u. | sensor | `LMax, RMax, LAntenna, RAntenna` |
   | `contact` | `(n, 3)` | float64 | µN | world | 6 legs × (tibia, tarsus1-5), then x/y/z |

   `n` is 36 with the current adapter. The model uses mm-g-s, so its force
   unit is `g·mm/s² = 1e-6 N`; the fly's weight `m·g` is about 20 model
   units, matching its ~2 mg mass. The adapter
   emits both keys every step. `OdorTaxisPolicy` reads `obs.senses["odor"]`;
   its numerical behavior is unchanged. The old `contact=None` case becomes
   "the `contact` key is absent".

5. **A small access helper.** `FlyObservation.sense(key)` returns the array
   and raises `KeyError` naming the available keys when the sense is absent.
   `key in obs.senses` remains the availability check.

6. **Versioning.** `CONTRACT_VERSION` goes from `0.2.0` to `0.3.0` because
   `odor` and `contact` moved (breaking). While the version is below `1.0`,
   a breaking change bumps the minor version, as `0.1.0 -> 0.2.0` did.
   Adding a new key to `SENSE_SPECS` is a minor bump. Changing an existing
   key's shape, dtype, unit, frame, or axis order is a breaking change.
   Removing a key is breaking.

7. **No other contract changes.** `Observation`, `Snapshot`, `FlyAction`,
   `SteeringCommand`, `Controller`, `SteeringPolicy`, `Environment`,
   `Viewer`, `Recorder`, and the loop keep their current signatures.
   `Observation.odor_sources` stays for now; world-level context is a
   separate axis (see Follow-up).

8. **Future modalities are additive.** The following are proposed shapes,
   not implemented in this ADR. Each needs a `SenseSpec`, an adapter reading,
   docs, and a version bump; none needs a change to the `senses` container
   type.

   | key | shape | dtype | unit | frame | notes |
   |---|---|---|---|---|---|
   | `vision` | `(2, 721, 2)` | float32 | relative | eye | `get_ommatidia_readouts`; left/right × ommatidia × yellow/pale |
   | `temperature` | `(4,)` | float64 | °C | sensor | same four points unless the thermal model defines others |
   | `airflow` | `(4, 3)` | float64 | mm/s | world or body | the frame must be explicit in the spec; decide when the flow model exists |
   | `joint_angles` | `(42,)` | float64 | rad | joint | `Simulation.get_joint_angles` |
   | `joint_velocities` | `(42,)` | float64 | rad/s | joint | `Simulation.get_joint_velocities` |
   | `joint_forces` | `(42,)` | float64 | N·mm | joint | `Simulation.get_actuator_forces`; confirm units |
   | `heading` | `(3,)` | float64 | unit vector | world | anterior-posterior axis |

   Time-series modalities (for example audition) also fit as an ndarray with
   an explicit time axis and `sample_period_s`. A non-array modality would be
   a separate contract change; none is known.

9. **Vision is supported but must be cached.** `get_ommatidia_readouts`
   renders two eye cameras and maps the raw images to 721 ommatidia per eye.
   It must not run every `1e-4 s` physics step. The adapter caches the last
   readout per fly and refreshes it at a configured rate;
   `SenseSpec.sample_period_s` records the nominal period. The cached array
   is read-only and replaced, never mutated in place. If a policy later needs
   exact staleness, an additive `sense_times: Mapping[str, float]` can be
   added; it is not part of this decision.

10. **Recording is a separate milestone.** `flies.jsonl` will serialize a
    configured subset of `senses` as JSON arrays. High-dimensional vision is
    not written per step; it belongs in a video or a separate frame store.
    This ADR fixes only the in-memory contract.

## Alternatives considered

| Alternative | Why not |
|---|---|
| Keep one typed field per modality (`odor`, `temperature`, `airflow`, `vision`, `contact`, ...) | Every new modality changes the dataclass and every consumer; the interface would need a breaking change each time, which is exactly what the maintainer wants to avoid |
| Bare `Mapping[str, np.ndarray]` with no registry | Shape, unit, frame, and axis order become implicit; a swapped eye or a wrong axis order passes silently; conflicts with the typed-contract approach of ADR-0002 |
| `Mapping[str, SenseReading]` where each reading carries its own spec and timestamp | Self-describing and supports per-sense timestamps, but duplicates static metadata per fly per step, forces every policy to unwrap `.data`, and is heavier than the problem requires; timestamps can be added later as a separate mapping |
| A fixed `Senses` dataclass with known fields plus an `extra` mapping | Two access paths; still changes for each typed modality; does not solve the general case |
| Keep `odor` and add `extra_senses` | Minimal migration, but two parallel APIs and a permanent special case for odor; `contact` still needs a home |
| Put world sources into `senses` | Conflates per-fly sensory readings with world context; world context has different shapes and consumers |

## Consequences

### Positive

- One stable container. Adding vision, temperature, or airflow does not
  change `FlyObservation`'s type or the controller/policy protocols.
- Shape, dtype, unit, frame, and axis order are centralized and validated at
  construction; a typo or a shape drift fails early instead of silently
  producing a wrong turn.
- Policies can fuse modalities by reading multiple keys; the loop and
  controller stay modality-agnostic.
- Vision fits naturally as `(2, 721, 2)`; the paper's observation inventory
  maps onto registry entries without a new type.
- `contact` becomes a normal sense; the special `None` field disappears.

### Negative / risks

- Breaking change: `obs.odor` becomes `obs.senses["odor"]`, and
  `obs.contact` becomes `obs.senses["contact"]` or absence. All fakes,
  tests, and docs must be updated in the same change.
- No IDE autocomplete for sense names; the registry and `docs/contracts.md`
  must be read. The `sense()` helper gives a clear runtime error.
- `shape=(None, ...)` is weaker than an exact shape, and `axis_labels` are
  documentation rather than enforcement. Fixed-shape modalities should use
  exact shapes.
- `dtype` coercion can mask a producer bug (for example float64 to float32).
  The adapter tests must cover the actual dtypes.
- Large vision arrays require caching and a staleness rule; rendering cost
  is unmeasured. The `sample_period_s` bound is not a hard freshness
  guarantee.
- `MappingProxyType` is not directly JSON-serializable or picklable;
  recorders must iterate over the mapping. Observations are not currently
  pickled, so this is a documentation issue rather than a blocker.
- World-level context (`Observation.odor_sources`) remains modality-specific.

## Follow-up

- [x] ADR + issue (PR #15; issue #14)
- [x] Contract implementation: `SenseSpec`, `SENSE_SPECS`,
  `FlyObservation.senses`, `sense()`, tests; `CONTRACT_VERSION` `0.3.0`
- [x] Adapter: emit `odor` and `contact` under `senses`; tests
- [x] Steering: `OdorTaxisPolicy` reads `senses["odor"]`; tests
- [x] Docs: `docs/contracts.md`, `docs/data_format.md`,
  `docs/architecture.md`, `README.md`
- [ ] Vision spike: `fly.add_vision()`, multi-fly eye-camera naming, render
  cost, update rate, cache; no commitment to ship
- [ ] `sensing` config section before the first non-odor modality
  (`enabled`, update rate, and modality-specific fields)
- [ ] World context `Observation.sources` when temperature or airflow
  overlays are needed
- [ ] Multi-channel odor `(k, 4)` if the aversive or multi-odor task is
  implemented
- [ ] M3: generic `senses` in `flies.jsonl`; vision frames not per-step JSON

## Notes

Paper: S. Wang-Chen et al., "NeuroMechFly v2: simulating embodied
sensorimotor control in adult Drosophila," *Nature Methods* (2024),
doi:10.1038/s41592-024-02497-y. The observation inventory is in
Supplementary Note 1, "Observation space (for each fly)." The 2024-08-22
postprint was used.

FlyGym 2.1.0 APIs (installed source, `site-packages/flygym/`):

- `simulation.py:155-179` — `get_joint_angles`, `get_joint_velocities`
  (`(n_jointdofs,)`, rad and rad/s);
- `simulation.py:207-221` — `get_actuator_forces` (`(n_actuators,)`);
- `simulation.py:223-259` — `get_ground_contact_info` (six legs × 16 values);
- `simulation.py:261-328` — `get_bodysegment_contact_forces` (`(m, 3)`,
  world frame);
- `simulation.py:330-341` — `get_site_positions` (`(n_sites, 3)`, mm);
- `simulation.py:408-461` — `get_raw_vision` (`(2, height, width, 3)`);
- `simulation.py:463-485` — `get_ommatidia_readouts` (`(2, n_ommatidia, 2)`,
  float32);
- `compose/fly/base_fly.py:549` — `add_vision`;
- `assets/model/neuromechfly/compound_eye.npz` — 721 ommatidia per eye;
  `pale_mask` has shape `(721,)`.

Current project references:

- `multifly/adapters/flygym_env.py:67-72` — the four odor sensor points;
- `multifly/adapters/flygym_env.py:266-303` — observation construction and
  the inverse-square odor field;
- `multifly/steering/odor_taxis.py` — the M2 policy that will read
  `senses["odor"]`;
- ADR-0003 — why odor is implemented in the adapter (FlyGym 2.1.0 has no
  olfaction API).

The paper's odor observation is `R^{k×4}`; the current contract is scalar
`(4,)` (`k = 1`). Multi-channel odor is a future change to the `odor` spec,
not to the `senses` container. The paper sampled visual experience at 500 Hz
for its FlyVision model; this project should choose its own rate based on
rendering cost, not copy 500 Hz blindly.