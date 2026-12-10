---
name: AI task
about: A bounded task started by an AI. Prefer a draft PR for code; use this for multi-step or cross-session work.
title: "[AI] "
labels: ai, claimed
assignees: ''
---

## Intent

<!-- One sentence. What outcome do we want? -->

## Scope (paths)

<!-- Files/directories this task may touch. This is the collision-avoidance contract. -->

- `multifly/...`

## Acceptance

<!-- One runnable command and the expected result. -->

```powershell
# e.g. python -m pytest -q tests/contract/test_steering.py
```

## Constraints

- [ ] Does not change `multifly/core/contracts.py`
- [ ] Does not add/upgrade dependencies
- [ ] Does not touch `.github/` or `vendor/`
- [ ] If any box above is false: ADR + `needs-human` before coding

## Agent / Operator

- Agent:
- Operator:

## Status

- [ ] Claimed
- [ ] Draft PR opened: #
- [ ] Ready for review
- [ ] Closed / abandoned (reason in `docs/spikes/`)