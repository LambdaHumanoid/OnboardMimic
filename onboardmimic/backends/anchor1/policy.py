"""Bounded JSONL client for upstream FK/history/inference, with no motor API."""
import json
import os
import selectors
import socket
import subprocess
import time
import numpy as np
from .inference_trace import InferenceTrace
from .resources import config, MODEL, parameters, validate, TRT_POLICY, PLANNER_MODEL


class Policy:
    def __init__(self, response_timeout=.04):
        if not 0 < response_timeout <= 5:raise ValueError('Invalid response timeout')
        self.response_timeout = response_timeout
        validate()
        cfg = config()
        root = cfg['root']
        self.pending = b''
        self.selector = selectors.DefaultSelector()
        model = root+'/policy/'+MODEL+'/'
        self.channel = child = None
        self.shared_worker = None
        env = {k:v for k,v in os.environ.items() if not k.startswith('OM_ANCHOR_PLANNER_')}
        env.pop('OM_ANCHOR_TRACE_FD', None)
        self.trace = InferenceTrace() if cfg['binary'] == TRT_POLICY else None
        fds = []
        if self.trace and self.trace.fd is not None:
            fds.append(self.trace.fd)
            env['OM_ANCHOR_TRACE_FD'] = str(self.trace.fd)
        try:
            if cfg.get('planner') == TRT_POLICY:
                self.channel, child = socket.socketpair()
                fds.append(child.fileno())
                env.update(OM_ANCHOR_PLANNER_FD=str(child.fileno()),
                           OM_ANCHOR_PLANNER_MODEL=root+'/'+PLANNER_MODEL,
                           OM_ANCHOR_PLANNER_XML=model+'g1_29dof_validated_v1.xml')
            self.process = subprocess.Popen([root+'/'+cfg['binary'], model+'encoder.onnx', model+'decoder.onnx',
                model+'g1_29dof_validated_v1.xml', root+'/'+cfg['bound_config'], 'relocate', 'reference'],
                cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=None, bufsize=0,
                env=env, pass_fds=tuple(fds))
            if self.trace: self.trace.bind(self.process.pid)
            if child: child.close()
            self.selector.register(self.process.stdout, selectors.EVENT_READ)
            metadata = self.read(120.)
            if metadata.get('shared_planner',False) is not (self.channel is not None):
                raise ValueError('Anchor planner process mismatch')
            if cfg['binary']==TRT_POLICY and metadata.get('backend')!='tensorrt_fp32':
                raise ValueError('Expected TensorRT Anchor policy')
            if (metadata.get('schema') != 'anchor_offline_policy_v1' or metadata.get('decoder_width') != 1319
                    or metadata.get('deployment_contract') != 'anchor_feedback_v1' or metadata.get('error_source') != 'reference'):
                raise ValueError('Anchor native policy metadata mismatch')
            for key, expected in parameters().items():
                if key not in metadata or not np.allclose(metadata[key], expected, atol=1e-6, rtol=1e-6):
                    raise ValueError('Anchor native motor parameter mismatch: '+key)
            if self.channel:
                # Wait for planner initialization before the first policy tick.
                from .planner import Worker
                self.shared_worker = Worker(root, TRT_POLICY, self.channel)
            self.token_enabled = (metadata.get('om_token_replay') == 1 and
                                  os.environ.get('OM_ANCHOR_TOKEN_REPLAY') == '1')
            self.tick = 0
        except BaseException:
            if child: child.close()
            self.close()
            raise

    def read(self, timeout):
        deadline = time.monotonic()+timeout
        while b'\n' not in self.pending:
            left = deadline-time.monotonic()
            if left <= 0 or not self.selector.select(left):
                error = TimeoutError('Anchor inference response timeout: tick=%s limit_ms=%.1f pending_bytes=%d child_exit=%s' % (getattr(self,'tick','startup'),timeout*1000,len(self.pending),self.process.poll()))
                if getattr(self, 'trace', None) and hasattr(self, 'tick'):
                    error.inference_trace = self.trace.snapshot(self.tick)
                raise error
            chunk = os.read(self.process.stdout.fileno(), 65536)
            if not chunk: raise RuntimeError('Anchor inference process exited')
            self.pending += chunk
            if len(self.pending) > 512000: raise ValueError('Anchor response size limit')
        line,self.pending = self.pending.split(b'\n',1)
        return json.loads(line)

    def step(self, state, positions, orientations, standing, *, playback=None):
        q = np.asarray(state['quaternion'],dtype=float)
        if q.shape != (4,) or not np.isfinite(q).all() or not .99 < np.linalg.norm(q) < 1.01:
            raise ValueError('Invalid measured quaternion')
        request = dict(root_pos=[0.,0.,0.], root_quat=(q/np.linalg.norm(q)).tolist(),
            q=np.asarray(state['q']).tolist(), dq=np.asarray(state['dq']).tolist(),
            ang_vel=np.asarray(state['gyro']).tolist(), positions=np.asarray(positions).reshape(25,3).tolist(),
            orientations=np.asarray(orientations).reshape(25,4).tolist(),
            reference_state='standing' if standing else 'human')
        if playback:
            if not self.token_enabled or not standing:
                raise ValueError('Anchor replay adapter unavailable')
            request.update(om_token=playback['token'], om_weight=playback['weight'])
        # Relocate uses the upstream virtual origin; never claim global localization.
        payload = (json.dumps(request,allow_nan=False)+'\n').encode()
        if self.trace: self.trace.begin()
        self.process.stdin.write(payload)
        if self.trace: self.trace.sent = time.monotonic_ns()
        result = self.read(self.response_timeout)
        tick = result.get('tick')
        if type(tick) is not int or tick != self.tick:
            raise ValueError('Anchor inference tick discontinuity')
        self.tick += 1
        for name, width in (('q_target',29),('token',64),('encoder_input',327),('decoder_input',1319)):
            v = np.asarray(result.get(name))
            if v.shape != (width,) or not np.isfinite(v).all():raise ValueError('Invalid Anchor '+name)
        if playback:
            from .token_replay import reconstructed_input
            data = np.asarray(result['decoder_input'], dtype=np.float32)
            expected = reconstructed_input(playback['token'],live_proprio=data[388:1318])
            if not np.array_equal(data, expected) or not np.allclose(
                    result['feedback_selected_near'],result['feedback_reconstructed_near'],rtol=0,atol=1e-5):
                raise RuntimeError('Anchor reconstructed replay mismatch')
        return result

    def close(self):
        if self.shared_worker:
            self.shared_worker.close()
        if self.channel is not None:
            self.channel.close()
        if getattr(self,'process',None):
            self.process.terminate()
            try:self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
            for pipe in (self.process.stdin,self.process.stdout):pipe.close()
        if self.trace: self.trace.close()
        self.selector.close()
