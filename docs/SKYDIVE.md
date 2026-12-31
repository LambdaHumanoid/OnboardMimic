# SkyDive 使用指南 / SkyDive user guide

SkyDive 是 Anchor 1 的网页控制模式。以把桌上的物品放入盒子为例，四个画面提供观察视角，任务指引描述目标，右侧按钮控制行走、躯干、双臂和末端。可以先预览界面，再逐项接入硬件。

SkyDive is a browser control mode for Anchor 1. For a pick-and-place task, four views show the workspace, the guide describes the goal, and the controls on the right move the legs, torso, arms and end effectors. Preview the layout before connecting hardware.

## 1. 打开页面 / Open the console

1. 按 [Anchor 1 接入说明](../onboardmimic/backends/anchor1/README.md) 配置模型和运行环境，在 OM 选择 Anchor 1。打开 `/sim` 或点击 SkyDive。控制器停止时可查看四个占位框和示例任务。
2. 先确认相机视角与左右末端的对应关系。完成准备姿态、启动控制器并站稳后，点击「进入 SkyDive」。选择标签只切换页面。
3. 每次点按后等待反馈，再根据新画面决定下一步。点击「返回站立」退出页面控制，再按需进入 PICO Pose。

**真机上的 `/sim` 和 `/real` 连接同一台机器人。** 路径只决定打开哪个标签。相机占位和示例任务不提供物理仿真。未接入相机时请勿依据占位画面操作。

1. Follow the [Anchor 1 setup](../onboardmimic/backends/anchor1/README.md) and select Anchor 1 in OM. Open `/sim` or select SkyDive. The four placeholders and example task are available with the controller stopped.
2. Check camera orientation and left/right device assignments. Prepare the robot, start the controller and wait for a steady stance. Select **Enter SkyDive** to take control. Selecting the tab alone only changes the view.
3. Wait for feedback after each click and inspect the latest images before continuing. Choose **Stand** before switching to PICO Pose.

**On hardware, `/sim` and `/real` control the same robot.** The path selects the tab. Sample content provides no physics simulation. Never rely on placeholders for movement.

默认「适中幅度」每次调整手臂参考 4 cm、步长 8 cm、转向 12°。「较大幅度」对应 7 cm、10 cm 和 18°。实际位移随姿态和地面接触变化。参考[动作与 API](ANCHOR_SKYDIVE.md)。

Medium (default) adjusts the arm target by 4 cm, steps by 8 cm and turns by 12°. Large uses 7 cm, 10 cm and 18°. These are reference values. Actual motion depends on posture and ground contact. See [actions and API](ANCHOR_SKYDIVE.md).

