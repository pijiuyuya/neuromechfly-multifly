# 试跑记录（2026-12-10）

试跑环境：Windows 11、Windows PowerShell 5.1、Git 2.51.2、**未安装 `gh`**。
试跑仓库在 `E:\claude-scratch\20261210-workflow-trial\repo`（临时，结束后删除）。

## 跑过什么

| # | 场景 | 命令 | 结果 |
|---|---|---|---|
| 1 | 在 main 上收尾 | `ai-finish.ps1 -Message ...` | 按预期拒绝：`Refusing to finish on 'main'` |
| 2 | 本地模式开工 | `ai-start.ps1 -Topic "Workflow smoke test" -Paths README.md -LocalOnly` | 建 `ai/workflow-smoke-test`、空提交 `chore: start ...`、写 `.git/ai-pr-body.md`、打印手动 push/PR 步骤 |
| 3 | 改文件后收尾 | `ai-finish.ps1 -Message "docs: trial workflow smoke" -NoPush` | 跑 `dev.ps1 -CI`（无 pyproject 跳过）、提交、工作区干净 |
| 4 | 在非 main 上集成 | `integrate.ps1` | 按预期拒绝，提示 `-AllowBranch` |
| 5 | 合并后周集成 | `git merge --no-ff`；`integrate.ps1` | PASS，生成 `reports/weekly/2026-W50.md` |
| 6 | 重复开工同一主题 | `ai-start.ps1 -Topic "Workflow smoke test" ...` | 切回已有分支，**不再**加空提交 |
| 7 | 工作区脏时开工 | 改 README 后 `ai-start.ps1` | 按预期拒绝并列出脏文件 |
| 8 | 集成红灯 | 放一个 `exit 1` 的 `run_demo.py`，`integrate.ps1 -AllowBranch -SkipTests` | 报告 `Demo: FAIL (1)`、`Overall: FAIL`、退出码 1 |

另外：4 个 `.ps1` 通过 PowerShell Parser 语法检查；两个 workflow YAML 通过 `yaml.safe_load`；HTML 报告标签检查 0 错误。

## 试跑中发现并修掉的问题

1. **ISO 周算错一天**：`Get-Date` 带当前时分秒，两个时间相减被截断成 342 天，2026-12-10 被写成 W49。改为 `.Date` + `[datetime]::new($year,1,1)` + `TotalDays`，现输出 W50。
2. **重复开工产生多余空提交**：`ai-start.ps1` 现在只在**新建分支**时加 `chore: start`；已有分支直接续用。
3. **周报文件让工作区变脏**，下一次 `ai-start.ps1` 被拒。`reports/weekly/` 已加入 `.gitignore`；报告由 CI 上传 artifact，需要长期保留时人工挑一份提交。
4. **`-AllowBranch` 时仍会 `pull origin main`**：现在只在当前分支是 `main` 时 pull。
5. **跳过测试/没有 demo 时报告仍写 PASS**：现在分别写 `SKIPPED (no pyproject)` 与 `MISSING`，避免假绿。
6. 计划文档与脚本的 PR body 路径不一致（`.github/ai-pr.md` vs `.git/ai-pr-body.md`）：文档已统一为脚本实际使用的 `.git/ai-pr-body.md`。

## 没能测的

- **`gh` 相关路径全部未跑**：自动 push、`gh pr create --draft`、`gh pr ready`、PR 评论、`gh pr list` 路径重叠提示。需要先 `winget install --id GitHub.cli -e` 并 `gh auth login`。
- **GitHub 服务端门禁**：protected branch、required checks、merge queue 需要真实仓库和套餐，脚本层无法验证。
- **GitHub Actions 运行时**：两个 workflow 只做了 YAML 解析，没有在 Actions 上跑过。
- **真实 Python 检查**：仓库里没有 `pyproject.toml`，`dev.ps1` 走的是跳过分支；ruff/pytest 未验证。

## 已知限制（试运行阶段接受）

- 没有 `gh` 时不能自动判断路径冲突，只能靠 `git fetch` + 人看；`ai-start.ps1` 会打印提示。
- `ai-finish.ps1` 用 `git add -A`，会把工作区所有改动收进同一个提交；AI 应在收尾前自己确认没有无关文件。
- PR body 每次开工重写 `.git/ai-pr-body.md`；同一分支重复开工不会保留上次手补的内容。
- 分支落后 main 时不会自动 rebase；由 AI 或 integrator 在合并前处理。
- 周报不入库，审计依赖 Actions artifact（默认 90 天）与失败 issue。