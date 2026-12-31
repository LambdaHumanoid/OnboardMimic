"""Read-only Anchor policy evidence, joined with OM's protected DDS writer."""
import logging
import os
from pathlib import Path
import secrets
import time

from ..sonic.native.consumption import (NativeJoin, HW_JOINTS, RAW_TOPIC, digest,
                                        fingerprint, integer, vector)
from . import resources

MODES = ('planner', 'pose', 'skydive')
BOUNDARY = 'protected_writer_dds_publish_returned_not_motor_execution'
WIDTHS = dict(q=29, dq=29, effort=29, motor_error=29, imu_quaternion=4,
              imu_angular_velocity=3, imu_acceleration=3, torso_imu_quaternion=4,
              torso_imu_angular_velocity=3, torso_imu_acceleration=3)
TENSORS = dict(encoder_input=327, decoder_input=1319, action=29, clipped_action=29,
               feedback_reconstructed_near=180, feedback_selected_near=180, feedback_error=144)


def manifest():
    cfg = resources.config()
    files = cfg['files']
    root = 'policy/'+resources.MODEL+'/'
    artifacts = dict(native_executable=resources.sha256(Path('/proc/self/exe')),
                     policy_executable=files[cfg['binary']], configuration=files[cfg['bound_config']],
                     encoder=files[root+'encoder.onnx'], decoder=files[root+'decoder.onnx'],
                     model_xml=files[root+'g1_29dof_validated_v1.xml'])
    for name in resources.engine_files(cfg['binary'], cfg.get('planner')):
        artifacts[Path(name).name] = files[name]
    return dict(schema='om.anchor1.feedback.v1', artifacts=artifacts, parameters=resources.parameters())


def make_spec(native, bridge):
    if (native['schema'] != 'om.anchor1.feedback.v1' or
            bridge['schema'] != 'onboardmimic.sonic.bridge-manifest' or bridge['schema_version'] != 2
            or bridge['protected_writer'] is not True):
        raise ValueError('Invalid Anchor or bridge manifest')
    artifacts = dict(native['artifacts'], bridge_executable=bridge['artifacts']['bridge_executable'])
    for name in ('native_executable','policy_executable','configuration','encoder','decoder','model_xml','bridge_executable'):
        digest(artifacts[name])

    def field(name, size, unit):
        f = dict(shape=[size], dtype='int64' if name=='motor_error' else 'float32',
                 frame='unitree_g1' if size==29 else 'anchor1', semantic=name, unit=unit)
        if size == 29:
            f['joint_names'] = HW_JOINTS
        return f

    units = dict(q='rad', dq='rad/s', effort='Nm', tau='Nm', kp='Nm/rad', kd='Nm/(rad/s)')
    return dict(schema='onboardmimic.lab.controller-spec', schema_version=2,
                backend_id='anchor1', robot_id='unitree_g1', execution_id=resources.MODEL,
                clock='same_host_monotonic_ns', period_ns=20000000, max_gap_ns=40000000,
                reference_space='anchor1.feedback_v1.token', error_source='reference',
                reference={'motion_token':field('motion_token',64,'latent')},
                state={k:field(k,v,units.get(k,'rad/s' if 'velocity' in k else
                        'm/s^2' if 'acceleration' in k else 'unitless')) for k,v in WIDTHS.items()},
                control_output={k:field(k,29,units[k]) for k in ('q','dq','kp','kd','tau')},
                artifacts=artifacts, loaded_parameters=native['parameters'],
                record_modes=list(MODES), recording_policy='actual_decoder_consumption',
                control_output_boundary=BOUNDARY, physical_source=bridge['physical'],
                test_fixture=bool(native.get('test_fixture') or bridge.get('test_fixture')))


