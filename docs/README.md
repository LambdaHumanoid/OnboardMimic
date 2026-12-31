# OnboardMimic 文档 / Documentation

本目录描述当前源码支持的安装、使用和接口。OM 与 Lab 使用仓库根目录 `VERSION`，
同仓库发布、独立服务运行。请按源码、下载包和机载部署的版本标识选择对应指南。

These guides describe the current source. OM and Lab share the root `VERSION`
and run as independent services. Check the source, downloaded package and active
installation identities and use the matching guide.

**Anchor 1** · [SkyDive 使用指南 / User guide](SKYDIVE.md) · [动作与 API / Actions and API](ANCHOR_SKYDIVE.md) · [相机 / Cameras](SKYDIVE_CAMERAS.md) · [末端 / End effectors](SKYDIVE_END_EFFECTORS.md) · [任务指引 / Task guide](SKYDIVE_GUIDE.md)

[v0.3.0 · Anchor 1 + SkyDive](releases/v0.3.0.md)

[双控制器安装 / Dual WBC setup](../onboardmimic/backends/anchor1/README.md) · [Anchor 1 数采与回放](../lab/README.md#anchor-1) · [Anchor 1 recording and replay](../lab/README_en.md#anchor-1)

## 安装与更新 / Installation and updates

JP5、JP6 安装向导默认同时安装 OM 与 Lab；仅需 OM 时使用 `--no-lab`。
Both platform wizards install OM and Lab by default; use `--no-lab` for OM only.

- 首次部署 / Deployment：[中文](DEPLOYMENT_zh.md) · [English](DEPLOYMENT.md)
- JP5 预编译包 / JP5 packages：[中文](PREBUILT_zh.md) · [English](PREBUILT.md)
- 源码构建 / Source builds：[中文](SOURCE_BUILD_zh.md) · [English](SOURCE_BUILD.md)
- [JetPack 6](JETPACK6.md) — JP6 v0.1.1 passed G1 acceptance; v0.2.1 packages / JP6 v0.1.1 已通过 G1 真机验收，提供 v0.2.1 安装包
- 按变更范围部署 / Deployment by change scope：[中文](INCREMENTAL_DEPLOYMENT.md) · [English](INCREMENTAL_DEPLOYMENT_en.md)
- 完整安装迁移与回退 / Full migration and rollback：[中文](UPGRADE_zh.md) · [English](UPGRADE.md)
- 发布包构建 / Release packaging：[中文](RELEASE_BUILD_zh.md) · [English](RELEASE_BUILD.md)
- [验证范围 / Validation scope](VALIDATION.md)

## 使用 / Operation

- SONIC 模型选择 / Model selection：[中文](SONIC_MODELS.md) · [English](SONIC_MODELS_en.md)

- 控制台与 PICO / Controls and PICO：[中文](CONTROL_EXTENSIONS_zh.md) · [English](CONTROL_EXTENSIONS.md)
- [Lab 数采、数据处理和回放 / Recording, processing and replay](../lab/docs/README.md)
- 录制就绪条件 / Recording readiness：[中文](SONIC_RECORD_READY.md) · [English](SONIC_RECORD_READY_en.md)
- 模式无关录制 / Mode-independent recording：[中文](SONIC_MODE_INDEPENDENT_RECORDING.md) · [English](SONIC_MODE_INDEPENDENT_RECORDING_en.md)
- SONIC 真机回放协议 / SONIC physical replay protocol：[中文](SONIC_REFERENCE_REPLAY.md) · [English](SONIC_REFERENCE_REPLAY_en.md)

## 架构与接口 / Architecture and interfaces

- 架构 / Architecture：[中文](ARCHITECTURE_zh.md) · [English](ARCHITECTURE.md) · [图示 / Diagram](architecture/README.md)
- [原生桥接 / Native bridge](NATIVE_BRIDGE.md)
- [控制权 / Control ownership](CONTROL_AUTHORITY.md)
- [WBC 异常停止保护 / WBC abnormal-stop protection](WBC_PROTECTION.rst)
- [项目定位与来源 / Project scope and provenance](PROJECT.md)
- [部署贡献 / Deployment contributions](CONTRIBUTIONS.md)

## 发布说明 / Release notes

- [v0.3.0 · Anchor 1 + SkyDive](releases/v0.3.0.md)
- [v0.2.1 · SONIC 新版本与手柄模式 / New SONIC versions and controller input](releases/v0.2.1.md)
- [v0.2.0 — 数采、回放与保护 / Data collection, replay and protection](releases/v0.2.0.md)

## 文档维护 / Documentation maintenance

中英文版本保持相同章节范围、命令、字段、数值阈值、前提条件及链接目标。修改一侧时同步另一侧；短文采用逐段双语，长文提供完整的语言切换入口。第三方原文与许可证保留原样。

Keep both languages equivalent in section coverage, commands, fields, numeric thresholds, prerequisites and link destinations. Update both versions together. Use paired paragraphs for short documents and complete language-switch links for long ones. Preserve third-party originals and licenses.
