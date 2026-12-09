# SONIC 模型选择

[English](SONIC_MODELS_en.md)

网页顶部的「版本」支持原版、v1.1 和 Low Latency。默认保持原版；选择保存在 `var/sonic-model.json`，同一安装目录重启后恢复。切换只保存配置，下次点击「准备姿态」才加载模型，不会自动启动控制。

后端仅在控制器已停止、没有控制进程且回放空闲时接受切换。准备姿态、Planner、Pose、回放和故障退出期间均拒绝切换。未安装或未通过目标设备推理验证的版本不可选。

每个版本独立保存 encoder、decoder、观测配置和 TensorRT 缓存。启动前检查文件指纹与缓存头；运行时继续报告实际加载模型的 `controller_spec`。不同模型录制的 token 不能混用，回放继续校验实际模型身份。所有版本共用现有控制权、反馈检查、受保护输出与异常保护。

## 独立版本部署资产

v0.2.1 统一安装向导会准备三个版本，在目标 Jetson 上分别构建和验证 v1.1、Low Latency。已有安装完成基线引擎准备并停止控制后，也可在 OM 根目录运行 `.venv/bin/python -m onboardmimic.backends.sonic.install_variants`。下文为手动准备部署资产的流程。

官方来源：`nvidia/GEAR-SONIC`，固定修订 `6733128a3d8a523b1418b06bca3cdf61c8b0987f` 的 `sonic_v1_1/` 与 `low_latency/`。模型文件及配置的哈希固定在 `onboardmimic/backends/sonic/model_artifacts.json`。

在机器人控制已停止时，将官方三个文件放入独立工作目录；用对应平台的 `trtexec` 构建 `engines/encoder_fp32.engine`、`engines/decoder_fp32.engine`，使用 FP32 并关闭 TF32。JP5 使用 `--workspace=2048 --buildOnly --noTF32`，JP6 使用 `--memPoolSize=workspace:2048 --skipInference --noTF32`。分别提供 `--onnx` 和 `--saveEngine` 路径。

从完整 OM 源码目录执行：

```bash
python -m scripts.validate_sonic_variant /path/to/variant-work \
  --model sonic_v1_1 \
  --resources /path/to/installed/OM/onboardmimic/backends/sonic/deploy/onboard
```

该工具进行两模型数值比较、策略与共享 Planner 的并行推理测试，并在通过后生成带指纹的 `qualification.json` 和原生缓存。它不打开机器人通信，不启动控制器。结果属于模型推理验证，运动验收单独进行。

通过验证后，把两份 ONNX、`observation_config.yaml`、两份 `.trt` 和 `qualification.json` 纳入完整候选版本的 `onboardmimic/backends/sonic/deploy/policy/sonic_v1_1/`，同时登记部署资产清单，再按完整版本部署流程切换。JP5、JP6 分别构建和验证缓存。

每个版本在 `onboardmimic/backends/sonic/gains/` 独立保存完整的 29 关节硬件顺序 Kp/Kd（`release.json`、`sonic_v1_1.json` 和 `low_latency.json`）。三份配置均逐项保持原有 float 数值。所选配置用于准备姿态、策略输出与关节观测保护计算，其标识和实际增益纳入原生遥测及加载参数指纹。启动前先检查原生程序是否支持增益配置，旧二进制需重新编译后才能启动。修改一个版本不会改变另一个版本的配置，也不会改变模型的 action scale。官方 v1.1 示例中的踝俯仰 Kp/Kd ×1.5 是可选调参，本次未自动套用；保护动作仍使用独立保护参数。v1.1 encoder 输入为 1751 维，decoder 输入为 994 维，输出为 29 维，token 为 64 维。

Low Latency 使用同一验证流程，将 `--model` 和目标策略目录分别设为 `low_latency` 与 `policy/low_latency/`。encoder 输入为 1247 维，decoder 输入为 994 维，输出为 29 维，token 为 64 维。它独立使用 SMPL 四帧、步长 1 的参考输入；原版和 v1.1 的输入配置保持不变。这描述的是参考窗口，端到端遥操延迟仍需现场测量。Planner 与保护桥继续共用，模型、观测配置、增益、缓存和验证记录按版本独立管理。

运行时的关节实测速度阈值按版本隔离：v1.0、v1.1 为 12.5 rad/s，Low Latency 为 18 rad/s（全部 29 关节）。同一配置用于原生控制器、OM 反馈检查、录制与回放检查，并写入实际加载参数指纹。切回其他版本会恢复该版本阈值。该值是软件停机阈值，不是关节额定速度声明；保护接管后的 15 rad/s 减速策略及连接时的检查保持独立。
