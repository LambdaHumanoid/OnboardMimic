# Deployment by change scope (complete source snapshots)

English · [简体中文](INCREMENTAL_DEPLOYMENT.md)

`python -m scripts.deploy_incremental` compares complete `source-manifest.json` identities without requiring you to stage or discard workspace changes. It retains the old release and does not edit the active directory in place. First use requires OM Console and Lab Console versions that support asset versioning. Replay and recording must finish before the first switch. **This workflow does not automatically start SONIC, prepare posture or start the motor bridge.**

| Change | Operation | Control requirements |
| --- | --- | --- |
| OM/Lab HTML, CSS, JS | Atomically switch the asset-version pointer; restart no services | SONIC continues; open pages are not forcibly refreshed |
| OM Console Python | Restart Console only; update Lab Console too if the shared asset protocol changes | No control operation in progress; check background tasks according to the deployment plan |
| Lab webpage/replay-client Python | Restart Lab Console only | Replay and recording have ended |
| Lab shared Python | Update Lab Console and Collector | Replay and recording have ended |
| Native SONIC or shared headers | Incrementally build affected SONIC/bridge targets in a fixed working directory | Control stopped; a running bridge must confirm emergency stop |
| Native bridge code | Incrementally build the bridge and switch the control-side services safely | Same as above |
| Documentation only | Update the complete source snapshot without builds or runtime restarts | No control changes |
| Shared core code, unknown paths or installation metadata | Conservatively expand service scope and show it in the plan | Follow the plan's requirements |

Create the complete snapshot in the development container, upload it, and extract it into a **new empty directory**. Keep the active release intact. Configuration, models, data and credentials remain separately stored:

```bash
python -m scripts.package_source_snapshot --output /path/to/builds/source.tar.gz
```

Distinguish the source directories: `$old_release` is the current complete source snapshot in the asset registry, used by `plan` and `activate`. `$runtime_release` contains verified environments, models and native build reports, and is used by `stage`. A source directory produced by a frontend hot update may lack these runtime artifacts and cannot serve directly as a `stage` source. Use the same path when both directories coincide.

Run in the onboard candidate directory using the existing Python environment:

```bash
python -m scripts.deploy_incremental plan --current "$old_release" --candidate "$new_release"
# Frontend-only asset updates do not require stage/build.
# For backend service changes, first reuse verified runtime artifacts:
python -m scripts.deploy_incremental stage --current "$runtime_release" --candidate "$new_release"
# Run only when a native build is required. Load ROS2/CycloneDDS and keep control stopped.
# build_spec must match the target device's JP5/JP6 configuration.
python -m scripts.deploy_incremental build --current "$runtime_release" --candidate "$new_release" \
  --cache "$native_build_cache" --spec "$build_spec"
python -m scripts.deploy_incremental activate --current "$old_release" --candidate "$new_release"
```

`stage` verifies models and dependencies, reuses unchanged native binaries, and binds the new complete source identity. New native code requires a successful `build`; an incomplete build blocks activation. JP6 builds use a verified GoogleTest cache instead of downloading it on each build. `--offline` is for development/cross builds, not for bypassing physical-runtime checks.

Build caches are distinguished by compiler, system-package state, architecture, dependency content, build arguments and ROS environment. Source content is synchronized into a fixed cache directory; unchanged files retain mtime and deleted managed files are removed. The cache is never used to run the robot. Verified outputs are copied into a separate release directory. First use requires a build; CMake subsequently handles header dependencies and incremental compilation. Toolchain or dependency changes create a new cache.

Page versions are registered atomically in `~/.config/onboardmimic/assets.json`. Pages attach the registered `asset_version` to CSS/JS requests and can keep reading old assets across a switch until the user refreshes. Retain old release directories for old pages and services that have not restarted but use equivalent code. The two OM/Lab `/api/deployment-assets` endpoints confirm active asset versions. `deployment-state.json` and each release's `deployment-result.json` record source identities, restarted services and untouched services. Rollback also leaves motor-bridge startup manual.

Local validation covers session retention through real HTTP hot updates, zero service changes for frontend updates, targeted Python restarts, failure rollback, blocking on active control/replay/recording, rejection of source tampering, and real CMake reuse of unchanged object files. Deployment records remain in each release directory. Use this same workflow for subsequent switches.
