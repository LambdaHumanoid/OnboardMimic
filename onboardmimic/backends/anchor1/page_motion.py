"""Five-point targets in the Anchor runner. One sample per actual policy tick."""
from collections import deque
import math
import numpy as np
from scipy.spatial.transform import Rotation
from .kinematics import rotation, wxyz, blend
from .gait import Sidestep, Stride, SWING, MAX_SWINGS
from .skydive import (initial, next_command, DIRECTIONS, PROFILES, HANDS, ROLL_ACTIONS,
                      ROLL_LIMIT, STRIDES, held)


def z_rotation(angle):
    return Rotation.from_rotvec([0., 0., angle])


def palm_orientation(neutral, angle):
    """Preserve the original wrist pose at center and level the fingers at either end."""
    if not angle:
        return neutral
    yaw, pitch, roll = neutral.as_euler('ZYX')
    amount = abs(angle)/ROLL_LIMIT
    return Rotation.from_euler('ZYX', [yaw, pitch*(1.-amount**2), roll*(1.-amount)+angle])


def bounded(vector, limit):
    length = np.linalg.norm(vector)
    return vector if length <= limit else vector*(limit/length)


def extension(value):
    # Scale by the 21 cm reference used for posture compensation on G1.
    return min(1., max(0., value/.21))


def low_reach(offset):
    """Forward reach at low wrist height, fading out as that hand rises."""
    return extension(offset[0])*(1.-extension(offset[2]))


def mean_low_reach(offsets):
    return .5*(low_reach(offsets)+low_reach(offsets[4:]))


def arm_reference(rest, offset, side):
    """Heading-frame G1 wrist reference, before torso gestures and locomotion."""
    # Anchor tracks a whole-body target. The nominal shoulder moves forward
    # with the torso. A fixed arm-length sphere clips that part of the reach.
    shoulder = np.array([0., side*.14, .29])
    vector = rest + offset - shoulder
    distance = np.linalg.norm(vector)
    outer = .352 + .168*min(1., max(0., offset[0]/.26))
    scale = np.clip(distance, .18, outer) / max(.12, distance)
    strength = min(1., np.linalg.norm(offset)/.06)
    adjusted = rest + offset + strength*(scale-1.)*vector
    # The neutral wrist points down. Follow the forearm as the hand rises,
    # independently of the operator's local wrist roll.
    lift = max(0., adjusted[2]-rest[2])
    low = low_reach(offset)
    adjusted[2] += .035*low
    return adjusted, min(1.05, 5.*lift*(1.-.2*extension(offset[0]))+.20*low)


def arm_load(offsets):
    """Mean forward reach, mean lift and left/right reach imbalance."""
    left, right = extension(offsets[0]), extension(offsets[4])
    lift = (extension(offsets[2])+extension(offsets[6]))/2
    return (left+right)/2, lift, abs(left-right)


class StepEstimate:
    """Estimate a single displacement from native ankle FK, assuming no slip."""
    def __init__(self, heading, lead):
        self.frame = z_rotation(-heading)
        self.lead = 1 if lead == 3 else -1
        self.previous = None
        self.displacement = np.zeros(2)
        self.first = self.second = False
        self.valid = True
        self.at = None

    def add(self, positions, now):
        if not self.valid:
            return
        points = np.asarray(positions)
        if (points.shape != (5, 3) or points.dtype.kind not in 'fiu'
                or not np.isfinite(points).all()
                or (self.at is not None and not 0 < now-self.at <= .06)):
            self.valid = False
            return
        self.at = now
        delta = self.frame.apply(points[3]-points[4])
        # With one planted ankle, the midpoint moves half the change in
        # ankle separation. Fade to zero through double support.
        if self.previous is not None:
            height = .5*(delta[2]+self.previous[2])
            self.displacement += .5*np.clip(height/.006, -1., 1.)*(delta[:2]-self.previous[:2])
            if self.lead*height > .008:
                self.first = True
            elif self.first and self.lead*height < -.008:
                self.second = True
        self.previous = delta

    def result(self):
        if self.valid and self.second and np.linalg.norm(self.displacement) <= .15:
            return self.displacement
        return None


