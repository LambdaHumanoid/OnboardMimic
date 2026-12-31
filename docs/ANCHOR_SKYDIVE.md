# Anchor 1 · SkyDive

[四路相机接入 / Camera integration](SKYDIVE_CAMERAS.md) · [自定义任务指引 / Customize the task guide](SKYDIVE_GUIDE.md)

默认显示四个相机占位框与示例任务。真机控制台上的 `/sim` 仍连接真机，示例内容不会切换控制后端。

The default layout uses four camera placeholders and a sample guide. On the onboard console, `/sim` still controls hardware. Sample content leaves the control backend unchanged.

## 操作 / Operation

在 OM 选择 Anchor 1，启动控制器后进入 Planner。先站稳，再在 SkyDive 页选择「进入 SkyDive」。查看选项卡不会切换控制权。返回站立后才能切换到 Pose。PICO 左手柄 X 的 Planner 与 Pose 快捷切换在 SkyDive 期间暂停。Lab 可跨模式录制 Anchor 1 数据和一路视频，在匹配的 Anchor 1 配置下可回放本体动作。

Select Anchor 1 in OM and start the controller in Planner. After settling, choose **Enter SkyDive** on the SkyDive tab. Viewing the tab leaves control unchanged. Return to standing before selecting Pose. The PICO X shortcut is inactive during SkyDive. Lab records Anchor 1 across modes with one video stream. Use the matching Anchor 1 configuration to replay body motion.

点按方向键走一步，默认「适中幅度」的标称步长为 8 cm，「较大幅度」为 10 cm。按住「前进」或「后退」350 毫秒后进入交替迈步，每次长按最多走三个步长，继续走需要松开再按。双臂自然下垂时会轻微摆动，伸手操作时摆臂逐渐消失。左右侧移每次点按迈出并收脚。两档的转向参考分别为 12° 和 18°。

Tap a direction for one step. Nominal step length is 8 cm on Medium (default) or 10 cm on Large. Hold Forward or Back for 350 ms to alternate feet for up to three step lengths. Release and press again to continue. Gentle arm swing fades as you reach. Each lateral tap steps out and brings the other foot alongside. The corresponding turn references are 12° and 18°.

松开、移出按钮、页面失焦或持续按住信号过期时，机器人会完成当前摆腿，再收脚。松手后仍会有位移。页面断开后，其他已接受的单次动作可继续到保持位置。先将躯干复位才能移动或转向。「上身复位」保留当前位置、朝向与手指开合。返回站立可中断动作。OM 的急停、保护桥和机载验收继续生效。

On release, pointer exit, loss of page focus or expiry of the hold signal, the robot finishes its current swing and brings the other foot alongside. Allow room for movement after release. Other accepted single actions can finish and hold after a disconnect. Reset the torso before moving or turning. Upper reset preserves position, heading and finger state. Return to standing interrupts the action. OM emergency stop, the protected writer and onboard installation checks remain in effect.

抬臂时，手腕俯仰随手部高度调整，最大约 60°，手动旋腕仍然有效。前伸时，手腕参考范围考虑了躯干前移。低位前伸会额外抬高手腕参考最多 3.5 cm，同时将骨盆与双腕参考一起后移最多 3 cm，给骨盆增加最多 0.06 rad 的后倾补偿。抬高手臂会逐渐减弱对应侧的补偿。

As a hand rises, wrist pitch follows by up to about 60° while manual roll remains available. The wrist reference allows for torso motion during forward reach. A low forward reach adds up to 3.5 cm of wrist lift, shifts the pelvis and both wrists back together by up to 3 cm and adds up to 0.06 rad of backward pelvic pitch. Raising either arm gradually reduces its contribution.

左右手分别用「内旋」向上翻掌、「外旋」向下翻掌。中位向两侧各 5 次，从掌心朝下到朝上共 10 次，所有档位相同。到达端点时对应方向的按钮会停用。翻掌时手指逐步调平，并根据反馈小幅修正腕部位置。每次实际转角随手臂姿态而变。

