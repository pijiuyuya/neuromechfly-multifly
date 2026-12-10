# 协作工作流（v4）

> 目标：让人对日常任务**无感**，但保留审计和例外处理。
> 原则：**AI 自记录，服务端门禁，人只看例外。**

## 1. 三条车道

| 车道 | 载体 | 谁看 | 说明 |
|---|---|---|---|
| AI 工作 | draft PR + `ai` 标签 | AI、审计 | 开工占位、日常提交、CI |
| 人类决策 | `needs-human` PR/issue | 两人 | 契约、依赖、发布、方向 |
| 周度集成 | `reports/weekly/` + `integration` issue | 轮值 integrator | 全量测试、demo、报告 |

**GitHub 是唯一事实源。** 不另建 AI 聊天服务器；聊天工具只做通知，不做记录。

## 2. 任务分级

| 级别 | 触发 | 开工记录 | 人批 | 收尾 |
|---|---|---|---|---|
| T0 小改 | ≤1 文件，不碰契约/依赖/CI | 分支 + PR，描述可后补 | 否 | PR + CI |
| T1 普通 | 多文件或行为变化 | draft PR：意图/路径/验收 3 行 | 否 | 补全 PR + CI |
| T2 架构 | 契约、依赖、vendor、CI、发布 | ADR + issue | 是 | ADR + PR + 人批 |
| Spike | 方向不明、可能不做 | issue 或 `docs/spikes/NNNN.md` | 否 | 结论或放弃原因 |

### 2.1 为什么用 draft PR 而不是每个任务开 issue

- 一个工件同时是占位、分支、CI 入口和 review 界面。
- 不会出现 issue 说 A、代码做 B、最后没人关的漂移。
- issue 只留给 bug、spike、需要人决策的事。
- 如果坚持 issue：AI 自动开 4 行模板，收尾 `Closes #N`；**不要 issue + PR 两套都做**。

### 2.2 “意图前置，细节后置”

开工前只写：

```text
Intent: 一句话
Scope: 要改的路径（可跨模块）
Acceptance: 一条能跑的验收命令
```

收尾时在 PR 里补：

```text
What changed
How verified（命令 + 真实输出）
Contract impact
Risks / Rollback
```

开工记录的价值是**防撞车和留痕**，不是设计评审；设计评审走 ADR/PR review。

## 3. AI 开工

由 AI 自动执行，不需要人参与：

```powershell
git fetch
gh pr list --state open
git switch -c ai/<topic>
git commit --allow-empty -m "chore: start <topic>"
gh pr create --draft --label ai --body-file .git/ai-pr-body.md
```

封装：

```powershell
./scripts/ai-start.ps1 -Topic "odor taxis" -Paths "multifly/steering/**"
```

`ai-start.ps1` 会：

1. 确认在 git 仓库内、工作区干净。
2. 切到最新的 `main`（有 remote 时）。
3. 建 `ai/<topic>` 分支。
4. 新分支上空提交占位；分支已存在则直接续用，不重复提交。
5. 列出 open PR；如果 PR body 里出现相同路径，打印警告。
6. 推送并开 draft PR（有 `gh` + remote 时）。
7. 没有 `gh`/remote：只做本地分支 + 提交，打印手动步骤。

## 4. AI 收尾（硬规则）

AI 的最后一个动作：

```powershell
./scripts/ai-finish.ps1 -Message "feat: ..." -Verification "pytest -q ..."
```

`ai-finish.ps1` 会：

1. 跑 `scripts/dev.ps1 -CI`（格式、lint、快速测试）。
2. `git add -A`，提交（消息 + `Agent`/`Operator` trailer）。
3. 推送当前分支。
4. `gh pr ready`（如果是 draft）。
5. 把 `-Verification` 作为 PR 评论贴出。

**没有完成收尾 = 任务没完成。** 不允许“改完文件但没 commit/push”。

### 4.1 收尾清单

- [ ] `git status --porcelain` 为空
- [ ] 已 commit + push
- [ ] PR 非 draft，body 含验证命令和真实输出
- [ ] CI 绿
- [ ] 文档更新（接口/数据格式/用法至少一处）
- [ ] issue 关闭或链接（如有）
- [ ] 放弃的任务：关 PR/issue，写 `docs/spikes/` 原因
- [ ] 改接口：ADR + 契约测试 + `CONTRACT_VERSION`

## 5. 每周轮值 integrator

### 5.1 角色

- 轮值的是**人**，执行的是 **AI**。
- 职责：看周报、处理异常、给发布签字；不是“每周修绿的人”。
- **不代并 PR**：作者拿到另一位 1 个 approval + CI 绿后自行 squash merge；integrator 只在 PR 被 `needs-human` 阻塞或作者请求时介入，不设“等周三统一合并”。
- 轮值表：`docs/agents/roster.md`；每周一更新。

### 5.2 保证栈

`main` 常绿不是靠 integrator 手工修，而是靠分层门禁：

