# SONIC mode-independent recording

English · [简体中文](SONIC_MODE_INDEPENDENT_RECORDING.md)

Recording captures the motion token actually used by the current decoder, live state/history, raw network output and matching protected-output evidence. Planner, Pose, replay and input-mode transitions do not themselves determine recording eligibility. Recording sends no motion commands.

## Sessions and history

The native StateLogger preserves real history and session continuity across encoding-mode switches, heading-reference resets and replay entry. A change in the native process or protection-bridge session/generation creates a new session; process restarts are not joined into a continuous segment.

Replay retains its one-second live-history warmup, two-second transition, exclusive ownership and protected exit. Recorded state is not fed to the physical robot, and motion-admission requirements for mode changes remain in effect.

## Protocol

controller-spec v2 explicitly declares:

```json
{"record_modes":["planner","pose","replay"],"recording_policy":"actual_decoder_consumption"}
```

Each actual-consumption sample includes:

```json
{"native_mode":1,"token_source":"encoder","replay":null}
```

`native_mode` is the native encoding mode, not the mode currently requested by the webpage. `token_source` is `encoder`, `external` or `replay`. Replay samples use native_mode=3 and retain run/frame/scheduled_frame. When the encoder is not called, encoder_input and encoder_input_monotonic_ns are null; diagnostic inputs are not fabricated. Both Lab and OM replay-plan validators check these fields. Replay progress uses only evidence with scheduled_frame=true.

For SONIC contracts explicitly declaring this policy, Lab does not block recording on input_mode/mode_switch_pending. A mode transition can remain within one episode. Other WBCs are checked against their own contracts. Changes to spec content change the contract hash; configuration must use the actual exported spec, rather than substituting a digest to appear compatible.

## Required checks

Successful inference and commands, strictly matched protected commits, current process/model identity, a shared session, complete history, fresh feedback and armed protection remain required. Faults, protective takeover, stops, stale data and model/process changes revoke readiness. Actual missing frames still split segments; mode-switch support does not fill missing data. Physical recording also requires fresh camera video. Recording time starts only after every data source is ready.

## Validation scope

Protocol tests cover session continuity during mode changes, association of actual inference with protected output, recording eligibility and replay admission. Physical acceptance records the actual source, models and deployment environment. Final data uses [LeRobot v2.1](../lab/docs/lerobot-storage_en.md). Complete inference history and raw outputs are validation data used during collection, not required fields in the final training dataset.
