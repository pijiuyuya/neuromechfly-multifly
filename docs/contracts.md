# 接口契约

`multifly/core/contracts.py` 是唯一事实源；本文件解释**为什么**和**边界条件**。
`CONTRACT_VERSION` 当前为 `0.3.0`。改字段、形状、单位或语义 = 改契约，必须写 ADR 并升版本。

## 1. 单位、坐标、四元数

| 项目 | 约定 |
|---|---|
| 单位 | mm, g, s（与 FlyGym/MJCF 一致） |
| 坐标 | +x 前，+y 左，+z 上 |
| 四元数 | `wxyz`，单位四元数 |
| 角度 | 弧度 |
| 时间 | 秒；物理步长固定 `1e-4 s` |
| 气味读数 | 每个传感器一个标量，已对气味源求和；不是 (n_sources, 4) |
| 接触力 | µN（mm-g-s 下力的模型单位 `g·mm/s² = 1e-6 N`） |

## 2. 数据结构

所有 dataclass 都是 `frozen=True`，数组在构造时复制并设为只读。

### FlyObservation

```python
@dataclass(frozen=True)
class SenseSpec:
    key: str
    shape: tuple[int | None, ...]  # None 匹配任意长度
    dtype: np.dtype
    unit: str
    frame: str  # world / sensor / eye / joint / ...
    axis_labels: tuple[tuple[str, ...] | None, ...]
    sample_period_s: float | None = None
    description: str = ""


@dataclass(frozen=True)
class FlyObservation:
    name: str
    pos: np.ndarray  # (3,) mm
    quat: np.ndarray  # (4,) wxyz
    senses: Mapping[str, np.ndarray]
```

`SENSE_SPECS` 是 `senses` 允许出现的 key 及 shape / dtype / 单位 / 坐标系 / 轴顺序的唯一事实源：

| key | shape | dtype | 单位 | 坐标系 | 轴顺序 |
|---|---|---|---|---|---|
| `odor` | `(4,)` | float64 | a.u. | sensor | `[LMax, RMax, LAntenna, RAntenna]` |
| `contact` | `(n, 3)` | float64 | µN | world | 6 腿 × (`Tibia`, `Tarsus1`–`Tarsus5`)，再 x/y/z |

`contact` 的 `n` 当前为 36。单位是 µN：模型采用 mm-g-s，力的模型单位
`g·mm/s² = 1e-6 N`；整蝇重量 `m·g ≈ 20` 个模型单位，与约 2 mg 体重一致。

`senses` 的规则：

- key 必须存在于 `SENSE_SPECS`；未知 key 构造时直接 `ValueError`，消息里列出已知 key。
- sense 未启用时 key 直接缺席，不要传 `None` 或空数组；空 mapping 合法。
  `pos` / `quat` 始终存在。
- 每个值会转换为 `spec.dtype`，按 `spec.shape` 校验（`None` 匹配任意长度），
  浮点类型再检查 NaN/Inf。
- 可写数组会被复制并设为只读；已经是只读的数组按引用保留（视觉缓存不必
  每步复制）。生产者把数组交给观测后不得再原地修改。
- 外层 mapping 用 `MappingProxyType` 冻结，不能增删 key。
- 读取用 `obs.senses["odor"]`，判断可用性用 `"odor" in obs.senses`；
  `obs.sense("odor")` 在缺失时抛出的 `KeyError` 会列出当前可用的 key。

`odor` 的顺序**不能改**。四个传感器固定为
`[LMaxillaryPalp, RMaxillaryPalp, LAntenna, RAntenna]`（FlyGym 2.1.0 不再提供嗅觉 API，由 adapter 按 ADR-0003 自实现）。
M2 的吸引通道沿用官方 `(1, 9)` 权重（触角占九成）聚合：
`I_left = (odor[0] + 9*odor[2])/10`，`I_right = (odor[1] + 9*odor[3])/10`。

M2 每个传感器只有一个标量，因此 `OdorTaxisPolicy` 只实现官方例子的吸引分支。
厌恶分支需要每传感器两个通道（吸引/厌恶），即把 `odor` 改为 `(k, 4)`，
属于契约变更：ADR + 升 `CONTRACT_VERSION`。

`contact` 的顺序固定为 6 腿 × (`Tibia`, `Tarsus1`–`Tarsus5`)，共 36 项；
2.1.0 adapter 用 `get_bodysegment_contact_forces` 填充。关闭接触传感时
`contact` key 缺席（不是 `None`，也不要传空数组）。

新增模态（温度、气流、视觉）只需在 `SENSE_SPECS` 加 key 并在 adapter 填充，
不改 `FlyObservation` 类型。视觉的预留形状是 `(2, 721, 2)` float32
（左右眼 × 小眼 × yellow/pale），必须缓存并按配置频率刷新，不能每个
物理步渲染。

### FlyAction

```python
@dataclass(frozen=True)
class FlyAction:
    joints: np.ndarray  # (42,) 弧度
    adhesion: np.ndarray  # (6,) 0/1
```

- `joints` 顺序 = 6 腿（LF, LM, LH, RF, RM, RH）× 7 个语义 DoF
  （Coxa pitch, Coxa roll, Coxa yaw, Femur pitch, Femur roll, Tibia pitch,
  Tarsus1 pitch）。2.1.0 adapter 在 `step()` 里按每只蝇的
  `get_actuated_jointdofs_order` 做一次置换，控制器不用关心 MuJoCo 的
  actuator 顺序。
- `adhesion` 与腿顺序一致；只允许 0 或 1。
- 每只蝇的控制器/CPG 相位必须是独立状态；步态数据（`GaitCycle`）本身
  只读共享，不要在控制器里原地修改它。