For either hand, use Roll in to turn the palm up and Roll out to turn it down. All profiles use five clicks from center to either endpoint, or ten from palm down to palm up. At each endpoint the button for that direction becomes unavailable. The fingers gradually level out while wrist feedback corrects position drift. Travel per click varies with arm posture.

侧移时，脚在抬到最高点时继续横向移动。低位前伸时先迈出的脚会更早向外伸。8 cm 和 10 cm 档平滑转移重心，跟脚下落时回收骨盆。双腕参考随骨盆一起移动。

The swing foot keeps moving sideways through the top of its arc. With a low forward reach the leading foot moves out earlier. The 8 and 10 cm profiles smooth weight transfer and recenter the pelvis as the trailing foot descends. Both wrist references follow the pelvis.

点按的水平参考位移最多 10 cm，完整连步的总水平参考位移最多 30 cm。策略根据机器人状态生成实际动作。地面摩擦、执行延迟和指令间隔都会影响实际步长，实际位移可能超过标称步长。

The horizontal reference is capped at 10 cm per tap and 30 cm for a full held sequence. The policy generates motion from robot state. Ground friction, actuation delay and time between commands affect the resulting displacement, which can exceed the nominal stride.

在 3 秒内再次点击同一方向，若上一步的双脚摆动顺序和反馈有效，可对这一步进行小幅修正。改变姿态、档位、方向或中间执行其他动作会取消修正。系统不会自行补走一步。

When you repeat a direction within three seconds, feedback from the preceding step can trim the next step if both swings were detected in order. Changing posture, step size or direction, or performing another action, clears the correction. The controller never adds an extra step on its own.

进入 SkyDive 仍需站稳，躯干相对竖直方向的倾角须小于 0.35 rad（约 20°）。进入后，倾角达到 45° 时停止接受页面动作并请求回站立。OM 在运行日志中记录触发时的倾角、最近动作和策略反馈状态。站立和接口静稳确认沿用原有直立条件。

Entering SkyDive still requires a steady stance with torso tilt below 0.35 rad (about 20°) from vertical. During SkyDive, a tilt of 45° or more blocks further page actions and requests a return to standing. The runtime log records tilt, the last action and policy feedback at fallback. Standing and the API stability check retain the original upright requirement.

## 接口 / API

通过受信任的 OM 控制网络使用控制台会话令牌。SkyDive 客户端使用 `Authorization: Bearer <token>`，浏览器使用 `X-Control-Token`。先在 OM 上进入 SkyDive。每次提交前读取最新状态，仅在 `ready` 时提交。超时后查状态，避免自动重发。

Use the console session token on the trusted OM control network. SkyDive clients use `Authorization: Bearer <token>` and browsers use `X-Control-Token`. Enter SkyDive in OM first. Read fresh state before each action and submit only when `ready`. Query state after a timeout and avoid automatic retries.

| HTTP | 内容 / Payload |
| --- | --- |
| GET /api/actions | 动作列表、版本和就绪状态 / actions, revision and readiness |
| GET /api/state | 同上，含可用的 JPEG 数据 URI / same plus available JPEG data URIs |
| POST /api/action | `{"action":"left_grasp","revision":"<revision>"}` |
| GET /api/camera/head.jpg | 主摄像头 / main RGB |
| GET /api/camera/depth.jpg | 深度预览 / depth preview |
| GET /api/camera/left_wrist.jpg | 左腕彩色画面 / left wrist color view |
| GET /api/camera/left_wrist_depth.jpg | 左腕深度预览 / left wrist depth preview |

浏览器长按使用异步操作。以当前 `revision` 请求 `stride_forward` 或 `stride_backward`，机载端收到首次有效的 `stride_hold` 后才起步。每次按住信号使用上次响应的单次 `hold_revision`，在 200 毫秒内更新。松开时以本次连步的 `revision` 发送 `stride_end`。信号过期或开始收脚后，旧请求不能恢复步行。同步客户端使用原有的 `walk_*` 点按动作。

Browser holds use asynchronous actions. Submit `stride_forward` or `stride_backward` with the current `revision`. Walking starts on the first valid `stride_hold`. Each update uses the previous response's single-use `hold_revision` within 200 ms. Send `stride_end` with the stride's `revision` on release. Expired holds and closing steps cannot resume on an old request. Synchronous clients use the existing `walk_*` tap actions.

