# GitHub 标签约定

## 标签

| 标签 | 颜色（建议） | 用途 |
|---|---|---|
| `ai` | `5319e7` | AI 开的任务/PR |
| `claimed` | `0e8a16` | 已占位，别人不要改同一路径 |
| `needs-human` | `d93f0b` | 需要人决策/审批；人类唯一必须看的标签 |
| `contract` | `b60205` | 动契约，必须 ADR + 人批 |
| `release` | `fef2c0` | 发布相关，必须人批 |
| `spike` | `c5def5` | 探索，不保证进主路径 |
| `integration` | `1d76db` | 周集成 |
| `integration-red` | `b60205` | 周集成失败 |
| `human-only` | `000000` | AI 不评论/不改 |
| `size/S` | `ededed` | < 100 行 |
| `size/M` | `ededed` | 100–400 行 |
| `size/L` | `ededed` | > 400 行，建议拆分 |

## 创建命令

GitHub CLI 已登录后，在仓库根目录执行：

```powershell
gh label create ai --color 5319e7 --description "AI-created task/PR"
gh label create claimed --color 0e8a16 --description "Claimed; do not touch same paths"
gh label create needs-human --color d93f0b --description "Human decision required"
gh label create contract --color b60205 --description "Contract change; ADR + human approval"
gh label create release --color fef2c0 --description "Release; human approval required"
gh label create spike --color c5def5 --description "Exploration; may be abandoned"
gh label create integration --color 1d76db --description "Weekly integration"
gh label create integration-red --color b60205 --description "Weekly integration failed"
gh label create human-only --color 000000 --description "AI must not comment or edit"
gh label create size/S --color ededed --description "< 100 changed lines"
gh label create size/M --color ededed --description "100-400 changed lines"
gh label create size/L --color ededed --description "> 400 changed lines; split"
```

如果标签已存在，`gh` 会报错；可以忽略，或用 `gh label edit` 更新。

## 使用规则

- AI 开工：`ai` + `claimed`。
- 需要人：`needs-human`（唯一会主动通知人的标签）。
- 动契约：`contract`；合并前必须有人批 + ADR。
- 发布：`release`；AI 只能准备 notes。
- 人类专用讨论：`human-only`；AI 不评论。
- 周集成：`integration`；失败加 `integration-red`。

## 通知建议

- 两人都 watch 仓库、但只对 `needs-human`、`contract`、`release` 开邮件/手机通知。
- AI 用 bot 账号操作；通知落在 bot 账号，不打扰人。
- 每周报告由 integrator 主动看，不靠通知。