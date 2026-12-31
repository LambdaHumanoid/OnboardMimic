"""Anchor 1 registration and protected launch."""
import os
import logging
import sys
from onboardmimic.core.contracts import LaunchSpec, InputMode
from . import end_effector, skydive
from onboardmimic.backends.reference.adapter import ReferenceBackend
from . import resources
from .controller import ButtonEdge


class AnchorBackend(ReferenceBackend):
    default_speed = .3
    modes = ReferenceBackend.modes + (InputMode('skydive', 'SkyDive', timeout_s=3.,
        fallback='planner', stop_action='fallback', requires_stationary=True),)
    page_status = staticmethod(skydive.status)
    submit_page_action = staticmethod(skydive.submit)

    def transport(self, gateway, robot):
        transport = super().transport(gateway, robot)
        if gateway.physical and os.environ.get('OM_SONIC_NATIVE_RECEIVER') == '1':
            from ..sonic.native.receiver import Receiver
            from .recording import AnchorJoin
            receiver = Receiver.from_environment()
            receiver.join = AnchorJoin()
            gateway.native_consumption = receiver
        gateway.hands = end_effector.create(gateway, transport.stop)
        if gateway.hands is not None:
            gateway.hands.worker.start()
        return transport

    def mode_entered(self, gateway, mode):
        self.button_edge.reset()
        gateway.page_command = skydive.initial() if mode == 'skydive' else None

    def mode_failure(self, gateway, now):
        if gateway.input_mode == 'skydive' and not gateway.mode_pending:
            t = gateway.telemetry()
            feedback_ok = bool(skydive.feedback(gateway))
            if not feedback_ok or not skydive.within_tilt(t):
                angle = t.get('tilt_deg')
                at, status = gateway.policy_feedback or (None, {})
                # The monitor writes this snapshot outside the control loop.
                gateway.mode_incident = dict(
                    event='skydive_fallback', at=now, action=(gateway.page_command or {}).get('action'),
                    tilt_deg=angle, limit_deg=skydive.TILT_LIMIT_DEG, feedback_ok=feedback_ok,
                    feedback_age_ms=(now-at)*1000 if at is not None else None,
                    mode=status.get('mode'), playing=status.get('playing'),
                    epoch_matches=status.get('mode_request_epoch') == gateway.epoch)
                if not feedback_ok:
                    return 'SkyDive 策略反馈异常，已请求返回站立'
                if angle is None:
                    return 'SkyDive 躯干倾角不可用，已请求返回站立'
                return f'SkyDive 躯干倾角达到回站立阈值（{angle:.1f}° / {skydive.TILT_LIMIT_DEG:g}°）'
        return super().mode_failure(gateway, now)

    id = 'anchor1'
    label = 'Anchor 1'
    channel_port = 16806
    supports_recording = True
    supports_reference_replay = True

    def validate_replay_environment(self, environment):
        if environment.get('OM_SONIC_NATIVE_RECEIVER') != '1':
            raise ValueError('Anchor replay requires protected output telemetry')

    def replay_launch_environment(self, path):
        return dict(OM_ANCHOR_TOKEN_REPLAY='1')

    def reference_replay(self, gateway, path):
        from .replay import AnchorReplay
        return AnchorReplay(gateway, path)

    def replay_return(self, replay):
        return replay.return_to_planner()

    supports_input_calibration = False

    def recording_status(self, gateway, context):
        receiver = getattr(gateway, 'native_consumption', None)
        if receiver:
            value = receiver.status(context)
            if context['input_mode'] == 'replay':
                value.update(record_ready=False, reason='replay_active')
            return value
        return dict(record_ready=False, reason='native_telemetry_not_enabled',
                    contract_sha256=None, session_id=None)
    joint_speed_limit_rad_s = resources.MEASURED_SPEED_LIMIT_RAD_S

    def __init__(self):
        super().__init__()
        self._admitted_config = None
        self.walk_session = 0
        if resources.planner_available():
            self.capabilities = self.capabilities | {'planner'}
            self.max_speed = .5
            self.modes = (InputMode('planner','Planner',timeout_s=30.,stop_action='hold'),*self.modes[1:])
        self.shortcut_enabled = True
        self.button_edge = ButtonEdge()

    def command_allowed(self, gateway):
        return 'planner' in self.capabilities and gateway.input_mode == 'planner'

    def standing_confirmed(self, gateway, now):
        return (super().standing_confirmed(gateway,now)
                and ('planner' not in self.capabilities or not gateway.lease.owner)
                and not gateway.policy_feedback[1].get('locomotion_active'))

    def accept_command(self, gateway, command, now):
        if not self.command_allowed(gateway) or command.get('speed', gateway.lease.default_speed) not in (.3,.4,.5):
            raise ValueError('Anchor Planner 速度 / speed: 0.3, 0.4, 0.5 m/s')
        lease = gateway.lease
        if now >= lease.deadline:
            lease.stop()
        new = not lease.owner
        if new and not self.standing_confirmed(gateway,now):
            raise ValueError('请先等待站稳 / Wait for stable standing')
        lease.accept(command,now)
        if new:
            self.walk_session += 1
            gateway.mode_error = ''
        gateway.still_since = None

    def locomotion(self, gateway, now):
        lease = gateway.lease
        if (self.command_allowed(gateway) and gateway.phase=='active' and not gateway.mode_pending
                and lease.owner and now < lease.deadline):
            return dict(session=self.walk_session, deadline=lease.deadline, move=lease.move,
                        turn=lease.turn, speed=lease.speed)

    def configure_shortcut(self, enabled):
        self.shortcut_enabled = enabled
        self.button_edge.reset()

    def command_tick(self, gateway, telemetry, now):
        walk = None
        if 'planner' in self.capabilities:
            walk = self.locomotion(gateway,now)
            if not walk:
                gateway.lease.stop()
            status = (gateway.policy_feedback or (None,{}))[1]
            if status.get('planner_error') and status.get('failed_walk') == self.walk_session:
                gateway.mode_error = status['planner_error']
        super().command_tick(gateway, telemetry, now)
        if walk:
            gateway.last_packet['locomotion'] = walk
        if not self.shortcut_enabled or not gateway.pose_reader:
            return
        selection = getattr(gateway, 'backend_selection', None)
        replay = getattr(gateway, 'reference_replay', None)
        if (gateway.phase != 'active' or gateway.mode_pending or gateway.lease.owner
                or gateway.input_mode not in ('planner', 'pose')
                or (selection and selection.pending) or (replay and replay.busy)):
            self.button_edge.reset()
            return
        sample = gateway.pose_reader.button()
        if not self.button_edge.update(sample, gateway.epoch, gateway.clock()):
            return
        mode = 'planner' if gateway.input_mode == 'pose' else 'pose'
        try:
            gateway.select_local_mode(mode, sample['valid_until'])
        except ValueError as exc:
            gateway.mode_error = str(exc)
            logging.getLogger('control_audit').info('PICO X rejected %s: %s', mode, exc)
        else:
            logging.getLogger('control_audit').info('PICO X requested %s', mode)

    def baseline(self, robot):
        return resources.parameters()['default_angles']

    def validate_runtime_assets(self):
        return resources.validate()

    def validate_switch(self):
        if self.physical_prepare_block():
            raise ValueError('Anchor 1 安装自检未通过，请重新运行安装检查 / Repeat Anchor 1 installation checks')

    def physical_prepare_block(self):
        self._admitted_config = None
        try:
            self._admitted_config = resources.require_physical(return_config=True)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            logging.getLogger('control_audit').warning('Anchor 1 installation check failed: %s', exc)
            return 'Anchor 1 安装自检未通过，请重新运行安装检查。'
        return ''

    def launch_spec(self, robot):
        # The gateway lock also protects the transport heartbeat. Only compare
        # the manifest here. The runner rehashes all assets before opening I/O.
        if self._admitted_config is None or self._admitted_config != resources.config():
            raise ValueError('Anchor 1 安装配置未验证或已变更，请重新加载后台 / Reload the Anchor runtime')
        interpreter = self._admitted_config.get('python', sys.executable)
        return LaunchSpec([interpreter, '-m', 'onboardmimic.backends.anchor1.runner',
            '--model', self.id, '--channel-port', str(self.channel_port),
            '--output-port', str(robot.command_udp_port)], resources.ROOT.parents[2],
            dict(os.environ, OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', OM_WBC_CHANNEL_KEY=self.channel_key))

    def tracking_status(self, gateway):
        if not gateway.pose_reader:
            return super().tracking_status(gateway)
        snapshot = gateway.pose_reader.snapshot()
        button = gateway.pose_reader.button()
        return dict(ready=snapshot['ready'], reason=snapshot['reason'],
                    mode_shortcut=dict(enabled=self.shortcut_enabled,
                                       fresh=bool(button and gateway.clock() <= button['valid_until'])))

    def pose_reader(self, input_id, path):
        if input_id != 'pico':raise ValueError('Anchor 1 input must be PICO')
        from .reference import Reference
        return Reference(path)

    @staticmethod
    def inference_reference(packet):
        return packet
