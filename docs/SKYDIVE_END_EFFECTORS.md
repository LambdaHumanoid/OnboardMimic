# Anchor 1 末端接入 / End effectors

## 启用驱动 / Select a driver

默认不接入末端，两侧显示「末端 · 未接入」。已配置旧变量 `OM_REVO2_CONFIG` 的机器继续使用 Revo2。显式设置 `OM_END_EFFECTOR=none` 可停用末端。设置在机载后台 `onboardmimic.service`，控制停止并确认急停后再重启后台。

By default the console shows disconnected end effectors. Existing installations with `OM_REVO2_CONFIG` keep using Revo2. Set `OM_END_EFFECTOR=none` to disable it explicitly. Configure the onboard runtime unit `onboardmimic.service`. Stop control and confirm emergency stop before restarting the runtime.

```ini
[Service]
Environment=OM_END_EFFECTOR=revo2
Environment=OM_END_EFFECTOR_CONFIG=%h/.config/onboardmimic/hands.json
Environment=OM_END_EFFECTOR_POSE=1
```

[Revo2 配置示例 / Revo2 configuration](ANCHOR_SKYDIVE.md#revo2) · [驱动实现 / Driver](../onboardmimic/backends/anchor1/revo2.py)

## 接入自己的末端 / Implement a driver

在 `onboardmimic/backends/anchor1/` 新建驱动模块，在 [end_effector.py](../onboardmimic/backends/anchor1/end_effector.py) 的 `driver_for` 注册固定名称。将 `OM_END_EFFECTOR` 设为该名称。设备可以只有一侧。SkyDive 支持独立开合，Pose 扳机默认关闭。旧的 `OM_REVO2_POSE` 仅对 Revo2 生效。

Create a module in `onboardmimic/backends/anchor1/`, register its fixed name in `driver_for`, and set `OM_END_EFFECTOR` to that name. Either side may be omitted. SkyDive handles independent open and grasp commands. Pose triggers default to off. Legacy `OM_REVO2_POSE` applies to Revo2 only.

| 接口 / API | 约定 / Contract |
| --- | --- |
| `session(path)` | 同步上下文管理器，独占设备并返回左右设备映射。 / Sync context manager holding exclusive access and yielding a mapping keyed by left and/or right. |
| `await device.open()` | 5 秒内连接并校验设备身份，不驱动。 / Connect and verify identity within 5 s without motion. |
| `await device.read()` | 返回最新位置，例如单轴夹爪的 [0]。无效时抛异常。 / Return fresh JSON-safe position data, e.g. [0]. Raise on invalid feedback. |
| `target(previous, closed, age, dt)` | 从实测位置或上次指令计算下个目标。时间单位为秒，closed 为真表示抓取。 / Compute the next setpoint from measured or last commanded positions. Times are seconds. True means grasp. |
| `await device.write(sent)` | 写入一次限幅后的目标，失败抛异常。 / Submit one bounded target and raise on failure. |
| `complete(sent, closed, age)` | 返回指令序列是否结束，不能作为抓取成功判据。 / Return whether command generation finished. This does not establish grasp success. |
| `device.close()` | 同步释放资源，兼容打开失败。 / Release resources synchronously even after a failed open. |

读写各限 200 ms，使用可取消的异步 I/O。目标计算在网关锁内执行，必须为快速纯函数。驱动自行实施设备限位、限速和失联保护。不要在驱动中另开控制通道。先用[单轴测试](../tests/anchor1/test_skydive.py)验证逻辑，再验证设备身份、断连、急停和超时。

Reads and writes each have a 200 ms deadline. Use cancellable asynchronous I/O. Keep target computation fast and pure because it runs under the gateway lock. Enforce device limits, rate limits and communication loss handling in the driver. Use the shared command path throughout. Start with the [single-axis test](../tests/anchor1/test_skydive.py), then verify identity, disconnects, emergency stop and timeouts.