当前动作的 `motion` 包含左右手腕目标调整距离 `wrist_adjustment_m`。移动时还会返回行进坐标系中的参考位移 `reference_xy_m` 和双踝运动学估算位移 `estimated_xy_m`，单位为米，正向分别为前、左。估算假设支撑脚不打滑，无法确认时返回 `null`。判断实际到达位置请使用独立定位。

The current action’s `motion` includes left and right wrist target adjustment distances in `wrist_adjustment_m`. For steps, `reference_xy_m` and `estimated_xy_m` give the reference and ankle-based displacement estimate in meters along the forward and left axes. Estimation assumes a stationary support foot and returns `null` when unavailable. Use independent localization to verify arrival.

浏览器提交后轮询状态。Bearer 请求等待参考执行反馈与静稳检查，最多 6 秒。版本随模式会话和动作序号变化。反馈表示策略完成参考序列并尝试提交输出。手部反馈表示 SDK 写入结束。物体抓取结果需独立确认。

Browser submissions return for subsequent polling. Bearer requests wait up to six seconds for reference feedback and a quiet posture. Revisions track session and action index. Policy feedback indicates completion of the reference sequence and attempted output submission. Hand feedback indicates SDK write completion. Verify object grasp separately.

## G1 RGB-D

单台 D435 可使用仓库内的 [RealSense 预览程序](../scripts/d435_preview.cpp)。在机载 Linux 上安装 OpenCV 4 和 librealsense2 开发包后，从仓库根目录编译。程序同时读取 640×480、15 fps 的原生 RGB 和 Z16 深度流，按相机标定将深度投影到彩色视角。深度预览直接按约 0.25–4 m 着色，近暖远冷，黑色表示该位置没有有效深度。预览保留对齐后的空洞，关闭补洞和时空滤波。两路 JPEG 携带同一帧对标识，浏览器配对解码后同时更新。

For a single D435, build the [RealSense preview producer](../scripts/d435_preview.cpp) from the repository root on Linux with OpenCV 4 and librealsense2 development headers. The two native 640×480 streams run at 15 fps. Device calibration projects depth into the color view. The preview maps Z16 depth directly to colors from warm to cool over approximately 0.25–4 m. Black pixels indicate missing depth. Gaps in registered depth remain visible with hole filling, spatial and temporal filtering disabled. The browser matches the JPEG pair identifiers and displays both images together after decoding.

```sh
g++ -O2 -std=c++17 scripts/d435_preview.cpp $(pkg-config --cflags --libs opencv4 realsense2) -o /tmp/d435-preview
export OM_RGBD_DIR="$XDG_RUNTIME_DIR/onboardmimic-rgbd"
install -d -m 700 "$OM_RGBD_DIR"
OPENBLAS_NUM_THREADS=1 /tmp/d435-preview "$OM_RGBD_DIR"
```

给控制台服务设置 `OM_RGBD_DIR`。外部相机程序以原子替换写入 `head.jpg`、`depth.jpg`。每帧最大 2 MiB，有效期 1 秒。缺失或过期返回 503，页面显示占位。深度图由相机端着色。

Set `OM_RGBD_DIR` on the console service. The external camera producer atomically replaces `head.jpg` and `depth.jpg`. Each frame is limited to 2 MiB and expires after one second. Missing or stale frames return 503 and show a placeholder. The producer colorizes depth.

## 左腕 D405 / Left wrist D405

双机使用上面编译的同一程序，在两个独立服务中分别指定 D435 和 D405 的 **RealSense SDK 序列号**。从 SDK 的 `RS2_CAMERA_INFO_SERIAL_NUMBER` 读取，USB 设备路径中的序列号可能不同。给控制台和对应的预览服务设置相同的私有目录，服务退出后自动重启。以下两条启动命令各在一个服务中运行。

For two cameras use the binary built above in two independent services. Bind the D435 and D405 by their **RealSense SDK serial numbers** from `RS2_CAMERA_INFO_SERIAL_NUMBER`. The USB device path may contain a different serial. Share each private directory with the console, configure restart on exit and run each of the following launch commands in its own service.

