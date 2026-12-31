# Collection configuration and lifecycle

English · [简体中文](collection.md)

## Controller and bare-hand modes

Anchor 1 enables both shortcuts by default. OM handles left X independently of recording. Right A starts or stops recording the current Lab task.

For SONIC, select **Controller mode / Bare-hand mode** in OM's **Pose** panel. X switches Pose / Planner without creating a task or recording. Bare-hand mode disables controller shortcuts; full-body tracking is unchanged.

In controller mode, A uses the task and collector currently selected or entered in Lab. Changes synchronize to the background service automatically; no separate binding is required. A new task is created when recording first starts. X does not depend on a task, camera or recording readiness.

- Right **A** starts recording; press again to finish. The Collector validates, saves and queues processing automatically. Lab saves [LeRobot v2.1 data and video](lerobot-storage_en.md) for the selected WBC.
- Left **X** requests Pose / Planner through OM's authenticated API, preserving ownership, standing, fresh-tracking and protection checks. Start the selected WBC in OM first. X does not prepare or start a controller.
- Body motion uses the existing tracker path. Lab records body motion. Configure end effectors separately.
- Release A/X after enabling, reconnecting or a timestamp regression before pressing. Held buttons and repeated packets do not repeat actions; each controller has independent freshness checks.
- The independent Collector handles buttons even when the web page is closed. Its switch defaults off after a Collector restart; recordings do not resume automatically. Failed recordings and evidence remain available for review through the existing save/discard controls.

The installer adds `pico_status_file` to `collection.json`, pointing at the local PICO receiver's `runs/live/status.json`. Independent installations can configure this path explicitly without importing OM. Older configurations show “Controller receiver not configured” until this setting is added.

Deploy the receiver code together with the `onboardmimic-pico-receiver:controllers-20261208` image built by `prepare_container.sh` to provide independent left/right controller timestamp getters. Replacing receiver Python alone is insufficient. Older SDKs retain body tracking but expose no controller inputs; head timestamps are never substituted. Service changes retain OM's stopped-control and confirmed-estop deployment checks.

Web and controller recording share the same audio cues: **“Start”** once data sources are ready and capture begins, and **“Stop”** when capture stops or aborts. Cancelling while waiting for sources does not announce a start. The Collector sends notifications asynchronously through the authenticated OM HTTP interface; audio failure does not affect capture, and protection announcements take priority.

## Configuration and recording


Lab installs and runs independently. It neither imports the OM Python package nor scans OM installation directories. Physical recording uses `sonic-native-v2` to receive actual-consumption telemetry and controller_spec published by OM. `reference-v1` remains for software WBC contract integration. Missing or unknown capture_adapter values produce explicit errors.

```bash
onboardmimic-lab configure-sonic --spec /path/controller-spec.json --output /path/collection.json --data-root /path/data
onboardmimic-lab validate-collection --config /path/collection.json
onboardmimic-lab-collector --config /path/collection.json
```

See `lab/configs/collection.example.json`. `controller_spec_file` allows waiting for OM to export the real spec; an inline spec produced by configure-sonic is also supported. Private `token_file` credentials access the local gateway and never enter the browser. Legacy configure, prepare, runtime-root discovery and sonic debug-stream capture entry points have been removed.

Recording subscribes only to telemetry, video and read-only status. Both initial and ongoing recording check contract, session, actual consumption and freshness, and support Planner/Pose transitions. There is no fixed recording-duration limit. After stopping, the user saves or discards the recording. Saving first confirms durable raw data, then exports [LeRobot v2.1](lerobot-storage_en.md) in the background. Processing failure retains raw data for retry; success cleans temporary data.

Live recording takes ownership of exclusively held JSON parse results to avoid deep-copying full state, history and encoder inputs every frame. The full previous frame remains available for continuity checking and asynchronous breakpoint archiving; samples must not be mutated after handoff. Other callers retain copy isolation by default. `controller.jsonl` stores full samples and `controller_received` retains receive diagnostics. `controller_write_returned` stores the write-return time and `sample_ref` (file, session, index) rather than duplicating the full diagnostic tree. This event means a buffered write returned, not that fsync completed.

