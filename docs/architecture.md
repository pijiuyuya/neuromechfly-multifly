# 架构

> 目标：2–4 只 NeuroMechFly v2 果蝇在同一个 MuJoCo 环境里，各自根据同一静态气味源独立转向。
> 约束：两人不固定分工，模块边界必须让人和 AI 都能随时接手。

## 1. 分层与依赖方向

```text
presentation     viewers/, cli/, scripts/         只读 Snapshot，不改物理
evaluation       metrics/, records/, experiments/ 只读 Snapshot/Action
domain           controllers/, steering/          纯计算，不碰 FlyGym
adapter          adapters/                        唯一 import FlyGym/MuJoCo
core             core/                            契约、配置、循环、组装根
```

依赖只能向下：

- `core` 不 import `flygym`、`mujoco`、`dm_control`、`matplotlib`、`torch`（`dm_control` 是迁移前的遗留，仍由边界测试禁止）。
- `controllers`、`steering`、`metrics`、`records`、`viewers` 同样不 import 上述库。
- 只有 `adapters/` 可以 import FlyGym/MuJoCo。Viewer 需要的底层句柄由 adapter 创建，再以不透明 `SceneHandle` 传给 `Viewer.open()`。
- `adapters/` 只能 import `core/`（和自己）；不得 import `controllers/`、`steering/`、`viewers/`。共享的数据类型放 `core/`，例如 `core/gait.py` 的 `GaitCycle`。
- 跨层只通过 `multifly/core/contracts.py` 的 dataclass / Protocol 通信。
- `core/build.py` 是组装根：允许 import `adapters`（函数内延迟 import）、`controllers`、`steering`、`viewers`；其它 `core/*` 不允许 import `adapters`。

`tests/test_import_boundaries.py` 用 AST 强制执行这些规则；违反时 CI 直接红。

## 2. 模块地图

```text
multifly/
  core/
    contracts.py      FlyObservation / SenseSpec / FlyAction / Observation / Snapshot / Protocol
    gait.py           后端无关的 GaitCycle（adapter 采样、controller 消费）
    config.py         pydantic v2 严格配置；YAML 读写与指纹
    registry.py       组件注册表（按字符串名挑实现）
    loop.py           固定步长循环：steering.command -> controller.act -> env.step -> viewer.update
    build.py          组装根：配置 -> 具体 adapter/controller/viewer
  adapters/
    flygym_env.py     FlyGym 2.1.0 Simulation 包装；多蝇、气味场、快照
    gait.py           从内置 single_steps_v2.npz 采样出后端无关的 GaitCycle
    assets/           官方单步数据的 pickle-free 转换（来源与哈希见 README）
    flygym_viewer.py  passive viewer 句柄（唯一接触 mujoco.viewer 的地方）
  controllers/
    straight_walk.py  M0：预编程步态直走
    turning.py        M1：从 HybridTurningNMF 抽取的转向控制器
    cpg.py            M1：CPGNetwork 的本地副本
  steering/
    scripted.py       M1：固定的左右 DN，用于 demo 与集成测试
    odor_taxis.py     M2：Eq. 3–6（吸引分支）-> 左右 DN
  metrics/
    basic.py          成功率、到源时间、路径长度
  records/
    jsonl_npz.py      flies.jsonl / events.jsonl / states.npz
  viewers/
    live.py           passive viewer（由 adapter 提供启动句柄）
    replay.py         1× 回放
    headless.py       无窗口，供 CI/批处理
  cli/
    demo.py           python -m multifly.cli.demo
```

未实现的目录先不创建；不要为了“看起来完整”放空文件。

## 3. 一次运行的调用链

```text
load_config(path)
  -> build_environment(cfg)      # adapter
  -> build_controllers(cfg)      # 每蝇一份，互不共享可变状态
  -> build_steering(cfg)         # 记录模式下包一层 RecordingSteeringPolicy
  -> make_run_dir / make_run_meta
  -> JsonlNpzRecorder + BasicMetrics
  -> build_viewer(cfg)
  -> Loop(env, controllers, viewer, steering, recorders, metrics).run(seed, meta)
```

循环每个物理步：

1. `obs = env.snapshot().obs`（或上一步的返回值）。
2. 每 `decision_interval` 才调用 `steering.command(fly_obs)`；中间步沿用上一次 DN。
3. `controller.act(fly_obs)` 用 DN + CPG 产生 `FlyAction`。
4. `env.step({name: action})`。
5. 在「该记录或该刷 viewer」的步上拍一次 `Snapshot`：metrics 先 `update`，recorder 再 `on_step`；viewer 按 `sync_every` 更新。`record_every = min(logging.interval_steps, logging.states_every)`，因此 JSONL 与 states.npz 的采样点都能精确命中。

