# SONIC model selection

[中文](SONIC_MODELS.md)

The console's Version selector supports the original policy, v1.1 and Low Latency. The original remains the default. Selection is saved in `var/sonic-model.json` and restored on restart within the same installation. Selecting a model only saves configuration; the next Prepare pose request loads it. Selection never starts control automatically.

The backend accepts changes only when the controller is stopped, no owned control process exists, and replay is idle. Changes are rejected during preparation, Planner, Pose, replay, and fault exit. Variants without installed, target-qualified inference assets are unavailable.

Each variant has separate encoder, decoder, observation configuration and TensorRT caches. Startup verifies fingerprints and cache headers. Runtime continues to report the actual loaded `controller_spec`. Tokens recorded with different models are not interchangeable; replay still checks actual model identity. All variants use the existing ownership, feedback checks, protected output and fault protection.

## Independent variant deployment assets

The v0.2.1 unified installer prepares all three versions. It builds and qualifies v1.1 and Low Latency separately on the target Jetson. For an existing stopped installation with baseline engines ready, run `.venv/bin/python -m onboardmimic.backends.sonic.install_variants` from the OM root. The following workflow is for manually preparing deployment assets.

Official source: `sonic_v1_1/` and `low_latency/` in `nvidia/GEAR-SONIC`, pinned revision `6733128a3d8a523b1418b06bca3cdf61c8b0987f`. Model and configuration hashes are pinned in `onboardmimic/backends/sonic/model_artifacts.json`.

With robot control stopped, place the three official files in a separate working folder. Build `engines/encoder_fp32.engine` and `engines/decoder_fp32.engine` with the target platform's `trtexec`, FP32 and TF32 disabled. Use `--workspace=2048 --buildOnly --noTF32` on JP5 or `--memPoolSize=workspace:2048 --skipInference --noTF32` on JP6, supplying the appropriate `--onnx` and `--saveEngine` paths.

From a complete OM source checkout:

```bash
python -m scripts.validate_sonic_variant /path/to/variant-work \
  --model sonic_v1_1 \
  --resources /path/to/installed/OM/onboardmimic/backends/sonic/deploy/onboard
```

The tool compares both models numerically, benchmarks policy inference concurrently with the shared Planner, and generates fingerprinted `qualification.json` and native caches on success. It opens no robot communications and starts no controller. This qualifies model inference; physical-motion acceptance is separate.

After qualification, include both ONNX files, `observation_config.yaml`, both `.trt` files and `qualification.json` under `onboardmimic/backends/sonic/deploy/policy/sonic_v1_1/` in the complete candidate release. Register them in its deployment asset manifest, then use the complete-release activation workflow. Build and qualify caches separately for JP5 and JP6.

Each variant owns a complete 29-joint hardware-order Kp/Kd profile under `onboardmimic/backends/sonic/gains/` (`release.json`, `sonic_v1_1.json` and `low_latency.json`). All three profiles preserve the existing float values exactly. The selected profile applies to pose preparation, policy output and joint observation-guard calculations; its identity and actual gains are included in native telemetry and the loaded-parameter fingerprint. Startup probes native gain-profile support before passing hardware arguments, rejecting old binaries until rebuilt. Updating one profile does not modify the other or the model action scale. The ankle-pitch Kp/Kd ×1.5 tuning in the official v1.1 example is optional and is not applied automatically here. Protection continues to use its independent parameters. The v1.1 encoder input is 1751-dimensional; decoder input is 994-dimensional, output is 29-dimensional, and tokens are 64-dimensional.

Low Latency uses the same qualification workflow with `--model low_latency` and target directory `policy/low_latency/`. Its encoder input is 1247-dimensional; decoder input is 994-dimensional, output is 29-dimensional, and tokens are 64-dimensional. It independently uses four SMPL reference frames at step 1; original and v1.1 input configurations remain unchanged. This describes the reference window; end-to-end teleoperation latency requires field measurement. Planner and the protection bridge remain shared, while models, observation configurations, gains, caches and qualification records are managed per variant.

Runtime measured joint-speed limits are version-specific: 12.5 rad/s for v1.0 and v1.1, and 18 rad/s for Low Latency across all 29 joints. The same configuration drives the native controller, OM feedback admission, recording and replay checks, and is included in the loaded-parameter fingerprint. Switching versions restores that version’s limit. This is a software stop threshold, not a statement of rated joint speed; the 15 rad/s braking policy after protection takeover and connection-time checks remain independent.
