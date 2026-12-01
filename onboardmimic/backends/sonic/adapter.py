"""SONIC controller integration; no hardware I/O during discovery."""
import json
import os
from pathlib import Path
from onboardmimic.core.contracts import S0Backend, LaunchSpec, BackendProgress

DEPLOY = Path(__file__).resolve().parent/'deploy'
RESOURCES = DEPLOY/'onboard'


def controller_args(root, interface, robot=None, model='release'):
    from .variants import variant, gain_profile
    policy = variant(model)['directory']
    from onboardmimic.core.paths import ROOT
    # root is the backend resource directory, retained for diagnostic callers.
    deploy = Path(root).parent
    return [str(deploy/'target/release/g1_deploy_onnx_ref'), interface,
        policy+'/model_decoder.onnx', 'reference/example/',
        '--obs-config',policy+'/observation_config.yaml',
        '--encoder-file',policy+'/model_encoder.onnx',
        '--joint-measured-speed-limit',str(variant(model)['speed_limit_rad_s']),
        '--motor-gains-json',json.dumps(gain_profile(model), allow_nan=False, separators=(',', ':')),
        '--planner-file','planner/target_vel/V2/planner_orin_compatible.onnx',
        '--input-type','zmq_manager','--output-type','zmq','--hand-type','none',
        '--zmq-host','127.0.0.1','--zmq-port','16686','--zmq-out-port','16687',
        '--zmq-robot-ip','127.0.0.1','--zmq-robot-state-port',str(robot.state_port if robot else 16660),
        '--zmq-robot-cmd-port',str(robot.command_port if robot else 16661),
        '--zmq-robot-lowcmd-udp-port',str(robot.command_udp_port if robot else 16663)]


class SonicBackend(S0Backend):
    id = 'sonic'
    label = 'SONIC'
    compatible_robots = frozenset(('unitree_g1',))
    capabilities = frozenset(('planner','pose'))
    supported_inputs = frozenset(('pico',))

    def initialize_model_selection(self):
        from .variants import load_selection
        self.selected_model = load_selection()

    @property
    def joint_speed_limit_rad_s(self):
        from .variants import variant
        return variant(getattr(self, 'selected_model', 'release'))['speed_limit_rad_s']

    def feedback_safe(self, robot, telemetry):
        return robot.safe(telemetry, speed_limit_rad_s=self.joint_speed_limit_rad_s)

    def model_status(self):
        from .variants import describe
        return describe(DEPLOY, getattr(self, 'selected_model', 'release'))

    def select_model(self, value):
        from .variants import variant, installed, save_selection
        variant(value)
        if not installed(DEPLOY, value):
            raise ValueError('SONIC 模型尚未安装或验证')
        save_selection(value)
        self.selected_model = value

    def installer(self, robot):
        if robot.id not in self.compatible_robots:
            return super().installer(robot)
        from .setup import main
        return main

    def baseline(self, robot):
        return json.loads((RESOURCES/'baseline_q.json').read_text())

    def launch_spec(self, robot):
        interface, hardware_env = robot.controller_environment()
        env = dict(os.environ, SONIC_SIM_GESTURES='0', HAND_TYPE='none', **hardware_env)
        env.pop('SONIC_LOWCMD_ZMQ_FALLBACK',None)
        model = getattr(self, 'selected_model', 'release')
        return LaunchSpec(controller_args(RESOURCES,interface,robot,model),DEPLOY,env)

    def validate_runtime_assets(self):
        from .runtime_assets import validate_caches
        return validate_caches(DEPLOY, model=getattr(self, 'selected_model', 'release'))

    def checked_launch_spec(self, spec):
        import sys
        return LaunchSpec([sys.executable, str(Path(__file__).with_name('runtime_assets.py')),
                           str(DEPLOY), '--model', getattr(self, 'selected_model', 'release')] + spec.argv, spec.cwd, spec.env)

    def progress(self, text):
        return BackendProgress(preparing='[LowCmd TX] transport=' in text,
            prepared='Init Done' in text, active='Bumpless policy handoff complete' in text,
            armed='CONTROL armed' in text)

    def decode_status(self, topic, value):
        if topic != 'g1_debug' or not isinstance(value,dict):
            return None
        encoder = value.get('encoder_mode')
        return dict(mode='pose' if encoder == 2 else 'planner' if encoder in (0,1) else None,
                    playing=value.get('play') is True, pose_entry_progress=value.get('pose_entry_progress'))

    def reference_replay(self, gateway, path):
        from .native.replay import Replay
        return Replay(gateway,path)

    def transport(self, gateway, robot):
        from .transport import Transport
        return Transport(gateway,state_port=robot.state_port)

    def pose_reader(self, input_id, path):
        if input_id != 'pico':
            return super().pose_reader(input_id,path)
        from .pico.pose_reader import PoseReader
        return PoseReader(path)
