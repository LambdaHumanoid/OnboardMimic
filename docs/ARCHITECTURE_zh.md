# OnboardMimic 架构

[English](ARCHITECTURE.md) · 简体中文

OnboardMimic 在 **宇树 G1** 上支持 **SONIC 和 Anchor 1**。两个控制器共用控制权管理、状态反馈和保护桥。每次由一个 WBC 控制本体，停止控制后可在控制台切换。

## 模块分工

| 模块 | 职责 | 不应包含 |
| --- | --- | --- |
| `core/` | 生命周期、指令租约、会话/ticket 和时效验证、模式切换、进程监控、适配器契约 | DDS 消息、关节顺序、模型加载、人体重定向 |
| `console/` | 电脑/手机界面、需认证的本机接口代理、按能力展示控制项 | 控制器私有协议和直接电机输出 |
| `inputs/pico/` | PICO SDK 容器、人体追踪接收、设备配置、只读骨架预览 | SONIC 姿态编码、机器人准入和控制权 |
| `robots/unitree_g1/` | 29 关节反馈和阈值、ROS/DDS、宇树模式连接、原生桥接、单发送源准入 | SONIC 模型转换与 Planner 消息格式 |
| `backends/sonic/` | 启动配置、SONIC 协议、进度解码、PICO→SONIC 映射、模型清单、构建与安装打包 | 控制台布局、其他本体的硬件假设 |
| `backends/anchor1/` | MotionBricks Planner、PICO Pose、SkyDive、动作 token 回放 | 直接发布电机指令 |

SONIC 原生程序包含 G1 专属策略代码。适配新机器人需要对应的模型、原生实现和硬件适配器。

## 选择组合

`core/registry.py` 使用延迟加载的工厂注册本体、后端和输入设备。
`select(robot, backend)` 在启动服务和通信前，检查支持关系、关节数、非 NaN/Inf 的参考关节角和能力声明。
适配器构造函数不得连接硬件或发送指令。

```python
from onboardmimic.core.registry import select
robot, backend = select('unitree_g1', 'sonic')
```

安装的 API 和控制台服务记录同一组 `--robot` / `--backend`，新安装统一使用 `onboardmimic*` 服务名。
控制台发现后台的本体/后端不匹配会拒绝启动；急停仍可以尝试发送。

安装向导提供 `--wbc sonic`、`--wbc anchor1` 和 `--wbc both`。安装两款控制器后，可在停控状态下通过控制台切换。开机时 API 和页面处于空闲状态，连接、准备姿态和启动控制器分别执行。详见[安装与自检](../onboardmimic/backends/anchor1/README.md)。

## Lab 与执行控制权

`lab/` 与 OM 同仓库、统一根 VERSION，安装和服务保持独立。Lab 网页与 Collector
通过 HTTP/遥测协议交互，不导入 OM 内部模块；OM 负责 iframe 嵌入、语言同步、页面
就绪确认及失联占位重试。

Lab 记录实际 token/state 与视频，生成 LeRobot v2.1 数据和 reference-plan v2；
OM 负责机载回放时序、实时反馈/历史、独占控制和受保护输出。录制、数据处理和回放
不依赖浏览器续租；Planner 行走与 Pose 输入仍有各自的新鲜度要求。
正常回放结束或用户停止返回 Planner，执行故障走保护退出。新增 WBC 必须明确接入
受保护写入器与自有进程生命周期。见 [Lab](../lab/README.md)、
[回放协议](SONIC_REFERENCE_REPLAY.md)和[保护模块](WBC_PROTECTION.rst)。

## 控制台本体 / WBC 选择接口

电脑和手机的顶栏共用从注册表读取的紧凑本体 / WBC 选择框。`GET /api/platform` 返回 `schema_version: 1`、
`robots`、`backends`、经过校验的兼容 `pairs`、控制台的 `selected: {robot_id, backend_id}`
以及 `switching`。注册信息表示适配能力，不代表模型已经就绪或硬件已连接。
实际运行的组合与状态仍以 `GET /api/controller` 为准。

运行端通过 `backend_switch` 声明停止状态下的 WBC 切换能力。
`select_backend` 复用控制接口的鉴权与 ticket。运行端在生命周期锁内保留切换请求，
拦截新的启动，检查控制停止且保护桥急停得到新鲜确认，再在控制锁外校验目标资源。
旧传输、追踪工作进程与回放资源关闭后，替换 Python 进程；新运行端以停止状态启动，
独立初始化增益、历史与模式。新运行端就绪后才将选择保存到
`~/.config/onboardmimic/backend-selection.json`，服务重启后保留选择。
预检查期间仍可急停；切换本身不准备姿态、不启动 WBC。本体仍固定为已安装本体。

控制台展示全部已注册 WBC，SONIC 版本作为独立选项。
Lab 能力元数据列出支持的 WBC 版本；不支持的控制器在 Lab 嵌入窗口位置显示支持说明。

## 新增本体

在 `robots/<id>/adapter.py` 实现 `RobotAdapter`：

