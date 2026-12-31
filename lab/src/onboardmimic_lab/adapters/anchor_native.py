"""Anchor feedback v1 validation and LeRobot columns. Independent of OM and model SDK."""
from copy import deepcopy
from ..contracts import fields, integer, sha256, tensor

PROFILE = 'anchor1_feedback_v1'
BOUNDARY = 'protected_writer_dds_publish_returned_not_motor_execution'
MODES = ['planner','pose','skydive']
STATE = dict(q=29,dq=29,effort=29,motor_error=29,imu_quaternion=4,imu_angular_velocity=3,
             imu_acceleration=3,torso_imu_quaternion=4,torso_imu_angular_velocity=3,torso_imu_acceleration=3)
POLICY = dict(encoder_input=327,decoder_input=1319,action=29,clipped_action=29,
              feedback_reconstructed_near=180,feedback_selected_near=180,feedback_error=144)


def validate_spec(value):
    spec = deepcopy(value)
    expected = dict(schema='onboardmimic.lab.controller-spec',schema_version=2,
                    backend_id='anchor1',robot_id='unitree_g1',execution_id='anchor_1_release_v0',
                    clock='same_host_monotonic_ns',period_ns=20000000,max_gap_ns=40000000,
                    reference_space='anchor1.feedback_v1.token',error_source='reference',
                    record_modes=MODES,recording_policy='actual_decoder_consumption',
                    control_output_boundary=BOUNDARY)
    if any(spec.get(k)!=v for k,v in expected.items()):
        raise ValueError('Unsupported Anchor 1 controller contract')
    for k in ('physical_source','test_fixture'):
        if type(spec[k]) is not bool: raise ValueError('Invalid Anchor source')
    for k in ('native_executable','policy_executable','configuration','encoder','decoder','model_xml','bridge_executable'):
        sha256(spec['artifacts'][k])
    for digest in spec['artifacts'].values():sha256(digest)
    for group,widths in [('state',STATE),('reference',dict(motion_token=64)),
                         ('control_output',dict.fromkeys(('q','dq','kp','kd','tau'),29))]:
        desc = fields(spec[group])
        if set(desc)!=set(widths):raise ValueError('Invalid Anchor fields')
        for k,n in widths.items():
            if desc[k]['shape']!=[n] or desc[k]['dtype']!=('int64' if k=='motor_error' else 'float32'):
                raise ValueError('Invalid Anchor field '+k)
            if n==29 and desc[k]['joint_names']!=spec['state']['q']['joint_names']:
                raise ValueError('Anchor joint order mismatch')
    return spec


def validate_sample(s,spec):
    p = s['policy']
    if set(p)!=set(POLICY):raise ValueError('Missing Anchor policy evidence')
    for k,n in POLICY.items(): tensor(p[k],[n])
    d = p['decoder_input']
    if (s['reference_evidence']!='consumed' or s['token_source']!='encoder' or
            integer(s['native_mode'],'mode')>=len(MODES) or d[-1]!=1 or
            d[:64]!=s['reference']['motion_token'] or d[64:388]!=p['encoder_input'][3:] or
            any(type(e) is not int or e for e in s['state']['motor_error'])):
        raise ValueError('Anchor inference evidence mismatch')
    out = s['output_commit']
    for k in ('generation','sequence','stream','timestamp_monotonic_ns'):integer(out[k],k,1)
    at = s['timestamp_monotonic_ns']
    if (not s.get('control_output') or out['boundary']!=BOUNDARY or
            not 0<=at-integer(s['feedback_ns'],'feedback',1)<50000000 or
            not 0<=at-integer(s['torso_ns'],'torso',1)<100000000 or
            not at<=integer(s['inference_finished_monotonic_ns'],'finished',1)<=out['timestamp_monotonic_ns']
            <=integer(s['published_monotonic_ns'],'published',1)<=at+250000000):
        raise ValueError('Missing or stale Anchor protected output')
    return s


def body_fields(s):
    p = s['policy']
    state = s['state']
    token = s['reference']['motion_token']
    commit = s['output_commit']
    row = {'action':token,'action.motion_token':token,
           'observation.sparse':p['decoder_input'][64:388],
           'observation.raw_proprio':p['decoder_input'][388:1318],
           'observation.encoder_input':p['encoder_input'],
           'action.feedback_v1.raw_action':p['action'],
           'action.feedback_v1.clipped_action':p['clipped_action'],
           'action.feedback_v1.q_target':s['control_output']['q'],
           'source.input_mode':s['native_mode'],'source.feedback_ns':s['feedback_ns'],
           'source.torso_ns':s['torso_ns'],'source.commit_ns':commit['timestamp_monotonic_ns'],
           'source.output_stream':commit['stream'],
           'source.inference_finished_monotonic_ns':s['inference_finished_monotonic_ns'],
           'source.output_sequence':commit['sequence'],'source.output_generation':commit['generation']}
    for k,v in state.items():
        row['observation.'+{'q':'state','dq':'velocity'}.get(k,k)] = v
    feedback = dict(decoder_input=p['decoder_input'],reconstructed_near=p['feedback_reconstructed_near'],
                    selected_near=p['feedback_selected_near'],error=p['feedback_error'],
                    error_source=[1],control_tick=[s['index']-1],valid=[1],schema_version=[1],status=[0],
                    receive_age_ms=[integer(s['collector_validation_ns'],'validation time')/1e6],
                    inference_time_s=[s['inference_finished_monotonic_ns']/1e9])
    row.update({'observation.feedback_v1.'+k:v for k,v in feedback.items()})
    return row
