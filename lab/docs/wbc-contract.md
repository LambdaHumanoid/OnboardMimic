# 软件 WBC 契约

[English](wbc-contract_en.md) · 简体中文

本文定义 `capture_adapter=reference-v1` 软件参考后端，不是真机 SONIC 录制或回放契约。SONIC 使用 `sonic-native-v2`、包含各字段实际历史时间戳的导出 spec、[模式无关就绪判断](../../docs/SONIC_RECORD_READY.md)、[LeRobot v2.1 存储](lerobot-storage.md)及 [reference-plan v2 执行](../../docs/SONIC_REFERENCE_REPLAY.md)。

软件参考后端的等间隔历史和软件计划限制不套用到 SONIC 原生真机链路。旧 SONIC 数据格式、旧配置探测命令和旧真机回放客户端已移除。

OM 负责执行、控制权和保护退出。Lab 观察 reference、保存数据集并校验计划。新增真机 WBC 必须明确接入 OM 的唯一受保护写入端及生命周期；仅声明契约不授予电机控制权。见[保护说明](../../docs/WBC_PROTECTION.rst)。

## 配置

使用明确指定 `reference-v1` 的采集 JSON，通过 `onboardmimic-lab validate-collection --config FILE` 校验。无需探测 OM 源码目录或导入 OM Python 包。[reference-collection.fixture.json](../examples/reference-collection.fixture.json) 展示软件 schema，不代表真机控制器身份。

## Controller spec v1

可执行示例配置是完整规范示例，校验位于 `contracts.py`。必需字段：

| 字段 | 含义 |
| --- | --- |
| `schema`, `schema_version` | `onboardmimic.lab.controller-spec`，整数 `1` |
| `robot_id`, `backend_id`, `execution_id` | 机器人、WBC 实现、带版本的执行语义 |
| `reference_space` | 带版本的语义身份；token 与关节目标属于不同空间 |
| `artifacts` | 名称到小写 SHA256 的非空映射；实际原生控制器/模型/归一化身份 |
| `clock` | `same_host_monotonic_ns`；此版本不支持跨主机录制 |
| `period_ns`, `max_gap_ns` | 整数名义 reference 周期与最大连续间隔 |
| `state`, `reference`, `control_output` | 具名张量字段定义；output 可为 null 或省略 |
| `history` | `length`、`period_ns`、`order: oldest_first`、`reset: required/stateless` 及解释性的 `layout` |
| `record_modes` | 明确允许生成示范数据的 OM 输入模式 |

每个张量声明 `shape`、`unit`、`frame`、`semantic`；关节字段另需与最后一维相符且无重复的 `joint_names`。State 张量第一轴为历史轴，等于 `history.length`，长度为 1 时也保留。数值为嵌套有限数值数组，不使用推测的扁平向量。Token 字段可使用 `unit: latent`、`frame: encoder_space` 和声明的潜空间语义。

历史是**实际采样的输入历史**，有明确时间戳，按声明周期均匀采样。此版本拒绝不规则或填充历史；预热结束后才发布，不从接收端快照伪造历史。

`contract_sha256` 是下式 UTF-8 字节的 SHA256：
`json.dumps(spec, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)`。
对完整传入 spec 求哈希；额外字段也参与兼容性绑定。先校验契约再求哈希。即使形状相同，语义、顺序和制品仍约束兼容性。哈希是身份声明，不是运行代码的密码学证明；OM 必须将其绑定到实际启动的原生进程和加载制品。

## 就绪

需鉴权的 `GET /api/controller` 提供 `lab.record_ready`、`contract_sha256` 和 `session_id`。Lab 要求实际且新鲜的执行数据、匹配的契约、有效且允许的软件模式及稳定会话。源失联、未授权模式或 session 变化会使采集失败。软件模式检查不覆盖 SONIC 的模式无关策略。RuntimeStatus 只暴露安全的就绪/原因字段，不暴露 ticket 或凭据。

## 标准只读遥测

本机 ZMQ PUB 地址由 `telemetry_endpoint` 指定，SUB topic 为 `oml/controller/v1`。严格使用**两个 multipart 帧**：topic 字节、UTF-8 JSON 样本。此路径不加 MessagePack 前缀、不复用旧 `g1_debug`。单样本上限 1 MiB。

```json
{
  "contract_sha256": "<spec SHA256>",
  "session_id": "<same session as readiness>",
  "index": 123,
  "timestamp_monotonic_ns": 5000000000,
  "timestamp_realtime_ns": 1800000000000000000,
  "state_history_ns": [4990000000, 5000000000],
  "state": {"q": [[0, 0, 0], [0.01, 0.01, 0.01]]},
  "reference_id": "ref-123",
  "reference_evidence": "consumed",
  "reference": {"q_target": [0.02, 0.02, 0.02]},
  "control_output": {"q_target": [0.02, 0.02, 0.02]}
}
```

`consumed` 的 `reference` 表示**该执行时刻真正使用的目标**，不是最近发到 socket 的输入。无法确认消费时使用 `submitted`；这些行保留在原始数据中，但排除在处理后的标签及可执行计划之外。`submitted_reference` 可按同一字段定义另存变换前目标。若表达方式不同，应设计独立原始流，不能用 consumed reference 的 spec 标记不兼容表示。`control_output` 可选，提供时必须符合声明的 spec。

索引和两种源时钟都必须递增。缺失索引或过大时间间隔会分段；session/时钟重置结束 episode。源到录制端年龄须在 0..250 ms 内，实际执行遥测和 GoPro 输入均须在 500 ms 内保持新鲜。源时间戳锚定实际执行时刻，历史不能来自未来或已过期。

## 软件数据集与计划

软件后端使用原始 controller/camera/runtime 流和紧凑视频索引进行契约检查。真机 SONIC 导出 LeRobot v2.1；软件存储不是旧真机 episode 的兼容入口。

软件 `onboardmimic.lab.reference-plan` schema 1 包含原始样本及相对源时间的 `offset_ns`，限定为同一个连续且已执行的片段。校验接受 2..100000 帧、最长 120 秒。这些是软件参考后端限制；原生 SONIC 回放没有配置总时长上限。State 用于来源记录或仿真初始化，不替代实时真机反馈。

`ReferencePolicy` 校验模型/执行身份和 reference 数据块。已注册的软件仿真适配器负责自己的物理系统与仿真历史。用 fixture 检查契约，用现场观察验收真机动作。当前 SONIC LeRobot 录制保存 motion token、state 和视频；[回放页面](replay-console.md)提供视频预览与真机回放。诊断仿真需要合适数据源提供完整推理历史。
