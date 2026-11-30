# SONIC reference-plan v2 execution protocol

English · [简体中文](SONIC_REFERENCE_REPLAY.md)

This describes physical replay between the current SONIC adapter and Lab. Lab owns data and plans; OM owns onboard execution, control authority and protection.

## Execution path and activation

Lab selects a continuous segment → uploads the complete reference-plan v2 once → OM validates it → SONIC's native control loop schedules token64 sequentially at 50 Hz → tokens directly fill the decoder input, bypassing the encoder → live onboard feedback supplies state/history → existing command post-processing and protection bridge → DDS publish.

Loading creates or starts no control process. Starting requires SONIC to have been started through the normal workflow and to be standing steadily in Planner mode. The replay API does not prepare posture, start SONIC or switch onboard services.

The runtime requires explicit `--enable-reference-replay`, together with `--physical`, SONIC, `--experimental-protection-socket`, `OM_SONIC_NATIVE_RECEIVER=1` and `OM_SONIC_NATIVE_TELEMETRY_PORT`. It reuses existing native/bridge/receiver telemetry ports and creates a private Unix socket for the child process, without adding an external listener. Without the flag, replay execution is rejected.

**Normal completion and operator stop return smoothly to Planner; feedback/ownership/execution faults use protected exit. Closing or losing the browser does not terminate an active task.** Fault exits do not use the ordinary halt branch that disarms protection. The existing protected writer takes over after WBC exit or output timeout. A fault exit requires preparing the controller again; teleoperation does not resume automatically. Explicit emergency stop can still cancel protective motion and retains its priority.

## HTTP interfaces

All endpoints reuse the runtime's `Authorization: Bearer ...` at `127.0.0.1:18921`. Remote access uses the authenticated tunnel, not per-frame token delivery.

| Method | Path | Request/effect |
| --- | --- | --- |
| POST | `/api/execution/v2/plans` | `{"plan": <OML reference-plan v2>}`; fully validate and store one segment, without motion |
| POST | `/api/execution/v2/plans/{plan_id}/start` | Standard control credentials; start a replay and return a new `run_id` |
| GET | `/api/execution/v2/plans/{plan_id}` | Actual progress/stop acknowledgment; does not renew a lease |
| POST | `/api/execution/v2/plans/{plan_id}/stop` | Standard control credentials plus current `run_id`; request smooth return to Planner, then query takeover or fault-stop confirmation |

`plan_id` is the SHA256 of the canonical complete uploaded JSON. Only one plan is retained. Replacement is rejected while running or awaiting stop confirmation. Reload before replaying again; after a successful return to Planner, the same SONIC instance can be reused.

Start/stop obtain lightweight control credentials from `/api/controller/ticket`:

```json
{"client":"oml-replay-ui","seq":1,"epoch":"<current epoch>","ticket":"<current ticket>"}
```

`ticket` expires after 250 ms. Obtain fresh credentials before each explicit command; `seq` increases monotonically per backend client. Stop also supplies the current `run_id`; backend owner/run checks remain. OM owns active tasks, so no HTTP lease renewal is needed and GET is read-only. Loading requires only Bearer authentication.

Example response (illustrative values, not robot data):

```json
{
  "schema":"onboardmimic.execution.status","schema_version":2,
  "plan_id":"<SHA256>","model_validation":"matched_live",
  "run_id":123,"state":"running","reason":"",
  "source_frame_position":7,"source_frame_index":804,
  "source_reference_id":"<recorded source reference_id>",
  "output_commit":{"boundary":"protected_writer_dds_publish_returned_not_motor_execution",
    "timestamp_monotonic_ns":1234567890,"stream":111,"sequence":222,"generation":9},
  "progress_boundary":"protected_writer_dds_publish_returned_not_motor_execution",
  "stop_ack":false,
  "stop_boundary":"owned_wbc_exited_and_protected_writer_terminal_not_contact_verified",
  "task_lifetime":"runtime_owned", "browser_lease_required":false
}
```

Normal states are `empty → loaded → loading → starting → running → completed`. Fault exit follows `running → stopping → stopped/failed`. Operator stop enters the return-to-Planner phase and finishes as `completed`, `reason=operator_stop`. `loading` loads the compact token plan into the local native instance after start; `starting` includes live-history warmup and transition. Before actual submission evidence exists for the same run, the three source-frame fields are null. Sent counts, timers or the word `running` cannot establish executed frames.

