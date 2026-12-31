# OnboardMimic Lab

English · [简体中文](README.md)

Lab is an independent recording and replay service that communicates with OnboardMimic through protocols. Its source lives in `lab/` and ships with OnboardMimic. The repository's root `VERSION` is the only version source; Lab no longer maintains a separate release version.

The web service and Collector remain separate processes. OnboardMimic embeds Lab in an iframe, keeping recording and video processing separate from control. The `onboardmimic_lab` package and service names remain; obsolete commands and legacy-format entry points have been removed.

## Anchor 1

Choose `--wbc anchor1` or `--wbc both` with Lab enabled. Forward one MPEG-TS video stream to UDP 18554 on the robot. Start Anchor 1, wait for camera and robot readiness, select or create a task in Lab and start recording. Right A starts or stops recording the current task by default. Left X switches between Planner and Pose even when idle between recordings. Planner, Pose and SkyDive can share an episode subject to the usual stance and tracking checks. Stop recording before changing controllers.

Lab writes a separate LeRobot v2.1 dataset under `anchor1/{data,videos,meta}` with profile `anchor1_feedback_v1`. Preview the video or [replay body motion](docs/replay-console_en.md) with the matching Anchor 1 model and configuration. SkyDive camera tiles and end-effector commands stay outside this dataset.

- `action` contains the 64 values consumed by the decoder. `observation.state` contains 29 measured joint angles in G1 hardware order. Additional fields include joint velocity, estimated torque, both IMUs, the 327 encoder inputs, 1319 decoder inputs, feedback error and protected targets.
- `source.input_mode` maps 0, 1 and 2 to Planner, Pose and SkyDive. Video and dataset indices follow a 50 Hz timeline. `source.robot_monotonic_ns` and `source.commit_ns` retain observed timing. Each accepted sample matches a protected bridge publication. Use measured state to evaluate motor tracking.

## One-command OM + Lab installation

