"""Owned WBC process; outputs exclusively through the existing OM UDP bridge."""
import argparse
import json
import os
import secrets
import socket
import time
import numpy as np
from .preparation import bounded_target, PreparationReadiness
from .feedback import policy_imu
from .timing import RunnerTiming, EvidenceWriter
from .control_gc import ControlGC
from .live_feedback import LiveFeedback, SelectedFeedback, FEEDBACK_PORT_OFFSET
from .status_delivery import latest_publisher
from onboardmimic.robots.unitree_g1.bridge.command_packet import encode
from onboardmimic.robots.unitree_g1.stop_diagnostics import JOINT_NAMES


def main(pipeline_factory, qualification, gain_function, models, speed_limit):
    def smooth(t):
        t = np.clip(t, 0., 1.)
        return t*t*(3.-2.*t)
    p = argparse.ArgumentParser()
    p.add_argument('--model', choices=models, required=True)
    p.add_argument('--channel-port', type=int, required=True)
    p.add_argument('--output-port', type=int, required=True)
    args = p.parse_args()
    qualification(args.model)
    key = os.environ['OM_WBC_CHANNEL_KEY']
    import zmq, msgpack
    pipeline = pipeline_factory(args.model)
    # Model imports and warmup finish before full-heap collection. This owned
    # child exits on stop; do not change GC in the shared gateway or reference worker.
    control_gc = ControlGC()
    control_gc.start()
    ctx = zmq.Context()
    control, feedback = ctx.socket(zmq.SUB), latest_publisher(ctx)
    control.setsockopt(zmq.SUBSCRIBE, b'')
    control.setsockopt(zmq.CONFLATE, 1)
    control.connect('tcp://127.0.0.1:%d' % args.channel_port)
    measured = LiveFeedback(ctx, args.channel_port+FEEDBACK_PORT_OFFSET, key)
    direct = None
    feedback.bind('tcp://127.0.0.1:%d' % (args.channel_port+1))
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    stream, sequence = secrets.randbits(63), 0
    recorder = None
    if args.model == 'anchor1' and os.environ.get('OM_SONIC_NATIVE_RECEIVER') == '1':
        from ..anchor1.recording import open_publisher
        recorder = open_publisher(ctx)
    start, initial, active_at, epoch, session = None, None, None, None, None
    prepared = active = False
    preparation_ready = PreparationReadiness()
    evidence = EvidenceWriter()
    timing = RunnerTiming(reporter=evidence.submit, gc_monitor=control_gc)
    waiting_deadline = time.monotonic()+15
    previous_sleep = None
    print('OM_WBC_LOADING', flush=True)
    try:
        while True:
            timing.begin(sequence+1)
            begin = time.monotonic()
            if previous_sleep:
                requested, target_wake, before_sleep = previous_sleep
                timing.current.update(previous_sleep_ms=(target_wake-requested)*1000,
                    wake_late_ms=(begin-target_wake)*1000)
                if before_sleep is not None and timing.sched_start is not None:
                    # Queue time across sleep and wake, not time asleep.
                    timing.current['wake_runqueue_ms'] = (timing.sched_start[0]-before_sleep[0])/1e6
                previous_sleep = None
            if not control.poll(100):
                if start is not None or time.monotonic() > waiting_deadline: raise RuntimeError('OM control channel timeout')
                continue
            timing.mark('command_available')
            payload = control.recv()
            timing.current['command_bytes'] = len(payload)
            timing.mark('command_bytes_received')
            command = msgpack.unpackb(payload, raw=False)
            now = time.monotonic()
            timing.mark('command_received')
            timing.current.update(mode=command.get('mode'), epoch=command.get('epoch'),
                command_feedback_age_ms=(now-command.get('feedback_at', now))*1000,
                command_age_ms=(now-command.get('at', now))*1000,
                secondary_age_at_receive_ms=(now-command.get('secondary_feedback_at', now))*1000,
                protection=command.get('protection_status'),
                transport_timing=command.get('transport_timing'),
                status_receipt=command.get('status_receipt'),
                dispatch_to_receive_ms=(now-command['transport_timing']['pack_started_at'])*1000
                    if command.get('transport_timing', {}).get('pack_started_at') is not None else None)
            if command.get('key') != key or command.get('pid') != os.getpid(): continue
            if not command.get('authorized'):
                if start is not None: raise RuntimeError('OM protection admission lost')
                if now > waiting_deadline: raise RuntimeError('OM protection arming timeout')
                continue
            if not 0 <= now-command['at'] < .1:
                raise RuntimeError('OM control authorization stale')
            if session is None: session = command['session']
            if session != command['session']: raise RuntimeError('Control session changed')
            selection = command.get('selected_feedback')
            if selection is not None and direct is None:
                if args.model != 'anchor1' or start is not None:
                    raise RuntimeError('Unexpected feedback transport change')
                direct = SelectedFeedback(ctx, selection['session'])
            try:
                if direct:
                    if not selection: raise RuntimeError('Missing selected feedback identity')
                    sample = direct.latest(selection)
                    if sample:
                        command.update(torso_imu=sample['torso_imu'],
                                       secondary_feedback_at=sample['secondary_feedback_at'])
                else:
                    fallback = dict(received_at=command['feedback_at'], body=command['body']) if 'body' in command else None
                    sample = measured.latest(fallback)
            finally:
                timing.current['measured_selection'] = (direct or measured).diagnostic
                timing.current['measured_publication'] = command.get('measured_publication')
            if sample is None:
                if start is not None or now > waiting_deadline:
                    raise RuntimeError('Measured feedback channel unavailable')
                continue
            feedback_at, body = sample['received_at'], sample['body']
            now = time.monotonic()
            timing.mark('measured_feedback_selected')
            timing.current.update(feedback_received_at=feedback_at,
                feedback_age_at_receive_ms=(now-feedback_at)*1000,
                measured_sequence=sample.get('sequence'))
            motors, imu = body['motor_state'][:29], policy_imu(body)
            state = dict(q=np.array([m['q'] for m in motors]), dq=np.array([m['dq'] for m in motors]),
                         quaternion=np.array(imu['quaternion']), gyro=np.array(imu['gyroscope']))
            if (len(motors) != 29 or any(m.get('motorstate', 0) for m in motors)
                    or not all(np.isfinite(v).all() for v in state.values())
                    or np.max(abs(state['dq'])) > speed_limit or not .9 < np.dot(state['quaternion'], state['quaternion']) < 1.1):
                over = {JOINT_NAMES[i]:float(v) for i,v in enumerate(state['dq'])
                        if np.isfinite(v) and abs(v) > speed_limit}
                if over:
                    timing.current.update(overspeed_rad_s=over, speed_limit_rad_s=speed_limit)
                    print(json.dumps(dict(event='wbc_joint_overspeed', joints=over,
                          limit_rad_s=speed_limit, sequence=sample.get('sequence'))), flush=True)
                    raise RuntimeError('Joint overspeed: '+', '.join('%s %+.3f rad/s' % item
                                       for item in over.items())+' (limit %.2f rad/s)' % speed_limit)
                raise RuntimeError('Invalid/faulted/overspeed measured state')
            if start is None: start, initial = now, state['q'].copy()
            reference = command.get('reference')
            if reference:
                try: pipeline.ingest(reference, command['at'])
                except (ValueError, KeyError, TypeError) as exc:
                    pipeline.return_standing(now, str(exc))
            timing.mark('reference_ingested')
            kp, kd = gain_function(pipeline.cfg)
            if not prepared:
                weight = float(smooth((now-start)/3.))
                target = initial+(pipeline.stand[7:]-initial)*weight
                status = dict(mode='planner', playing=False, transition_complete=False)
                ready = preparation_ready.update(state, now, now-start)
                timing.current['preparation_readiness'] = preparation_ready.diagnostic
                if ready:
                    prepared = True
                    print('OM_WBC_PREPARED', flush=True)
                elif now-start > 12:
                    raise RuntimeError('Standing preparation not stable: '+json.dumps(preparation_ready.diagnostic))
            elif command['phase'] in ('starting_policy', 'active'):
                if active_at is None: active_at = now
                # Only an explicit new mode request may resume Pose after loss.
                if command['epoch'] != epoch:
                    epoch = command['epoch']
                    if command['mode'] == 'pose': pipeline.enter_pose(now)
                    elif command['mode'] == 'skydive': pipeline.enter_page(state, now)
                    else: pipeline.return_standing(now)
                if command['mode'] == 'skydive':
                    pipeline.page_command = command['page_command']
                if hasattr(pipeline,'walk_command'):
                    pipeline.walk_command = (command.get('locomotion') if command['mode']=='planner'
                        and command['phase']=='active' and active else None)
                if command['mode'] == 'replay':
                    if not active or command['phase'] != 'active' or not recorder:
                        raise RuntimeError('Replay requires active protected recording feedback')
                    pipeline.token_window = command['token_window']
                elif hasattr(pipeline, 'token_window'):
                    pipeline.token_window = None
                timing.mark('mode_transition')
                inference_at, wall_at = time.monotonic_ns(), time.time_ns()
                result, status = pipeline.step(state, now, mark=timing.mark)
                finished = time.monotonic_ns()
                timing.mark('policy_step')
                timing.current['inference_started_ns'] = inference_at
                weight = float(smooth((now-active_at)/1.))
                kp, kd = gain_function(pipeline.cfg, weight)
                target = pipeline.stand[7:]*(1-weight)+result.q_target*weight
                if now-active_at >= 1 and not active:
                    active = True
                    print('OM_WBC_ACTIVE', flush=True)
            else:
                target = pipeline.stand[7:].copy()
                status = dict(mode='planner', playing=False, transition_complete=True)
            timing.check_output_age(feedback_at, pipeline,
                                    inferred=command['phase'] in ('starting_policy', 'active'))
            sequence += 1
            if not active:
                target = bounded_target(target, state, kp, kd, pipeline.cfg.effort_limit)
            sent = time.monotonic_ns()
            packet = encode(target, kp, kd, stream=stream, sequence=sequence,
                            timestamp_ns=sent, mode_machine=body['mode_machine'])
            udp.sendto(packet, ('127.0.0.1', args.output_port))
            timing.mark('output_sent')
            # This is inference/attempted submission feedback, NOT writer commit acknowledgement.
            status.update(key=key, pid=os.getpid(), session=session, at=time.monotonic(),
                          mode_request_epoch=epoch,
                          q_target=target.tolist(), imu_source='rt/lowstate.imu_state',
                          attempted_output_sequence=sequence, output_boundary='udp_sent_not_protected_commit')
            feedback.send(msgpack.packb(status, use_bin_type=True))
            timing.mark('status_sent')
            if recorder and active and command['phase'] == 'active' and status['playing']:
                recorder.submit(result.inference, body, command, status['mode'], feedback_at,
                                inference_at, wall_at, finished, stream, sequence, sent, target, kp, kd)
                timing.mark('telemetry_submitted')
                if isinstance(result.inference, dict) and type(result.inference.get('tick')) is int:
                    timing.current['inference_index'] = result.inference['tick'] + 1
            timing.finish()
            before_sleep = timing.scheduler()
            requested = time.monotonic()
            target_wake = max(requested, begin+.02)
            previous_sleep = (requested, target_wake, before_sleep)
            time.sleep(target_wake-requested)
    except Exception as exc:
        print(json.dumps(timing.failure(exc), ensure_ascii=False), flush=True)
        raise
    finally:
        try:
            if recorder: recorder.close()
            timing.close()
            if direct: direct.close()
            udp.close(); measured.close(); control.close(0); feedback.close(0); ctx.term()
        finally:
            control_gc.close()
            if hasattr(pipeline, 'close'): pipeline.close()