`stop_ack=true` requires the owned WBC to have exited, fresh state from the same bridge PID/owner/generation/stream confirming fencing, and protection reaching a terminal state (or confirmed explicit emergency stop). It does not establish sensor-verified ground contact; aborted protection returns failed. Normal completion requires actual-consumption evidence for every frame and confirmed return to Planner. Operator stop can complete Planner takeover after only some frames, so `completed` alone does not mean the entire segment played. Missing consumption evidence causes consumption_gap, rather than inferring success from the final frame. Connection loss leaves confirmation pending; HTTP timeout is not successful stop confirmation.

## Validation and ownership

- Accept only `onboardmimic.lab.reference-plan` **schema_version=2**, not old token-plan v1.
- Current input/history layout is 994 dimensions/10 frames. A segment needs at least 2 frames at 50 Hz. There are no fixed total-duration, frame-count, HTTP JSON or native compact-plan size limits; available memory is the practical bound. Native socket length fields are 64-bit and must be deployed with OM. Loading timeouts and execution protection remain.
- Accept only `sample_profile=lerobot_body_v21`, `reference_evidence=consumed_at_capture`. Validate spec/contract digests and source_sha256 format; token64/body-state dimensions and finite float32 values; gravity direction; continuous indices; strictly increasing source clocks and matching offsets. Reject fixtures, non-physical sources and plans spanning breakpoints. Compact plans omit full recorded history/decoder input, so these tensors are not recomputed.
- Match actually loaded decoder/encoder TRT/ONNX, observations, parameters, history and joint mapping individually. Recording and execution executable hashes may differ, while original provenance remains. Start separately verifies the **current** WBC/protection-bridge kernel process identities and loaded spec, binding PID/generation/stream; changes during execution cause exit.
- If the native instance has not supplied its spec at load time, return `model_validation=pending_live_instance`. Actual matching must succeed at start; pending does not authorize execution. If a live instance exists at load time, match immediately.
- Start requires the owned SONIC to be active, real Planner-mode feedback, no mode transition, valid primary/standby feedback, fresh/armed protection without fence/estop/takeover, stable standing and no other active teleoperation owner. First enter the initial reference, then verify live joint speeds at most 0.6 rad/s, base-gravity difference from the recorded start at most 0.15, and continuous stability for 0.2 seconds. Entry has a 6-second deadline; timeout causes protected exit.
- Replay holds exclusive control. Teleoperation, mode changes and re-preparation are rejected. Ordinary webpage stop also uses the controlled replay-exit path. Emergency stop retains highest priority.

## Native scheduling, history and timeouts

The native service receives compact `entry_protocol=3 / period_ns / artifacts / start_q / start_gravity / frames[{offset_ns,token}]`. Initial state is used only for entry checks/diagnostics. **Recorded histories are not accepted, and recorded state is not used as decoder feedback or motor joint targets.** The native load reply must confirm `entry_protocol=3` (first-frame transition, sequential 50 Hz token scheduling, and return to Planner on normal completion). A new backend cannot start replay on an old native program.

After start, Planner runs for a one-second warmup using continuous live feedback. The first token is then held and smoothly blended through the existing Pose command for two seconds, followed by live-feedback stability confirmation. That confirmation starts a new execution clock: beginning with source frame 0, advance one token every 20 ms. Source offsets remain recording evidence. While `state=starting`, top-level `entry_phase` advances through `warming / transitioning / aligning`, then `playing`. Progress recognizes only actual protected submissions. Lease, feedback, ownership and protection checks apply throughout entry.

Entry follows FH Navi's first-reference transition logic. Recorded state is measured feedback at capture time, not the token's motor-position command; the difference between PD targets and measured angles need not be zero.

Timing uses the native monotonic clock, independent of per-frame HTTP/network delivery. Source `offset_ns` is unchanged. Nominal scheduling is `due[i] = i * 20ms`, with bounded deferral below. Every source token executes in order: no interpolation, skipping or batch catch-up. Status reports `timing.mode=sequential_50hz`; `source_duration_ns` preserves recorded duration and `scheduled_duration_ns=N*20ms` gives playback duration excluding entry/exit. Source-time continuity, session and feedback-evidence validation remain. Neither source nor playback duration has a fixed cap. More than 30 ms lateness relative to the current schedule causes `schedule_overrun` and protected exit. Final-frame submission may take at most 100 ms to confirm. Confirmation makes the runtime send a run-bound finish request and begin returning to Planner; timeout without confirmation causes protected exit.

The reference is OpenLambda `c51574f`, `data_collection/human/data_alignment/src/simulation/rollout.py`: sequential token replay at fixed 50 Hz. OM uses the same sequential time semantics while retaining onboard scheduling, protected-output confirmation, leases and independent timeouts. It does not copy the simulation's network-send loop.

The current Lab page has no simulation-replay entry. Simulation interfaces remain; compact LeRobot data lacks full inference history and cannot support numerical recomputation that requires it.

