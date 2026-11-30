# Integrated Lab module

Lab is part of the OnboardMimic repository, not a separate release or Git destination.
Use the root VERSION as the only release-version source. Packaging is defined in
root pyproject.toml; the onboardmimic-lab distribution name and CLI entry points
remain for compatibility. Do not add a separate Lab version or nested Git repository.

Keep recording passive and preserve controller ownership, freshness checks and
protected exits. Offline checks run from the OM root with scripts/test.sh --all.
Do not start physical robot services or motion as part of tests.

OM and Lab are runtime-independent. Lab must install and run without the OM
Python package or checkout. Interoperation is via HTTP/telemetry contracts; do
not share internal Python modules or import OM to discover configuration. Small
asset-registry readers remain separate implementations of the same file contract.
OM-dependent tests belong to explicit integration checks, not Lab unit tests.

## 简体中文

Lab 属于 OnboardMimic 仓库，不是独立发布或 Git 目标。根目录 VERSION 是唯一发布版本来源，打包配置位于根 pyproject.toml；保留 onboardmimic-lab 分发名和 CLI 入口以兼容现有工具，不新增独立 Lab 版本或嵌套 Git 仓库。

录制保持被动，保留控制器控制权、新鲜度检查和保护退出。在 OM 根目录使用 scripts/test.sh --all 进行离线检查；测试不启动真机服务或动作。

OM 与 Lab 运行时独立；Lab 必须能在没有 OM Python 包和源码目录的环境安装、运行。双方通过 HTTP/遥测契约交互，不共享内部 Python 模块、不导入 OM 来发现配置。小型资源登记读取器是同一文件契约的独立实现。依赖 OM 的测试属于显式集成检查，不属于 Lab 单元测试。
