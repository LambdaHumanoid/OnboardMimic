# Anchor 1 in OM

## Scope / 范围

OM uses [Anchor 1](https://github.com/ArchonRobotics/anchor/tree/329544575d65952e9825adc61dbc24b330531ed2)
with the `anchor_1_release_v0` model. Select Planner, PICO Pose or
[SkyDive](../../../docs/ANCHOR_SKYDIVE.md) in the console. Lab records all three modes with video. See the [recording guide](../../../lab/README_en.md#anchor-1).

OM 通过上述固定版本的 Anchor 1 和 `anchor_1_release_v0` 模型提供 Planner、PICO Pose
和 [SkyDive](../../../docs/ANCHOR_SKYDIVE.md)。Lab 支持以上三种模式的同步数采，详见[录制指南](../../../lab/README.md#anchor-1)。

## Planner

The [official Planner](https://archonrobotics.github.io/anchor/planner.html) starts at rest.
Hold WASD or the arrow keys to walk, and Q/E to turn. OM offers 0.3 (default) and 0.4 m/s
in slow walk and 0.5 m/s in walk. Release to return to standing. Wait until
the robot is steady before entering Pose or SkyDive.

The installer downloads `anchor_planner.tar.gz` (684 MB) and retains the
NVIDIA Open Model Agreement and notice. Include it in the offline cache.
Run the full Anchor installation to upgrade a standing-only configuration.
On Jetson, OM runs the WBC on one CPU thread and MotionBricks in a separate TensorRT FP32 process. The installer builds the Planner engine on the target GPU. MotionBricks resamples
30 Hz plans to 50 Hz, applies foot separation and computes five-link FK.
The policy uses the same five-frame input layout as Pose. Releasing control,
losing the command lease or exhausting the plan returns the policy to standing.

[官方 Planner](https://archonrobotics.github.io/anchor/planner.html) 启动后保持站立。
按住 WASD 或方向键行走，Q / E 转向，松开回站立。慢走默认 0.3 m/s，也可选 0.4 m/s，
常规行走为 0.5 m/s。站稳后可切换到 Pose 或 SkyDive。

安装向导下载 `anchor_planner.tar.gz`（684 MB）并保留 NVIDIA 模型协议和声明。
离线安装时请将此文件加入缓存。旧站立配置需运行完整 Anchor 安装流程升级。
Jetson 上的 WBC 使用 CPU 单线程，MotionBricks 在独立进程中使用 TensorRT FP32。安装向导在目标 GPU 上构建规划引擎。规划器将 30 Hz 轨迹重采样至
50 Hz，处理双脚间距并计算五点正向运动学。策略沿用 Pose 的五帧参考格式。
松开按键、控制指令过期或规划轨迹耗尽时，策略回到站立。

## Execution / 执行链路

PICO receive-only status → Anchor standard skeleton and H-prime mapping →
five-frame sparse references → Anchor native FK/history/encoder/feedback decoder →
OM protected UDP bridge → robot. There is no upstream DDS motor publisher in
this path. The bridge retains exclusive motor ownership, fault handling,
watchdogs and protective takeover. Browser visibility does not renew authority.

PICO 接收状态经 Anchor 标准骨架与 H-prime 映射，产生五帧稀疏参考；官方原生
FK、历史、encoder 和 feedback decoder 执行推理，输出交给 OM 保护桥。该路径不
启动官方 DDS 电机发布器，控制权、故障处理、超时与保护接管仍由 OM 管理。
浏览器显示状态不参与控制权续租。

The adapter uses `relocate` with the upstream virtual root origin. Measured
joint positions/velocities and the **LowState IMU** feed model history. Encoder
327 → token 64; decoder 1319 → raw action 29. The native implementation owns
clipping, action history, hardware ordering, offsets and scales. Anchor's
preparation and policy gains are isolated from SONIC.

适配使用 `relocate` 及官方定义的虚拟根位置。模型历史来自实时关节角、速度及
**LowState IMU**。327 维 encoder 产生 64 维 token，1319 维 decoder 产生 29 维
原始动作；裁剪、动作历史、关节顺序、偏移与缩放由官方原生实现处理。Anchor
准备姿态和策略执行的增益独立于 SONIC。

Pose entry blends sparse positions and shortest-path normalized quaternions from
measured FK to the operator reference over 0.5 s. Return to standing uses the
upstream live-FK canonical-standing transition. At 200 ms source age, Pose returns
to standing; fresh data alone cannot re-enter Pose. Duplicate timestamps never
renew freshness. Policy/feedback/ownership faults continue through OM protection.

进入 Pose 时，从实时 FK 在五点参考空间内用 0.5 秒过渡到人体参考；位置平滑插值，
四元数按最短路径归一化插值。回站立使用官方实时 FK 到标准站立的过渡。
人体参考过期 200 ms 后返回站立，数据恢复不会自动进入 Pose；重复时间戳不刷新
新鲜度。策略、真机反馈或控制权故障仍进入 OM 保护处理。

## Install and check / 安装与验证

From the v0.3.0 tree, complete the platform prerequisites, stop control and
choose the matching command below. The default is `sonic`. Choose `both` for
console switching or `anchor1` for Anchor alone. Both include Lab by default. Source installs also validate the shared
G1 runtime through the SONIC build. The JP5 source command follows the
[validated source build](../../../docs/SOURCE_BUILD.md).

在 v0.3.0 目录中完成平台准备、停止控制后，按平台执行下列一条命令。
默认选项是 `sonic`。选择 `both` 可在控制台切换，选择
`anchor1` 仅启用 Anchor。两者默认均安装 Lab。源码安装还会通过
SONIC 构建流程验证 G1 公共运行环境。JP5 源码安装先完成[源码构建和验证](../../../docs/SOURCE_BUILD_zh.md)。

```bash
# JP5, validated source / 已验证的源码
python3 scripts/setup.py --source --configure-only --wbc both --pico
# JP5, matching prebuilt tree / 同版本预编译目录
python3 scripts/setup.py --wbc both --pico
# JP6, source or matching prebuilt tree / 源码或同版本预编译目录
bash install_scripts/install_jp6.sh --wbc both
```

The wizard pins the [source and resource checksums](https://github.com/ArchonRobotics/anchor/blob/329544575d65952e9825adc61dbc24b330531ed2/config/resource_downloads.json).
It downloads the [policy and assets](https://huggingface.co/ArchonRobotics/anchor/tree/b63cbc26d96be4726896afafa8b116852252eca0)
and CPU ONNX Runtime 1.16.3, then builds the inference-only executable under
`var/anchor1/<revision>/`. The [model manifest](https://github.com/ArchonRobotics/anchor/blob/329544575d65952e9825adc61dbc24b330531ed2/policy/anchor_1_release_v0/model_manifest.json)
lists Archon contributions under CC BY-NC 4.0 and separate third-party terms.

向导按固定版本拉取官方源码，校验策略、资源和 CPU ONNX Runtime 1.16.3 的摘要，
在 `var/anchor1/<revision>/` 编译仅执行推理的程序。上方官方模型清单将 Archon
贡献标为 CC BY-NC 4.0，第三方内容适用各自条款。

The wizard creates a Python 3.10 environment for Anchor, using a local uv
bootstrap on JP5 when needed. Pass `--anchor-python /path/to/python` to reuse
an environment with NumPy, SciPy, pyzmq, msgpack, PyYAML and PyTorch.
`--anchor-offline` uses an existing pinned checkout in `upstream/`, prepared
Python and archives in `downloads/` or `--anchor-cache DIR`. This flag only
covers Anchor dependencies. Verify the generated `anchor.json` before reuse.

向导为 Anchor 创建独立的 Python 3.10 环境，JP5 缺少解释器时用本地 uv 引导安装。
可用 `--anchor-python /path/to/python` 指定已装好上述依赖的解释器。
`--anchor-offline` 复用版本目录下的 `upstream/` 源码、已准备的 Python 环境及
`downloads/` 中的归档，也可用 `--anchor-cache DIR` 指定缓存。离线选项只覆盖
Anchor 依赖。复用配置前检查生成的 `anchor.json`。

To switch, stop control and replay, wait for the bridge to confirm E-stop,
then select the WBC and confirm. The console waits for the new idle backend.
Pose always uses the bundled SMPL-FK skeleton. Enable PICO full-body tracking and wait for live tracking before entering Pose.

切换前先停止控制和回放，等待保护桥确认急停，再在控制台选择 WBC 并确认。
新后台进入空闲状态后，按需准备和启动。Pose 固定使用内置 SMPL-FK 标准骨架。开启 PICO 全身追踪，等待追踪数据就绪后即可进入 Pose。

## PICO controller / PICO 手柄

Anchor 1 enables both shortcuts by default. Press **X** on the left controller
to switch between Planner and Pose, even without Lab or an active recording.
Release X first if held. Entering Pose requires a stable stance and fresh tracking.
Press **A** on the right controller to start or stop recording the current Lab task.

Anchor 1 默认启用手柄快捷键。按左手柄 **X** 切换 Planner 与 Pose，无需启动 Lab 或录制。
如果已按住 X，请先松开再按。进入 Pose 需要站稳且追踪数据有效。
按右手柄 **A** 开始或结束 Lab 当前任务的数采。

## Lab · Recording and replay / 数采与回放

Record Planner, Pose and SkyDive in one episode with one video stream. Lab keeps Anchor 1 and SONIC datasets separate. To replay an Anchor 1 episode, start the matching model in Planner and wait for a steady stance. See [recording](../../../lab/README_en.md#anchor-1), [replay](../../../lab/docs/replay-console_en.md) and [SkyDive](../../../docs/SKYDIVE.md).

同一条 episode 可连续录制 Planner、Pose 和 SkyDive 下的本体动作及一路视频。Lab 分开保存 Anchor 1 与 SONIC 数据。回放 Anchor 1 数据时，先启动匹配的模型，在 Planner 模式下站稳。详见[数采](../../../lab/README.md#anchor-1)、[回放](../../../lab/docs/replay-console.md)和 [SkyDive](../../../docs/SKYDIVE.md)。

## Installation checks / 安装自检

Run the installer on the target computer with control stopped. Use a full OM
checkout with the tests directory, g++ 10 or newer and the policy Python
environment. The installer checks the model files, runs inference with synthetic
feedback and sends commands through a pipe to an isolated copy of the OM
protection core. It checks standing, MotionBricks walking, Pose, return to standing, SkyDive and
control-channel loss. These checks do not drive the motors.

The installation stores the results with hashes of the policy, adapter and
installed files. No operator approval or renewal is required. A reboot does
not invalidate the checks. Run the following command on the target after
migration, an adapter or model update, or an upgrade from a trial installation.
Restart the OM backend with control stopped to load the updated configuration.

请在目标机停止控制后运行安装程序。使用含 tests 目录的完整 OM 源码、g++ 10 或更高版本 和策略 Python 环境。安装时自动校验模型文件，用模拟反馈测试推理时序，并通过
管道将指令送入隔离的 OM 保护程序，检查站立、MotionBricks 行走、Pose、回站立、SkyDive 和控制通道断连。
自检期间电机不动作。

安装配置保存自检结果和模型、适配器及安装文件的摘要。无需人工授权或续期，重启后
仍然有效。迁移到新机器、更新适配器或模型、从试运行版升级时，在目标机执行以下
命令。完成后在停止控制的状态下重启 OM 后台，加载更新后的配置。

```bash
export OM_ANCHOR_CONFIG="$PWD/var/anchor1/329544575d65952e9825adc61dbc24b330531ed2/anchor.json"
python3 -m scripts.check_anchor1 "$OM_ANCHOR_CONFIG"
```

The check reports ticks above the 20 ms cycle budget separately from ticks
at or above the 40 ms installation limit. The slowest tick includes the action,
wall time and, where available, Linux CPU and run queue time for the adapter
and native policy. Pass `--python /path/to/python` to test a new interpreter.
The manifest changes only after all checks pass.

自检分别统计超过 20 毫秒周期预算、达到或超过 40 毫秒安装门槛的帧数。
最慢帧会列出动作、总耗时，以及系统可提供的适配器和策略进程 CPU 用时与排队时间。
更换解释器时可加 `--python /path/to/python`，全部检查通过后才更新配置。

For a separate 50 Hz SkyDive comparison, run the following in the policy
environment. It uses synthetic feedback and leaves the installation record unchanged.

如需对比 SkyDive 在 50 Hz 节奏下的耗时，在策略环境执行下列命令。
它使用模拟反馈，保留原安装记录。

```bash
python -m tests.anchor1.native_smoke --paced
```

Before motion, check support, clearance and emergency stop access.
The OM bridge retains control of motor output. Measured absolute joint speed
above 15 rad/s triggers protection.

运动前检查吊具、周围净空和急停。电机输出由 OM 保护桥统一管理。
任一关节实测速度绝对值超过 15 rad/s 时触发保护。
