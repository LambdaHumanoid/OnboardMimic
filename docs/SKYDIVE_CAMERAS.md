# SkyDive 相机接入 / Camera integration

## 四个画面 / Four views

默认四格显示占位，不请求视频。分别配置两台相机，未配置的组继续占位。已配置但没有新帧时显示等待。占位只影响显示，真机控制台的 `/sim` 仍会控制机器人。

The four slots default to placeholders without video requests. Configure each pair independently. Configured slots wait for fresh frames. The onboard console at `/sim` still controls hardware.

| 位置 / Slot | Console 环境变量 / Environment | 文件 / File | GET |
| --- | --- | --- | --- |
| 左上 · 主 RGB / Main | OM_RGBD_DIR | head.jpg | /api/camera/head.jpg |
| 右上 · 主深度 / Main depth | OM_RGBD_DIR | depth.jpg | /api/camera/depth.jpg |
| 左下 · 左腕 RGB / Wrist | OM_LEFT_WRIST_DIR | left_wrist.jpg | /api/camera/left_wrist.jpg |
| 右下 · 左腕深度 / Wrist depth | OM_LEFT_WRIST_DIR | left_wrist_depth.jpg | /api/camera/left_wrist_depth.jpg |

## 接入 / Setup

用 `systemctl --user edit onboardmimic-console.service` 设置目录。先让独立采集程序创建私有目录并持续写帧，确保控制台账号可读。仅接一台时省略另一行。控制停止后重启控制台并刷新页面。移除对应变量可恢复占位。RealSense 示例见[操作手册](ANCHOR_SKYDIVE.md)。

Set the directories with `systemctl --user edit onboardmimic-console.service`. An independent producer creates private directories and writes frames readable by the console user. Omit unused pairs. With control stopped, restart the console and refresh. Unset the corresponding variable to restore placeholders. See the [RealSense example](ANCHOR_SKYDIVE.md).

```ini
[Service]
Environment=OM_RGBD_DIR=%t/skydive-head
Environment=OM_LEFT_WRIST_DIR=%t/skydive-wrist
```

## 帧协议 / Frame contract

用普通 JPEG 文件，单帧最多 2 MiB，修改时间距现在小于 1 秒。深度图由生产者对齐、着色。推荐 4:3。先写同目录临时文件再原子替换。以下函数供单写入者使用，同一组的两张图传相同帧号。已有 OMP1 头的 JPEG 无需重复插入。

Use regular JPEG files up to 2 MiB, updated less than one second ago. Register and colorize depth upstream. Prefer 4:3. Atomically replace each file from the same directory. This single-writer example takes the same frame ID for both views of a pair. Skip insertion for JPEGs already tagged with OMP1.

```python
from pathlib import Path

def publish(directory, name, jpeg, frame_id):
    path = Path(directory) / name
    tag = b"\xff\xfe\x00\x0eOMP1" + frame_id.to_bytes(8, "big")
    temp = path.with_suffix(".tmp")
    temp.write_bytes(jpeg[:2] + tag + jpeg[2:])
    temp.replace(path)
```

## 检查 / Verification

查看 `GET /api/skydive-config` 的 `cameras`，返回已配置的文件名去掉扩展名。浏览器自动用 `X-Control-Token` 请求 JPEG。403 表示鉴权失败，503 表示文件缺失、无效或过期。带 OMP1 的一对画面仅在帧号相同时更新。两张均无标记时独立显示。断流后旧画面约一秒后隐藏。

Check `cameras` in `GET /api/skydive-config` for configured filename stems. The browser supplies `X-Control-Token` automatically. HTTP 403 indicates authorization failure and 503 indicates missing, invalid or stale files. Tagged pairs require matching IDs. Two untagged images display independently. Old frames disappear about one second after updates stop.
