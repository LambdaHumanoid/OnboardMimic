# Raw-data saving and background processing

English · [简体中文](background-export.md)

The version is managed by OM's root VERSION.

## Workflow

1. End recording: flush/fsync raw video and telemetry, record file digests, and enter the pending-save state.
2. Save: recheck raw files, atomically move them into `episodes/<id>`, and confirm that the directory is durable.
3. The page reports that raw data is saved and immediately allows another recording. Processing queue status is shown separately.
4. Replay is available after background processing completes. Failure retains raw data and offers a processing retry.

Collector `state=saved` means that raw data was saved successfully, not that export has finished. `exports[]` provides queued/running/paused/complete/failed states, episode numbers and errors. The raw manifest uses `status=raw_saved` and `export` to describe pending work. The software reference backend writes `status=saved` and `aligned_manifest` only after export. Physical export publishes standard LeRobot meta and removes the temporary raw directory when complete. Legacy formats are no longer available for replay.

`POST /api/collection {action:"retry_export", id:"<episode UUID>"}` retries a failed task. Unprocessed recordings appear in the replay list, but inspect/real_load/simulate reject raw_saved data.

## Resources and recovery

- One background subprocess, nice +10; FFmpeg decoding, filtering and encoding each have bounded thread counts.
- New recording pauses the background process group, including FFmpeg. Processing resumes after recording finishes; queue waits do not block recording.
- Active processing has a 1200-second (20-minute) limit, excluding paused time. Service shutdown terminates the process group and leaves tasks for recovery at restart.
- A Linux parent-death guard prevents decoder processes from remaining after an abnormal Collector exit.
- Export failure never deletes raw data. Retrying cleans only interrupted `.export-<uuid>` temporary outputs.
- Interrupted recordings remain failed; incomplete collection is not automatically accepted as replayable data.

## Processing pipeline

New SONIC episodes use [LeRobot v2.1](lerobot-storage_en.md). Save confirmation means raw data was received durably; background processing produces the final compact dataset. Output consists of Parquet, MP4 and standard meta indexes. Actual-consumption evidence, continuous segments and the 75 ms causal match are checked before export. Actual source clocks are retained in source columns; standard data/video timelines run at 50 Hz. Temporary raw streams are deleted after success. Legacy formats are unsupported; the software reference backend is for contract tests only.

`camera_index.py` supplies the shared camera PTS index. The software reference backend retains a compact index format for contract integration. Export/read paths for the old reference format with per-frame JPEGs have been removed.
