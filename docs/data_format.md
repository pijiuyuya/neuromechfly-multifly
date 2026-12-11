# 数据格式

本文件定义配置、运行目录和记录文件。配置字段变更必须同步这里和
`multifly/core/config.py`；跨层接口（`core/contracts.py`）变更还需要
ADR、契约测试和 `CONTRACT_VERSION` 版本号。

## 1. 配置文件

`configs/default.yaml` 是最小可用示例；所有字段都有默认值，可以只写要覆盖的部分。

```yaml
run:
  name: m0_demo            # 运行目录名的一部分：字母/数字开头，只含 A-Za-z0-9_.-
  duration: 5.0            # 仿真秒数
  seed: 0                  # master seed

world:
  arena: odor
  odor_sources: [[25.0, 0.0, 1.5]]
  peak_intensity: [[1.0]]   # shape (n_sources, n_dimensions)
  inter_fly_collision: false  # M0–M3 固定 false

flies:
  n: 2                     # 1–4；演示目标 2–4
  spawn: circle            # line | circle | random
  heading: source          # source | random；random 均匀采样 [0, 2π)
  radius: 10.0             # circle 半径，mm
  spacing: 5.0             # line 间距，mm
  enable_adhesion: true

controller:
  type: turning            # straight | turning
  decision_interval: 0.05  # 必须是 1e-4 s 的整数倍

steering:
  type: scripted           # none | scripted | odor_taxis
  commands: [[1.2, 0.4], [0.4, 1.2]]  # 按蝇序号，仅 scripted
  attractive_gain: -500    # 仅 odor_taxis
  aversive_gain: 80        # 仅 odor_taxis；M2 无厌恶通道，必须保持默认

viewer:
  enabled: true
  mode: live               # live | replay | off
  sync_every: 5
  follow_fly: -1           # -1 自由相机；0..n-1 跟随
  overlay: []              # [odor] 已实现；dn 需要转向指令 overlay，尚未实现

logging:
  enabled: true            # false 时不写运行目录（--no-record 亦可覆盖）
  interval: 0.05           # flies.jsonl 采样间隔，s
  video: false             # 未实现；true 会被 CLI 显式拒绝
  states_every: 10         # 每 N 个物理步存一次 qpos/qvel
  senses: [odor]           # 写进 flies.jsonl 的 sense 子集，key 必须来自 SENSE_SPECS

metrics:
  success_radius: 2.0      # 距最近气味源的水平距离 ≤ 此值算到达，mm
```

加载规则：

- pydantic `extra="forbid"`：拼错字段名直接报错。
- `run.name` 会成为目录名，因此只允许字母/数字开头，后接字母、数字、`_`、`.`、`-`。
- `flies.spawn: random` 在半径 `flies.radius` 的圆盘内均匀采样位置（不保证最小间距）；`flies.heading: random` 再为每只蝇均匀采样 `[0, 2π)` 朝向。默认 `heading: source` 让所有蝇面向第一个气味源。位置与朝向都由 `run.seed` 派生，同 seed 可复现。
- `odor_sources` 与 `peak_intensity` 行数必须相等；每行 `peak_intensity` 宽度一致。
- `decision_interval` 必须是 `1e-4 s` 的整数倍（0.05 s = 500 步）；`ControllerSection.decision_steps` 给出整步数。
- `logging.interval` 也必须是 `1e-4 s` 的整数倍；`logging.interval_steps` 给出整步数。
- `logging.states_every` 与 `logging.interval_steps` 必须互相整除（例如 10 与 500，或 1000 与 500）。这样循环取两者中较细的节拍拍快照，就能同时命中 JSONL 与 states 的采样点，不会因为互质而退化成每步拍快照。
- `logging.senses` 可省略（默认 `[odor]`），可为空列表；未知 key 或重复 key 直接报错。`contact`（36×3）默认不写。
- `steering.type` 不是 `none` 时 `controller.type` 必须是 `turning`；`straight` 会忽略转向指令，配置直接报错。
- `steering.commands` 只能在 `type: scripted` 时出现，条数必须等于 `flies.n`，每项 `[左, 右]` 都在 `[-0.5, 1.5]` 内。
- `steering.type: odor_taxis` 要求 `controller.type: turning`；`aversive_gain` 必须保持默认 `80`，非默认值会在 build 时显式报未实现（M2 只有吸引通道）。
- `world.peak_intensity` 每行宽度目前必须是 1；多通道气味（例如吸引 + 厌恶）会在 adapter 构造时显式报未实现。
- `viewer.overlay: [odor]` 已实现（橙色球标出气味源）；`[dn]` 目前会在 build 时显式报未实现。
- `viewer.follow_fly` 必须小于 `flies.n`。
- `viewer.mode: replay` 不是新仿真模式；用 `--replay RUN_DIR` 回放已记录的 `states.npz`。
- `Config.fingerprint()` 是规范化 JSON 的 SHA256，用于 run manifest。

## 2. 运行目录

```text
runs/20261210_1430_m0_demo/
  config.yaml        # 本次实际生效的配置（不是原始文件）
  env.json           # 版本、seed、git commit、平台
  flies.jsonl        # 按 logging.interval 采样，追加写
  events.jsonl       # 交互/异常事件，追加写
  states.npz         # 每 logging.states_every 步的 qpos/qvel，供 1× 回放
  summary.json       # 指标汇总
  video.mp4          # 未实现（logging.video）
```

