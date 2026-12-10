# 构建预编译发布包

[English](RELEASE_BUILD.md) · 简体中文

默认构建 JP5 预编译包；构建 JP6 包时添加 `--platform jp6`。`--version` 显式取自根 VERSION。
发布文档使用 `docs/` 和 `lab/docs/` 中的现行指南；私有测试报告和开发交接记录不作为发布文档。

打包过程不会执行 ARM64 控制器。使用干净且已提交的源码、与原生源码匹配的 ARM64 二进制和构建报告，以及已审核的模型/引擎快照。原生源码变化后须重新编译二进制。

```bash
python3 scripts/build_prebuilt_release.py \
  --snapshot /PATH/TO/AUDITED_MODEL_ENGINE_SNAPSHOT \
  --native-binary /PATH/TO/NEW/g1_deploy_onnx_ref \
  --build-report /PATH/TO/native_build_report.json \
  --planner-validation /PATH/TO/planner_validation.json \
  --bridge-build /PATH/TO/ARM64_BRIDGE_BINARIES \
  --bridge-report /PATH/TO/bridge_build_report.json \
  --patchelf /PATH/TO/patchelf \
  --version "v$(cat VERSION)" --output /PATH/TO/EMPTY/OUTPUT
```

在开发快照的 `deploy/onboard/` 目录运行 `validate_planner.py`，生成原始与兼容 Planner 的 24 组数值对照报告。`--planner-validation` 将报告与两个模型的哈希绑定。安装包仅包含兼容 Planner，目标机引擎验证以它为参考。

`native_build_report.json` 记录 `architecture: aarch64`、`binary_sha256`、`native_source_hashes`（须匹配 `onboardmimic/backends/sonic/native_source_manifest.json`）、`method`、`built_at_utc`，以及链接的 Unitree SDK/DDS 和 ONNX Runtime 库的 `runtime_library_sha256`。还应记录编译器、sysroot 版本及相关验证细节。打包器拒绝源码/哈希不一致或非 AArch64 的二进制。构建报告说明工具链、输入和构建检查，目标机验证结果另行记录并与报告关联。

两份构建报告均须记录 `validation.cxx_static_initialization: "passed"`。使用相同编译器、sysroot 和链接参数构建 `tests/native_startup_smoke.cpp`，在 QEMU 中配合目标 sysroot 运行这个纯测试程序。它不依赖 ROS、GPU、网络或机器人。记录测试程序和目标 CRT 对象的哈希。`Scrt1.o` 以及 `crt1.o`、`crti.o`、`crtn.o` 必须来自目标 glibc；缺文件时 GCC 可能悄悄使用主机工具链中的较新版本。仅做动态加载器 `--list` 检查无法发现 C++ 构造函数未执行的问题。

桥接报告单独记录 `architecture`、原生桥接 CPP/HPP/CMake/构建脚本的 `source_hashes`，以及 `sonic_state_reader` 和 `sonic_command_bridge` 的 `binary_sha256`。两个可执行文件均为必需，校验后纳入包内。ROS2 Foxy 和匹配的目标 `unitree_hg` 运行环境不随包分发，须使用记录的目标 sysroot 单独验证动态加载。

快照提供未经修改的原始模型、转换后的 planner、严格 FP32 引擎、24 组 planner 验证报告、ONNX Runtime 1.16.3 和固定版本的 Unitree DDS 库。原生控制器二进制由单独的构建产物提供。快照中的 SDK 库必须与新控制器链接时使用的库一致。

输出文件使用 `OnboardMimic-<version>-{runtime,models,engines}.tar.gz` 命名，解压到 `OnboardMimic/`。包内包含文件哈希、源码提交、原生构建报告，并分别记录重新编译的原生代码与复用引擎的来源。添加 OnboardMimic 下载链接前，先发布匹配的源码标签和已验证的完整安装包。

源码标签、运行包和链接的指南必须描述同一版本。在清单中记录源码版本，保持包内与独立清单一致，将全部安装制品哈希写入 SHA256SUMS。将运行包、清单、校验值和 Release 说明作为一致的整体发布，再重新下载并验证已上传文件。保留原生构建来源和模型身份记录。

交付前，在干净目录解压三个压缩包，运行 `python3 scripts/check_prebuilt.py --files-only`、核心及可选 PICO 离线测试，检查包内 ELF 架构、共享库依赖和 ABI 版本。这些步骤在工作站完成；GPU 推理、重启、头显追踪和动作检查按[目标机验收流程](VALIDATION.md)进行。

发布交叉编译使用 x86-64 Ubuntu 22.04 容器、GCC 10.5 AArch64 交叉编译器，以及目标 JetPack 5 / L4T 35.3.1 头文件和库的只读快照。构建过程不会在机器人上运行控制器或推理。完整源码编译与链接在工作站完成，随后核验安装包校验值。

打包器以根目录 VERSION 为准。打包前，按发布提交重新生成并核对原生控制器与桥接构建报告。平台统一向导默认安装 OM 与 Lab，发布前验证两个独立环境和空闲服务。`python -m scripts.prepare_lab_install --help` 保留为高级配置生成入口，参见 [Lab 安装与开发](../lab/README.md)。

构建 JP6 时，在同一命令中添加 `--platform jp6`，使用 **JP6 ARM64** 控制器和桥接构建报告。支持的二进制配置为 Ubuntu 22.04、CUDA 12.6、TensorRT 10.3 和 ROS Humble。使用对应 ARM64 sysroot（含目标 CRT）编译与链接，沿用固定版本编译器及模型身份，并为目标 JP6 环境生成引擎。

不指定 `--engine-dir` 时，JP6 生成 `OnboardMimic-<version>-jp6-runtime.tar.gz` 和 `OnboardMimic-<version>-jp6-models.tar.gz`。安装器在配置服务前于目标机生成引擎并进行数值和时序验证。运行包已包含原生控制器与两个桥接可执行文件，安装器直接复用。按[验收流程](VALIDATION.md)在 JP6 上完成目标机推理及真机验收。

若随包提供 JP6 引擎，需指定来自匹配 Jetson 环境的 `--engine-dir` 和 `--target-validation`。发布前，在空目录验证两个 JP6 包，并使用 JP6 sysroot 检查 ELF 依赖。各平台的构建报告分别保留。合并 JP5/JP6 附件时，JP6 独立清单命名为 `jp6-prebuilt_manifest.json`（包内仍为 `prebuilt_manifest.json`），JP6 独立构建报告添加 `jp6-` 前缀。最终生成覆盖所有发布附件的统一 `SHA256SUMS`；发布完整附件后，`docs/JETPACK6.md` 的安装链接即可使用。
