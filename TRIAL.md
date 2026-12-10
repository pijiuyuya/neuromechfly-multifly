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

## 真实仓库试跑（同日）

- 仓库：<https://github.com/pijiuyuya/neuromechfly-multifly>（private，个人账号）。
- 环境：`gh 2.106.1`，账号 `pijiuyuya`。
- `ai-start.ps1` 生成 draft PR #1（label `ai`）；`ai-finish.ps1` push、转 ready、贴验证评论，均正常。
- PR CI `checks` 通过（约 1 分钟）；`main` 保护已启用：1 review、required check `checks`、strict、禁 force push/删除，`enforce_admins=false`。
- `integrate.ps1 -AllowBranch` 在真实 remote 上 PASS，报告列出 open PR。
- 新发现问题：`gh` 2.106 会往 stderr 打提示，PS 5.1 在 `ErrorActionPreference=Stop` 下把 `2>$null` 当成终止错误；三个脚本已改用 `Invoke-Gh`。PR body 的 UTF-8 BOM 也已去掉。
- PR #1 未合并：作者不能自审，需要第二人 review，或管理员在 UI 里 bypass。合并前 `main` 上仍是旧脚本。

## 没能测的

- **PR 合并与 review 流程**：PR #1 停在「ready + CI 绿」，没有第二人账号可批准，也没有走管理员 bypass。
- **周集成的定时触发**：只在本地跑过 `integrate.ps1`；Actions 的 schedule 尚未触发（可手动 dispatch 验证）。
- **真实 Python 检查**：仓库里没有 `pyproject.toml`，`dev.ps1` 走的是跳过分支；ruff/pytest 未验证。

## 已知限制（试运行阶段接受）

- 没有 `gh` 时不能自动判断路径冲突，只能靠 `git fetch` + 人看；`ai-start.ps1` 会打印提示。
- `ai-finish.ps1` 用 `git add -A`，会把工作区所有改动收进同一个提交；AI 应在收尾前自己确认没有无关文件。
- PR body 每次开工重写 `.git/ai-pr-body.md`；同一分支重复开工不会保留上次手补的内容。
- 分支落后 main 时不会自动 rebase；由 AI 或 integrator 在合并前处理。
- 周报不入库，审计依赖 Actions artifact（默认 90 天）与失败 issue。

## 2026-12-10 复核补充

- 个人私有仓库的 branch protection 实测可用；原生 merge queue 不可用（官方：组织 public 仓库任意套餐，组织 private 仓库需 Enterprise Cloud）。
- 单人账号 + required approvals=1 会死锁；已把「单人启动期 approvals=0，第二人加入后改回 1」写进 `setup.md` / `workflow.md`，不再依赖 admin bypass。
- v4 主干（短分支 + draft PR 占位 + 服务端 gates）保留；新增 `CLAUDE.md` 入口和「reviewer 先 AI 预审、人再签字」。