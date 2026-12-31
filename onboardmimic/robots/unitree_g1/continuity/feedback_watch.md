# Optional ingress diagnostics / 可选收包诊断

Run on the Jetson as the OM user after both DDS readers start. Supply the internal
Ethernet interface and the robot peer IPv4 address. The transient service ends at
reboot. Stop and relaunch it after reader restarts because DDS ports can change.

在 Jetson 上以 OM 用户运行，先启动两路 DDS 接收器。传入机内网卡和机器人发送端 IPv4 地址。
临时服务重启后失效。接收器重启可能更换端口，此时应停止诊断服务并重新运行。

```bash
g++ -std=c++17 -O2 onboardmimic/robots/unitree_g1/continuity/feedback_watch.cpp -lzmq -o /tmp/feedback_watch
scripts/watch_feedback.sh /tmp/feedback_watch eth0 "$ROBOT_PEER_IPV4"
journalctl -u onboardmimic-feedback-watch -f
# Manual snapshot / 手动快照
sudo systemctl kill -s USR1 onboardmimic-feedback-watch
# End the monitor / 停止诊断
sudo systemctl stop onboardmimic-feedback-watch
```

The kernel filter passes only IPv4 and UDP headers for inbound RTPS from the peer.
CAP_NET_RAW is dropped after binding. Confirm all five counters increase in the
initial summary. UDP lengths are G1 traffic signatures, not decoded topic IDs.
Only first fragments are counted. A positive count does not prove successful
reassembly or DDS delivery.

内核只向诊断进程传入匹配发送端的 RTPS 流量的 IPv4 和 UDP 包头。绑定后立即放弃
CAP_NET_RAW。请确认启动摘要中五路都有计数。UDP 长度是 G1 的流量特征，不能据此确认
具体话题。分片只计首片，收到首片不能证明重组或 DDS 投递成功。

## Evidence / 证据

Up to 32 files in `/var/lib/onboardmimic-feedback-watch/gap-*.jsonl`. The header
gives trigger time and ports. Rows cover about 3 s before and 2 s after the trigger,
sampled every 10 ms. All times are microseconds. Compare monotonic times with OM.
Check drops, invalid timestamps and collector lag before interpreting gaps.

在上述目录轮换保留 32 个文件。首行给出触发时间和端口。其后约每 10 毫秒一行，
覆盖触发前 3 秒与后 2 秒。时间单位为微秒，用单调时钟对照 OM。先检查诊断丢包、
无效时间戳及读取延迟，再判断断流。

- `packets / last_wall_us / max_gap_us` — counts, last kernel realtime timestamp and
  maximum interarrival gap per drain / 每次读取的包数、最近内核实时时钟时间戳和最大包间隔。
- Lanes / 顺序 — primary 2188, primary 156, standby 2188, standby 156, port 7401
  length 2188 / 主路大、小包，备路大、小包，7401 大包。
- `trigger` — bit mask / 位掩码。1/2/4/8/16 indicate a lane gap ≥50 ms after
  100 packets / 对应流收到 100 包后间隔达到 50 毫秒。32 relay health loss / 反馈源失效，
  64 relay silent / 中继静默，128 clock step / 时钟跳变，256 socket drop / 诊断丢包，
  512 manual / 手动。
- `healthy` — primary bit 1, standby bit 2, unknown -1 / 主路 1、备路 2、未知 -1。
  `mux_us` is the last relay report / 最近中继报告时间。
