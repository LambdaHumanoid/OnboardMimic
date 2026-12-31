# Recording, data processing and physical replay

English · [简体中文](pipeline.md)

Lab’s independent Collector subscribes to execution feedback from SONIC or Anchor 1 and one video stream. A single episode can span Planner, Pose and Anchor 1 SkyDive. The Collector checks feedback freshness, ownership and session continuity throughout recording and sends no motion commands.

First deploy using the [unified OM + Lab installer](../README_en.md#v020-deployment-configuration), and forward camera video to UDP 18554 on the robot.

1. Connect services, prepare posture and start the selected controller in the OM console.
2. Select a task in Lab. Start collection after camera and robot data are ready.
3. End and save the recording. Background processing produces LeRobot v2.1 data; you can collect further episodes in the meantime.
4. Select a processed recording for video preview or physical replay. Lab validates and uploads a continuous segment automatically. OM executes it using live state and sequential 50 Hz token scheduling.
5. Completion and operator-requested stops return smoothly to Planner. OM handles execution faults through protected exit.

Continuing tasks do not depend on browser lease renewal. Simulation interfaces remain available, but the current page has no simulation-replay entry. Recorded state never replaces live robot feedback.

[Configuration and lifecycle](collection_en.md) · [Background processing](background-export_en.md) · [Storage format](lerobot-storage_en.md) · [Replay page](replay-console_en.md) · [SONIC execution protocol](../../docs/SONIC_REFERENCE_REPLAY_en.md)