- `id`、`label`、`joint_count`、`state_topics`：本体标识和反馈契约。
- `telemetry(latest, target, now)`：返回 `q`、`dq`、`fresh`、`valid`、`faults`、
  `upright`、`max_speed_rad_s` 等规范化状态。使用单调时钟，关节顺序必须与后端参考角一致。
- `safe(telemetry)`：本体特定的准入和运行阈值。缺失、损坏、过期反馈不能通过。
- `guard(owned_pid)`：检查当前控制权和通信状态；不得为了抢占而停止其他控制者。
- `ingest`、`feedback_ready`、`feedback_status`：可选反馈健康状态；G1 用于主备反馈与接管准入检查。
- `connection()`：控制台显式连接、状态查询和取消连接流程。
- `service_units(root, config)`、`environment_template(root)`：本体服务与配置模板。
  硬件服务不能因此获得开机自动输出电机指令的行为。

用 `register_robot` 注册，并补齐兼容的后端方案、离线协议测试和真机验收。
控制权需要跨安装目录互斥：G1 沿用 `/tmp/sonic-motor-control.lock`，不要改名或删除来抢占。

启动前严格检查准入：发现其他控制器或检查不完整时拒绝准备姿态。控制器运行后，
`core/admission.py` 将这类检查失败作为诊断告警，保留当前控制者。持续异常每 5 秒
最多记录一次 `running_admission_warning`，恢复后记录 `running_admission_recovered`，
日志位于 `var/logs/runtime-events.log`。进程诊断只记录限量的 PID、程序名和错误信息，
不记录完整命令参数。桥接共享锁继续拒绝后来者，通信看门狗、实测反馈限制和急停
继续有效。外部 DDS 访问由部署网络配置。

## 新增 S0 后端

在 `backends/<id>/adapter.py` 实现 `S0Backend`：

- `compatible_robots`、`capabilities`、`supported_inputs`：显式支持矩阵。
- `baseline(robot)`：本体硬件顺序下的参考关节角，必须有限且维数一致。
- `launch_spec(robot)`：返回 `LaunchSpec(argv, cwd, env)`，仅在明确准备请求通过检查后调用。
  使用参数列表，不拼接 shell 命令。
- `progress(log)`：将控制器反馈转成 `BackendProgress`；不能仅凭时间经过推断准备或接管成功。
- `decode_status(topic, value)`：返回规范化的 `{mode, playing}`；无关消息返回 `None`。
- `transport(gateway, robot)`：后端协议收发，提供 `thread`、`stop`、`ready`、`last_tick`、
  `error`、`stage`、`shutdown_reason`。反馈经 `gateway.ingest`，生命周期更新后才发送获准指令。不得从模型就绪推断运动已获许可。
- `prepare_seconds`、`handoff_seconds`、准备/接管超时和 `max_speed`：后端约束及界面显示信息。
- `pose_reader(input_id, path)`：可选映射线程，提供 `thread`、`stop`、`snapshot()`；
  快照包括 `ready`、`reason` 和后端数据包。
- `installer(robot)`：可选组合安装流程；不支持的组合必须在修改安装前拒绝。

当前公共生命周期要求后端提供 `planner` 待命/速度模式，`pose` 可选。Pose 断流后返回 Planner 并等待确认。
没有这种回退能力的控制器需要扩展生命周期，不能虚报能力。SONIC 编码器索引和 ZMQ 格式留在后端内部。

Planner 接口表达方向、目标速度和朝向。核心负责序列号、550 ms 租约和朝向积分，后端负责转成自己的消息。
SONIC 传输适配器保留原协议数值约定。

## 新增追踪输入

实现 `TrackingInput`，通过 `register_input` 注册。`status()`、`skeleton()` 仅用于只读诊断。
每个支持该输入的后端还需提供明确的映射；接收到人体骨架不代表可以接管机器人。
PICO SDK 坐标保留在 `inputs/pico/`，SMPL/手腕转换和 SONIC Pose 编码位于 `backends/sonic/pico/`。

## 路径与兼容

- `backends/sonic/resources.json`：模型、SDK 固定版本和校验值。
- `backends/sonic/native_source_manifest.json`：原生源码校验值。
- `backends/sonic/deploy/`：原生 CMake、源码、策略配置和参考动作。
- `backends/sonic/deploy/onboard/`：模型转换、TensorRT 验证和缓存工具。
- `var/`：运行日志、私有 DDS 配置和连接状态，忽略提交。
- `inputs/pico/runs/`、`devices.json`：采集和设备配置，忽略提交。
- 根目录 `scripts/`、`install_scripts/`：保留的命令入口；具体实现位于对应模块。

在仓库根目录通过 `python -m onboardmimic.core.runtime --help`、
`python -m onboardmimic.console.server --help` 查看入口。包内文件使用模块方式执行，避免依赖工作目录导入。
通用 HTTP 路由为 `/api/controller`、`/api/control`。
配置目录统一为 `~/.config/onboardmimic`；控制权锁继续与已有桥接互斥，协议字节和第三方版权标识保持原值。

