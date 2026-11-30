WBC abnormal-stop protection / WBC 异常停止保护
================================================

This module belongs to the protected motor writer, independently of the SONIC
adapter. Physical execution requires the bridge and runtime to be explicitly
configured with the same private protection endpoint. Connect this endpoint
to enable execution, then follow the preparation and arming sequence below.

保护模块位于电机指令写入端，不依赖 SONIC 专有接口。桥接和运行端须显式配置同一
私有保护端点，并按下述准备、布防流程启用执行。

Activation and ownership / 布防与控制权
--------------------------------------

Preparation binds the owned WBC child PID before its first output. Acceptance of
the first valid output arms protection atomically. It remains armed through
standing, walking and mode changes. Child exit or more than 50 ms without a new
accepted command fences the WBC stream and requests protection. Late packets
cannot revive an expired stream. Exit before the first output gives a warning
without issuing a protective motion.

After takeover, both old and replacement WBC streams are rejected. Completion
or abort does not release this fence. An explicit prepare session is required
before another controller can take ownership. Reset cannot interrupt an active
protective action. Motor publication and cancellation serialize on the writer
lock; a canceled command cannot publish after cancellation acknowledgement.

The endpoint is a local SOCK_SEQPACKET socket in a private service-owned directory.
Peer credentials, direct-child ownership and generation checks reject unrelated
or stale requests. Native state is authoritative for armed, fenced, estopped,
phase and completion; a Python monitoring event alone grants no motor authority.

准备阶段在首条输出前绑定自有 WBC 子进程 PID；接受首条有效输出时原子布防，站立、行进和模式切换期间持续布防。子进程退出或超过 50 ms 没有新接受的命令时，隔离 WBC 输出流并请求保护。晚到包不能恢复已过期输出流；首条输出前退出仅提示，不执行保护动作。

接管后拒绝旧 WBC 和替换 WBC 的输出流；完成或中止均不解除隔离。另一控制器需显式准备新会话后才能接管；reset 不能打断正在执行的保护。电机发布和取消在写入锁上串行化，取消确认后，被取消命令不能再发布。

端点为服务所有者私有目录中的本机 SOCK_SEQPACKET socket。对端凭据、直接子进程归属和 generation 检查拒绝无关或过期请求。armed、fenced、estopped、phase 和 completion 以原生状态为准；Python 监测事件本身不授予电机控制权。

Protective motion / 保护动作
---------------------------

The G1 executor uses measured joints and pelvis IMU. Feedback must be finite and
fresh within 30 ms, subject to the single-joint isolation exception below. It
uses folded poses and an adaptive ankle adjustment based on measured pitch rate.
Standing entry uses a 1.4 s crouch. Moving entry selects a 0.12 s velocity
transition and 0.8 s crouch; a strongly tilted entry selects a compact catch.
Joint targets, rates and predicted effort remain bounded.

Joint speeds above 15 rad/s trigger braking of the affected joints while the
other joints continue folding. Braking uses zero position gain, zero velocity
target and bounded damping. Below 10 rad/s, each joint rejoins through a 120 ms
gain transition. Excessive speed alone does not permanently abandon the fold.

Any one of the 29 body joints may use the single-fault profile for a 0x200 motor
fault or invalid position/velocity feedback. The affected joint is isolated with
zero drive; healthy joints continue the posture. This profile requires standing
entry: healthy measured joint speed at most 2 rad/s, absolute roll at most
0.2 rad and pitch at most 0.25 rad. It does not cover arbitrary fault codes or
multiple failed joints. Isolation remains latched until successful healthy re-arm.

Invalid/stale IMU or unsupported feedback faults, writer deadlines and measured
joint-envelope violations cause damping fallback. Isolated joints remain zero
in damping and emergency stop. The sequence reaches terminal damping at 7 s;
completion marks the end of the timed trajectory. Verify ground contact onsite.

G1 执行器使用实测关节和骨盆 IMU；反馈须为有限值且在 30 ms 内新鲜，下述单关节隔离例外除外。动作采用收身姿态，并根据实测俯仰角速度调整踝部。站立进入使用 1.4 秒下蹲；运动中进入使用 0.12 秒速度过渡和 0.8 秒下蹲；明显倾斜时选择紧凑承接动作。关节目标、变化速率及预测力矩均受限。

