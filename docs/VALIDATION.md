# Validation scope / 验证范围

Validation applies to a specific source, model, build and platform combination. Record the source commit or complete source-manifest identity, native build reports, model/engine hashes, platform versions and operator observations together.

验证结论绑定具体源码、模型、构建和平台。每次验证同时记录提交或完整源码快照标识、原生构建报告、模型/引擎哈希、平台版本及现场观察。

## Validated platforms and installation paths / 已验证平台与安装路径

**JP5 v0.2.0 and JP6 v0.1.1 have completed real-robot testing on Unitree G1.**

**JP5 v0.2.0 与 JP6 v0.1.1 均已完成 Unitree G1 真机测试。**

The v0.2.0 JP6 runtime has completed ARM64 compilation, linking, QEMU startup probes, library resolution and archive checks. Installation generates and validates engines on the target. Commission the device using the acceptance workflow below.

v0.2.0 JP6 运行包已完成 ARM64 编译、链接、QEMU 启动探针、动态库解析和归档检查。安装器在目标机生成并校验引擎，现场调试按下方验收流程进行。

- **JP5:** G1 29-DOF body, Orin NX 16 GB, JP5 / L4T 35.3.1, CUDA 11.4, TensorRT 8.5.2. v0.2.0 completed target installation, 522 controller tests, 115 Lab tests and Encoder/Decoder/Planner inference checks. The onsite operator reported successful robot testing.

  **JP5：**G1 29 自由度身体、Orin NX 16 GB、JP5 / L4T 35.3.1、CUDA 11.4、TensorRT 8.5.2。v0.2.0 已通过目标机安装、522 项控制端测试、115 项 Lab 测试及 Encoder/Decoder/Planner 推理检查；现场用户确认真机测试正常。

- **JP6:** G1, Orin NX 16 GB, Ubuntu 22.04, JP6 / **L4T 36.4.7**, **CUDA 12.6**. v0.1.1 passed physical acceptance on this configuration and uses the [JP6 installation path](JETPACK6.md). These are the platform fields identified in the historical record; the v0.2.0 binary profile uses TensorRT 10.3.

  **JP6：**G1、Orin NX 16 GB、Ubuntu 22.04、JP6 / **L4T 36.4.7**、**CUDA 12.6**。v0.1.1 在此配置通过真机验收，使用 [JP6 安装路径](JETPACK6.md)。历史记录标识上述平台字段；v0.2.0 预编译配置使用 TensorRT 10.3。

Record workstation tests, Jetson inference and onsite motion checks separately. Generate TensorRT engines for the target Jetson environment.

工作站测试、Jetson 推理和现场动作检查分别记录；TensorRT 引擎针对目标 Jetson 环境生成。

## Software checks / 软件检查

[Source-build checks](SOURCE_BUILD.md) cover lifecycle, control ownership, feedback freshness, command expiry, protection, installer behavior, source identity and UI behavior. Lab checks cover recording eligibility, camera/state requirements, LeRobot export, replay contracts and independent service lifetimes. Mock controllers, software joint backends and offline tests validate software logic; physical motion is checked using the onsite workflow below.

[源码检查](SOURCE_BUILD_zh.md)覆盖生命周期、控制权、反馈新鲜度、指令到期、保护、安装行为、源码身份和界面行为。Lab 检查覆盖录制资格、相机/state 要求、LeRobot 导出、回放契约和独立服务生命周期。模拟控制器、软件关节后端和离线测试用于软件逻辑验证；物理动作按下方现场流程检查。

## Target-device acceptance / 目标机验收

1. Check exact platform dependencies, source/binary identity, models and inference outputs.

   核对确切的平台依赖、源码/二进制身份、模型和推理输出。

2. Check service installation, desktop/mobile access and optional receive-only PICO setup.

   检查服务安装、电脑/手机访问，以及可选的只接收 PICO 配置。

3. Verify boot opens idle services without starting robot motion.

   验证开机启动空闲服务，不启动机器人动作。

4. With onsite support, verify preparation, operator stop and emergency stop.

   在现场可靠支撑下验证准备姿态、用户停止和急停。

5. Validate enabled Planner/Pose, recording/video, data-processing and replay paths. Replay includes first-frame entry and return to Planner.

   验证本版启用的 Planner/Pose、数采/视频、数据处理和回放链路；回放包括首帧过渡和返回 Planner。

6. Validate enabled protective actions on supported hardware. Record trajectory completion, observed ground contact and measured impact separately.

   在支持的硬件上验收已启用保护动作；轨迹完成、观察到的触地情况及实测冲击分别记录。

Record installation, idle startup, control, recording, processing and replay individually. Validate protective actions separately, distinguishing service state, API results, simulation results and onsite observations.

现场验收按安装、空闲启动、控制、数采、数据处理与回放逐项记录。保护动作单独验证；分别记录服务状态、接口结果、仿真结果和现场运动观察。

[Deployment](DEPLOYMENT.md) · [Controls](CONTROL_EXTENSIONS.md) · [Protection](WBC_PROTECTION.rst) · [Deployment updates](INCREMENTAL_DEPLOYMENT_en.md)

[部署](DEPLOYMENT_zh.md) · [控制](CONTROL_EXTENSIONS_zh.md) · [保护](WBC_PROTECTION.rst) · [部署更新](INCREMENTAL_DEPLOYMENT.md)