升级器识别基线生成的服务，将标准 LAN/PICO 覆盖配置重新生成为新路径，保留 token，并复制已有的 PICO 设备配置。
自定义覆盖配置保留并要求核对，不会自动停止运行中的服务。目标机验证完成前保留旧安装目录，恢复步骤见[升级指南](UPGRADE_zh.md)。

## 验证

按源码指南安装测试依赖后运行 `PYTHON=python3 bash scripts/test.sh --all`。
`tests/test_adapters.py` 覆盖双关节本体、不同 S0 反馈协议、组合不匹配、能力拒绝和各后端速度限制。
现有 G1 生命周期/反馈、PICO 映射、HTTP 权限、控制台、安装升级和打包检查继续保留。

不连接 ROS 或电机的原生检查：

```bash
cmake -S onboardmimic/robots/unitree_g1/native_bridge -B /tmp/onboardmimic-bridge-test -DBUILD_ROS_BRIDGE=OFF
cmake --build /tmp/onboardmimic-bridge-test
ctest --test-dir /tmp/onboardmimic-bridge-test --output-on-failure
python3 onboardmimic/robots/unitree_g1/native_bridge/differential_test.py \
  --reference onboardmimic/robots/unitree_g1/bridge/lowcmd_transport.py \
  --binary /tmp/onboardmimic-bridge-test/core_test
```

离线测试之后，按[验证流程](VALIDATION.md)完成目标机安装、推理、开机和动作验收。

## 多 WBC 接入边界

`WBCBackend` 是控制器接入接口；`S0Backend` 保留为同一类型的兼容名称。
构造 Adapter 只读取元数据，不连接硬件、不启动进程。OM 运行层持有控制权、
进程生命周期、反馈安全检查、保护接管和停机证据，Adapter 不能通过声明能力跳过这些检查。

- 回放：Adapter 声明 `supports_reference_replay`，实现环境校验、子进程回放配置和执行器工厂。
  OM 仍要求配置保护通道，并在切换版本时检查进程已停止、回放空闲。
- 录制：`recording_status(gateway, context)` 返回实际执行证据对应的就绪状态。
  默认不支持录制；公共运行层再次检查控制状态、反馈有效性、新鲜度和快照一致性。
  SONIC 的原生消费接收器及其协议留在 SONIC Adapter 内。
- 版本：公共状态使用 `wbc_version`，操作使用 `select_wbc_version`，参数仍为 `model`。
  `sonic_model` 与 `select_sonic_model` 保留给已有 SONIC 客户端；后者不能操作其他 WBC。
- 测试：`tests/runtime/test_wbc_boundary.py` 使用纯软件双关节本体与替代 WBC，
  验证默认拒绝、版本互斥、反馈失效和公共录制门槛，不执行真机动作。

输入模式由各 WBC 的 `modes` 与 `initial_mode` 明确声明，不要求同时存在 Planner 和 Pose，
也不要求存在 Planner。同名模式不代表相同的指令格式或执行逻辑。
`InputMode` 定义切换超时、回退目标、进入前是否需站稳，以及停止时保持、回退或结束控制。
模式集合、默认模式和回退链会在接入时校验；不存在的回退目标及循环回退会被拒绝。

SONIC 的姿态输入检查、Pose 过渡确认、Planner 指令生成均位于 SONIC Adapter 中。
公共层负责新鲜反馈确认、切换期间的指令互斥及超时处理；无回退模式时调用现有保护退出路径。
初次启动也调用模式输入检查，因此 Pose-only 控制器不能跳过输入就绪检查。
`select_input_mode` 接收 WBC 自己的模式 ID。回放停止由 `replay_return` 交给适配器，
SONIC 保持原有末帧过渡回 Planner 的实现。

控制台现有 Planner/Pose 展示字段保留兼容，通用状态新增 `input_modes`、`initial_mode`
及 `mode_command_allowed`。其他模式的专用操控界面与参考输入协议随具体 WBC 接入实现。
新的参考输入应由其 Adapter 定义，不能默认采用 SONIC 的 64 维 motion token。

### 只有 Pose 模型时的站立待命

`StandingPoseBackend` 提供“站立待命 → Pose → 站立待命”的接入模板。
初始模式使用 `planner` 兼容原有控制台入口，但 `role=standing`、标签为“站立”，
且不声明 Planner 模型能力，不接受行走和转向指令。
启动不依赖人体追踪；必须确认新鲜的站立执行反馈、直立状态、低关节速度及本体定义的站姿误差。
确认后仍需站稳，才允许手动进入 Pose。停止遥操或输入失联请求回到站立；恢复输入不自动重入 Pose。
站立接管超时或失效走公共保护退出。

具体 WBC 实现 `standing_reference`、`pose_input_ready` 和经验证的站姿关节误差阈值，
并在自身 transport 中完成站立启动与模式过渡。站立与 Pose 使用同一个受保护输出通道；
模板本身不写电机，也不假设某个关节位置就是所有本体的直立姿态。
当前通过双关节软件适配器验证该流程，真实站立实现随新 WBC 接入。
