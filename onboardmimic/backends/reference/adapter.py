"""WBC registration uses no inference imports and never creates a motor writer."""
import math
from onboardmimic.core.contracts import BackendProgress, InputMode
from onboardmimic.core.standing_pose import StandingPoseBackend


class ReferenceBackend(StandingPoseBackend):
    compatible_robots = frozenset(('unitree_g1',))
    supported_inputs = frozenset(('pico',))
    supports_input_calibration = True
    requires_protected_output = True
    # Policy standing is confirmed from live stability, not joint target error.
    standing_position_tolerance_rad = None
    joint_speed_limit_rad_s: float
    handoff_timeout = 15
    modes = (InputMode('planner', '站立', timeout_s=30., stop_action='hold', role='standing'),
             InputMode('pose', 'Pose', timeout_s=30., fallback='planner', requires_stationary=True, stop_action='fallback'))

    def feedback_safe(self, robot, telemetry):
        return robot.safe(telemetry, speed_limit_rad_s=self.joint_speed_limit_rad_s)

    def standing_reference(self, gateway):
        return dict(mode='planner')

    def pose_input_ready(self, gateway):
        return bool(gateway.pose_reader and gateway.pose_reader.snapshot()['ready'])

    def standing_confirmed(self, gateway, now):
        # Only admission/mode completion requires a quiet stance. Active balance
        # corrections must not be treated as a lost controller.
        return (self.standing_failure(gateway, now) is None
                and gateway.telemetry().get('max_speed_rad_s', 99) < .6)

    def standing_failure(self, gateway, now):
        sample = gateway.policy_feedback
        if not sample:
            return '站立策略执行反馈缺失，已请求保护退出'
        age = now-sample[0]
        if not 0 <= age < .1:
            return f'站立策略执行反馈过期（{age*1000:.1f} ms），已请求保护退出'
        value = sample[1]
        if (value.get('mode') != 'planner' or value.get('playing') is not True
                or value.get('transition_complete') is not True):
            return ('站立策略状态异常（mode=%s, playing=%s, transition_complete=%s），已请求保护退出'
                    % (value.get('mode'), value.get('playing'), value.get('transition_complete')))
        reference, target = value.get('reference_qpos', []), value.get('q_target', [])
        telemetry = gateway.telemetry()
        measured = telemetry.get('q', [])
        if (len(reference) != 36 or len(target) != 29 or len(measured) != 29
                or not all(type(v) in (int, float) and math.isfinite(v)
                           for row in (reference, target, measured) for v in row)):
            return '站立参考、策略目标或关节反馈数据无效，已请求保护退出'
        if not gateway.feedback_ready():
            return '站立时真机反馈未就绪，已请求保护退出'
        if not gateway.feedback_safe(telemetry):
            return '站立时真机反馈安全检查未通过，已请求保护退出'
        if not telemetry.get('upright'):
            return '站立时身体倾斜超出直立范围，已请求保护退出'
        error = max(abs(a-b) for a,b in zip(reference[7:],gateway.baseline))
        if error >= .001:
            return f'站立参考未归位（参考误差 {error:.4f} rad），已请求保护退出'
        return None

    def mode_failure(self, gateway, now):
        if gateway.input_mode == 'pose' and gateway.policy_feedback:
            at, status = gateway.policy_feedback
            if (0 <= now-at < .1 and status.get('mode_request_epoch') == gateway.epoch
                    and status.get('requires_reentry')):
                return '参考流中断，已请求返回站立'
        return super().mode_failure(gateway, now)

    def mode_complete(self, gateway, feedback):
        # A previous transition cannot acknowledge a newer operator request.
        return (feedback.get('mode_request_epoch') == gateway.epoch
                and super().mode_complete(gateway, feedback))

    def progress(self, text):
        return BackendProgress(preparing='OM_WBC_LOADING' in text,
            prepared='OM_WBC_PREPARED' in text, active='OM_WBC_ACTIVE' in text)

    def decode_status(self, topic, value):
        return value if topic == self.id+'/status' and isinstance(value, dict) else None

    def calibrate_input(self, gateway):
        if not self.supports_input_calibration:
            return super().calibrate_input(gateway)
        if not gateway.pose_reader: raise ValueError('Tracking receiver not configured')
        gateway.pose_reader.calibrate()

    def transport(self, gateway, robot):
        from .transport import Transport
        return Transport(gateway, robot, self.channel_port)
