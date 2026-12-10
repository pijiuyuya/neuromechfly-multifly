# 首次设置清单

> 目标：让两个人在 30 分钟内把 v4 工作流跑起来。
> 这份清单是给**人**看的；AI 只要读 `AGENTS.md` 和 `workflow.md`。

## 1. 建仓库

- 在 GitHub 建私有仓库 `neuromechfly-multifly`。
- 两人加入，角色 `Write`。
- **先确认套餐**：私有仓库是否支持：
  - protected branches（必需 PR、必需 checks、禁止 force push）
  - merge queue（可选）
  
  如果 GitHub Free 私有仓库不支持，选一个：
  1. 升级 GitHub Pro/Team；
  2. 改用实验室 GitLab；
  3. 公开仓库（确认许可证和数据允许）；
  4. 接受门禁降级为约定（不推荐）。

## 2. 本地环境

- Windows 11，PowerShell 5.1。
- 安装 Git（已有）。
- 安装 GitHub CLI：

```powershell
winget install --id GitHub.cli -e
gh auth login
```

- 克隆仓库：

```powershell
git clone <repo-url> E:\neuromechfly\multifly
cd E:\neuromechfly\multifly
```

## 3. 放入 scaffold

把本目录（`workflow-scaffold/`）的内容复制到仓库根目录：

```powershell
Copy-Item -Recurse -Force .\workflow-scaffold\* E:\neuromechfly\multifly\
```

> 不要复制 `.git`（scaffold 本身不是仓库）。

## 4. 建标签

```powershell
cd E:\neuromechfly\multifly
gh label create ai --color 5319e7 --description "AI-created task/PR"
gh label create claimed --color 0e8a16 --description "Claimed; do not touch same paths"
gh label create needs-human --color d93f0b --description "Human decision required"
gh label create contract --color b60205 --description "Contract change; ADR + human approval"
gh label create release --color fef2c0 --description "Release; human approval required"
gh label create spike --color c5def5 --description "Exploration; may be abandoned"
gh label create integration --color 1d76db --description "Weekly integration"
gh label create integration-red --color b60205 --description "Weekly integration failed"
gh label create human-only --color 000000 --description "AI must not comment or edit"
```

## 5. 保护 main

在 GitHub 仓库 Settings → Branches → Add branch protection rule：

- Branch name pattern：`main`
- 勾选：
  - Require a pull request before merging
  - Require approvals：1
  - Dismiss stale pull request approvals when new commits are pushed
  - Require status checks to pass before merging
  - Require branches to be up to date before merging
  - Do not allow bypassing the above settings
- 禁止：
  - Allow force pushes
  - Allow deletions

> 如果套餐不支持，先记录在 `docs/agents/workflow.md` 的“已知限制”，不要假装有门禁。

## 6. 填 CODEOWNERS

编辑 `CODEOWNERS`，把 `@YOUR_GITHUB_HANDLE` 换成实际 handle（两个人都填，或填团队）：

```text
/multifly/core/contracts.py @alice @bob
/.github/ @alice @bob
/vendor/ @alice @bob
/pyproject.toml @alice @bob
/environment.yml @alice @bob
```

提交前确认 GitHub 能识别这些用户，否则 CODEOWNERS 不生效。

## 7. 设置本地身份

每个 AI/每人建议使用独立 bot 账号；至少设置：

```powershell
git config user.name "Alice (Claude Code)"
git config user.email "alice+claude@users.noreply.github.com"
```

并在提交时带：

```text
Agent: claude-code
Operator: Alice
```

## 8. 首次试跑

```powershell
$env:AI_AGENT = "claude-code"
$env:AI_OPERATOR = "A"

./scripts/ai-start.ps1 -Topic "workflow smoke" -Paths "README.md"
# 改一行 README
./scripts/ai-finish.ps1 -Message "docs: workflow smoke" -Verification "echo ok"
```

确认：

- 分支 `ai/workflow-smoke` 存在；
- draft PR 已开；
- PR body 有 Intent/Scope/Acceptance；
- `ai-finish` 后 PR 变成 ready，且有验证评论。

## 9. 周集成

- 编辑 `docs/agents/roster.md`，填本周 integrator。
- 确认 `.github/workflows/weekly-integration.yml` 的 cron 是周三。
- 第一次手动跑：

```powershell
./scripts/integrate.ps1
```

- 看 `reports/weekly/<week>.md` 是否生成。
- 如果 CI/runner 跑不了 MuJoCo 渲染，保留 headless smoke，完整 demo 在本地跑。

## 10. 常见问题

| 问题 | 处理 |
|---|---|
| `gh: command not found` | 安装 GitHub CLI，重开终端 |
| `gh auth status` 失败 | `gh auth login`，选 HTTPS + browser |
| `git push` 失败 | 检查 remote、权限、分支保护 |
| `ai-start` 说工作区不干净 | 先 commit/stash；不要强行覆盖 |
| `ai-finish` 说 nothing to commit | 检查是否真的改了文件；或只更新 PR |
| GitHub 套餐不支持 protected branches | 升级/换 GitLab/公开仓库；否则记录为已知限制 |