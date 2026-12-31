"""Actual runner control/status test with a pipe sink replacing ALL UDP output.

Qualification is replaced only in this isolated child, after installing the
non-network output factory. Never run a physical bridge or write gate reports.
"""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time


def worker(args):
    from onboardmimic.backends.reference import runner
    sink = subprocess.Popen([str(args.sink)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    class PipeOutput:
        def sendto(self, packet, address):
            if address != ('127.0.0.1', 0): raise ValueError('Probe refuses motor/network destinations')
            sink.stdin.write(packet);sink.stdin.flush()
            if not sink.stdout.readline().strip().isdigit(): raise RuntimeError('Protected sink rejected runner output')
            return len(packet)
        def close(self):
            sink.stdin.close()
            tail = sink.stdout.read()
            code = sink.wait(timeout=5)
            if code or b'protection_checks_passed' not in tail:
                raise RuntimeError('Protected sink failure: '+str(code))
    def factory(*unused, **kwargs): return PipeOutput()
    # Isolate only the runner's motor output. Leave AF_UNIX socketpair intact.
    from types import SimpleNamespace
    runner.socket = SimpleNamespace(socket=factory, AF_INET=0, SOCK_DGRAM=0)
    sys.argv = ['runner', '--model', args.model, '--channel-port', str(args.port), '--output-port', '0']
    from onboardmimic.backends.anchor1.pipeline import Pipeline, gains
    from onboardmimic.backends.anchor1.resources import MEASURED_SPEED_LIMIT_RAD_S
    from tests.anchor1.probe_timing import ProbeTiming
    class InstrumentedPipeline(Pipeline):
        def __init__(self, model):
            super().__init__(model)
            self.probe = ProbeTiming(self.policy.process.pid)

        def step(self, *args, **kwargs):
            return self.probe.protected_step(super().step, *args, **kwargs)
    return runner.main(InstrumentedPipeline, lambda model: None, gains, ('anchor1',), MEASURED_SPEED_LIMIT_RAD_S)


def probe(model, sink, delayed_feedback=False, loaded_preparation=False, selected_feedback=False):
    import zmq, msgpack
    from onboardmimic.backends.reference.live_feedback import FEEDBACK_PORT_OFFSET
    ctx=zmq.Context();command=ctx.socket(zmq.PUB);feedback=ctx.socket(zmq.SUB)
    port=command.bind_to_random_port('tcp://127.0.0.1',min_port=22000,max_port=30000)
    feedback.setsockopt(zmq.SUBSCRIBE,b'');feedback.setsockopt(zmq.CONFLATE,1)
    feedback.connect('tcp://127.0.0.1:'+str(port+1))
    measured=ctx.socket(zmq.PUB);measured.setsockopt(zmq.CONFLATE,1)
    measured.bind('tcp://127.0.0.1:'+str(port+FEEDBACK_PORT_OFFSET))
    key=secrets.token_hex(24)
    # A full timing history can exceed pipe capacity. Keep native stderr
    # separate so it cannot interleave with the runner's failure JSON.
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        process=subprocess.Popen([sys.executable,'-m',__spec__.name,'--worker','--model',model,
            '--port',str(port),'--sink',str(sink)],stdout=output,stderr=errors,
            env=dict(os.environ,OM_WBC_CHANNEL_KEY=key))
        return exercise(process, output, errors, ctx, command, measured, feedback, key,
                        model, delayed_feedback, loaded_preparation, selected_feedback)


def exercise(process, output, errors, ctx, command, measured, feedback, key,
             model, delayed_feedback, loaded_preparation, selected_feedback=False):
    import msgpack
    def read_log():
        output.seek(0)
        errors.seek(0)
        return (output.read()+b'\n'+errors.read()).decode(errors='replace')
    from onboardmimic.backends.anchor1.resources import parameters
    from onboardmimic.backends.anchor1.skydive import initial, next_command
    page = initial()
    q=[0.,0.,0.,1.,0.,0.,0.] + parameters()['default_angles']
    state=dict(mode_machine=5,imu_state=dict(quaternion=q[3:7],gyroscope=[0,0,0]),motor_state=[dict(q=v,dq=0.,motorstate=0) for v in q[7:]])
    selected = None
    if selected_feedback:
        from onboardmimic.robots.unitree_g1.continuity.selected import SelectedPublisher
        from onboardmimic.robots.unitree_g1.continuity.state_mux import Frame, StateMux
        mux = StateMux()
        selected = SelectedPublisher(ctx, secrets.token_hex(16))
    stages=set();start=time.monotonic();count=0
    failure=''
    try:
        while time.monotonic()-start < 29:
            now=time.monotonic();elapsed=now-start
            # Reproduce the real preparation failure while keeping policy input
            # synthetic and motor output disconnected.
            state['motor_state'][10]['q'] = q[17] + (-.153042 if loaded_preparation else 0.)
            # Reproduce a delayed stream, then a full independent-channel pause.
            if selected:
                for topic, data, tick in (('rt/lowstate',dict(state,tick=count),count),
                                          ('rt/secondary_imu',state['imu_state'],None)):
                    if not mux.ingest(Frame('primary',topic,'synthetic',count,now,
                            msgpack.packb(data,use_bin_type=True),tick),now):
                        raise ValueError('Probe source rejected')
                for frame in mux.select(now):
                    selected.publish(mux,frame,now)
            elif not (delayed_feedback and 18 <= elapsed < 20):
                measured.send(msgpack.packb(dict(schema=1,key=key,
                    received_at=now-(.035 if delayed_feedback else 0),
                    sequence=count,body=state),use_bin_type=True))
            mode = 'pose' if 5 <= elapsed < 12 or elapsed >= 16 else 'planner'
            epoch = 1 if elapsed < 5 else 2 if elapsed < 12 else 3 if elapsed < 16 else 4
            extra = {}
            if selected:
                extra['selected_feedback'] = dict(session=selected.session,source='primary',generation=1)
            if elapsed >= 26:
                mode, epoch = 'planner', 5
                if elapsed >= 27:
                    mode, epoch = 'skydive', 6
                    if elapsed >= 28 and page['index'] == 0:
                        page = next_command(page, 'left_forward')
                    extra['page_command'] = page
            if 13.1 <= elapsed < 14.7:
                extra['locomotion'] = dict(session=1,deadline=now+.5,move='forward',turn='',speed=.3)
            reference=dict(schema='om.anchor.sparse.v1',calibrated=True,
                positions=[[[0,0,.8],[.2,.2,1.],[.2,-.2,1.],[0,.1,.08],[0,-.1,.08]]]*5,
                orientations=[[[1.,0.,0.,0.]]*5]*5,source_age_ms=0,
                source_timestamp_ns=time.monotonic_ns()) if elapsed<24.5 else None
            command.send(msgpack.packb(dict(key=key,pid=process.pid,authorized=True,at=now,
                # Old control-snapshot state must not replace the independent
                # measured sample, whose original receive time is above.
                feedback_at=now if delayed_feedback else now-.04,session='isolated-probe',
                **(dict(body=state) if delayed_feedback else {}),
                imu=dict(quaternion=[0,0,0,0],gyroscope=[999,999,999]),reference=reference,
                phase='active',mode=mode,epoch=epoch,**extra),use_bin_type=True))
            if feedback.poll(0):
                status=msgpack.unpackb(feedback.recv(),raw=False)
                assert status['pid']==process.pid and status['session']=='isolated-probe'
                assert status['output_boundary']=='udp_sent_not_protected_commit'
                stages.add((status['mode'],status['transition_complete'],bool(status.get('requires_reentry'))))
                if status.get('planner_error'):
                    raise RuntimeError(status['planner_error'])
                if status.get('locomotion_applied') and status['mode']=='planner':
                    stages.add(('motionbricks',True,False))
                if status.get('page_index') == 1 and status['transition_complete']:
                    stages.add(('page_action',True,False))
                if 15 <= elapsed < 16 and status['mode']=='planner' and status['transition_complete'] and not status.get('locomotion_active'):
                    stages.add(('operator_return', True, True))
            if process.poll() is not None: raise RuntimeError('Runner exited before control-channel timeout')
            count+=1;time.sleep(max(0.,.02-(time.monotonic()-now)))
        # No more synthetic control. The real runner must exit on channel loss.
        process.wait(timeout=3)
        log=read_log()
        if process.returncode==0 or 'OM control channel timeout' not in log or 'Protected sink failure' in log:
            raise RuntimeError('Missing control-channel timeout')
        if ('page_action',True,False) not in stages:
            raise RuntimeError('Missing SkyDive action feedback')
        if not {('planner',True,False),('pose',True,False),('planner',True,True),('operator_return',True,True)} <= stages:
            raise RuntimeError('Missing mode transition: '+str(stages))
    except Exception as exc:
        failure=str(exc)
        if process.poll() is None:process.kill()
        process.wait()
        log=read_log()
        failure+=' '+log[-1500:]
    finally:
        if selected: selected.close()
        command.close(0);feedback.close(0);measured.close(0);ctx.term()
    evidence = None
    for line in log.splitlines():
        if line.startswith('{'):
            try:
                value = json.loads(line)
                if value.get('event') == 'reference_wbc_failure': evidence = value
            except ValueError: pass
    return dict(model=model,physical_output=False,selected_feedback=selected_feedback,delayed_feedback=delayed_feedback,loaded_preparation=loaded_preparation,passed=not failure,stages=sorted(stages),failure=failure,
                diagnostic=evidence)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--worker',action='store_true')
    p.add_argument('--model',choices=['anchor1'],default='anchor1');p.add_argument('--port',type=int);p.add_argument('--sink',type=Path,required=True)
    p.add_argument('--output',type=Path)
    p.add_argument('--delayed-feedback',action='store_true')
    p.add_argument('--loaded-preparation',action='store_true')
    p.add_argument('--selected-feedback',action='store_true')
    a=p.parse_args()
    if a.worker: worker(a)
    else:
        results=[probe(a.model,a.sink,a.delayed_feedback,a.loaded_preparation,a.selected_feedback)]
        if a.output:a.output.write_text(json.dumps(results,indent=2))
        print(json.dumps([{**r,'diagnostic':(r['diagnostic'] or {}).get('current')} for r in results],indent=2))
        if not all(r['passed'] for r in results):raise SystemExit(1)