```sh
export OM_LEFT_WRIST_DIR="$XDG_RUNTIME_DIR/onboardmimic-left-wrist"
install -d -m 700 "$OM_RGBD_DIR" "$OM_LEFT_WRIST_DIR"
bash scripts/rgbd_preview.sh /tmp/d435-preview "$OM_RGBD_DIR" --head "$D435_SDK_SERIAL"
bash scripts/rgbd_preview.sh /tmp/d435-preview "$OM_LEFT_WRIST_DIR" --left-wrist "$D405_SDK_SERIAL"
```

D405 同时读取 640×480、15 fps 彩色和 Z16 深度，按设备标定和镜头畸变将深度投影到左腕彩色视角。`left_wrist_depth.jpg` 使用 7–60 cm 色阶，近暖远冷，超出色阶的有效深度显示端点颜色，黑色表示深度缺失。两台相机各自配对，组内帧号一致才同时更新，任一相机掉线时另一组继续刷新。

The D405 captures 640×480 color and Z16 depth at 15 fps. Registration uses device calibration and lens distortion to project depth into the wrist color view. The color scale of `left_wrist_depth.jpg` covers 7–60 cm from warm to cool. Valid depths outside this range use the endpoint colors. Black indicates missing depth. Each camera updates its two views together on matching pair IDs. If one camera disconnects the other keeps updating.

## 末端接口 / End effectors

[接入自定义末端 / Integrate a custom end effector](SKYDIVE_END_EFFECTORS.md)

## Revo2

在 OM 机载后台的 Python 环境安装设备对应的 `bc_stark_sdk`，让服务用户可以访问串口。将后台环境变量 `OM_REVO2_CONFIG` 指向下列 JSON 文件，替换设备路径与完整序列号。可以只配置一侧。后台与 OpenLambda 共用 `/tmp/openlambda-pico-hands.lock`，需要共用相同的临时目录。

Install the matching `bc_stark_sdk` in the onboard gateway Python environment and grant the service user serial access. Point the gateway variable `OM_REVO2_CONFIG` at a JSON file like this, replacing the device paths and full serial numbers. Either side can be omitted. OM and OpenLambda must share the same temporary directory for the exclusive lock at `/tmp/openlambda-pico-hands.lock`.

```json
{
  "left":  {"port": "/dev/serial/by-id/LEFT",  "serial": "LEFT_SERIAL"},
  "right": {"port": "/dev/serial/by-id/RIGHT", "serial": "RIGHT_SERIAL"}
}
```

左 126、右 127，460800 波特。连接时只读。SkyDive 模式接受 `left_open`、`left_grasp`、`right_open`、`right_grasp`。握合先预握 300 ms，再收拢。通信异常或动作途中失去控制权时停止后续写入，已发指令可能继续完成。排除故障后，在机器人可靠承重、控制已停止时重启后台重连。

Modbus IDs are 126 on the left and 127 on the right at 460800 baud. Connecting only reads hand feedback. The four commands above open or close each hand independently. Closing starts with a 300 ms clamp stage. Communication or control loss interrupts further writes. A command already sent can finish. After resolving a fault, restart the gateway with control stopped and the robot supported.

### PICO 扳机 / PICO triggers

设置 `OM_REVO2_POSE=1` 可在 Anchor 1 的 Pose 模式使用双手扳机，无需打开 X 键快捷切换。
开启 PICO 全身追踪并进入 Pose 后，先松开扳机。每只手独立响应，按到 60% 握合，松到 40% 张开。
手柄数据失效、控制权改变或退出 Pose 后停止下发新指令。恢复后先松开，再按下。
同一串口只允许一个服务控制。切换前请停止其他手部服务。

Set `OM_REVO2_POSE=1` to use both triggers in Anchor 1 Pose independently of the X shortcut.
Enable PICO full-body tracking, enter Pose and release the triggers first. Each trigger closes its
own hand at 60% and opens it at 40%. Stale tracking, loss of authority or leaving Pose
stops new writes. Release before squeezing again after recovery. Stop other hand services
before switching serial ownership.