Each replay inference records internal mode=3 and run/frame identity, then follows inference index → actual transport sequence → protected DDS commit association. Only exactly matching commands under current writer authority advance progress. Transition outputs are not presented as source frames. Replay evidence serves OM's internal progress association and is also published to the Lab telemetry topic with actual `native_mode`, `token_source=replay` and run/frame provenance. Recording eligibility is mode-independent but still requires actual consumption, valid history, process identity and protection authority. Transition frames with `scheduled_frame=false` never advance source-plan progress. See [mode-independent recording](SONIC_MODE_INDEPENDENT_RECORDING_en.md).

An independent OM worker checks consumption feedback/faults and maintains the native heartbeat; there is no browser/HTTP lease. The native service and control loop check the 500 ms lease and control heartbeat in both directions. Once the native watchdog latches stop, LowCommandWriter also stops refreshing old commands. Even if inference/control hangs, the independent protection bridge can take over through output timeout. Existing bridge watchdog/pidfd checks cover whole-native-process hangs/exits.

## Scheduling and return confirmation

Each control callback advances at most one source token, without batch catch-up. Bounded deferral removes backlog: one-step lateness over 30 ms, callback gaps over 50 ms, deferral over 50 ms in a rolling second, or total deferral over 100 ms all cause `schedule_overrun` and protected exit. The status `schedule` retains actual timing and stop reasons.

Normal completion first confirms the final frame's actual submission, then requests return to Planner. Operator stop returns from the current token, not from the recorded final frame. Return retains ownership, blends smoothly into live Planner for two seconds, and confirms continuously stable joint speeds/gravity for 200 ms plus new protected output. Return timeout is six seconds.

Successful takeover returns `state=completed`, `completion_ack=true`, `stop_ack=false`; SONIC keeps running. Operator stop additionally reports `reason=operator_stop`, with progress retained at the last actually submitted frame. Fault exits use `stop_ack`; emergency stop remains separate from ordinary stop.

## Task lifetime and webpage

OM's backend owns replay. Switching tabs, refreshing/closing the browser or losing Lab queries does not cancel an active task. Reconnection queries the same plan/run without automatically starting again. The backend maintains the native 500 ms heartbeat; watchdog, live feedback, process identity, ownership and protection checks remain active. Backend restart never automatically resumes motion. Live Planner commands and Pose input retain their own expiry rules.

After confirming `task_lifetime=runtime_owned` and `browser_lease_required=false`, Lab uses load, start, status and stop interfaces. Entry/return displays actual `entry_phase`; progress reflects protected submissions. Ordinary stop awaits Planner-takeover confirmation; fault stop awaits protective-exit confirmation.

## Feedback-stall diagnostics

Fault snapshots retain socket receipt, decode completion, enqueue, dequeue and application-completion times separately in `admission.feedback_receiver.applied`. Existing `feedback_timing.inbox_wait_ms` is total time from receipt to entry into `ingest`, including decoding and thread stalls; it is not queue wait alone. Actual queue residence is `queue_wait_ms`. These fields are diagnostic only and do not alter original receipt times used for freshness.

`runtime_diagnostics` retains recent slow stages in the main process, GC start/end times, triggering thread/call location, and per-thread `schedstat` read asynchronously about every 100 ms by the existing monitoring thread. Stages cover feedback reception, PICO mapping, control loop and replay handling. GC callbacks do not read files, enumerate objects or save local variables. Scheduler records are cumulative counters with independent sampling times, not exact run-queue measurements at the fault instant. Records are bounded; main-process GC, thread priorities and control thresholds are unchanged.

## Validation

Software tests cover plan validation, ownership, live history, first-frame entry, per-frame submissions, return to Planner on completion/operator stop, independent watchdogs and fault exit. Reproduce with:

```bash
python -m unittest tests.sonic.test_reference_replay -q
cmake -S onboardmimic/robots/unitree_g1/native_bridge -B /tmp/om-replay-tests -DBUILD_ROS_BRIDGE=OFF
cmake --build /tmp/om-replay-tests -j2
ctest --test-dir /tmp/om-replay-tests --output-on-failure
```

Record current-version software tests, target deployment checks and onsite motion acceptance separately, bound to the corresponding source, models and runtime environment.

During external-token replay, PICO pose mapping is suspended to remove unused Python work from the runtime process. The PICO receiver continues running. Mapping resumes after leaving replay with a new five-frame window and the existing pose-admission checks; stale preview/pose packets are invalidated. Planner operation otherwise keeps pose mapping available. State freshness limits and protective exits are unchanged. Scheduler diagnostics run on a separate 100 ms worker so inventory scans cannot directly delay their sampling.