class AnchorJoin(NativeJoin):
    make_spec = staticmethod(make_spec)
    publish_on_demand = True

    @staticmethod
    def decode_native(payload):
        import msgpack
        return msgpack.unpackb(payload, raw=False)

    def _join(self, a, mapping, commit, now):
        at, finished = integer(a['at_ns'],1), integer(a['finished_ns'],1)
        sent, written = integer(mapping['send_ns'],1), integer(commit['at_ns'],1)
        if not (a['generation']==mapping['generation']==self.generation==commit['generation']==self.writer_generation
                and commit['authority'] is True and a['send_ns']==sent==commit['send_ns']
                and a['stream']==mapping['stream'] and a['seq']==mapping['seq']
                and 0 <= a['mode'] < len(MODES) and at <= finished <= sent <= written <= now
                and now-at <= 250000000 and written-sent <= 50000000
                and a['command']==commit['command']):
            return None
        state, policy = a['state'], a['policy']
        for k,n in WIDTHS.items(): vector(state[k],n)
        for k,n in TENSORS.items(): vector(policy[k],n)
        for k in self.spec['control_output']: vector(commit['command'][k],29)
        vector(policy['token'],64)
        decoder = policy['decoder_input']
        replay = a.get('replay')
        reconstructed = replay is not None and replay['phase'] != 'planner'
        if replay is not None:
            integer(replay['run'],1)
            integer(replay['frame'])
            if (a['mode'] != 0 or replay['phase'] not in ('entering','playing','returning','planner')
                    or replay['scheduled_frame'] is not (replay['phase']=='playing')):
                return None
        if (decoder[-1]!=int(not reconstructed) or decoder[:64]!=policy['token']
                or (any(decoder[64:388]) if reconstructed else decoder[64:388]!=policy['encoder_input'][3:])
                or any(state['motor_error']) or not 0<=at-a['feedback_ns']<50000000
                or not 0<=at-a['torso_ns']<100000000 or policy['tick']+1!=a['index']):
            return None
        session = fingerprint(dict(native=self.sessions['native'], native_generation=self.generation,
                                   writer=self.sessions['bridge'], writer_generation=self.writer_generation))
        return dict(contract_sha256=self.contract,session_id=session,index=a['index'],
                    timestamp_monotonic_ns=at,timestamp_realtime_ns=integer(a['realtime_ns'],1),
                    feedback_ns=a['feedback_ns'],torso_ns=a['torso_ns'],state=state,
                    reference_id=session+':'+str(a['index']),reference_evidence='consumed',
                    reference=dict(motion_token=policy['token']),native_mode=a['mode'],token_source='replay' if reconstructed else 'encoder',replay=replay,
                    policy={k:policy[k] for k in TENSORS},inference_finished_monotonic_ns=finished,
                    published_monotonic_ns=now,control_output=commit['command'],
                    output_commit=dict(boundary=BOUNDARY,timestamp_monotonic_ns=written,
                                       stream=mapping['stream'],sequence=mapping['seq'],generation=commit['generation']))


class Publisher:
    """Bounded nonblocking local PUB. No camera, disk or acknowledgements in the WBC."""
    def __init__(self, ctx, port):
        import msgpack, zmq
        self.pack = msgpack.packb
        self.flags = zmq.DONTWAIT
        self.session = secrets.token_hex(16)
        self.sequence = 0
        self.serialization_drops = 0
        self.metadata = manifest()
        self.socket = ctx.socket(zmq.PUB)
        try:
            self.socket.setsockopt(zmq.SNDHWM, 16)
            self.socket.bind('tcp://127.0.0.1:'+str(int(port)))
        except Exception:
            self.close()
            raise

    def close(self):
        self.socket.close(0)

    def send(self, **event):
        self.sequence += 1
        event.update(native_session=self.session, publication_sequence=self.sequence,
                     serialization_drops=self.serialization_drops,
                     published_monotonic_ns=time.monotonic_ns())
        self.socket.send_multipart([RAW_TOPIC,self.pack(event,use_bin_type=True)],flags=self.flags)

    def submit(self, result, body, command, mode, feedback_at, at, wall, finished, stream, seq, sent, target, kp, kd):
        try:
            if not self.sequence or result['tick']%25==0:
                self.send(kind='manifest',manifest=self.metadata)
            motors = body['motor_state'][:29]
            state = {field:[m[k] for m in motors] for field,k in
                     [('q','q'),('dq','dq'),('effort','tau_est'),('motor_error','motorstate')]}
            for prefix,imu in (('imu_',body['imu_state']),('torso_imu_',command['torso_imu'])):
                for field,key in (('quaternion','quaternion'),('angular_velocity','gyroscope'),('acceleration','accelerometer')):
                    state[prefix+field] = imu[key]
            output = dict(q=target.astype('float32').tolist(),kp=kp.astype('float32').tolist(),
                          kd=kd.astype('float32').tolist(),dq=[0.]*29,tau=[0.]*29)
            identity = dict(stream=stream,seq=seq,send_ns=sent,index=result['tick']+1,
                            generation=command['protection_status']['generation'])
            self.send(kind=0,**identity,at_ns=at,realtime_ns=wall,finished_ns=finished,
                      feedback_ns=int(feedback_at*1e9),torso_ns=int(command['secondary_feedback_at']*1e9),
                      timing=dict(scope='anchor_policy'),
                      mode=MODES.index(mode),replay=result.get("replay"),command=output,inference_ok=True,command_ok=True,
                      policy={k:result[k] for k in (*TENSORS,'token','tick')}, state=state)
            self.send(kind=1,**identity)
        except Exception:
            # A malformed/dropped row stays missing. The next index shows the gap.
            self.serialization_drops += 1


def open_publisher(ctx):
    try:
        return Publisher(ctx, os.environ.get('OM_SONIC_NATIVE_TELEMETRY_PORT','16689'))
    except Exception:
        logging.getLogger(__name__).exception('Anchor recording transport unavailable')
        return None
