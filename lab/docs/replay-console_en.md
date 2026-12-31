# Lab replay page

English · [简体中文](replay-console.md)

The page reads LeRobot v2.1 datasets and provides task/episode selection, video preview and physical replay. Loading a plan automatically validates file integrity, controller contracts, actual execution feedback and continuity. Each replay uses one continuous segment.

## Anchor 1 physical replay

Select the WBC, model and configuration used to record the episode. Start from a steady stance in Planner. SONIC and Anchor 1 each use 64-dimensional tokens with different meanings and decoders. Each recording requires its own controller.

Anchor 1 blends into the first frame over about one second, then reads tokens at 50 Hz. The decoder uses live joint and IMU history with reconstructed error feedback. On completion or **Stop replay**, the current token weight fades to zero over 150 policy ticks, returning to Planner in about three seconds. Emergency stops and fault protection operate independently.

Progress counts source frames submitted through the protection bridge. After the last frame, wait for confirmation of the return to Planner before starting another replay. SkyDive episodes replay body motion. Operate the end effector separately for grasping.

## Execution and status

Lab generates reference-plan v2 and loads, starts, queries and stops it through OM's `/api/execution/v2/plans` interfaces. OM owns onboard 50 Hz scheduling, live state/history, control ownership and protection. Loading causes no motion. OM checks actual controller readiness before starting. The page displays actual submission progress; both normal completion and operator stop return smoothly to Planner. Browser disconnection does not stop an active replay; the OM backend maintains the execution heartbeat. See the [SONIC replay protocol](../../docs/SONIC_REFERENCE_REPLAY_en.md).

If the browser receives no valid response to a start/stop request, the page shows that it is confirming the start/stop result. Read-only queries check the same plan, execution instance and service ownership without automatically resubmitting the operation. Progress updates after execution start or return to Planner is confirmed. Explicit request rejection and runtime stop reasons still appear as errors.

For service configuration, see [independent services](independent-services_en.md).

Status-query outages are distinct from execution failures. The first two failed browser or Lab-to-OM status polls show a reconnecting state and disable new starts. Three consecutive failures show a persistent connection warning; this does not assert that the runtime has stopped. A successful validated poll clears the warning. Confirmed execution failures retain priority even if a later status poll fails. No command is automatically retried.

Collection actions, episode inspection, and native replay commands fetch the current same-origin web session with no-store before every user operation. This avoids reusing process-local tokens after a web restart. Failure to obtain the session sends no command; submitted commands are never automatically retried. Host and Origin validation remain unchanged.

The recording-list poll is separate from execution polling. A transient list-query failure displays list recovery status, not execution failure. Three consecutive list failures show a list-specific warning; recovery clears it without issuing an execution command. The integrated page regression runs selection, inspection, load and start with concurrent list-query failure.