Lab 可在 SkyDive 中录制本体动作和一路数采视频。四个预览框与数采视频源分别配置。回放只驱动本体，末端开合需单独控制。详见 [Lab 指南](../lab/README.md#anchor-1)。

Lab records body motion and one recording stream in SkyDive. Configure that stream separately from the four preview tiles. Replay drives the body only. Control end effectors separately. See the [Lab guide](../lab/README_en.md#anchor-1).

## 2. 相机接口 / Cameras

[相机接入指南](SKYDIVE_CAMERAS.md) · [快照读取](../onboardmimic/console/skydive.py) · [浏览器显示](../onboardmimic/console/static/skydive.js)

| 视角 / View | 默认用途 / Default use | Console 环境变量 / Variable | JPEG |
| --- | --- | --- | --- |
| 1 · 左上 / Top left | 主视角 / Main RGB | `OM_RGBD_DIR` | `head.jpg` |
| 2 · 右上 / Top right | 主深度 / Main depth | `OM_RGBD_DIR` | `depth.jpg` |
| 3 · 左下 / Bottom left | 左腕 / Wrist RGB | `OM_LEFT_WRIST_DIR` | `left_wrist.jpg` |
| 4 · 右下 / Bottom right | 左腕深度 / Wrist depth | `OM_LEFT_WRIST_DIR` | `left_wrist_depth.jpg` |

独立采集进程将画面原子写入对应目录。深度图先对齐、着色，再输出为 JPEG。控制台通过 `GET /api/camera/<文件名>` 提供最近一秒内、最大 2 MiB 的帧。每对画面可写入相同的 OMP1 帧号，浏览器会等帧号一致再同时更新。未配置的组保留占位，另一组可独立工作。

An independent producer atomically replaces each JPEG. Register and colorize depth before writing. The console serves frames under one second old and up to 2 MiB via `GET /api/camera/<filename>`. Matching OMP1 IDs let the browser update both views of a pair together. An unconfigured pair keeps its placeholders while the other pair runs independently.

## 3. 末端接口 / End effectors

[驱动接入指南](SKYDIVE_END_EFFECTORS.md) · [公共控制逻辑](../onboardmimic/backends/anchor1/end_effector.py) · [Revo2 驱动](../onboardmimic/backends/anchor1/revo2.py)

默认显示「末端 · 未接入」。在机载后台设置 `OM_END_EFFECTOR=revo2` 和 `OM_END_EFFECTOR_CONFIG` 即可选择 Revo2 和设备配置文件。也可注册自定义夹爪驱动。仅连接一侧时，另一侧的开合按钮保持禁用。

网页使用 `left_open`、`left_grasp`、`right_open` 和 `right_grasp`。OM 检查控制权、动作序号、策略反馈和保护状态，独立工作线程调用驱动读写设备。驱动负责设备识别、限速和目标转换。写入结束后仍需通过画面或传感器确认物体是否抓牢。

The default status is **End effector · Not connected**. Set `OM_END_EFFECTOR=revo2` and point `OM_END_EFFECTOR_CONFIG` to the device configuration in the onboard runtime. You can also register a custom gripper. An absent side keeps its controls disabled.

The browser submits `left_open`, `left_grasp`, `right_open` or `right_grasp`. OM checks ownership, command sequence, policy feedback and protection status. A worker handles device I/O. The driver handles identity, rate limits and setpoint conversion. Verify the grasp with images or sensors after the write finishes.

## 4. 任务指引接口 / Task guide

[任务指引配置](SKYDIVE_GUIDE.md) · [默认 JSON](../onboardmimic/console/static/skydive-guide.json)

给 SkyDive 写清目标、物体特征和完成条件。例如，要求把蓝色袋子放入右侧黑色抽屉，松手后袋子应留在抽屉内。将下列文件的绝对路径设置为控制台的 `OM_SKYDIVE_GUIDE`。可以只提供一种语言。

Describe the target, object features and completion criteria for SkyDive. For example, the blue bag should remain inside the right-hand black drawer after release. Set the console variable `OM_SKYDIVE_GUIDE` to the absolute path of a file like this. A single language is also supported.

```json
{
  "zh-CN": {
    "goal": "将蓝色袋子放入右侧黑色抽屉，松手后袋子留在抽屉内。",
    "steps": ["走近柜子", "用左手抓取", "放入抽屉"],
    "tips": ["结合视角 3 和 4 判断左手与袋子的距离。"]
  },
  "en": {
    "goal": "Place the blue bag in the black drawer on the right. It must stay inside after release.",
    "steps": ["Walk up to the cabinet", "Grasp with the left hand", "Place in the drawer"],
    "tips": ["Use views 3 and 4 to judge the distance from the left hand to the bag."]
  }
}
```

控制台通过 `GET /api/skydive-config` 返回 `guide`、示例标记 `example` 和已配置的相机列表 `cameras`。页面按纯文本显示目标、步骤、可选高亮项 `important` 和提示。修改同一文件后刷新即可。打开指引不会提交动作。

`GET /api/skydive-config` returns `guide`, the `example` flag and configured `cameras`. The page renders the goal, steps, optional `important` highlight and tips as plain text. Refresh after editing the same file. Opening the guide sends no motion commands.

## 5. 动作执行与参考项目 / Execution and references

[Skydive-Humanoid](https://github.com/ShengqianChen/Skydive-Humanoid) 提供了在 MuJoCo 中通过浏览器观察、点按动作、再观察的交互范例。OM 沿用这种方式，在机载端增加双视角 RGB-D、可替换末端与任务配置。Revo2 的分阶段握合与速率限制参考 OpenLambda 机器人端的 `pico_hands.py`（`BinaryGrasp`）。

网页读取当前动作与 `revision`，将选择提交到 `POST /api/action`。[动作处理](../onboardmimic/backends/anchor1/skydive.py)校验请求，[PageMotion](../onboardmimic/backends/anchor1/page_motion.py)生成骨盆、双腕和双踝参考。[Anchor 1](https://github.com/ArchonRobotics/anchor) 根据参考和实时反馈推理，OM 保护桥提交身体关节指令。末端由独立驱动执行。超时后先查询状态，避免重复执行。详见[动作与 HTTP 接口](ANCHOR_SKYDIVE.md)。

[Skydive-Humanoid](https://github.com/ShengqianChen/Skydive-Humanoid) demonstrated a browser loop of observing a MuJoCo scene, clicking an action and inspecting the result. OM adapts that interaction to onboard control with two RGB-D pairs, replaceable end effectors and configurable tasks. Revo2 staged grasping and rate limiting draw on OpenLambda’s robot-side `pico_hands.py` (`BinaryGrasp`).

The page reads the available actions and current `revision`, then submits a selection to `POST /api/action`. The [action handler](../onboardmimic/backends/anchor1/skydive.py) validates the request. [PageMotion](../onboardmimic/backends/anchor1/page_motion.py) builds pelvis, wrist and ankle references. [Anchor 1](https://github.com/ArchonRobotics/anchor) uses these references and live feedback to infer joint commands, which OM submits through the protected bridge. End effectors use their own driver. Check status after a timeout before issuing another command. See [actions and HTTP API](ANCHOR_SKYDIVE.md).
