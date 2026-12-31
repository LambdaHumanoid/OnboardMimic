# Lab 文档 / Lab documentation

OM 与 Lab 同仓库、统一版本，通过 HTTP 和遥测协议解耦。OM 负责机器人执行与保护，Lab 负责录制、数据集与界面。

OM and Lab share a repository and version, with independent runtimes connected through HTTP and telemetry contracts. OM owns robot execution and protection; Lab owns recording, datasets and its UI.

## 使用 / Operation

| 内容 / Topic | 中文 | English |
| --- | --- | --- |
| OM + Lab 统一安装 / Unified installation | [安装](../README.md#v020-部署配置准备) | [Installation](../README_en.md#v020-deployment-configuration) |
| 功能与独立开发 / Features and standalone development | [Lab 指南](../README.md) | [Lab guide](../README_en.md) |
| Anchor 1 数采与回放 / Anchor 1 recording and replay | [使用说明](../README.md#anchor-1) | [Guide](../README_en.md#anchor-1) |
| 采集到回放 / Recording through replay | [流程](pipeline.md) | [Workflow](pipeline_en.md) |
| 采集配置与生命周期 / Collection configuration and lifecycle | [采集](collection.md) | [Collection](collection_en.md) |
| 后台数据处理 / Background processing | [处理](background-export.md) | [Processing](background-export_en.md) |
| LeRobot v2.1 存储 / Storage format | [格式](lerobot-storage.md) | [Format](lerobot-storage_en.md) |
| 回放页面 / Replay console | [回放](replay-console.md) | [Replay](replay-console_en.md) |

## 接口与部署 / Interfaces and deployment

| 内容 / Topic | 中文 | English |
| --- | --- | --- |
| 独立服务 / Independent services | [服务](independent-services.md) | [Services](independent-services_en.md) |
| iframe、语言与就绪确认 / Embedding, language and page readiness | [嵌入](embedding.md) | [Embedding](embedding_en.md) |
| 软件 WBC 契约 / Software WBC contract | [契约](wbc-contract.md) | [Contract](wbc-contract_en.md) |
| SONIC 录制就绪 / SONIC recording readiness | [就绪条件](../../docs/SONIC_RECORD_READY.md) | [Readiness](../../docs/SONIC_RECORD_READY_en.md) |
| 模式无关录制 / Mode-independent recording | [录制策略](../../docs/SONIC_MODE_INDEPENDENT_RECORDING.md) | [Recording policy](../../docs/SONIC_MODE_INDEPENDENT_RECORDING_en.md) |
| SONIC 真机回放协议 / SONIC physical replay protocol | [协议](../../docs/SONIC_REFERENCE_REPLAY.md) | [Protocol](../../docs/SONIC_REFERENCE_REPLAY_en.md) |
| 部署与切换 / Deployment and activation | [部署](../../docs/INCREMENTAL_DEPLOYMENT.md) | [Deployment](../../docs/INCREMENTAL_DEPLOYMENT_en.md) |