顺序固定为「先物理、后 metrics/recorder、最后 viewer」。viewer 永远不写 `qpos/qvel`；recorder 也在 viewer 之前跑，所以关窗口导致的停止仍会留下已记录的数据。循环结束后 `Metric.result()` 汇总成 `summary`，`on_end(summary)` 写 `summary.json`。

> `Loop` 已实现 1–5：`decision_interval` 降频、每蝇派生 seed、检查 `recorders` 时强制要求 `RunMeta`、viewer 同步、recorder/metrics 接入。多蝇时每个 controller / steering policy 独立一份，不共享可变状态。

## 4. 扩展点

| 想换什么 | 新增/修改 | 不需要改 |
|---|---|---|
| 物理后端（MJX、Isaac） | 新 `Environment` adapter | controllers、steering、metrics、viewer（Snapshot 契约不变） |
| 转向算法 | 新 `SteeringPolicy` | CPG/controller、环境 |
| 步态/CPG | 新 `Controller` | 气味策略、环境 |
| 新增观测模态（温度、气流、视觉） | `SENSE_SPECS` 加 key；adapter 填充 `senses` | `FlyObservation` 类型、控制器/策略协议、循环 |
| 显示方式 | 新 `Viewer` | 物理、控制器 |
| 统计指标 | 新 `Metric` | 其它全部 |
| 记录格式 | 新 `Recorder` | 其它全部 |

新增实现后在 `core/registry.py` 注册字符串名，配置里只写名字，不写 import 路径。

## 5. 确定性

- 一个 master seed；用 `np.random.SeedSequence(master).spawn(2n)` 给每蝇/每模块派生，禁止全局 `np.random`。
- 前 n 个序列按 `fly_names` 顺序给 controller，后 n 个给 steering policy；controller 的 seed 不因是否启用 steering 而变。
- 派生出的 seed 写进 `env.json` / 日志，失败可复现。
- 固定 `timestep=1e-4 s`；改步长必须先过足部接触回归并写 ADR。
- 跨机器不保证逐位一致；用统计指标比较，不用单条轨迹。

## 6. Viewer 与线程

- `mujoco.viewer.launch_passive` 必须在主线程创建和 `sync()`。
- 物理步进与 viewer 更新串行；不可以在 viewer 回调里改物理。
- Live 模式是**慢放**，不是 1×；1× 演示用 `python -m multifly.cli.demo --replay runs/<run>`
  回放 `states.npz`。`ReplayViewer` 只按样本调用 `FlyGymScene.show_state()`：写 `qpos/qvel` 后
  `mj_forward`，不调用 `mj_step`，因此不会重新积分物理。
- 配置里写 `viewer.mode: replay` 不能用于正常 build；`_build_viewer` 会报错并指向上面的命令。
- `viewer.overlay: [odor]` 在 adapter 的 `FlyGymScene` 里把气味源画进 `Handle.user_scn`；这是纯展示层几何，不写 `mj_data`，不改变物理。
- 无显示器/CI 用 `HeadlessViewer`，不 import `mujoco.viewer`。

## 7. 错误处理

- 配置错误：pydantic 在启动时抛 `ValidationError`，不进入仿真。
- 契约错误：dataclass 构造时抛 `ValueError`（形状、NaN、未知 sense key、重复蝇名）。
- 物理发散：adapter 在每步后检查 `qpos/qvel` 是否有限，发现 NaN/Inf 时抛 `RuntimeError` 并停止，不静默继续。demo CLI 在记录模式下先写 `physics_error` 事件，再让异常冒泡。
- 记录错误：`JsonlNpzRecorder` 每行 flush，中途失败已写入的数据保留；`close()` 幂等，仍会尽量写出 `states.npz` 和 `run_end`。`summary.json` 只在 `on_end` 成功后存在，所以缺 `summary.json` 表示运行没有正常完成。
- 不支持的配置（例如 M0 的 `inter_fly_collision=true`、`logging.video=true`）：启动时显式报错，不悄悄忽略。

## 8. 刻意不做的事

- 不为每个未来功能预先建目录/接口；第二个用例出现再抽象。
- 不把 FlyGym 的 `Fly`/`Simulation` 泄漏进 core。
- 不在 viewer 里做物理或策略计算。
- 不把 4 蝇硬编码进环境；`flies.n` 是配置。