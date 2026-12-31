# SkyDive 任务指引 / Task guide

## 替换示例 / Replace the example

默认使用[双语示例](../onboardmimic/console/static/skydive-guide.json)。把以下 UTF-8 JSON 保存到控制台账号可读的文件。界面只显示纯文本，打开指引不会发出动作。真机入口的控制按钮仍然生效。

The default is a [bilingual example](../onboardmimic/console/static/skydive-guide.json). Save the UTF-8 JSON below in a file readable by the console. The guide renders plain text. Opening it sends no commands. Controls on the onboard page still operate the robot.

```json
{
  "zh-CN": {
    "goal": "把积木放入盒子。",
    "steps": ["找到积木", "抓取积木", "放入盒子"],
    "tips": ["从两个视角确认位置。"]
  },
  "en": {
    "goal": "Put the block in the box.",
    "steps": ["Locate the block", "Grasp it", "Place it in the box"],
    "tips": ["Check the position from both views."]
  }
}
```

## 字段 / Fields

至少填写一种语言，缺少当前语言时显示另一种。每种语言必填非空字符串 `goal`。可选字段包括有序步骤 `steps`、高亮文字 `important` 和普通提示 `tips`。步骤和提示均为字符串数组。文件最大 64 KiB，内容可通过控制台读取，请勿填写凭据。

Supply at least one language. A missing translation falls back to the other language. Each language requires a nonempty `goal` string. Optional fields are ordered `steps` and `tips` (arrays of strings) and highlighted `important` text. Maximum file size is 64 KiB. Anyone with console access can read the guide. Keep credentials out.

## 配置与验证 / Configuration and verification

用 `systemctl --user edit onboardmimic-console.service` 配置文件路径。首次设置或更换路径后，在控制停止时重启控制台。随后修改同一文件只需刷新网页。删除变量恢复示例。

Set the path with `systemctl --user edit onboardmimic-console.service`. After adding or changing the path, restart the console with control stopped. Later edits at the same path need only a page refresh. Unset the variable to restore the example.

```ini
[Service]
Environment=OM_SKYDIVE_GUIDE=%h/.config/onboardmimic/task.json
```

打开 SkyDive 的「任务指引」查看效果。`GET /api/skydive-config` 返回 `guide` 和 `example`。自定义文件生效时 `example` 为 false。读取或校验失败时 `guide` 为空，页面提示不可用，详见 `journalctl --user -u onboardmimic-console.service`。

Open **Task guide** in SkyDive. Check `guide` and `example` in `GET /api/skydive-config`. A valid custom file sets `example` to false. Read or validation errors return an empty guide and display an unavailable message. Inspect `journalctl --user -u onboardmimic-console.service` for details.