Camera ingress parses MPEG-TS PTS once and passes `(payload, monotonic_ns, realtime_ns, pts)` to the recorder. Timestamps remain the original UDP receipt times. Recording start resets the parser and queue together, removing packets left from earlier recordings or idle periods. A standalone UDP path without shared camera ingress parses its own packets once.

SONIC video export decodes raw video once, matches actual decoded PTS to camera receipt times, and chooses an image no later than the robot sample and at most 75 ms old. Missing, duplicate or backwards timestamps still cause rejection or segmentation; replacement source timestamps are not fabricated. Output remains 50 Hz, 640×480, H.264. Repeated images reuse conversion results and statistics. Output-integrity and video-frame-count checks remain in effect.

`lab.recording_validation` retains the conditions and measured values from OM's final check before returning status. They are saved through `runtime.jsonl` and breakpoint runtime context, including snapshot age, control state and process changes, feedback-stream ages, joint faults and speed. Existing native-execution errors retain their original reason, while final-check failures are listed separately rather than obscured by a reasonless `record_ready=false`.

Both status snapshots and final checks first apply feedback already in the receive queue, then check freshness against original receipt times. They do not wait for new packets, send control commands or replace receipt time with application time. A snapshot that fails because feedback is unavailable is not reused; the next query checks again. `captured_feedback_pipeline` and `feedback_pipeline` retain per-topic receipt, decoding, enqueueing, queueing and application times and pending topics at the two checks. Existing collection logs and fault-evidence paths store this metadata. The 50 ms feedback threshold, feedback-source switch stabilization period, joint-fault and overspeed checks remain unchanged.

The recorder permits one immediate recheck only when `recording_status_snapshot_expired` is the sole final-check failure, native-execution checks passed, and contract/session are unchanged. The new query must return within 100 ms and pass all checks, otherwise collection stops. Rechecking neither refreshes source timestamps nor skips frame validation or extends subsequent retry budgets. Control/process changes, invalid feedback, joint faults and overspeed do not use this retry path.

## Current limits and failure handling

| Path | Current condition | Effect |
| --- | --- | --- |
| Source startup | 15 seconds without both sources ready | Capture fails before recording starts |
| Source freshness | Camera or consumed controller stream older than 0.5 seconds | Capture stops with a source-loss error |
| Runtime readiness | Session/contract change, inactive control, or readiness loss; transient stale readiness gets up to 0.1 seconds of rechecks | Capture stops with the corresponding error |
| Disk reserve | Less than 512 MiB free, checked every 0.5 seconds | Capture stops to preserve existing data |
| Background export | 1200 seconds (20 minutes) of active processing; paused time excluded | Export fails, raw data retained for retry |
| Native real replay | At least 2 input frames; no configured total-duration, frame-count or plan-body size cap | Invalid plans are refused before execution |
| Native replay supervision | 0.5-second OM-to-native heartbeat/watchdog (no browser lease), 6-second entry/return deadline, scheduling and actual-output freshness checks | Controlled replay stop; existing protection retained |
| Data segmentation | Unproven index gaps or source time gaps over 60 ms; camera alignment rejection | Segment boundary, not a recording-duration cutoff |

Replay scheduling stops on a callback gap over 50 ms, one-step lateness over 30 ms, accumulated correction over 50 ms within one second, or total correction over 100 ms. These are execution safeguards, not capture limits. Task name and collector name accept 100 characters each; task description accepts 500.

During recording, a separate readiness worker starts a check every 0.5 seconds without blocking policy-frame or video reception. Queries have a 1-second deadline; capture stops if more than 1.5 seconds have elapsed since the start of the last successful check. Session, contract, permission, fault and 250 ms per-frame freshness checks remain active. Diagnostics include query wall/thread CPU time, receive gaps, decode completion times and rejected frames.
