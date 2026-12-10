## Intent

<!-- One paragraph: what problem does this solve? Link the issue/draft PR. -->

Closes #

## What changed

<!-- Bullet list. Mention any contract, config, or data-format change. -->

-

## How verified

<!-- A command that a reviewer can run, plus the real output. Do not paste "it works". -->

Command:

```powershell
# e.g. python -m pytest -q tests/contract
```

Output:

```text
# paste the real tail here
```

## Contract impact

- [ ] None
- [ ] Yes — ADR: `docs/adr/NNNN-*.md`; `CONTRACT_VERSION` updated
- [ ] Yes — downstream adapter/viewer updated

## AI usage

- Agent:
- Operator:
- [ ] I read `AGENTS.md`, `docs/contracts.md`, and `docs/agents/workflow.md`
- [ ] I did not guess FlyGym/MuJoCo APIs; citations are in the code/comments
- [ ] No secrets, tokens, large files, or vendor changes

## Risks / rollback

<!-- What could break? How do we revert? -->

-

## Checklist

- [ ] `git status --porcelain` is empty
- [ ] Tests added/updated; golden/determinism test if behavior changed
- [ ] Docs updated (contracts/data format/usage)
- [ ] CI green
- [ ] PR is < 400 changed lines (or split is explained)
- [ ] No force push; no direct push to `main`

## Review

- [ ] Reviewer's AI pre-review posted (see `docs/agents/review.md`; AI comments are not an approval)
- [ ] Human reviewer signed off
- [ ] Solo bootstrap exception recorded, if there is no second reviewer yet