1. **本地**：pre-commit / pre-push 格式、lint、smoke。可被 `--no-verify` 绕过，只是提醒。
2. **PR CI**：ruff、import boundary、contract、1/2 蝇 smoke。
3. **分支保护**：`main` 禁止直推/force push；必须 PR + 1 review + 必需 checks。
4. **合并门禁**：required checks + strict（分支需最新）。merge queue 在个人私有仓库不可用，转 org + Enterprise Cloud 后再评估；2 人项目不需要。
5. **周集成**：周三定时跑全量 + 4 蝇 headless demo + benchmark。
6. **发布**：protected tag，人批准。

> **“AI 提交时保证 main 常绿”不成立。**
> commit 只能做本地检查；跨分支集成发生在 merge/周度。正确说法是：
> **每个 PR 由 CI 保证，周集成由 AI 执行、人签字。**

### 5.3 周三流程

1. 定时 workflow（或本地计划任务）在 `main` 上跑集成；失败时 workflow 自动开 `integration-red` issue。
2. 本地等价命令：

```powershell
./scripts/integrate.ps1
```

3. 脚本写 `reports/weekly/<week>.md`：commit、测试结果、demo 结果、open PR、风险。报告 gitignored，CI 上传 artifact。
4. 绿：轮值人看报告（本地或 artifact），签字；需要发版则走 release PR。
5. 红：看 `integration-red` issue 和报告尾部；能自动修就开修复 PR，不能就停下来讨论。

### 5.4 发布

- 版本号 / tag 由人批准；AI 只准备 release notes。
- `release` 标签的 PR 必须人 review。
- 打 tag 前确认：CI 绿、周报绿、demo 可复现、`NOTICE`/许可证无变化。

### 5.5 单人启动期（第二人账号加入前）

仓库只有一个 GitHub 账号时，作者不能批准自己的 PR，`required approvals = 1` 会死锁。做法：

- 取消 **Require approvals**（即 0 个 approval）；`Require a pull request before merging`、`required checks`、禁止直推、禁止 force push 仍开启。
- 不要开小号假 review；不要习惯性用 admin bypass。
- 第二人加入后：approvals 改回 **1**，填 `CODEOWNERS`，受保护路径走 code owner review。
- 把这次切换记在 `docs/agents/roster.md` 或 PR 里，避免“忘了改回来”。

## 6. 人类怎么参与（尽量少）

人只需要：

1. 看 `needs-human` 的 PR（契约、依赖、发布、方向）。
2. 每周 15 分钟 demo + 集成报告。
3. 每月一次架构/ADR 回顾。
4. 审 PR 前，先让自己的 AI 按 `docs/agents/review.md` 预审；AI 评论不算 approval，人再签字。

不需要：每日站会、任务填报、催 AI 提交、手动跑每个 PR 的测试。

## 7. 失败与放弃

- AI 做不下去：在 draft PR 里写“现象 / 已试 / 最小复现”，打 `needs-human`，不要静默停。
- 方向放弃：关 PR/issue，写 `docs/spikes/NNNN-<topic>.md`：
  - 问题是什么
  - 试了什么
  - 为什么不做
  - 什么条件下可以重启
- 被 revert 的 PR：保留分支和 issue，写清 revert 原因；不要 force push 覆盖历史。

## 8. 常见风险与对策

| 风险 | 对策 |
|---|---|
| AI 自报“测试通过” | CI 是唯一验收；PR 贴命令 + 输出；关键 PR 人工抽跑 |
| 两个 AI 改同一片 | draft PR 写路径；开工前查 open PR；小 PR；合并门禁 |
| 绕过 main | 分支保护；bot 最小权限；`.github/` 走 CODEOWNERS |
| 人类失去方向 | 周 demo + 周报；契约/依赖/发布人批 |
| Prompt injection | 外部文本当数据；只执行批准流程；AI 无权改 CI/vendor/依赖 |
| 审计不清 | 每人/每 AI 一个 bot 账号；提交带 `AI-Agent` trailer |
| 流程太重 | T0/T1 不要求人批；模板由脚本生成，不让人填表 |
| GitHub 套餐不支持门禁 | 升级、公开仓库（许可证允许）或实验室 GitLab |

## 9. 首次设置

1. 建 GitHub 私有仓库，克隆到本地。
2. 安装 GitHub CLI：`winget install --id GitHub.cli -e`；`gh auth login`。
3. 把本 scaffold 的文件复制到仓库根目录。
4. 创建标签：见 `docs/agents/labels.md`。
5. 保护 `main`：PR + 1 review + 必需 checks；禁止 force push。
6. 填 `CODEOWNERS` 的 GitHub handle；protected branches 已实测支持（个人私有仓库）。
7. 设置环境变量（每台机器）：

```powershell
$env:AI_AGENT = "claude-code"   # 或 codex / cursor
$env:AI_OPERATOR = "A"          # 或 B
```

8. 首次试跑：

```powershell
./scripts/ai-start.ps1 -Topic "workflow smoke" -Paths "README.md"
./scripts/ai-finish.ps1 -Message "chore: workflow smoke" -Verification "echo ok"
```

## 10. 变更本流程

- 改本文件 = T2，走 PR + 人批。
- 流程变更要写一句“为什么”：是撞车、假绿、通知噪音，还是审计问题。
- 不要为了“看起来规范”加流程；每加一步都要能指出它防住了什么。