### SteeringCommand

```python
@dataclass(frozen=True)
class SteeringCommand:
    left: float
    right: float
```

- 左右两侧的下行神经（DN）驱动，沿用 FlyGym `HybridTurningNMF` 的约定：
  `abs(value)` 是该侧 CPG 幅值，正值正向步进，非正值反向步进。
- 两个值必须有限，且在 `[-0.5, 1.5]`（官方 `action_space` 的范围）。
  需要更宽的范围 = 改契约 + ADR。
- `None` 表示“没有转向指令”：straight controller 忽略它；turning controller
  按中性直行 `(1.0, 1.0)` 处理。

### Observation / Snapshot

```python
@dataclass(frozen=True)
class Observation:
    t: float
    flies: tuple[FlyObservation, ...]
    odor_sources: np.ndarray  # (n_sources, 3)


@dataclass(frozen=True)
class Snapshot:
    t: float
    qpos: np.ndarray  # 1-D
    qvel: np.ndarray  # 1-D
    obs: Observation
```

`Snapshot` 是 viewer 和 recorder 的唯一输入。Viewer 不得把 `qpos` 写回物理。

## 3. Protocol

```python
class Environment(Protocol):
    fly_names: tuple[str, ...]

    def reset(self, *, seed: int) -> Observation: ...
    def step(self, actions: Mapping[str, FlyAction]) -> Observation: ...
    def snapshot(self) -> Snapshot: ...
    def close(self) -> None: ...


class Controller(Protocol):
    def reset(self, *, seed: int | None = None) -> None: ...
    def act(
        self,
        obs: FlyObservation,
        command: SteeringCommand | None = None,
    ) -> FlyAction: ...


class SteeringPolicy(Protocol):
    def reset(self, *, seed: int | None = None) -> None: ...
    def command(self, obs: FlyObservation) -> SteeringCommand: ...


class Viewer(Protocol):
    def open(self, scene: SceneHandle) -> None: ...
    def update(self, snapshot: Snapshot, *, paused: bool) -> None: ...
    def close(self) -> None: ...


class Metric(Protocol):
    name: str

    def reset(self) -> None: ...
    def update(self, snapshot: Snapshot) -> None: ...
    def result(self) -> dict[str, float]: ...


class Recorder(Protocol):
    def on_start(self, meta: RunMeta) -> None: ...
    def on_step(self, snapshot: Snapshot, actions: Mapping[str, FlyAction]) -> None: ...
    def on_end(self, summary: Mapping[str, float]) -> None: ...
```

### 职责边界

- **Controller** 决定「怎么走」：CPG、关节角、黏附开关。输入是单蝇 `FlyObservation`
  和可选的 `SteeringCommand`，输出 `FlyAction`。
- **SteeringPolicy** 决定「往哪走」：气味 -> 左右 DN。输入是单蝇 `FlyObservation`，
  输出 `SteeringCommand`。
- 两者不互相 import 具体实现；由 `core/loop.py` 或 `core/build.py` 接线。
- Loop 在第 0 步及每 `decision_every` 个物理步调用一次策略，缓存结果并逐步传给
  controller；`decision_every = controller.decision_interval / 1e-4`。
- 每只蝇的 controller 与 policy 各自拿到一个由
  `SeedSequence(master).spawn(2 * n_flies)` 派生的整数种子，不共享、不使用全局 RNG。
- **Environment** 是唯一知道 FlyGym 名字映射（`fly0` -> `Fly` 对象）的层。
- **Viewer** 只读 `Snapshot`；`SceneHandle` 对 core 不透明。

## 4. 适配器义务

`FlyGymEnv` 必须：

1. 用 `fly_names` 暴露稳定的名字元组，动作字典的 key 必须与之一致。
2. `reset(seed=...)` 返回的 `Observation` 中 `t=0`，且每蝇 `senses["odor"]`
   顺序符合上面的定义。2.1.0 的 `Simulation.reset()` 不接受 seed，只回到
   编译时的 spawn keyframe；蝇的生成布局由构造时的配置决定，重复 reset
   必须逐位一致。
3. `step()` 只接受完整字典；缺 key / 多 key 直接报错，不做隐式补齐。
4. `snapshot()` 返回当前 `physics.data.qpos.copy()` / `qvel.copy()`；不要让调用方拿到可变视图。
5. `close()` 释放 viewer 与相机资源；可重复调用。
6. 不把 `flygym` 类型放进返回值。

## 5. 版本与兼容

- `SENSE_SPECS` 新增 key（不改已有 key）：minor。
- 新增可选字段（带默认值）且不改变语义：minor。
- 改字段名、形状、单位、顺序、删除字段，或改/删已有 sense key：breaking。
  1.0 之前 breaking 升 minor（`0.2.0 -> 0.3.0`），1.0 之后升 major；
  必须 ADR + 同步改测试与文档。
- `CONTRACT_VERSION` 与 `multifly.__version__` 不要求相同；前者只管接口。
- 契约测试在 `tests/contract/`；任何契约改动必须同时改测试。

## 6. 契约测试覆盖什么

- 形状、NaN/Inf、只读、frozen。
- `SENSE_SPECS` 注册表一致性；未知 key、坏 shape/axis labels 被拒绝；
  mapping 与数组冻结；只读数组按引用保留；dtype 转换；`sense()` 报错。
- 重复蝇名。
- `FlyAction` 的 42/6 长度与 0/1 约束。
- `SteeringCommand` 的有限性与 `[-0.5, 1.5]` 范围、frozen。
- Protocol 的结构化满足（用 fake 实现）。
- 依赖方向（`tests/test_import_boundaries.py`）。

不覆盖数值正确性；那属于各实现自己的单元测试和 golden trajectory。