# ADR-0001: Use pydantic v2 for run configuration

- Status: proposed
- Date: 2026-12-10
- Deciders: project maintainers
- Related: M0 config loading, `multifly/core/config.py`

## Context

The project needs one validated `RunConfig` assembled from YAML/CLI, with clear errors for unknown keys and wrong types. The current `neuromechfly-v2` conda environment does not have pydantic installed. The alternative is hand-written dataclasses plus validation, which tends to drift as config grows.

## Decision

Add `pydantic>=2` as the only new runtime dependency in M0. Use models with `extra="forbid"`, explicit units/shapes in field descriptions, and write the resolved config (including defaults) to the run directory.

## Alternatives considered

| Alternative | Why not |
|---|---|
| dataclasses + manual `validate()` | Works for 5 fields; error messages and nested validation get messy; easy to forget a field |
| attrs + cattrs | Good, but another dependency and less familiar to collaborators |
| OmegaConf | Good for Hydra-style configs, but heavier than needed for one `RunConfig` |
| No validation, trust YAML | Silent typos (`n_fly` vs `n_flies`) cost more than the dependency |

## Consequences

### Positive

- Unknown keys fail fast (`extra="forbid"`).
- Nested config (`flies`, `controller`, `viewer`, `logging`) stays readable.
- JSON schema export can drive docs/editor autocomplete later.

### Negative / risks

- New dependency must be installed in the shared conda env and CI.
- Pydantic v1 vs v2 API differences; pin `>=2,<3`.
- Do not let pydantic models leak into `core/contracts.py`; contracts stay plain dataclasses/Protocols.

### Follow-up

- [ ] Add `pydantic>=2,<3` to `pyproject.toml`
- [ ] Install in `neuromechfly-v2`
- [ ] Add config tests: unknown key, wrong type, defaults, seed derivation
- [ ] Write resolved config to `runs/<id>/config.yaml`
- [ ] Update `docs/contracts.md` / `docs/data_format.md` if fields change

## Notes

The plan's M0 scope treats this as the only new runtime dependency. If pydantic cannot be installed in the frozen environment, fall back to dataclasses + manual validation and mark this ADR superseded.