"""Contracts implemented by robot and S0 adapters (Python 3.8 compatible).

Adapters are trusted installed code. Constructing one must not connect to hardware,
start a service or send commands. A supported pair is selected before runtime starts.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, FrozenSet, List


@dataclass(frozen=True)
class LaunchSpec:
    argv: List[str]
    cwd: Path
    env: Dict[str, str]


@dataclass(frozen=True)
class BackendProgress:
    preparing: bool = False
    prepared: bool = False
    active: bool = False
    armed: bool = False


@dataclass(frozen=True)
class InputMode:
    """Backend-local mode identity; names never imply command semantics."""
    id: str
    label: str
    timeout_s: float = 2.
    fallback: str = None
    requires_stationary: bool = False
    stop_action: str = 'halt'
    role: str = 'input'



class RobotAdapter(ABC):
    id: str
    label: str
    joint_count: int
    state_topics: FrozenSet[str]

    @abstractmethod
    def telemetry(self, latest, target, now):
        """Decode hardware feedback into q/dq/faults/fresh/valid/upright fields."""

    @abstractmethod
    def safe(self, telemetry):
        """Robot-specific admission thresholds; never infer from model success."""

    @abstractmethod
    def guard(self, owned_pid=None):
        """Read-only live control-owner and transport readiness checks."""

    def ingest(self, topic, value, now):
        """Optional feedback-health messages (e.g. redundant receiver status)."""

    def feedback_ready(self, latest, now):
        return True

    def feedback_status(self, latest, now):
        return {}

    def service_units(self, root, config):
        raise ValueError("No service installation for "+self.id)

    def environment_template(self, root):
        return ""

    @abstractmethod
    def connection(self):
        """Return a console connection adapter; no side effects on construction."""


class WBCBackend(ABC):
    id: str
    label: str
    compatible_robots: FrozenSet[str]
    capabilities: FrozenSet[str]
    prepare_seconds = 3
    handoff_seconds = 1
    prepare_timeout = 150
    handoff_timeout = 12
    max_speed = 5.0
    supported_inputs = frozenset()

    modes = ()
    initial_mode = None

    def mode_spec(self, mode):
        for spec in self.modes:
            if spec.id == mode:
                return spec
        raise ValueError('Unsupported input mode: '+str(mode))

    requires_protected_output = False
    supports_input_calibration = False

    def calibrate_input(self, gateway):
        raise ValueError('Backend does not support input calibration')

    def tracking_status(self, gateway):
        """Optional backend input readiness for the tracking UI."""
        return None

    def initial_mode_ready(self, gateway, now):
        """Additional measured confirmation before startup becomes active."""
        return True

    def prepare_mode(self, gateway, mode):
        """Validate backend inputs before entry, including initial policy start."""

    def mode_entered(self, gateway, mode):
        """Reset adapter-local input state after a requested transition."""

    def mode_failure(self, gateway, now):
        """Return an input failure reason, or None. OM owns fallback/stop."""
        return None

    def mode_complete(self, gateway, feedback):
        return True

    def mode_confirmed(self, gateway):
        """Release transition-only adapter resources after fresh confirmation."""

    def command_allowed(self, gateway):
        return False

    def accept_command(self, gateway, command, now):
        raise ValueError('Backend mode does not accept these commands')

    def command_tick(self, gateway, telemetry, now):
        """Generate backend-local input. Transport still uses protected output."""
        gateway.last_packet = None

    def stop_input(self, gateway):
        """Cancel adapter-local teleoperation input without changing authority."""

    def replay_return(self, replay):
        """Request a backend-defined controlled exit; never assume Planner."""
        raise ValueError('Backend has no controlled replay return')

    @abstractmethod
    def baseline(self, robot):
        """Reference joint positions in the selected robot's hardware ordering."""

    @abstractmethod
    def launch_spec(self, robot):
        """Prepare launch arguments; called only after explicit posture preparation."""

    @abstractmethod
    def progress(self, text):
        """Decode backend-specific progress into BackendProgress."""

    @abstractmethod
    def decode_status(self, topic, value):
        """Return normalized {mode, playing} or None for unrelated messages."""

    @abstractmethod
    def transport(self, gateway, robot):
        """Create the backend command/feedback transport, without starting it."""

    def feedback_safe(self, robot, telemetry):
        """Apply the installed backend/robot pair's feedback admission policy."""
        return robot.safe(telemetry)

    supports_reference_replay = False
    supports_recording = False

    def validate_replay_environment(self, environment):
        """Read-only backend preflight; OM separately requires protected execution."""
        raise ValueError('Backend does not support reference replay: '+self.id)

    def replay_launch_environment(self, path):
        """Child-only configuration for the backend-owned replay endpoint."""
        raise ValueError('Backend does not support reference replay: '+self.id)

    def reference_replay(self, gateway, path):
        """Create an executor using gateway authority and protected output only."""
        raise ValueError('Backend does not support reference replay: '+self.id)

    def recording_status(self, gateway, context):
        """Actual execution evidence, before OM's final feedback/authority checks.

        Unsupported recording fails closed. A reference sent to a controller is
        not evidence that the controller consumed it or committed its output.
        """
        return dict(record_ready=False, contract_sha256=None, session_id=None,
                    reason='recording_not_supported')

    def installer(self, robot):
        """Return a pair-specific setup entrypoint, or reject before any mutation."""
        raise ValueError("No installer for "+robot.id+"/"+self.id)

    def pose_reader(self, input_id, path):
        raise ValueError('Backend does not support input: '+input_id)

    def protection_output(self, topic, value, session, received_at):
        """Optional OutputEvidence from validated, newly accepted WBC commands.

        Adapter must bind evidence to this run, reject replays and preserve
        trustworthy receipt time. Ordinary mode/debug messages are insufficient.
        None explicitly means command-stall monitoring is unavailable.
        """
        return None

    def prepare_time_block(self):
        """Fast admission check for time-limited starts. Never interrupts a hold."""
        return ''

    def physical_prepare_block(self):
        """Read-only launch preflight at startup, outside the feedback loop."""
        return ''

    def validate_runtime_assets(self):
        """Optional read-only asset admission before launching a controller."""

    def validate_switch(self):
        """Read-only destination check before restarting an idle runtime."""
        self.validate_runtime_assets()

    def checked_launch_spec(self, spec):
        """Optional child-side preflight wrapper; never block the runtime lock."""
        return spec


# Existing adapters keep their import while new integrations use WBCBackend.
S0Backend = WBCBackend


class TrackingInput(ABC):
    id: str
    label: str

    def preview_script(self):
        """Optional trusted input-specific browser preview, without control actions."""
        return None

    @abstractmethod
    def status(self):
        """Receive-only overview, never robot admission or control authority."""

    @abstractmethod
    def skeleton(self):
        """Optional diagnostic skeleton; no retargeting or robot commands."""
