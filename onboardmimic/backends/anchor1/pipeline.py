"""Anchor-specific references and measured-state history; never import SONIC models."""
from types import SimpleNamespace
import numpy as np
from .resources import parameters, config
from .planner import Worker, Planner
from .policy import Policy
from .kinematics import Kinematics, entry_reference, blend
from .page_motion import PageMotion
from .skydive import HANDS, STRIDES, held


def smooth(t):
    t = np.clip(t, 0., 1.)
    return t*t*(3.-2.*t)


def gains(cfg, policy_weight=0.):
    # Anchor's own gains in both preparation and policy execution.
    return cfg.kp.copy(), cfg.kd.copy()


class Pipeline:
    def __init__(self, model='anchor1', policy=None, fk=None):
        if model != 'anchor1':raise ValueError('Unknown Anchor model')
        p = parameters()
        self.cfg = SimpleNamespace(kp=np.array(p['kp']), kd=np.array(p['kd']),
                                  effort_limit=np.array([139,139,88,139,25,25]*2+[88,25,25]+[25,25,25,25,25,5,5]*2,dtype=float))
        self.stand = np.r_[np.zeros(3), 1.,0.,0.,0.,p['default_angles']]
        self.policy = policy or Policy()
        self.token_window = self.cursor = None
        self.fk = fk if fk is not None else Kinematics()
        self.entry = None
        self.reference = None
        self.at = None
        self.stamp = None
        self.mode = 'planner'
        self.requires_reentry = False
        self.changed = 0.
        self.last_target = self.stand[7:].copy()
        self.walk_command = self.planner = None
        if policy is None:
            try:
                cfg = config()
                if cfg.get('planner'):
                    worker = self.policy.shared_worker or Worker(cfg['root'], cfg['planner'])
                    self.planner = Planner(worker, self.fk)
            except BaseException:
                self.policy.close()
                raise

    def ingest(self, packet, at):
        if packet.get('schema') != 'om.anchor.sparse.v1' or packet.get('calibrated') is not True:
            raise ValueError('Anchor requires calibrated sparse input')
        positions = np.asarray(packet.get('positions'), dtype=float)
        orientations = np.asarray(packet.get('orientations'), dtype=float)
        if (positions.shape != (5,5,3) or orientations.shape != (5,5,4)
                or not np.isfinite(positions).all() or not np.isfinite(orientations).all()
                or np.max(abs(np.linalg.norm(orientations,axis=-1)-1)) > 1e-3):
            raise ValueError('Invalid Anchor sparse window')
        stamp = packet.get('source_timestamp_ns')
        if type(stamp) is not int or stamp <= 0:raise ValueError('Missing Anchor source clock')
        if self.stamp is not None and stamp < self.stamp:raise ValueError('Anchor source clock regressed')
        if stamp == self.stamp:return  # Cached input never renews source freshness.
        age = packet.get('source_age_ms')
        if type(age) not in (int,float) or not np.isfinite(age) or not 0 <= age < 200:
            raise ValueError('Anchor source stale')
        self.reference = positions.copy(), orientations.copy()
        self.at, self.stamp = at-age/1000, stamp

    def enter_page(self, state, now):
        self.page = PageMotion(state, self.fk)
        self.page_stand_ticks = None
        self.page_command = self.page.command
        self.mode, self.changed, self.requires_reentry = 'skydive', now, False
        self.reference = self.at = self.stamp = None

    def page_reference(self, state, now):
        cmd = self.page_command
        action = cmd['action']
        # Keep the page session and command sequence, but start the next body
        # motion from measured FK, not from the previous walk's endpoint.
        if self.page_stand_ticks is not None and cmd['index'] != self.page.command['index']:
            moves = (action not in HANDS and not action.startswith('step_')
                     and action not in ('hold', 'home', 'waist_reset'))
            if action in STRIDES:
                moves = bool(cmd.get('pulse')) and held(cmd, now)
            if moves:
                page = PageMotion(state, self.fk)
                page.command = self.page.command
                self.page = page
                self.page_stand_ticks = None
        window = self.page.sample(cmd, now)
        # Complete the existing reach/roll trajectory before handing off to
        # Anchor's ten-tick canonical standing transition.
        if (self.page_stand_ticks is None and not self.page.plan
                and action in ('home', 'waist_reset') and not any(cmd['offsets'])):
            self.page_stand_ticks = 11
        return window

    def enter_pose(self, now):
        if self.at is None or not 0 <= now-self.at < .2:
            raise ValueError('Fresh Anchor sparse reference required')
        self.mode, self.changed = 'pose', now
        self.requires_reentry = False
        self.entry = None

    def return_standing(self, now, reason=''):
        if self.mode != 'planner':
            self.mode, self.changed = 'planner', now
            self.entry = None
        self.requires_reentry = bool(reason) or self.requires_reentry

    def step(self, state, now, mark=lambda stage:None):
        if self.mode == 'pose' and (self.at is None or not 0 <= now-self.at < .2):
            self.return_standing(now, 'Anchor reference lost')
        if self.reference is None:
            positions = np.zeros((5,5,3))
            orientations = np.zeros((5,5,4));orientations[:,:,0] = 1
        else:positions, orientations = self.reference
        weight = float(smooth((now-self.changed)/.5))
        standing = self.mode == 'planner'
        walking = False
        if self.planner:
            plan = self.planner.sample(self.walk_command if standing else None,state,now,
                                       standing=standing and weight >= 1)
            if plan is not None:
                positions, orientations = plan
                standing = False
                walking = True
        if self.mode == 'skydive':
            positions, orientations = self.page_reference(state, now)
            standing = self.page_stand_ticks is not None
        if self.mode == 'pose':
            if self.entry is None:
                self.entry = entry_reference(state, positions, orientations, self.fk)
            positions,orientations = blend(self.entry, (positions,orientations), weight)
        # In standing the native adapter replaces these placeholders with live FK.
        if self.token_window is not None:
            if not standing or self.mode != 'planner' or walking:
                raise RuntimeError('Replay and locomotion are mutually exclusive')
            if self.cursor is None:
                from .token_replay import Cursor
                self.cursor = Cursor(self.token_window['run'])
            playback, evidence = self.cursor.tick(self.token_window, now)
            result = self.policy.step(state, positions, orientations, standing, playback=playback)
            result['replay'] = evidence
        else:
            self.cursor = None
            result = self.policy.step(state, positions, orientations, standing)
        mark('anchor_native_inference')
        if self.mode == 'skydive':
            if self.page_stand_ticks:
                self.page_stand_ticks -= 1
            self.page.observe(result.get('robot_positions'), now)
        target = np.asarray(result['q_target'],dtype=float)
        if target.shape != (29,) or not np.isfinite(target).all():raise ValueError('Invalid Anchor target')
        self.last_target = target.copy()
        return SimpleNamespace(q_target=self.last_target.copy(), inference=result), dict(mode=self.mode, playing=True,
            token_enabled=getattr(self.policy,'token_enabled',False),
            locomotion_active=bool(self.planner and (self.planner.session or self.planner.settle)),
            locomotion_applied=walking,
            planner_phase=self.planner.phase if self.planner else None,
            planner_error=self.planner.error if self.planner else '',
            failed_walk=self.planner.failed if self.planner else None,
            transition_complete=weight >= 1 and (self.mode != 'skydive' or
                (not self.page.plan and not self.page.awaiting_hold and not self.page_stand_ticks)),
            page_index=self.page_command['index'] if self.mode == 'skydive' else None,
            page_motion=self.page.motion_status() if self.mode == 'skydive' else None,
            reference_qpos=self.stand.tolist(),
            requires_reentry=self.requires_reentry, native_tick=result['tick'],
            reference_frame='relocate', source_timestamp_ns=self.stamp)

    def close(self):
        if self.planner and self.planner.worker is not getattr(self.policy,'shared_worker',None):
            self.planner.worker.close()
        self.policy.close()
