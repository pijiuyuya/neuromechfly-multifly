# 数据格式

本文件定义配置、运行目录和记录文件。字段变更必须同时改这里和
`multifly/core/config.py` / `multifly/records/`，并升 `CONTRACT_VERSION`。

## 1. 配置文件

`configs/default.yaml` 是最小可用示例；所有字段都有默认值，可以只写要覆盖的部分。

```yaml
run:
  name: m0_demo
  duration: 5.0          # 仿真秒数
  seed: 0                # master seed

world:
  arena: odor
  odor_sources: [[25.0, 0.0, 1.5]]
  peak_intensity: [[1.0]]   # shape (n_sources, n_dimensions)
  inter_fly_collision: false  # M0–M3 固定 false

flies:
  n: 2                   # 1–4；演示目标 2–4
  spawn: circle          # line | circle | random
  radius: 10.0           # circle 半径，mm
  spacing: 5.0           # line 间距，mm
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
  mode: live             # live | replay | off
  sync_every: 5
  follow_fly: -1         # -1 自由相机；0..n-1 跟随
  overlay: []            # [odor] 已实现；dn 需要转向指令记录，尚未实现

logging:
  interval: 0.05         # flies.jsonl 采样间隔，s
  video: false
  states_every: 10       # 每 N 个物理步存一次 qpos/qvel
```

加载规则：

- pydantic `extra="forbid"`：拼错字段名直接报错。
- `odor_sources` 与 `peak_intensity` 行数必须相等；每行 `peak_intensity` 宽度一致。
- `decision_interval` 必须是 `1e-4 s` 的整数倍（0.05 s = 500 步）；`ControllerSection.decision_steps` 给出整步数。
- `steering.type` 不是 `none` 时 `controller.type` 必须是 `turning`；`straight` 会忽略转向指令，配置直接报错。
- `steering.commands` 只能在 `type: scripted` 时出现，条数必须等于 `flies.n`，每项 `[左, 右]` 都在 `[-0.5, 1.5]` 内。
- `steering.type: odor_taxis` 要求 `controller.type: turning`；`aversive_gain` 必须保持默认 `80`，非默认值会在 build 时显式报未实现（M2 只有吸引通道）。
- `world.peak_intensity` 每行宽度目前必须是 1；多通道气味（例如吸引 + 厌恶）会在 adapter 构造时显式报未实现。
- `viewer.overlay: [odor]` 已实现（橙色球标出气味源）；`[dn]` 需要转向指令记录，目前会在 build 时显式报未实现。
- `viewer.follow_fly` 必须小于 `flies.n`。
- `Config.fingerprint()` 是规范化 JSON 的 SHA256，用于 run manifest。

## 2. 运行目录

```text
runs/20261210_1430_m0_demo/
  config.yaml        # 本次实际生效的配置（不是原始文件）
  env.json           # 版本、seed、git commit、平台
  flies.jsonl        # 每 50 ms 一行，追加写
  events.jsonl       # 交互/异常事件，追加写
  states.npz         # 每 N 步的 qpos/qvel，供 1× 回放
  summary.json       # 指标汇总
  video.mp4          # 可选
```

`runs/` 在 `.gitignore` 中；长期数据放网盘/OneDrive，不要进 git。

## 3. env.json

```json
{
  "format_version": 1,
  "run_id": "20261210_1430_m0_demo",
  "name": "m0_demo",
  "seed": 0,
  "derived_seeds": {"fly0": 123, "fly1": 456},
  "config_hash": "sha256:...",
  "git_commit": "bd22ecf...",
  "flygym_version": "2.1.0",
  "mujoco_version": "3.9.0",
  "python_version": "3.12.16",
  "platform": "Windows-11",
  "started_at": "2026-12-10T10:30:00+00:00"
}
```

`git_commit` 取 `git rev-parse HEAD`；有未提交改动时加 `-dirty`。不要记录用户名、主机名、token。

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
| `vel` | mm/s, [3] | 胸部速度 |
| `heading` | rad, float | 偏航角（从四元数解算；M0 可先写 `null`） |
| `senses` | object | 按配置写出的 sense 子集，key 与 `SENSE_SPECS` 一致，值为 JSON 数组；计划默认只写 `odor`（顺序同契约） |
| `dn` | [2] | 左右下降信号；`straight` 或未启用 steering 时写 `[1.0, 1.0]` |
| `dist` | mm, float | 到最近气味源的水平距离 |

`senses` 只写低维、每步都需要的读数。`contact`（36×3）默认不写；
未来的 `vision (2, 721, 2)` 写入独立帧存储或视频，不要塞进 JSONL。

追加写、每行 flush；长跑中断也能保留已有数据。

## 5. events.jsonl

```json
{"t": 2.31, "t_wall": "2026-12-10T10:35:12+00:00", "event": "pause", "payload": {}}
```

事件名至少包括：`pause`、`resume`、`reset`、`gain_change`、`physics_error`、`viewer_close`。
`payload` 只放结构化的小字段；不要塞整帧图像。

## 6. states.npz

| key | shape | dtype | 说明 |
|---|---|---|---|
| `t` | (n_samples,) | float64 | 采样时间 |
| `qpos` | (n_samples, nq) | float64 | 完整物理状态 |
| `qvel` | (n_samples, nv) | float64 | 完整速度 |

回放时按样本写回 `data.qpos/qvel`，调用 `mj_forward`，不改物理参数。
`nq/nv` 随蝇数变化；读取方必须从数组形状推断，不要硬编码。

## 7. summary.json

```json
{
  "format_version": 1,
  "duration": 5.0,
  "n_flies": 2,
  "success_rate": 1.0,
  "time_to_source": [4.2, 4.8],
  "path_length": [31.0, 33.5]
}
```

指标名与 `Metric.name` 一致；数组按 `fly_names` 顺序。

## 8. 复现

```powershell
python -m multifly.cli.demo --config runs/20261210_1430_m0_demo/config.yaml --seed 0
```

同一 commit + 同一 seed + 同一配置应得到相同统计指标；跨机器不保证逐位一致。