关节速度超过 15 rad/s 时，对超速关节减速，其余关节继续收身。减速使用零位置增益、零速度目标和有界阻尼。速度降至 10 rad/s 以下后，各关节通过 120 ms 增益过渡重新加入动作；仅因超速不会永久放弃收身。

29 个身体关节中的任意一个发生 0x200 电机故障，或位置/速度反馈无效时，可使用单故障模式。故障关节零驱动隔离，健康关节继续执行姿态。该模式要求站立进入：健康关节实测速度不超过 2 rad/s，绝对 roll 不超过 0.2 rad，pitch 不超过 0.25 rad；不适用于任意故障码或多个故障关节。隔离锁存到健康状态下成功重新布防。

IMU 无效/过期、不支持的反馈故障、写入超时或实测关节越界会转为阻尼。已隔离关节在阻尼和急停中仍保持零驱动。动作在 7 秒时进入终态阻尼；完成表示定时轨迹结束，接地情况由现场验证。

Stops and replay / 停止与回放
----------------------------

- Stopping Planner movement clears walking requests while WBC and protection stay active.
- Normal replay completion and Stop replay transition back to Planner, retaining WBC control.
- Unexpected WBC exit, replay execution faults or output timeout request protected exit.
- Emergency stop explicitly cancels protection before terminating the owned WBC;
  the runtime must receive writer cancellation acknowledgement before claiming stop.

- 停止 Planner 运动仅清除行走请求，WBC 和保护继续运行。
- 正常回放结束和停止回放平滑返回 Planner，保留 WBC 控制。
- WBC 意外退出、回放执行故障或输出超时请求保护退出。
- 急停先显式取消保护，再终止自有 WBC；运行端收到写入器取消确认后才能确认停止。

Voice / 语音
------------

An abnormal takeover request signals one audio batch per generation:
``控制停止，后滚保护。Controller off. Protection active.`` played twice.
The embedded clip is the selected Yunxi male voice. Audio runs on a separate
thread and never waits in the motor writer. Arming, preparation and normal
Planner/replay stopping do not trigger this warning. Audio failure does not
block protection; an API acknowledgement is not confirmation that sound was heard.

每个 generation 的异常接管请求只触发一批音频，连续播放两遍：
``控制停止，后滚保护。Controller off. Protection active.``
内置音频为选定的 Yunxi 男声。音频由独立线程处理，电机写入端不等待播放。布防、准备姿态和正常 Planner/回放停止不播放提示。音频失败不阻塞保护；API 确认不表示现场已听到声音。

Configuration and limits / 配置与边界
-------------------------------------

Configure ``--experimental-protection-socket /PRIVATE_DIR/control.sock`` on both
bridge and runtime. ``run_bridge.sh`` also accepts
``ONBOARDMIMIC_EXPERIMENTAL_PROTECTION_SOCKET``. The directory must already exist,
belong to the service UID and deny access to other users. Voice requires the
bridge's ``--protection-voice`` option. These settings belong to the deployment;
opening the console does not enable or arm them.

Another WBC must explicitly use the same sole writer, command freshness/session
validation and owned-child lifecycle. Route all of its motor commands through
that writer. The posture and joint order are specific to this G1. Active protection
requires power and a functioning host and bridge. A different robot needs its own motion adaptation and validation. Record predicted torque limits,
simulation contact forces and measured physical impacts as separate results.
See ``VALIDATION.md`` for deployment identity and target/onsite validation, and
``INCREMENTAL_DEPLOYMENT_en.md`` for deployment updates.

桥接和运行端都配置 ``--experimental-protection-socket /PRIVATE_DIR/control.sock``；``run_bridge.sh`` 也接受 ``ONBOARDMIMIC_EXPERIMENTAL_PROTECTION_SOCKET``。目录必须预先存在、属于服务 UID 且禁止其他用户访问。语音需要桥接的 ``--protection-voice`` 选项。这些属于部署配置，打开控制台不会启用或布防。

另一 WBC 必须显式接入相同唯一写入端、命令新鲜度/会话验证和自有子进程生命周期，全部电机命令均经过该写入端。姿态与关节顺序专属于此 G1；更换本体需要独立动作适配与验证。主动保护要求持续供电且主机、桥接正常工作。预测力矩限制、仿真接触力和实测物理冲击分别记录。

部署身份、目标机验证和现场观察范围见 ``VALIDATION.md``；更新流程见 ``INCREMENTAL_DEPLOYMENT.md``。