目录名是 `<yyyyMMdd_HHMM>_<run.name>`（本地时间）；同一分钟内重名时依次加
`-2`、`-3`。`--out DIR` 可改根目录（默认 `runs/`），`--no-record` 或
`logging.enabled: false` 不写目录。

`runs/` 在 `.gitignore` 中；长期数据放网盘/OneDrive，不要进 git。

## 3. env.json

```json
{
  "format_version": 1,
  "run_id": "20261210_1430_m0_demo",
  "name": "m0_demo",
  "seed": 0,
  "derived_seeds": {
    "controller": {"fly0": 123, "fly1": 456},
    "steering": {"fly0": 789, "fly1": 101}
  },
  "config_hash": "sha256:...",
  "git_commit": "bd22ecf...",
  "flygym_version": "2.1.0",
  "mujoco_version": "3.9.0",
  "python_version": "3.12.16",
  "platform": "Windows-11",
  "started_at": "2026-12-10T10:30:00+00:00"
}
```

`derived_seeds` 与 `Loop` 实际使用的 seed 一致：前 n 个 spawn 序列按
`fly_names` 顺序给 controller，后 n 个给 steering。`git_commit` 取
`git rev-parse HEAD`；有未提交改动时加 `-dirty`。不要记录用户名、主机名、token。

## 4. flies.jsonl

每行一个采样点，UTF-8，JSON 对象：

```json
{
  "t": 0.05,
  "fly": "fly0",
  "pos": [1.2, 0.0, 0.3],
  "vel": [0.1, 0.0, 0.0],
  "heading": 1.57,
  "senses": {"odor": [0.5, 0.4, 0.2, 0.1]},
  "dn": [1.0, 0.9],
  "dist": 24.1
}
```

| 字段 | 单位/类型 | 说明 |
|---|---|---|
| `t` | s, float | 仿真时间 |
| `fly` | str | `FlyObservation.name` |
| `pos` | mm, [3] | 胸部位姿 |
| `vel` | mm/s, [3] | 相邻两个 JSONL 采样点的有限差分；首行为 `[0,0,0]` |
| `heading` | rad, float | 从四元数解算的偏航角 |
| `senses` | object | 按 `logging.senses` 写出的子集，key 与 `SENSE_SPECS` 一致，值为 JSON 数组 |
| `dn` | [2] | 最近一次左右下降信号；`straight`、未启用 steering 或尚无命令时写 `[1.0, 1.0]` |
| `dist` | mm, float \| null | 到最近气味源的水平距离；无气味源时为 `null` |

`senses` 只写低维、每步都需要的读数。`contact`（36×3）默认不写；
未来的 `vision (2, 721, 2)` 写入独立帧存储或视频，不要塞进 JSONL。

追加写、每行 flush；长跑中断也能保留已有数据。

## 5. events.jsonl

```json
{"t": 2.31, "t_wall": "2026-12-10T10:35:12+00:00", "event": "pause", "payload": {}}
```

M3 会写：`run_start`、`run_end`、`viewer_close`、`physics_error`。
`pause`、`resume`、`reset`、`gain_change` 留给交互式 viewer。
`payload` 只放结构化的小字段；不要塞整帧图像。

## 6. states.npz

| key | shape | dtype | 说明 |
|---|---|---|---|
| `t` | (n_samples,) | float64 | 采样时间 |
| `qpos` | (n_samples, nq) | float64 | 完整物理状态 |
| `qvel` | (n_samples, nv) | float64 | 完整速度 |

回放时按样本写回 `data.qpos/qvel`，调用 `mj_forward`，不改物理参数。
`nq/nv` 随蝇数变化；读取方必须从数组形状推断，不要硬编码。
第一个样本在 `states_every` 个物理步之后；若 viewer 提前关闭，最后一个样本
可能早于实际停止时间。

## 7. summary.json

```json
{
  "format_version": 1,
  "duration": 5.0,
  "n_flies": 2,
  "success_rate": 1.0,
  "time_to_source.fly0": 4.2,
  "time_to_source.fly1": 4.8,
  "path_length.fly0": 31.0,
  "path_length.fly1": 33.5
}
```

`Metric.result()` 只能返回 `dict[str, float]`，所以每蝇指标用点号平铺
（`time_to_source.<fly>`），不写数组。`success_rate` 是到达蝇数 / 总蝇数。
未到达的 `time_to_source.<fly>` 是 `NaN`，JSON 中写成 `null`。
`path_length` 只累计水平（xy）距离，单位 mm。

## 8. 记录与回放

```powershell
# 运行并记录（默认写 runs/<时间>_<run.name>/）
python -m multifly.cli.demo --config configs/m2_n4.yaml --duration 0.5 --viewer off

# 只跑不记录
python -m multifly.cli.demo --duration 0.5 --viewer off --no-record

# 1× 回放；优先读 RUN_DIR/config.yaml，缺失时用默认配置
python -m multifly.cli.demo --replay runs/20261210_1430_m2_n4

# 显式指定回放所用模型配置
python -m multifly.cli.demo --replay runs/... --config configs/m2_n4.yaml
```

`--replay` 不能与 `--duration`、`--seed`、`--viewer`、`--out`、`--no-record`
同时使用；回放窗口总是打开，不会重新记录。

复现同一 commit + 同一 seed + 同一配置应得到相同统计指标；跨机器不保证逐位一致。