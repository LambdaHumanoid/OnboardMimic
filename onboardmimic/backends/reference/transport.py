"""OM feedback/control transport. Inference lives in its owned child process."""
import secrets
import threading
import time
from onboardmimic.core.feedback_inbox import FeedbackInbox
from .live_feedback import FEEDBACK_PORT_OFFSET
from .status_delivery import StatusDelivery, latest_publisher


def inference_body(body, recording=False):
    """Only fields consumed by the runner; full feedback stays in OM's inbox."""
    result = {k: body[k] for k in ('mode_machine',) if k in body}
    motor_keys = ('q','dq','motorstate') + (('tau_est',) if recording else ())
    imu_keys = ('quaternion','gyroscope') + (('accelerometer',) if recording else ())
    if 'motor_state' in body:
        result['motor_state'] = [{k: m[k] for k in motor_keys if k in m}
                                 for m in body['motor_state'][:29]]
    if 'imu_state' in body:
        imu = body['imu_state']
        result['imu_state'] = ({k: imu[k] for k in imu_keys if k in imu}
                               if isinstance(imu, dict) else imu)
    return result


def inference_reference(packet):
    if not packet: return packet
    keys = ('schema', 'reference_contract', 'joint_names', 'source', 'error', 'calibrated',
            'source_age_ms', 'reference_age_ms', 'generation', 'rows',
            'source_timestamp_ns', 'origin_ns')
    return {k: packet[k] for k in keys if k in packet}


