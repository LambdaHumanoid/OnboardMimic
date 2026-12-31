# LeRobot v2.1 真机录制格式

[English](lerobot-storage_en.md) · 简体中文

SONIC 使用采集根目录，Anchor 1 使用其下的 `anchor1/` 目录。每个数据集独立编号，目录结构相同。

    data/chunk-000/episode_000000.parquet
    videos/chunk-000/observation.images.ego_view/episode_000000.mp4
    meta/info.json
    meta/tasks.jsonl
    meta/episodes.jsonl
    meta/episodes_stats.jsonl

每个数据集内的 `episode_index` 连续递增。task_index 对应任务描述，每个任务可包含多条 episode。任务内显示编号和采集人员保存在 OM 元数据中。episodes.jsonl 的 om 扩展保存采集 ID、模型/配置身份、匹配片段、哈希和统计；官方读取器忽略该扩展。

## Anchor 1 · `anchor1_feedback_v1`

- `observation.state` 为 G1 硬件顺序的 29 个关节角。`action` 为解码器实际使用的 64 维动作 token。
- `source.input_mode` 的 0、1、2 对应 Planner、Pose、SkyDive，可在一条 episode 中变化。
- `observation.sparse` 保存解码器稀疏参考，`observation.raw_proprio` 保存本体历史。真机回放使用实时反馈构建历史。详见[回放页](replay-console.md)。

## SONIC

- observation.state：float32 state32（29 个身体绝对关节角 + gravity3）。
- action：SONIC 实际使用的 float32 motion token64。
- 具名的身体位置、速度、重力、token 字段和有效掩码。
- 实际源索引、实时时钟/单调时钟/接收时间、相机序号、因果匹配相机年龄和 segment_index。
- RGB 视频：中心裁剪至 4:3，640×480，H.264 CRF18。
- 标准帧/episode/任务/全局索引、任务元数据、特征定义和 episode 统计。图像统计使用空间步长 4，数值统计使用全部行。

格式沿用 OpenLambda 的机器人 observation/action 字段和人体采集器的 LeRobot v2.1 组织方式。当前采集接口不提供双手与原始根姿态四元数，因此不生成虚构列，也不声明带手的 44D/76D 数据。关节位置使用实际加载的默认角度和映射；速度保留原生观测保护处理后的语义。

最终数据不长期保存 encoder/decoder 输入、历史窗口、原始策略输出、逐帧受保护输出转储、原始视频传输流、JPEG 或诊断日志。保留回放所需的控制器身份与布局元数据，其中不含录制历史张量。

## 时间

数据集 timestamp 和 MP4 PTS 使用 frame_index/50，与逐 token 顺序回放一致。这是数据集/视频时间轴，不是真实采集时间。实测时钟原样保存在 source.robot_*_ns。相机保持 75 ms 内的因果匹配，必要时重复图像。

源数据缺口与 segment_index 保留可见；OM 拒绝跨片段回放。使用时间窗口训练时，需根据 segment_index 处理含断点的录制；LeRobot 通用读取器不会解释这一自定义字段。

## 持久化与执行

采集将临时数据流写入 episodes/<capture-id>。后台工作进程负责转换，在新采集期间暂停。提交具备明确类型的 Parquet 和 MP4 前，验证源文件完整性、实际执行证据及解码视频帧数。派生元数据先写入，随后原子提交 episodes.jsonl；只有已提交产物的哈希和行数验证通过后才删除原始数据。导出失败保留原件。写锁恢复会还原已提交元数据并删除尚未提交的下一索引文件。视频编码不阻塞下一次采集。

回放使用 sample_profile=lerobot_body_v21 的 reference-plan v2，包含 token、对应采样时刻的身体 state 和源时钟，不构造虚假的历史张量。继续校验模型/配置、连续性、形状、有限值、时长和重力。WBC 历史仍由实时反馈构建。OM 负责时序、独占控制、保护桥及原生看门狗。正常完成与用户停止返回 Planner；执行故障请求保护退出。无需浏览器续租。进度 reference ID 是明确的 Parquet 行定位信息。

旧计划会被拒绝。需要已丢弃推理历史的诊断仿真明确返回不可用错误，接口保留。

部署前安装 capture 依赖（NumPy/PyArrow/PyAV）；录制预检查会拒绝缺少导出依赖的环境。这不要求重新构建原生 SONIC。

## 官方读取器

已使用 LeRobot v0.3.3 / dataset version v2.1 验证：

    ds = LeRobotDataset("om/local", root="/path/to/data", video_backend="pyav")
    frame = ds[0]

OM 离线命令：

    onboardmimic-lab inspect /path/to/data --episode-index 0
    onboardmimic-lab replay-plan /path/to/data --episode-index 0

真机回放需在控制台显式启动；上述命令不发送机器人动作，也不自动转换旧录制。

### 已确认输出序列

新录制在 `source.robot_index` 中保留推理索引，另存 `source.consumption_sequence` 和 `source.consumption_segment`。`quality.superseded_attempts` 统计有证据证明在受保护输出前已被后续尝试替代的中间推理尝试；这些尝试不生成虚构训练行。每个已确认样本的原始时间戳和 token 保持不变。精简回放计划以执行序列作为 `sample.index`，原始源索引保存在 `sample.inference_index`。

只有 OM 提供完整的未提交证据时，源索引跳跃才可保留在同一片段。已执行样本的发布缺失、未知缺口、受保护控制权变化、相机匹配拒绝及超过既有 60 ms 限制的间隔仍会断开连续性。回放继续以 50 Hz 顺序执行录制的已确认 token；原始时间用于分析，不从计数器重建。已经保存的 episode 不会自动重新分类。
