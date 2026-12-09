# 数采配置与生命周期

[English](collection_en.md) · 简体中文

## 手柄与裸手模式

在 OM 的 **PICO Pose** 页选择 **手柄模式 / 裸手模式**。手柄模式下，X 切换 Pose / Planner 无需创建任务或录制。裸手模式关闭手柄快捷键，全身追踪保持不变。

手柄模式下，A 默认使用 Lab 当前选择或填写的任务与采集人员，修改后自动同步到后台，无需额外绑定。新任务在首次开始采集时创建。X 不依赖任务、相机或录制就绪状态。

- 右手柄 **A**：开始数采；再次按下结束，并由 Collector 自动校验、保存和排队处理。保留现有 LeRobot v2.1 的 state32/action64 与视频，不设固定录制时长上限。
- 左手柄 **X**：通过 OM 鉴权接口请求 Pose / Planner 切换，复用控制权、站稳、追踪新鲜度与保护检查。先在 OM 启动 SONIC；X 不执行准备姿态或启动控制器。
- 使用现有 Tracker 全身追踪路径。扳机不控制灵巧手，也不新增手部录制字段。
- 开启、断流重连或时间戳回退后，先松开 A/X，再按下。长按与重复数据包不会重复执行；左右手柄分别检查新鲜度。
- 按键由独立 Collector 处理，关掉网页仍有效。Collector 重启后开关默认关闭；不自动恢复录制。录制失败保留记录和证据，页面继续提供保存/丢弃操作。

安装向导在 `collection.json` 写入 `pico_status_file`，指向本机 PICO 接收器的 `runs/live/status.json`。独立安装可显式配置该路径，不依赖 OM Python 包。旧配置不包含此项时，页面显示“未配置手柄接收”。

部署需同步更新接收器代码并使用 `prepare_container.sh` 构建 `onboardmimic-pico-receiver:controllers-20261208` 镜像，获得独立的左右手柄时间戳 getter；仅替换 Python 接收文件不够。旧 SDK 继续支持身体追踪，但手柄输入保持不可用，不用头部时钟伪造新鲜度。服务切换沿用 OM 的停止与急停确认检查。

## 配置与录制

OML 独立安装、运行；不导入 OM Python 包，不扫描 OM 安装目录。
真机通过 `sonic-native-v2` 接收 OM 发布的实际消费遥测和 controller_spec。
`reference-v1` 保留用于软件 WBC 协议联调；缺失或未知的 capture_adapter 明确报错。

```bash
onboardmimic-lab configure-sonic --spec /path/controller-spec.json --output /path/collection.json --data-root /path/data
onboardmimic-lab validate-collection --config /path/collection.json
onboardmimic-lab-collector --config /path/collection.json
```

配置示例见 `lab/configs/collection.example.json`。配置中的 `controller_spec_file`
允许等待 OM 导出真实 spec；也可使用 configure-sonic 生成的内联 spec。通过私有
`token_file` 访问本机网关，凭据不进入浏览器。旧 configure、prepare、runtime-root
探测及 sonic 调试流采集入口已移除。

录制只订阅遥测、视频和只读状态。开始和持续录制都校验合同、session、实际消费及
新鲜度；支持 Planner/Pose 切换。没有固定采集时长上限。停止后由用户保存或丢弃。
保存先确认原始数据安全落盘，再后台导出 [LeRobot v2.1](lerobot-storage.md)。
数据处理失败保留原始数据并可重试；成功后清理临时数据。

实时录制接管独占的 JSON 解析结果，避免每帧深拷贝完整状态、历史与 encoder 输入。
完整前一帧仍保留用于连续性检查和异步断点归档，交接后不得修改样本；其他调用方
默认保留复制隔离。`controller.jsonl` 保存完整样本，`controller_received` 保留
接收诊断；`controller_write_returned` 保存写入返回时间及 `sample_ref`（文件、
session、index），不再重复写一份完整诊断树。该事件仍只表示缓冲写入返回，不代表 fsync。

相机入口只解析一次 MPEG-TS PTS，并将 `(payload, monotonic_ns, realtime_ns, pts)`
一起交给录制端；时间戳仍是原始 UDP 接收时刻。开始录制时同步重置解析器和队列，
不沿用上一段或空闲期间的残留包。没有共享相机入口的独立 UDP 路径自行解析一次。

SONIC 视频导出只解码原始视频一次，按真实解码 PTS 匹配相机接收时刻，
选择不晚于机器人采样时刻且不超过 75 ms 的图像。缺失、重复或倒退的时间戳
仍按协议拒绝或分段，不生成替代源时间戳。输出保持 50Hz、640×480、H.264，
重复图像复用转换结果和统计；输出完整性与视频帧数校验保留。

录制状态中的 `lab.recording_validation` 保留 OM 返回前最后复核的条件和现场数值，
通过 `runtime.jsonl` 与断点证据的 runtime context 保存。包括快照年龄、控制状态及
进程变化、各反馈流年龄、关节故障和速度。原生执行反馈已有错误时保留其原因，
另列最终复核失败条件，避免用无原因的 `record_ready=false` 掩盖来源。
状态快照和最终复核均先应用接收队列里已到达的反馈，再按原始接收时间检查新鲜度；
不等待新包，不发送控制指令，也不把应用时间改写为接收时间。因反馈不可用而失败的
状态快照不复用，下一次查询重新检查。`captured_feedback_pipeline` 和
`feedback_pipeline` 保存两次检查时各主题的接收、解码、入队、排队、应用时间及
待应用主题；这些元数据经原有数采日志和故障证据路径保存。50 ms 反馈门槛、反馈源
切换稳定期、故障和超速检查不变。

只有 `recording_status_snapshot_expired` 是唯一复核失败条件、原生执行检查通过且
合同/session 不变时，录制端允许一次立即重查；新查询需在 100 ms 内返回且全部
检查通过，否则停止。重查不刷新源时间戳、不跳过帧校验，不延长后续重查预算。
控制状态/进程变化、反馈失效、关节故障或超速不走这条重查路径。

## 当前限制与故障处理

| 环节 | 当前条件 | 结果 |
| --- | --- | --- |
| 数据源启动 | 15 秒内两个源未同时就绪 | 正式录制前失败 |
| 数据源新鲜度 | 相机或控制器实际执行流超过 0.5 秒未更新 | 以数据源失联错误停止采集 |
| 运行端就绪 | session/contract 变化、控制非活动或就绪丢失；短暂就绪过期最多重查 0.1 秒 | 按对应原因停止采集 |
| 磁盘预留 | 每 0.5 秒检查，剩余空间不足 512 MiB | 停止采集以保留已有数据 |
| 后台导出 | 有效处理 1200 秒（20 分钟），不计暂停时间 | 导出失败，保留原始数据供重试 |
| 原生真机回放 | 输入至少 2 帧；未配置总时长、帧数或计划请求体大小上限 | 不合格计划在执行前拒绝 |
| 原生回放监测 | OM 到原生的 0.5 秒心跳/看门狗（无浏览器租期），进入/返回限时 6 秒，持续检查调度和实际输出新鲜度 | 受控停止回放，保留现有保护 |
| 数据分段 | 未获证据解释的帧号缺口、超过 60 ms 的源时间间隔或相机匹配拒绝 | 产生片段边界，不是录制时长限制 |

回放回调间隔超过 50 ms、单步迟到超过 30 ms、1 秒内累计顺延超过 50 ms，或整段累计顺延超过 100 ms 时停止。这些是执行保护，不是采集时长限制。任务名称和采集人员各支持 100 字符，任务描述支持 500 字符。