class PageMotion:
    def __init__(self, state, fk):
        positions, quats = fk(state)
        self.rest = positions.copy(), quats.copy()
        self.heading = rotation(quats[0]).as_euler('ZYX')[0]
        self.turn = 0.
        self.translation = np.zeros(3)
        self.window = deque([self.rest]*5, maxlen=5)
        self.plan = deque()
        self.awaiting_hold = False
        self.stride = self.sidestep = None
        self.command = initial()
        self.tick = 0
        self.next_lead = 3
        self.estimate = None
        self.last_step = None
        self.diagnostics = {}
        self.wrist_adjustment = [0., 0.]
        self.wrist_feedback = None
        self.roll_anchors = {}
        self.rolling = None

    def target(self, offsets):
        p, q = (a.copy() for a in self.rest)
        if not any(offsets):
            # Neutral wrists and pelvis already have the measured FK pose.
            self.wrist_adjustment = [0., 0.]
            return self.place(p, q)
        pitch, yaw, roll, height = offsets[8:]
        frame = z_rotation(self.heading)
        for i, base in ((1, 0), (2, 4)):
            offset = offsets[base:base+3]
            rest = frame.inv().apply(p[i]-p[0])
            adjusted, lift = arm_reference(rest, offset, 1 if i == 1 else -1)
            self.wrist_adjustment[i-1] = float(np.linalg.norm(adjusted-rest-offset))
            p[i] = p[0]+frame.apply(adjusted)
            follow = frame*Rotation.from_rotvec([0.,-lift,0.])*frame.inv()
            p[i] = p[0]+z_rotation(yaw).apply(p[i]-p[0])
            p[i] += frame.apply([.28*pitch, -.25*roll, height-.06*pitch])
            q[i] = wxyz(palm_orientation(z_rotation(yaw)*follow*rotation(q[i]), offsets[base+3]))
        # Bias the pelvis only for low forward reach. High reaches already
        # bring the torso upright. Keep the operator's waist gesture separate.
        low = mean_low_reach(offsets)
        p[:3] += frame.apply([-.03*low, 0., 0.])
        p[0,2] += height
        q[0] = wxyz(z_rotation(yaw)*rotation(q[0])*Rotation.from_euler('YX',[pitch,roll])
                    *Rotation.from_rotvec([0.,-.06*low,0.]))
        return self.place(p, q)

    def place(self, p, q):
        if not self.turn:
            return p + self.translation, q
        pivot = self.rest[0][0]
        turn = z_rotation(self.turn)
        p = pivot + turn.apply(p-pivot) + self.translation
        return p, wxyz(turn*rotation(q))

    def step_delta(self, cmd, length, side, lead, now):
        axis, sign = DIRECTIONS[side]
        desired = np.zeros(2)
        desired[axis] = sign*length
        reach, lift, imbalance = arm_load(cmd['offsets'])
        load = max(reach, lift)
        # Anchor under-steps with the arms elevated. Its fore-aft drift
        # reverses between tucked and extended arms.
        delta = desired*(1.+.14*load)
        delta[0] += length*(.12*reach - .21*lift*(1.-reach) + .20*imbalance*lift)
        if self.last_step is not None and load:
            previous, at, measured = self.last_step
            if (previous == cmd['action'] and 0 <= now-at < 3.
                    and sign*measured[axis] > .25*length):
                # One bounded trim on the next explicit repeat only.
                delta += load*np.clip(.35*(desired-measured), -.08*length, .08*length)
        if axis == 1:
            # On small sidesteps the policy otherwise tends to drag the
            # trailing foot under a low forward reach.
            correction = .32 if cmd['profile'] == 'fine' else .09
            delta[1] *= 1.+correction*mean_low_reach(cmd['offsets'])
        delta *= min(1., PROFILES['large'][1]/np.linalg.norm(delta))
        low = mean_low_reach(cmd['offsets'])
        if axis == 0 and cmd['action'] in STRIDES:
            if sign > 0:
                delta[0] *= 1.+.17*(1.-load)
                delta[1] += .015*lift+.008*low-.003*(1.-load)
            else:
                delta[1] += .012*lift-.005*low+.004*(1.-load)
        delta = bounded(delta, PROFILES['large'][1])
        self.estimate = StepEstimate(self.turn+self.heading, lead)
        self.diagnostics = dict(reference_xy_m=delta.tolist(), estimated_xy_m=None)
        return np.r_[delta, 0.]

    def observe(self, positions, now):
        points = np.asarray(positions)
        self.wrist_feedback = None
        if points.shape == (5, 3) and points.dtype.kind in 'fiu' and np.isfinite(points).all():
            self.wrist_feedback = now, points[1:3]-points[3:5].mean(axis=0)
        if self.estimate is None:
            return
        self.estimate.add(positions, now)
        if not self.plan:
            measured = self.estimate.result()
            if measured is not None:
                self.last_step = self.command['action'], now, measured
                self.diagnostics['estimated_xy_m'] = measured.tolist()
            self.estimate = None

    def trim_wrist(self, pose, now):
        """Hold the turning wrist relative to the ankle midpoint, using the last native FK."""
        i = self.rolling
        if self.wrist_feedback is None or not 0 < now-self.wrist_feedback[0] <= .06:
            self.roll_anchors.pop(i, None)
            return
        measured = self.wrist_feedback[1][i-1]
        nominal = self.plan[0][1][0][i]
        anchor = self.roll_anchors.setdefault(i, measured)
        previous = self.window[-1][0][i]
        step = bounded(.085*(anchor-measured), .0018)
        pose[0][i] = nominal + bounded(previous-nominal+step, .055)

    def motion_status(self):
        return dict(self.diagnostics, wrist_adjustment_m=self.wrist_adjustment.copy())

    def prepare(self, cmd, now):
        action = cmd['action']
        if self.plan or cmd != next_command(self.command, action):
            raise ValueError('Discontinuous SkyDive reference')
        self.command = cmd
        self.diagnostics = {}
        self.stride = self.sidestep = None
        if not action.startswith('walk_'):
            self.last_step = None
        if action in HANDS or action.startswith('step_') or action == 'hold':
            return
        start = self.window[-1]
        self.rolling = ROLL_ACTIONS[action][0] if action in ROLL_ACTIONS else None
        if not self.rolling:
            # Blend out the correction from the last delivered pose on reposition or home.
            self.roll_anchors.clear()
        if not action.startswith(('walk_', 'turn_', 'stride_')):
            end = self.target(cmd['offsets'])
            distance = np.max(np.linalg.norm(end[0]-start[0],axis=1))
            ticks = max(24, math.ceil(distance/.003))
            if self.rolling or action == 'home':
                # Keep the prototype's angular timing even for a multi-click reset.
                angle = max((rotation(a).inv()*rotation(b)).magnitude()
                            for a,b in zip(start[1][1:3], end[1][1:3]))
                ticks = max(ticks, math.ceil(angle*50/1.05))
            self.plan.append((start, end, ticks, 6, None))
            return
        _, length, degrees, _, _ = PROFILES[cmd['profile']]
        kind, side = action.split('_')
        lead = 3 if side == 'left' else 4 if side == 'right' else self.next_lead
        if kind == 'turn':
            self.turn += math.radians(degrees)*(1 if side == 'left' else -1)
        else:
            delta = self.step_delta(cmd, length, side, lead, now)
            self.last_step = None
            if side in ('forward', 'backward'):
                self.next_lead = 7-lead
                continuous = kind == 'stride'
                if continuous:
                    self.estimate = None
                frame = z_rotation(self.turn+self.heading)
                self.travel_delta = frame.apply(delta)*(MAX_SWINGS//2 if continuous else 1)
                self.translation += self.travel_delta
                end = self.target(cmd['offsets'])
                offsets = cmd['offsets']
                reach, lift, _ = arm_load(offsets)
                free = max(0., 1.-max(np.linalg.norm(offsets[:4]), np.linalg.norm(offsets[4:8]))/.12)
                self.stride = Stride(start, end, frame, lead, side == 'forward',
                                     mean_low_reach(offsets), lift, max(reach,lift), free, continuous)
                self.plan.append(self.stride)
                return
            self.translation += z_rotation(self.turn+self.heading).apply(delta)
        end = self.target(cmd['offsets'])
        previous = start
        # Stay over the ankle midpoint at double support during a full
        # low reach. Fine steps need the original transfer to lift both feet.
        lateral = mean_low_reach(cmd['offsets']) if action in ('walk_left', 'walk_right') else 0.
        fine = cmd['profile'] == 'fine'
        transfer = 0. if fine else lateral
        swing = (.5+.20*lateral, .5-(.15 if fine else .05)*lateral)
        progress = (.35, .65-.15*transfer, .85-.05*transfer, 1.)
        landing = None
        if lateral:
            # Recenter as the trailing foot descends, by up to 12 mm.
            amount = .012*lateral
            landing = z_rotation(self.heading+self.turn).apply(
                [0., -amount if lead == 3 else amount, 0.])
        # Shift the upper body with the step. Keep the support foot planted.
        for i, fraction in enumerate(progress):
            p, q = blend(start,end,fraction)
            foot = lead if i < 2 else 7-lead
            support = 7-foot
            fixed = start if i < 2 else end
            p[support], q[support] = fixed[0][support], fixed[1][support]
            partial = blend(start,end,swing[i//2]) if i%2 == 0 else end
            p[foot], q[foot] = partial[0][foot], partial[1][foot]
            if i%2 == 0:
                p[foot,2] += .035 if kind == 'turn' else .065
                if kind == 'walk':
                    # Transfer weight towards the planted foot during swing.
                    p[:3] += z_rotation(self.heading+self.turn).apply(
                        [0., .035 if support == 3 else -.035, 0.])
            self.plan.append((previous,(p,q),9,(0,2,0,6)[i],landing if i == 3 else None))
            previous = (p,q)
        if kind == 'walk' and not fine:
            # Keep the weight transfer knots at their nominal locations.
            # Correct only the landing target and the swing leading to it.
            frame = z_rotation(self.turn+self.heading)
            local = delta*(1.-(.11 if lead == 3 else .135)*lateral)
            local[0] += (.006 if lead == 3 else .012)*(1.-lateral)
            local = bounded(local, PROFILES['large'][1])
            correction = frame.apply(local-delta)
            self.translation += correction
            previous[0][:] += correction
            self.diagnostics['reference_xy_m'] = local[:2].tolist()
        if kind == 'walk':
            self.sidestep = Sidestep(start, previous, z_rotation(self.turn+self.heading), lead, lateral, fine)
            self.side_tick = 0

    def sample(self, cmd, now=0.):
        keep = held(cmd, now)
        self.awaiting_hold = False
        if cmd['action'] in STRIDES:
            # Pointer updates never create a new action or reset its phase.
            if not cmd.get('pulse') and keep:
                # An arm request alone cannot move the robot. Wait for a
                # separate, fresh pointer confirmation against this receipt.
                self.awaiting_hold = True
                self.diagnostics = dict(awaiting_hold=True)
                return tuple(np.stack(values) for values in zip(*self.window))
            cmd = {k:v for k,v in cmd.items() if k not in ('held_at','pulse')}
        if cmd != self.command:
            if cmd['action'] in STRIDES and not keep and not self.plan:
                if cmd != next_command(self.command, cmd['action']):
                    raise ValueError('Discontinuous SkyDive reference')
                self.command, self.diagnostics, self.last_step = cmd, dict(closing=True), None
            else:
                self.prepare(cmd, now)
        pose = self.window[-1]
        if self.plan and self.stride:
            self.tick += 1
            pose, done = self.stride.sample(self.tick, keep)
            if cmd['action'] in STRIDES:
                self.diagnostics.update(swing=(self.tick-1)//SWING+1,
                    closing=self.stride.released or self.tick >= (MAX_SWINGS-1)*SWING)
            if done:
                self.translation -= self.travel_delta*(1.-self.stride.fraction)
                self.plan.clear()
                self.tick = 0
        elif self.plan:
            start, end, ticks, settle, landing = self.plan[0]
            self.tick += 1
            u = min(1.,self.tick/ticks)
            weight = .5-.5*math.cos(math.pi*u)
            pose = blend(start,end,weight)
            if self.rolling:
                # Only the new sample is corrected. Preserve the four older inputs,
                # the opposite hand and the last position when feedback is missing.
                pose[0][1:3] = self.window[-1][0][1:3]
                self.trim_wrist(pose, now)
            if landing is not None:
                # Zero displacement and velocity at both phase boundaries.
                pose[0][:3] += (4*weight*(1-weight))*landing
            if self.sidestep:
                self.side_tick += 1
                pose = self.sidestep.sample(self.side_tick, pose)
            if self.tick == ticks+settle:
                self.plan.popleft()
                self.tick = 0
        self.window.append(pose)
        return tuple(np.stack(values) for values in zip(*self.window))
