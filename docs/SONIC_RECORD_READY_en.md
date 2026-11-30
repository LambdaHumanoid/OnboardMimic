# SONIC recording readiness

English · [简体中文](SONIC_RECORD_READY.md)

`lab.record_ready` in `GET /api/controller` indicates that the current SONIC instance can provide validated execution data. Process startup, model loading or webpage readiness alone does not establish recording readiness.

## OM checks

All of these conditions must hold before OM returns `true`:

- The current session/contract has produced actual inference inputs, real history and matching protected output. The latest valid consumption sample is at most 60 ms old, with no inference or association fault.
- Data comes from a real native instance; both native source and runtime declare physical operation. Test fixtures are ineligible for recording.
- The gateway-owned SONIC process is alive and active, with valid robot feedback.
- The protection connection is configured/fresh/armed, without fencing, emergency stop, takeover or connection errors.
- Output stream, protection generation and WBC PID match the current instance. Native and bridge executable identities match the actually loaded controller_spec.

Process identity is verified using kernel process information and the private protection connection, not a PID claimed by telemetry. Verification runs in the background; executable files are not read or hashed in the motion thread.

Planner, Pose, replay and input-mode transitions do not themselves revoke recording eligibility. The current contract explicitly declares `recording_policy=actual_decoder_consumption`. Process restarts, model/spec/session changes, invalid feedback and protective takeover still revoke readiness. See [mode-independent recording](SONIC_MODE_INDEPENDENT_RECORDING_en.md).

## Lab start conditions

Lab checks the current spec digest, session and execution data, and also requires fresh camera video. Recording and its timer begin only when both data sources are ready. Ownership, session, data and freshness are checked throughout recording; mode independence does not mean ignoring data faults. See the [collection guide](../lab/docs/collection_en.md).

```json
{"lab":{"record_ready":true,"contract_sha256":"<current actual spec digest>","session_id":"<current session>","native_consumption_fresh":true,"reason":""}}
```

When data expires, the spec/session association values may remain, but `record_ready=false`; their presence does not establish current readiness. `native_telemetry_not_enabled` means telemetry is disabled. `native_consumption_stale_or_warming` means warmup is in progress or fresh valid data is unavailable. These states follow current runtime evidence; there is no independent switch that bypasses checks for a supposedly unaligned protocol.

After recording, [background processing](../lab/docs/background-export_en.md) produces [LeRobot v2.1](../lab/docs/lerobot-storage_en.md) data. Full history and raw outputs used for validation during collection are not retained as final training data. Replay rebuilds history using live robot feedback; see the [physical replay protocol](SONIC_REFERENCE_REPLAY_en.md).

## Receive backlog and diagnostics

Native inference/command mappings and protection-bridge commits are still associated and validated individually. The receiver alternates batch reads between the two ready sockets; if one temporarily empties, it continues with the other. Each batch allows at most 64 records and a 4 ms processing budget, checked only after the current record's validation finishes. Between batches, it checks the publisher subprocess, heartbeat and exit signals. Each confirmed replay frame and fault state is immediately reported to the main process within the batch. Frames are neither merged nor dropped, and source timestamps remain unchanged. Freshness requirements remain 60 ms for recording and 100 ms for replay.

`consumption-receiver-*.jsonl` records a `receiver_loop` window approximately every 100 ms, including wall/thread CPU time for reading, parsing, association validation, publication enqueueing, IPC notification and polling; context switches; maximum receive delay on both inputs; batch-budget hits; and GC overlaps. Asynchronous auditing adds the receiver thread's cumulative Linux `schedstat` running/queueing time, receiver-process RSS, sampling time, audit delay and queue depth. These are not exact samples at the window boundaries. `process_cpu_ns` includes other threads in the process. Compare it with thread CPU time to locate overhead; it cannot alone establish CPU queueing or GIL contention.

Batch processing or inter-batch pauses exceeding 20 ms save a timing incident; normal idle poll waits do not. `lab.diagnostics.stages.loop` carries only a window summary. Detailed stage records remain in asynchronous audit and incident files; full tensors are not passed to the control process.

The onboard `ProcessReceiver` performs audit JSON encoding, incident archiving and file writing in a separate process with a bounded FIFO queue. Audit-drop counts, write failures and process death are explicitly reported. Audit state is diagnostic only: it cannot confirm execution frames or refresh control feedback. The ordinary `Receiver` retains its threaded implementation for standalone tools.

Audit IPC batches ordinary records: at most 16, submitted on the next receive loop after 4 ms. During idle periods this can also include one poll wait of up to 10 ms, plus scheduling delay. Faults, slow processing and window summaries are submitted immediately; shutdown drains the final batch. Records are still written individually with original timestamps and FIFO ordering. Capacity is counted in records, including the unsent tail, rather than expanded by counting batches. This waiting affects only asynchronous diagnostics, not execution-evidence IPC.

For inference frames whose consumption has been confirmed or explicitly rejected, subsequent mappings are tracked in a bounded index keyed by exact `(stream, seq)`. Their commits need not occupy the association cache until TTL expiry. Commits that arrive first are also removed from the cache when their mappings arrive. Every commit is still checked for freshness, continuity, session, writer generation and ownership. Commits with unknown mappings remain cached for out-of-order association. The index is bounded by the association-cache capacity, has a 200 ms matching lifetime, and is cleared on session or generation changes. Raw receive records remain; later duplicate commits are logged as `redundant_commit`, without advancing execution or refreshing feedback timestamps.

The receiver subprocess uses reference counting to release acyclic JSON trees and bounded history containers. Automatic cyclic GC is disabled inside this dedicated spawn subprocess to avoid scanning the Python heap during execution confirmation. The original setting is restored on exit. The main control process, auditor and publisher retain normal GC. `receiver_loop.automatic_gc_enabled`, `gc_counts` and asynchronous RSS measurements allow checking the policy and memory trend. Keep this policy confined to the dedicated subprocess, and keep per-frame objects on the critical path free of cycles that require cyclic GC for reclamation.

Periodic broadcasts of the same native session/manifest no longer rebuild the spec. The contract digest is recalculated only when a verified manifest changes. The session digest is invalidated when the native/protection-bridge session or generation changes. Per-frame validation of inputs, history, outputs, timestamps and protection identity is unchanged; runtime readiness independently checks the current spec against execution evidence.
