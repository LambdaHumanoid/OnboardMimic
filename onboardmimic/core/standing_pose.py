"""Standing standby for a WBC with a Pose model and no locomotion Planner.

The adapter produces the standing reference; its transport must use the same
protected writer as Pose. This template never writes motor commands itself.
"""
from abc import abstractmethod
import math
from .contracts import WBCBackend, InputMode


class StandingPoseBackend(WBCBackend):
    capabilities = frozenset(('pose',))
    # Keep the UI slot/legacy action; this mode does not imply a Planner model.
    modes = (InputMode('planner', '站立', stop_action='hold', role='standing'),
             InputMode('pose', 'Pose', fallback='planner', requires_stationary=True,
                       stop_action='fallback'))
    initial_mode = 'planner'

    @property
    @abstractmethod
    def standing_position_tolerance_rad(self):
        """Validated standing joint tolerance for this WBC/body pair."""

    @abstractmethod
    def standing_reference(self, gateway):
        """Return a backend-local reference for its protected standing controller."""

    @abstractmethod
    def pose_input_ready(self, gateway):
        """Whether fresh valid input is available for entering/continuing Pose."""

    def tracking_status(self, gateway):
        ready = bool(self.pose_input_ready(gateway))
        return dict(ready=ready, reason='' if ready else '人体追踪姿态尚未就绪')

    def command_allowed(self, gateway):
        return False

    def standing_confirmed(self, gateway, now):
        sample = gateway.policy_feedback
        if not sample or not 0 <= now-sample[0] < .25:
            return False
        value = sample[1]
        if value.get('mode') != 'planner' or value.get('playing') is not True:
            return False
        telemetry = gateway.telemetry()
        q = telemetry.get('q', [])
        tolerance = self.standing_position_tolerance_rad
        return bool(type(tolerance) in (int, float) and math.isfinite(tolerance) and tolerance > 0
            and gateway.feedback_safe(telemetry) and gateway.feedback_ready()
            and telemetry.get('upright') and telemetry.get('max_speed_rad_s', 99) < .6
            and len(q) == len(gateway.baseline)
            and all(type(v) in (int, float) and math.isfinite(v) and abs(v-target) <= tolerance
                    for v, target in zip(q, gateway.baseline)))

    def initial_mode_ready(self, gateway, now):
        return self.standing_confirmed(gateway, now)

    def prepare_mode(self, gateway, mode):
        # Standing must work without a human tracking stream.
        if mode == 'pose' and not self.pose_input_ready(gateway):
            raise ValueError('人体追踪姿态尚未就绪')

    def mode_complete(self, gateway, feedback):
        if gateway.input_mode == 'planner':
            return self.standing_confirmed(gateway, gateway.clock())
        return feedback.get('transition_complete') is True

    def mode_failure(self, gateway, now):
        if gateway.input_mode == 'pose' and not self.pose_input_ready(gateway):
            return '人体追踪断流，已请求返回站立；需手动重新进入 Pose'
        if gateway.input_mode == 'planner' and not gateway.mode_pending:
            return self.standing_failure(gateway, now)
        return None

    def standing_failure(self, gateway, now):
        """Runtime health gate; balancing policies override the settled-pose test."""
        if not self.standing_confirmed(gateway, now):
            return '站立保持未确认，已请求保护退出'
        return None

    def command_tick(self, gateway, telemetry, now):
        if gateway.input_mode == 'planner':
            gateway.last_packet = self.standing_reference(gateway)
            if self.standing_confirmed(gateway, now):
                gateway.still_since = now if gateway.still_since is None else gateway.still_since
            else:
                gateway.still_since = None
        else:
            gateway.last_packet = None
            gateway.still_since = None
