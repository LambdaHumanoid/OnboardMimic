"""Body-only Anchor reference-plan v2 using the protected reference runner."""
import struct

from ..sonic.native import compact_replay
from ..sonic.native.consumption import digest, integer
from ..sonic.native.replay import Replay
from onboardmimic.core.execution.software import fingerprint


def validate(plan):
    s = plan['controller_spec']
    if (plan.get('schema') != 'onboardmimic.lab.reference-plan' or plan.get('schema_version') != 2
            or s.get('schema') != 'onboardmimic.lab.controller-spec' or s.get('schema_version') != 2
            or s.get('backend_id') != 'anchor1' or s.get('execution_id') != 'anchor_1_release_v0'
            or s.get('robot_id') != 'unitree_g1' or s.get('reference_space') != 'anchor1.feedback_v1.token'
            or s.get('error_source') != 'reference' or s.get('physical_source') is not True
            or s.get('test_fixture') is not False or s.get('clock') != 'same_host_monotonic_ns'
            or s.get('period_ns') != 20000000 or s.get('max_gap_ns') != 40000000
            or plan.get('contract_sha256') != fingerprint(s)):
        raise ValueError('Physical Anchor 1 v2 recording required')
    digest(plan['source_sha256'])
    integer(plan['segment_index'])
    for key in ('encoder','decoder','model_xml','configuration','policy_executable','native_executable','bridge_executable'):
        digest(s['artifacts'][key])
    value = compact_replay.validate(plan, s)
    # Compare the exact float32 representation consumed by the decoder.
    value['tokens'] = [struct.unpack('<64f',struct.pack('<64f',*r['token'])) for r in value.pop('native')['frames']]
    return value


class AnchorReplay(Replay):
    backend_id = 'anchor1'

    @staticmethod
    def check_model(recorded, live):
        for key in live.keys() | recorded.keys():
            if key != 'artifacts' and recorded.get(key) != live.get(key):
                raise ValueError('Anchor contract mismatch: '+key)
        for key in live['artifacts'].keys() | recorded['artifacts'].keys():
            if key not in ('native_executable','bridge_executable','policy_executable'):
                if live['artifacts'].get(key) != recorded['artifacts'].get(key):
                    raise ValueError('Anchor model mismatch: '+key)

    def load_bytes(self, payload):
        return self._install(self.loader.decode(payload,anchor=True))

    def load(self, value):
        return self._install(validate(value))

    def status(self):
        return dict(super().status(),anchor_token_replay=True)

    def require_standing(self, live):
        if self.g.input_mode != 'planner' or not self.g.backend.standing_confirmed(self.g,self.clock()):
            raise ValueError('Stable Anchor standing required')
        _, sample = self.live()
        if (not sample or sample.get('replay') or sample['native_mode'] != 0
                or not 0 <= self.clock()-sample['timestamp_monotonic_ns']/1e9 < .15):
            raise ValueError('Fresh protected standing feedback required')
        if not self.g.policy_feedback[1].get('token_enabled'):
            raise ValueError('Anchor token adapter unavailable')
        self.session = sample['session_id']

    def start(self, owner):
        result = super().start(owner)
        self.heartbeat = self.run_started
        return result

    def window(self):
        # Only loopback transport carries this sliding buffer. An unresponsive
        # executor cannot keep feeding frames through the transport heartbeat.
        base = 0 if self.frame is None else self.frame+1
        tokens = self.plan['tokens']
        return dict(run=self.run, base=base, total=len(tokens), tokens=tokens[base:base+10],
                    stop=self.operator_return,heartbeat=self.heartbeat)

    def matches_sample(self, frame, sample):
        return (sample['session_id']==self.session and
                tuple(sample['reference']['motion_token'])==tuple(self.plan['tokens'][frame]))

    def step(self):
        # The idle worker has no deadline or command to process. Always
        # recheck ownership under the lock before touching an active run.
        if not self.busy:return
        with self.g.lock:
            if not self.busy:return
            if self.state=='stopping':return super().step()
            self._progress()
            if self.state=='stopping':return
            try:self._admit()
            except (ValueError,KeyError) as exc:
                self.detail=str(exc)
                return self.stop('runtime_admission_lost')
            _,last=self.live()
            now=self.clock()
            if (not last or last['session_id']!=self.session or
                    not 0 <= now-last['timestamp_monotonic_ns']/1e9 < .15 or
                    last['output_commit']['generation']!=self.binding[2] or
                    last['output_commit']['stream']!=self.binding[3]):
                return self.stop('consumption_timeout')
            self.heartbeat=now
            evidence=last.get('replay') or {}
            if evidence.get('run')!=self.run:
                if now-self.run_started > .25:return self.stop('consumption_timeout')
                return
            self.entry_phase=evidence['phase']
            if self.entry_phase!='planner':return
            if not self.operator_return and self.frame!=len(self.plan['tokens'])-1:
                # The receiver may have queued the final frame after _progress.
                self._progress()
                if self.state=='stopping':return
                if self.frame!=len(self.plan['tokens'])-1:return self.stop('consumption_gap')
            if not self.commit or last['output_commit']['sequence']<=self.commit['sequence']:return
            if self.g.backend.standing_failure(self.g,now):return self.stop('standing_handoff_failed')
            self.handoff=last['output_commit']
            self.state='completed'
            self.reason='operator_stop' if self.operator_return else 'completed'
            self.g.lease.stop()
            self.g.last_packet=None
            self.g.input_mode='planner'
            self.g.still_since=None