For robot deployment, use the [JP5 wizard](../docs/PREBUILT.md) or [JP6 wizard](../docs/JETPACK6.md), which installs OM and Lab together by default. The wizard configures independent environments, backend services, embedding and recording/replay. See [unified installation options](#v020-deployment-configuration).

## Development environment and CLI

```bash
# In the Lab Python environment, install from the OM root; version comes from root VERSION.
python -m pip install -e '.[capture]'
onboardmimic-lab --help

# Run directly from the same source without installing the package.
PYTHONPATH=lab/src python -m onboardmimic_lab --help
bash scripts/test.sh --all
python scripts/check_oml_execution.py
```

Root packaging retains the `onboardmimic-lab` distribution name for existing tools, with its version managed by OM. Robot installation follows the [JP5 deployment guide](../docs/DEPLOYMENT.md) or [JP6 installer](../docs/JETPACK6.md). The commands above do not start robot services or motion.

## Capabilities and boundaries

- Validate actual consumption and protected output during collection, then save motion tokens, body state, video and metadata. Recording spans Planner, Pose and Anchor 1 SkyDive and supports input-mode changes during an episode. See [mode-independent recording](../docs/SONIC_MODE_INDEPENDENT_RECORDING_en.md).
- Record GoPro video and robot data together. Timing begins after both sources are ready; saving produces continuous-segment replay plans. See [collection](docs/collection_en.md).
- OM handles physical execution using live feedback and existing ownership. Normal completion/stop returns to Planner; execution faults use protected exit. See [physical replay](docs/replay-console_en.md).
- [Embedding](docs/embedding_en.md) and independent Collector responsibilities are unchanged.

## Deployment

OM and Lab use the same source snapshot with independent environments and services. Configuration can retain existing data directories; directory reuse does not imply legacy-format support. See [deployment and activation](../docs/INCREMENTAL_DEPLOYMENT_en.md).

Licenses and third-party attribution are in [NOTICE](NOTICE), `third_party/openlambda/` and OM's root LICENSE.

## Continuous recording and background processing

Once saving completes, the next recording can start. Raw-data saving and processing completion have separate status displays. Failed processing can be retried; only processed recordings are replayable. Background processing runs one task at low priority and pauses during new recording. See [background processing](docs/background-export_en.md) for lifetime and recovery.

## LeRobot v2.1 storage

New physical SONIC recordings use standard LeRobot v2.1 data, videos and meta directories. A task can have multiple episodes. The description belongs to the task; the collector name belongs to each episode. Data uses state32/action64, without fabricating unrecorded hand data. Successful background export/validation removes temporary raw telemetry, inference history and video streams; no JPEGs are retained. Legacy replay entry points are removed. See [storage format](docs/lerobot-storage_en.md) for fields, timelines and recovery.

## Independent installation and tests

Build a wheel from this repository and install it in an environment with no OM Python package or checkout. It requires Python, capture dependencies and FFmpeg. Real recording still needs the local OM gateway and telemetry services. A same-host monotonic-clock constraint is not a source dependency. Root VERSION remains authoritative.

```bash
python -m pip wheel --no-deps . -w /path/wheels
# Install the wheel with capture dependencies in an independent environment.
python -m pip install '/path/wheels/onboardmimic_lab-VERSION-py3-none-any.whl[capture]'
# Lab unit tests need no OM source; OM integration tests run explicitly.
PYTHONPATH=lab/src:lab/tests python -m unittest discover -s lab/tests -q
```

The static-asset registry is a JSON file contract. Each side retains its own reader implementation, without a shared runtime package. See the [documentation index](docs/README.md).

<a id="v020-deployment-configuration"></a>

## Deployment configuration

For Anchor 1, use the [platform instructions](../onboardmimic/backends/anchor1/README.md) with `--wbc anchor1` or `--wbc both`. The examples below default to SONIC.

New installations use the unified wizard for OM and Lab, enabling recording, video reception and physical-replay configuration by default. From the platform package root, run:

```bash
# JP5: interactive wizard; Lab included by default.
python3 scripts/setup.py
# JP5: specify the LAN address; add --pico when using PICO.
python3 scripts/setup.py --yes --access lan --origin http://ROBOT_IP:8769
# JP6: Lab and PICO included by default; use --no-pico for Planner only.
bash install_scripts/install_jp6.sh --origin http://ROBOT_IP:8769
```

The wizard installs a separate `.lab-venv`, capture dependencies and FFmpeg. It configures Collector, the Lab webpage, OM iframe, actual execution feedback and replay interfaces, using the same protection endpoint for the runtime and bridge. Data defaults to `~/.local/share/onboardmimic-lab/data`. OM and Lab remain separate environments/services communicating over HTTP and telemetry. Only idle backends start afterward; robot connection, posture preparation and controller startup remain onsite operations.

- `--no-lab`: configure only OM on a new installation.
- `--access local`: bind both OM/Lab pages to loopback; the printed SSH command forwards 8769 and 8773 together.
- `--access lan --origin http://ROBOT_IP:8769`: select OM's browser address; Lab uses the same host on port 8773. Without `--origin`, the first detected LAN address is selected. Explicit selection is recommended on multi-interface hosts.
- JP5 `--install-only`: install/validate OM and install the Lab environment without changing services; then use `--configure-only` for configuration. Both stages accept `--no-lab`.

Forward camera video to UDP 18554 on the robot. The first startup of the selected WBC exports the real controller_spec. The page enables recording once fresh video and policy-execution feedback are both available.

For an existing deployment, first stop control, replay, recording, data processing and related backends. The wizard checks configuration conflicts and preserves data directories, tokens, protection settings and custom drop-ins. For cross-directory or custom deployments, use [deployment and activation](../docs/INCREMENTAL_DEPLOYMENT_en.md).

To generate and review Lab configuration separately:

```bash
python -m scripts.prepare_lab_install --root /opt/OnboardMimic --home /home/robot --origin http://ROBOT_IP:8769 --output /tmp/om-lab-install
```

Add `--pico` or `--access local` as needed. By default this only generates configuration. `--apply` installs dependencies/services after services are stopped and checks pass, leaving services stopped. Ordinary new installations use the unified wizard above.