class Transport:
    def __init__(self, gateway, robot, port):
        # Hash assets before the control thread/server starts. Prepare must not
        # perform model-file I/O while holding the lifecycle lock.
        gateway.backend.validate_runtime_assets()
        self.gateway, self.robot, self.port = gateway, robot, port
        self.stop, self.ready = threading.Event(), threading.Event()
        self.last_tick = time.monotonic()
        self.error = self.shutdown_reason = None
        self.measured_publication = None
        self.direct_session = None
        self.status_incident = None
        self.stage = 'initializing'
        gateway.backend.channel_key = secrets.token_hex(32)
        self.thread = threading.Thread(target=self.run, name='reference-control', daemon=True)

    def receive(self, ctx):
        import zmq, msgpack
        sub = ctx.socket(zmq.SUB)
        sub.setsockopt(zmq.SUBSCRIBE, b'rt/')
        sub.setsockopt(zmq.RCVHWM, 100)
        sub.connect('tcp://127.0.0.1:%d' % self.robot.state_port)
        measured = ctx.socket(zmq.PUB)
        measured.setsockopt(zmq.CONFLATE, 1)
        last_measured = float('-inf')
        sequence = 0
        diagnostics = getattr(self.gateway, 'runtime_diagnostics', None)
        try:
            measured.bind('tcp://127.0.0.1:%d' % (self.port+FEEDBACK_PORT_OFFSET))
            while not self.stop.is_set():
                if diagnostics: diagnostics.mark('reference_feedback','poll')
                if not sub.poll(10): continue
                if diagnostics: diagnostics.mark('reference_feedback','receive')
                latest_measured = None
                for _ in range(100):
                    try:
                        topic, payload = sub.recv_multipart(zmq.NOBLOCK)
                        at = self.gateway.clock()
                        cpu = time.thread_time_ns()
                        value = msgpack.unpackb(payload, raw=False)
                        self.gateway.feedback_inbox.put(topic.decode(), value, at,
                            decoded_at=self.gateway.clock(), decode_cpu_ns=time.thread_time_ns()-cpu)
                        if topic == b'rt/lowstate': latest_measured = (at, value)
                    except zmq.Again: break
                    except (ValueError, TypeError): continue
                # Publish the newest drained state, not the first queued one.
                # Reuse this receiver thread; authorization remains in g.tick.
                if latest_measured is not None and not self.direct_session:
                    at, value = latest_measured
                    if at-last_measured >= .01:
                        sequence += 1
                        published = self.gateway.clock()
                        measured.send(msgpack.packb(dict(schema=1,
                            key=self.gateway.backend.channel_key, sequence=sequence,
                            received_at=at, published_at=published,
                            body=inference_body(value, bool(getattr(self.gateway,'native_consumption',None)))), use_bin_type=True))
                        self.measured_publication = dict(sequence=sequence, received_at=at,
                                                        published_at=published)
                        last_measured = at
        except Exception as exc:
            self.error = str(exc)
            self.stop.set()
        finally:
            measured.close(0)
            sub.close(0)

    def run(self):
        import zmq, msgpack
        g = self.gateway
        ctx = zmq.Context()
        command, status = latest_publisher(ctx), ctx.socket(zmq.SUB)
        delivery_status = StatusDelivery()
        last_status_warning = float('-inf')
        receiver = None
        recorder = getattr(g, 'native_consumption', None)
        try:
            if recorder: recorder.thread.start()
            command.bind('tcp://127.0.0.1:%d' % self.port)
            status.setsockopt(zmq.SUBSCRIBE, b'')
            status.setsockopt(zmq.CONFLATE, 1)
            status.connect('tcp://127.0.0.1:%d' % (self.port+1))
            g.feedback_inbox = FeedbackInbox(g.robot.state_topics, clock=g.clock)
            g.transport_driven = True
            receiver = threading.Thread(target=self.receive, args=(ctx,), name='reference-feedback', daemon=True)
            receiver.start()
            self.ready.set()
            previous_dispatch = None
            wake_target = last_late_wake = None
            diagnostics = getattr(g, 'runtime_diagnostics', None)
            while not self.stop.is_set():
                begin = time.monotonic()
                if wake_target is not None and begin-wake_target > .005:
                    last_late_wake = dict(target=wake_target, actual=begin,
                                          late_ms=(begin-wake_target)*1000)
                if diagnostics:
                    diagnostics.mark('reference_control', 'control')
                self.stage = 'control'
                # This thread alone owns the SUB socket. Do not release the GIL
                # for socket I/O while holding the lifecycle lock.
                value = None
                try:
                    payload = status.recv(zmq.NOBLOCK) if status.poll(0) else None
                except zmq.Again:
                    payload = None
                if payload is not None:
                    received_at = g.clock()
                    value = msgpack.unpackb(payload, raw=False)
                lock_requested = time.monotonic()
                with g.lock:
                    locked = time.monotonic()
                    g.refresh_feedback()
                    refreshed = time.monotonic()
                    if value is not None:
                        if delivery_status.accept(value, g.clock(), g.backend.channel_key,
                                g.process.pid if g.process else None, g.protection.session,
                                received_at=received_at):
                            g.ingest(g.backend.id+'/status', value, received_at=received_at)
                    # Capture evidence BEFORE tick can revoke control on timeout.
                    # At most one small report per second; no per-frame file writes.
                    last = delivery_status.accepted
                    if (g.phase == 'active' and last and g.process and last['pid'] == g.process.pid
                            and g.clock()-last['received_at'] >= .06
                            and g.clock()-last_status_warning >= 1.):
                        last_status_warning = g.clock()
                        self.status_incident = dict(
                            event='reference_status_delivery_gap', at=last_status_warning,
                            control_loop_gap_ms=(begin-self.last_tick)*1000,
                            last_late_wake=last_late_wake,
                            lock_wait_ms=(locked-lock_requested)*1000,
                            delivery=delivery_status.snapshot())
                    g.tick()
                    ticked = time.monotonic()
                    latest = g.latest
                    body_at, body = latest.get('rt/lowstate', (0, {}))
                    imu_at, imu = latest.get('rt/secondary_imu', (0, {}))
                    protection = g.protection_executor.snapshot() if g.protection_executor else {}
                    protected = time.monotonic()
                    delivery = g.feedback_inbox.snapshot()['applied'].get('rt/lowstate')
                    # Do not attribute a different packet's queue delay to this input.
                    if delivery and delivery.get('received_at') != body_at:
                        delivery = None
                    # Only the authorized OM command selects a relay session.
                    # Never silently fall back to OM receive times once pinned.
                    selection = None
                    if g.backend.id == 'anchor1' and g.physical:
                        health = getattr(self.robot, 'health', None)
                        state = getattr(health, 'status', None) or {}
                        if state.get('selected_feedback') == 1:
                            self.direct_session = state['session']
                            selection = {k:state[k] for k in ('source','generation','session')}
                        elif self.direct_session:
                            raise RuntimeError('Selected feedback relay unavailable')
                    snapshot = dict(key=g.backend.channel_key, selected_feedback=selection, at=g.clock(), session=g.protection.session,
                        pid=g.process.pid if g.process else None, phase=g.phase, mode=g.input_mode,
                        # Runner consumes joints AND IMU from this LowState packet.
                        # Secondary IMU is checked by the shared robot health gate,
                        # but is not an inference input for these two policies.
                        epoch=g.epoch, feedback_at=body_at,
                        body=None if selection else inference_body(body, bool(recorder)),
                        measured_publication=self.measured_publication,
                        status_receipt=delivery_status.accepted,
                        secondary_feedback_at=imu_at,
                        torso_imu=imu if recorder and not selection else None,
                        protection_status={k: protection.get(k) for k in (
                            'fresh', 'armed', 'watching', 'fenced', 'estopped',
                            'wbc_pid', 'generation', 'phase', 'reason', 'error')},
                        authorized=bool(g.process and protection.get('fresh') and
                            protection.get('wbc_pid') == g.process.pid and
                            (protection.get('watching') or protection.get('armed')) and
                            not protection.get('estopped') and not protection.get('fenced')))
                    if (snapshot['authorized'] and g.phase == 'active' and g.input_mode == 'planner'
                            and isinstance(g.last_packet,dict) and 'locomotion' in g.last_packet):
                        snapshot['locomotion'] = g.last_packet['locomotion']
                    if g.input_mode == 'replay':
                        snapshot['token_window'] = g.reference_replay.window()
                    if g.input_mode == 'skydive':
                        snapshot['page_command'] = g.page_command
                    snapshot['transport_timing'] = dict(
                        boundary='OM_socket_receive_not_sensor_capture',
                        loop_started_at=begin, lock_wait_ms=(locked-lock_requested)*1000,
                        before_lock_ms=(lock_requested-begin)*1000,
                        wake_late_ms=max(0.,begin-wake_target)*1000 if wake_target is not None else None,
                        refresh_ms=(refreshed-locked)*1000, tick_and_status_ms=(ticked-refreshed)*1000,
                        protection_snapshot_ms=(protected-ticked)*1000,
                        lowstate_delivery=delivery, previous_dispatch=previous_dispatch)
                # Conversion/serialization never holds the control lock.
                reference_start = time.monotonic()
                if snapshot['mode'] not in ('skydive','replay'):
                    snapshot['reference'] = getattr(g.backend, 'inference_reference', inference_reference)(g.pose_reader.snapshot()['reference']) if g.pose_reader else None
                pack_start = time.monotonic()
                snapshot['transport_timing'].update(reference_snapshot_ms=(pack_start-reference_start)*1000,
                    pack_started_at=pack_start, feedback_age_at_pack_ms=(pack_start-body_at)*1000)
                command.send(msgpack.packb(snapshot, use_bin_type=True))
                self.last_tick = time.monotonic()
                previous_dispatch = dict(pack_started_at=pack_start,
                    pack_and_send_ms=(self.last_tick-pack_start)*1000,
                    loop_ms=(self.last_tick-begin)*1000)
                if diagnostics:
                    diagnostics.mark('reference_control', 'wait')
                wake_target = max(begin+.02, self.last_tick)
                self.stop.wait(max(0., wake_target-time.monotonic()))
        except Exception as exc:
            self.error = type(exc).__name__+': '+str(exc)
            self.shutdown_reason = 'reference_transport_failed'
        finally:
            self.stop.set()
            with g.lock: g.halt('WBC transport stopped: '+str(self.error or 'shutdown'))
            if receiver: receiver.join(timeout=1)
            if recorder: recorder.close()
            command.close(0); status.close(0); ctx.term()
            self.ready.set()
