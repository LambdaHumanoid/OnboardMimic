![OnboardMimic: Bring great controllers onboard. A bilingual onboard controller platform cartoon.](docs/assets/onboardmimic-platform-bilingual.png)

# OnboardMimic

**Bring great controllers onboard.** · **板载优秀的控制器，让它更好用**

**An Onboard S0 Platform for Humanoid Robots / 人形机器人的板载 S0 平台**

> 🚀 **[v0.3.0](docs/releases/v0.3.0.md) · Anchor 1 + SkyDive**
>
> **Full-body teleoperation, recording and mobile manipulation on G1**<br>
> **G1 全身遥操、数采与移动操作**

Run [Anchor 1](#anchor-skydive) on your G1’s Jetson. Walk with Planner, switch to Pose for PICO full-body teleoperation, or use [SkyDive](docs/SKYDIVE.md) to move and manipulate objects from the browser. Record the whole task in [Lab](#lab).

> 在 G1 的机载 Jetson 上运行 [Anchor 1](#anchor-skydive)。用 Planner 行走，切换 Pose 进行 PICO 全身遥操，也可以通过 [SkyDive](docs/SKYDIVE.md) 在浏览器里控制机器人移动、伸手和抓取。整个任务可在 [Lab](#lab) 中连续录制。

https://github.com/user-attachments/assets/6afc6f3e-d37e-4cd0-8d34-da85d1bc39bf

[📚 Documentation / 文档](docs/README.md) · [🚀 Get started / 开始使用](#get-started) · [📦 v0.3.0 release notes / 发布说明](docs/releases/v0.3.0.md) · [🤝 Community / 社区](#community) · [🧪 Lab](#lab) · [🎮 Console / 控制台](#consoles) · [🧩 Architecture / 架构](docs/ARCHITECTURE.md)

[Install v0.3.0 from source](onboardmimic/backends/anchor1/README.md) · [Record and replay](lab/docs/pipeline_en.md) · [Use SkyDive](docs/SKYDIVE.md)

> [从源码安装 v0.3.0](onboardmimic/backends/anchor1/README.md) · [数采与回放](lab/docs/pipeline.md) · [使用 SkyDive](docs/SKYDIVE.md)

## 📰 News / 更新

<a id="v030"></a>

- **[v0.3.0](docs/releases/v0.3.0.md) · Anchor 1 + SkyDive.** Anchor 1 now supports walking with MotionBricks Planner and full-body teleoperation with PICO Pose, with data collection and replay on G1 in both modes. SkyDive adds web-based control for mobile manipulation.

> **v0.3.0 · Anchor 1 + SkyDive。** 新增 Anchor 1 的 MotionBricks Planner 行走和 PICO Pose 全身遥操，两种模式均支持数采与真机回放。同时推出 SkyDive，支持通过网页控制机器人进行移动操作。

<a id="v021"></a>

- **[v0.2.1](https://github.com/LambdaHumanoid/OnboardMimic/releases/tag/v0.2.1) · More SONIC versions and controller input.** Adds SONIC v1.1 and Low Latency alongside v1.0, with isolated model settings. PICO controllers switch Planner/Pose modes and start or stop recording.

> **v0.2.1 · SONIC 新版本与手柄模式。** 在 v1.0 基础上新增 SONIC v1.1、Low Latency，各版本独立管理模型配置。手柄切换 Planner/Pose 模式和录制启停。

<a id="v020"></a>

- **[v0.2.0](https://github.com/LambdaHumanoid/OnboardMimic/releases/tag/v0.2.0) · Record, replay and protect.** Integrated [OnboardMimic Lab](#lab) with LeRobot v2.1 recording and replay, [fall protection](docs/WBC_PROTECTION.rst) on unexpected controller stops, and separate JP5/JP6 runtime packages.

> **v0.2.0 · 数采、回放与保护。** 集成 OnboardMimic Lab，支持 LeRobot v2.1 数采与回放，新增控制器异常停止时的摔倒保护，提供独立的 JP5、JP6 运行包。

- **[v0.1.1](https://github.com/LambdaHumanoid/OnboardMimic/releases/tag/v0.1.1) · Easier JP5 installation.** Automatic TensorRT dependency installation, broader JP5 compatibility, and improved controller detection.

> **v0.1.1 · JP5 安装更省心。** 自动补装 TensorRT 依赖，放宽 JP5 兼容检测，完善控制进程识别。

- **[v0.1.0](https://github.com/LambdaHumanoid/OnboardMimic/releases/tag/v0.1.0) · First aboard: SONIC.** [Prebuilt packages](https://github.com/LambdaHumanoid/OnboardMimic/releases/tag/v0.1.0) for G1 / JetPack 5, with bilingual desktop/mobile consoles for **Planner walking** and optional **PICO Pose** teleoperation. [Setup and controls](docs/CONTROL_EXTENSIONS.md).

> **v0.1.0 · 首个板载控制器：SONIC。** 提供面向 G1 / JP5 的预编译安装包，配套中英文电脑和手机控制台，支持 **Planner 行走**与可选 **PICO Pose 全身遥操**。[安装与控制说明](docs/CONTROL_EXTENSIONS_zh.md)。

<a id="anchor-skydive"></a>

## Anchor 1 & SkyDive / 全身控制与移动操作

🎬 **[Watch on Xiaohongshu · G1 walks up to a cabinet, picks up a blue bag and places it in a drawer](https://www.xiaohongshu.com/explore/6b242405000000001600a5f6)**<br>
**[小红书真机演示 · G1 走近柜子，抓起蓝色袋子放入抽屉](https://www.xiaohongshu.com/explore/6b242405000000001600a5f6)**

**[Anchor 1](https://github.com/ArchonRobotics/anchor)** uses [MotionBricks Planner](onboardmimic/backends/anchor1/README.md#planner) for walking and turning. Once steady, press left **X** to switch between Planner and PICO Pose. Right **A** starts or stops recording the current Lab task.

**[SkyDive](docs/SKYDIVE.md)** puts four camera views beside controls for stepping, turning, reaching and grasping. Customize the task guide and connect your cameras and end effectors. On the robot, `/sim` opens SkyDive and controls the same hardware as `/real`.

> **Anchor 1** 通过 [MotionBricks Planner](onboardmimic/backends/anchor1/README.md#planner) 行走和转向。站稳后按 PICO 左手柄 **X** 切换 Planner 与 Pose 全身遥操，按右手柄 **A** 启停 Lab 当前任务的数采。
>
> **[SkyDive](docs/SKYDIVE.md)** 将四路相机视角和迈步、转身、伸手、抓取按钮放在同一页面。相机、末端和任务指引均可自定义。机载控制台的 `/sim` 打开 SkyDive，与 `/real` 控制同一台真机。

## 📝 TODO / 计划

- [ ] **Integrate SuperMimic as an onboard backend. / 接入 SuperMimic 板载后端。**
- [x] Integrate recording and replay tooling in Lab. / 内置 Lab 数采与回放工具。
- [x] Adapt SONIC’s low-latency and newer policy variants. / 适配 SONIC 的低延迟版本和更新策略。
- [ ] Bring more controllers and robot bodies onboard. / 适配更多控制器与机器人本体。

## 📡 Let your Wi-Fi take a coffee break / 让 Wi-Fi 歇一会儿

**The control loop runs on G1.** The onboard Jetson runs SONIC or Anchor 1 using live robot feedback. Your laptop, phone or PICO headset sends instructions or tracking data. The first controller we brought onboard was SONIC.

Why does this matter? Official SONIC supports onboard deployment, but its [G1 Orin setup](https://nvlabs.github.io/GR00T-WholeBodyControl/getting_started/installation_deploy.html) requires **JetPack 6 and TensorRT 10.7**. For a G1 still on JP5, the [flashing guide](https://nvlabs.github.io/GR00T-WholeBodyControl/references/jetpack6.html) involves removing the back cover and NVMe SSD, flashing the system and module firmware, then reassembling the robot. You wanted to install software; now there is a screwdriver on the desk.

Running SONIC on an external GPU computer avoids that onboard setup, but puts network latency, jitter and dropped packets in the control path. Your robot has acquired a wireless leash.

With OnboardMimic’s SONIC backend, the control loop stays on the robot’s Jetson, using the supported JP5 or JP6 installation path below. The laptop or phone sends commands; PICO sends body tracking. Remote commands and tracking still need a network, but the local motion-control loop no longer takes the round trip.

> **运控闭环运行在 G1 本机。** 机载 Jetson 根据机器人实时反馈运行 SONIC 或 Anchor 1。电脑、手机和 PICO 负责发送操作指令或追踪数据。SONIC 是 OM 最早接入的控制器。
>
> 为什么需要这些工作？SONIC 官方支持板载部署，但其 [G1 Orin 部署指南](https://nvlabs.github.io/GR00T-WholeBodyControl/getting_started/installation_deploy.html)要求 **JetPack 6 和 TensorRT 10.7**。仍在使用 JP5 的 G1，按[刷机教程](https://nvlabs.github.io/GR00T-WholeBodyControl/references/jetpack6.html)需要拆背板、取出 NVMe SSD、刷系统和模块固件，再装回去。只是想装个运控，先拿起了螺丝刀。
>
> 放到外部 GPU 电脑上可以免去这套板载配置，但网络延迟、抖动和丢包会进入控制链路，给机器人拴上一根“无线牵引绳”。
>
> 使用下方支持的 JP5 或 JP6 安装路径，OnboardMimic 的 SONIC 后端让运控闭环留在机器人自身 Jetson 上。电脑和手机负责发指令，PICO 负责提供人体追踪；这些数据仍需网络传输，但本机运控闭环不再经过网络往返。

OM supports SONIC and Anchor 1. Robot adapters, controllers and input devices are separate modules to support those integrations. The algorithms and pretrained models remain the work of their original authors. [How the platform fits together →](docs/ARCHITECTURE.md)

> OM 已支持 SONIC 和 Anchor 1。平台将本体、控制器和输入设备拆分，为持续接入做好准备；算法和模型归属原作者。[看看模块如何配合 →](docs/ARCHITECTURE_zh.md)

<a id="get-started"></a>

## 🚀 Get started / 开始使用

**Unitree G1 · 29 body joints · Jetson Orin NX 16 GB.** For Anchor 1 or dual-controller setup, start with the [v0.3.0 installation guide](onboardmimic/backends/anchor1/README.md). The table lists the earlier SONIC packages and their [validation scope](docs/VALIDATION.md).

> **宇树 G1 · 29 个本体关节 · Jetson Orin NX 16 GB。** 安装 Anchor 1 或双控制器，请先看 [v0.3.0 安装指南](onboardmimic/backends/anchor1/README.md)。下表列出此前的 SONIC 安装包及其[验证范围](docs/VALIDATION.md)。

| SONIC v0.2.1 packages / 历史安装包 | System / 系统 | GPU runtime / GPU 运行环境 | Installation / 安装入口 |
| --- | --- | --- | --- |
| **JetPack 5** | Ubuntu 20.04 · L4T **35.3.1** | CUDA **11.4** · TensorRT 8.5.2 | [JP5 packages / 预编译安装](docs/PREBUILT.md) · [中文](docs/PREBUILT_zh.md) |
| **JetPack 6** | Ubuntu 22.04 · L4T **36.4.7** | CUDA **12.6** | [JP6 packages / 预编译安装](docs/JETPACK6.md) · [中文](docs/JETPACK6.md#install--安装) |

### Choose a WBC / 选择控制器

| Installer option / 安装选项 | Available controllers / 可用控制器 |
| --- | --- |
| `--wbc sonic` | SONIC (default / 默认) · v1.0, v1.1, Low Latency |
| `--wbc anchor1` | Anchor 1 · Planner, Pose, SkyDive |
| `--wbc both` | SONIC + Anchor 1 · Switch in the console / 控制台切换 |

1. Follow the [platform instructions](onboardmimic/backends/anchor1/README.md). The wizard includes Lab by default. Use `--no-lab` for OM alone.
2. Configure console access and optional PICO tracking. In the console, select the WBC, connect services, prepare posture and start the controller.
3. To change WBCs, finish recording and replay, support the robot, stop control and wait for bridge E-stop confirmation. Select the new WBC and confirm.

> 1. 按[平台说明](onboardmimic/backends/anchor1/README.md)安装。向导默认同时安装 Lab，仅需 OM 时加 `--no-lab`。
> 2. 配置控制台访问和可选的 PICO 追踪。在控制台选择 WBC，依次连接服务、准备姿态、启动控制器。
> 3. 更换 WBC 前先结束数采与回放，可靠支撑机器人，停止控制并等待保护桥确认急停。选择新 WBC 并确认切换。

<a id="lab"></a>

## 🧪 OnboardMimic Lab · Recording & replay / 数采与回放

[![OnboardMimic architecture: Lab data workspace, onboard control, WBC and protection bridge / Lab 数据工作台、机载控制、WBC 与保护桥](docs/architecture/architecture.svg)](docs/architecture/architecture.svg)

Lab records video, robot feedback and motion tokens in LeRobot v2.1 datasets. An Anchor 1 episode can span Planner, Pose and SkyDive. For example, walk up to a shelf in Planner, then switch to Pose to reach for an object. Lab keeps the entire task in one episode.

Physical replay uses the matching WBC, model and configuration. OM pairs recorded tokens with live robot feedback at 50 Hz. SONIC and Anchor 1 recordings stay in separate datasets.

> Lab 以 LeRobot v2.1 格式保存视频、真机反馈和动作 token。Anchor 1 的一条 episode 可以跨越 Planner、Pose 和 SkyDive。例如，先用 Planner 走近货架，再切到 Pose 伸手取物，整段任务可以连续录制。
>
> 真机回放需匹配录制时的 WBC、模型和配置。OM 在机载端以 50 Hz 结合录制 token 和实时反馈执行。SONIC 与 Anchor 1 分开存储，分别回放。

[Lab guide](lab/README_en.md) · [Recording & replay](lab/docs/pipeline_en.md) · [LeRobot v2.1](lab/docs/lerobot-storage_en.md)

[Lab 使用说明](lab/README.md) · [采集与回放流程](lab/docs/pipeline.md) · [LeRobot v2.1 数据格式](lab/docs/lerobot-storage.md)

<a id="consoles"></a>

## 🎮 Desktop & mobile consoles / 电脑与手机控制台

![OnboardMimic English Planner console with keyboard controls, speed setting, PICO Pose tab and emergency stop](docs/assets/console-planner-en.png)

*English UI, captured with a mock backend. Switch languages using **语言 / Language**. / 英文界面，使用模拟后端截图。通过 **语言 / Language** 切换中英文。*

- **Planner** · Walk with WASD or the arrow keys and turn with Q / E. Hold to move and release to stop. Adjust speed on the page.
- **Mobile** · landscape dual joysticks—walk on the left, turn on the right. [Phone/LAN setup](docs/CONTROL_EXTENSIONS.md#lan-access).
- **PICO Pose** · preview body tracking, then explicitly switch into full-body teleoperation. [Headset setup](docs/CONTROL_EXTENSIONS.md#pico-setup).

> - **Planner：** WASD / 方向键行走，Q / E 转向；按住移动，松开停止，目标速度在页面调节。
> - **手机：** 横屏双摇杆，左走右转。[手机与局域网配置](docs/CONTROL_EXTENSIONS_zh.md#lan-access)。
> - **PICO Pose：** 先预览人体追踪，再手动切入全身遥操。[头显配置](docs/CONTROL_EXTENSIONS_zh.md#pico-setup)。

### Open the console / 打开控制台

After setup, the console and API are ready at boot. Connect services, prepare posture and start the controller manually. With LAN access configured, open **`http://ROBOT_IP:8769/`** on your laptop or **`http://ROBOT_IP:8769/remote`** on your phone. Local-only access uses an SSH tunnel on your laptop:

> 完成配置后，控制台和后台开机就绪；连接服务、准备姿态和启动控制器均由用户手动操作。配置 LAN 访问后，电脑打开 **`http://ROBOT_IP:8769/`**，手机打开 **`http://ROBOT_IP:8769/remote`**；仅本机访问时在电脑使用 SSH 隧道。

```bash
ssh -N -L 8769:127.0.0.1:8769 -L 8773:127.0.0.1:8773 USER@ROBOT_HOST
```

Keep the tunnel open and visit **http://127.0.0.1:8769/**. / 保持隧道运行，在电脑浏览器打开上述地址。

Remote walking requests expire when updates stop; the local controller keeps running. Emergency stop terminates the controller. Provide physical support when stopping the controller. / 遥控断连后行走请求会到期，本机控制器继续运行；急停会终止控制器。停止控制器时请提供可靠支撑。

## 📚 Documentation / 文档

[Prebuilt packages](docs/PREBUILT.md) · [Source build](docs/SOURCE_BUILD.md) · [Deployment](docs/DEPLOYMENT.md) · [Planner & PICO](docs/CONTROL_EXTENSIONS.md) · [Upgrade](docs/UPGRADE.md) · [Incremental deployment](docs/INCREMENTAL_DEPLOYMENT_en.md) · [Architecture](docs/ARCHITECTURE.md) · [Validation](docs/VALIDATION.md)

[预编译安装](docs/PREBUILT_zh.md) · [源码构建](docs/SOURCE_BUILD_zh.md) · [首次部署](docs/DEPLOYMENT_zh.md) · [Planner 与 PICO](docs/CONTROL_EXTENSIONS_zh.md) · [升级与回退](docs/UPGRADE_zh.md) · [按变更部署](docs/INCREMENTAL_DEPLOYMENT.md) · [架构说明](docs/ARCHITECTURE_zh.md) · [验证范围](docs/VALIDATION.md)

## 🙏 Acknowledgements / 致谢

OnboardMimic integrates [NVIDIA GEAR SONIC](https://github.com/NVlabs/GR00T-WholeBodyControl) and [Archon Robotics Anchor 1](https://github.com/ArchonRobotics/anchor). [Skydive-Humanoid](https://github.com/ShengqianChen/Skydive-Humanoid) inspired the SkyDive interaction design. Credit for each controller and its pretrained models belongs to the original authors.

> OnboardMimic 集成了 [NVIDIA GEAR SONIC](https://github.com/NVlabs/GR00T-WholeBodyControl) 和 [源策未来 Anchor 1](https://github.com/ArchonRobotics/anchor)。SkyDive 的交互设计参考了 [Skydive-Humanoid](https://github.com/ShengqianChen/Skydive-Humanoid)。各控制器及预训练模型归属原作者。

[Project scope and provenance](docs/PROJECT.md) · [Apache-2.0 source license](LICENSE) · [Citation](CITATION.cff). Model weights and dependencies retain their own terms.

> [项目范围与来源](docs/PROJECT.md) · [Apache-2.0 源码许可证](LICENSE) · [引用信息](CITATION.cff)。模型权重和依赖仍遵循各自的条款。

## ✍️ Authors / 作者

**By [LambdaHumanoid](https://github.com/LambdaHumanoid) · [Yiming Jiang](https://iridescentjiang.github.io/) · [Yilun Chen](https://yilunchen.com/about/)\* · [codex](https://openai.com/codex/)**

\* Project Leader / 项目负责人

Questions, feedback, or a deployment story? Reach Yiming Jiang at [jiangyimingjym@buaa.edu.cn](mailto:jiangyimingjym@buaa.edu.cn).

> 有问题、建议，或想分享部署经历？通过 [jiangyimingjym@buaa.edu.cn](mailto:jiangyimingjym@buaa.edu.cn) 联系 Yiming Jiang。

<a id="community"></a>

## 🤝 Community & contributing / 社区共建与参与贡献

Help bring more great controllers onboard. We welcome new WBC backends, robot adaptations, easier installation, bug fixes and clearer documentation. Every contribution counts—whether it is code, a deployment report or a suggestion.

> 一起让更多优秀的控制器实现板载部署。欢迎接入新的 WBC、适配更多机器人、改进安装流程、修复问题和完善文档。代码、部署反馈和建议，都是对项目的贡献。

**JP5 and JP6 are both validated platforms.** We welcome contributions on either platform: testing additional JetPack/L4T versions, improving installation and controls, and adapting more hardware configurations.

Share your hardware/software versions, any required changes, and test results through an [Issue](https://github.com/LambdaHumanoid/OnboardMimic/issues) or [Pull Request](https://github.com/LambdaHumanoid/OnboardMimic/pulls). Use the [validation scope](docs/VALIDATION.md) as a reference. Confirmed results can be added to the **verified configurations list**, recording the exact versions, tested features and contributor credit.

> **JP5 和 JP6 均为已验证平台。** 欢迎在任一平台参与共建：测试更多 JetPack/L4T 版本、改进安装与操控体验、适配更多硬件配置。
>
> 通过 [Issue](https://github.com/LambdaHumanoid/OnboardMimic/issues) 或 [Pull Request](https://github.com/LambdaHumanoid/OnboardMimic/pulls) 分享软硬件版本、必要的修改和测试结果，并参考[验证范围](docs/VALIDATION.md)。确认结果后，我们可以将该配置加入**已验证版本列表**，注明具体版本、已验证功能与贡献者。

Thank you to everyone helping build OnboardMimic! / 感谢每一位参与 OnboardMimic 共建的贡献者！

<p>
  <a href="https://github.com/IridescentJiang"><img src="docs/assets/contributors/IridescentJiang.png" width="160" height="104" alt="@IridescentJiang — GitHub profile" /></a>
  <a href="https://github.com/chenyilun95"><img src="docs/assets/contributors/chenyilun95.png" width="160" height="104" alt="@chenyilun95 — GitHub profile" /></a>
  <a href="https://github.com/dadamrx"><img src="docs/assets/contributors/dadamrx.png" width="160" height="104" alt="@dadamrx — GitHub profile" /></a>
  <a href="https://github.com/longvs123"><img src="docs/assets/contributors/longvs123.png" width="160" height="104" alt="@longvs123 — GitHub profile" /></a>
</p>
