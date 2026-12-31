"""Bounded SkyDive foot trajectories, sampled on the Anchor policy clock."""
import math

import numpy as np
from scipy.spatial.transform import Rotation

from .kinematics import blend, rotation, wxyz

SWING = 22  # 440 ms at 50 Hz
MAX_SWINGS = 6  # Five alternating placements and one closing swing.


def clamp(x):
    return min(1., max(0., x))


def smooth(t):
    t = clamp(t)
    return t*t*(3.-2.*t)


def arc(t):
    return math.sin(math.pi*clamp(t))**2


def ease(t):
    return .5-.5*math.cos(math.pi*clamp(t))


def travel(t):
    """Trapezoidal speed with symmetric acceleration and braking."""
    ramp = .14
    if t < ramp:
        return t*t/(2*ramp*(1.-ramp))
    if t > 1.-ramp:
        return 1.-(1.-t)**2/(2*ramp*(1.-ramp))
    return (t-ramp/2)/(1.-ramp)


class Stride:
    """Alternate feet while held. Only a landing can authorize the next placement."""

    def __init__(self, start, end, frame, lead, forward, low, lift, load, free, continuous):
        self.start, self.end = start, end
        self.frame, self.lead = frame, lead
        self.count = MAX_SWINGS if continuous else 2
        self.placements = self.count-1
        self.sign = 1 if lead == 3 else -1
        self.shift = .035+(.004*low+.0025*lift if forward else .006*low+.003*lift)
        self.height = .067 if forward else .072+.012*low+.005*lift
        self.pitch = .06 if forward else -.01
        self.arm = .033*self.sign*(1 if forward else -1)*free
        self.fade = .84+.18*load
        self.released = not continuous

    @property
    def fraction(self):
        return (self.count-1)/self.placements

    def sample(self, tick, held):
        phase, i = divmod(tick-1, SWING)
        self.released |= not held
        if self.released and i == 0 and phase:
            self.count = min(self.count, phase+1)
        last = phase == self.count-1
        z = (i+1)/SWING
        swing = clamp((z-.025)/.87)
        length = self.placements+1
        progress = travel((phase+z)/length)
        if last and self.fraction < 1.:
            # The planted foot sets the stop point. Preserve incoming velocity
            # and bring the pelvis to rest while the trailing foot catches up.
            start = travel(phase/length)
            progress = start+(self.fraction-start)*smooth(z)+z*(1.-z)**2/(.86*length)
        p,q = blend(self.start, self.end, progress)
        active = self.lead if phase%2 == 0 else 7-self.lead
        wave = math.sin(math.pi*z)
        if not phase or last:
            wave = wave**1.7
        if last:
            wave *= self.fade
        p[:3] += self.frame.apply([0., (-1 if active == 3 else 1)*self.shift*wave, 0.])
        first = 0 if phase == 0 else (-1 if phase%2 == 0 else 1)
        second = 0 if last else (1 if phase%2 == 0 else -1)
        arm = self.frame.apply([self.arm*(first+(second-first)*ease(z)), 0., 0.])
        p[1] -= arm
        p[2] += arm
        # The supporting foot stays fixed for the full swing, including the close.
        for foot in (3, 4):
            if foot == active:
                a = max(phase-1, 0)
                b = phase if last else phase+1
                pos = (a+(b-a)*smooth(swing))/self.placements
            else:
                pos = phase/self.placements
            p[foot] = self.start[0][foot]+pos*(self.end[0][foot]-self.start[0][foot])
        p[active,2] += self.height*arc(swing)
        pitch = self.pitch*math.sin(2*math.pi*swing)*math.sin(math.pi*swing)
        q[active] = wxyz(rotation(q[active])*Rotation.from_rotvec([0., pitch, 0.]))
        return (p,q), last and i == SWING-1


class Sidestep:
    """Smooth both swing arcs and recenter the pelvis on the final landing."""

    def __init__(self, start, end, frame, lead, low, fine):
        self.start, self.end = start, end
        self.frame, self.lead, self.low = frame, lead, low
        self.fine = fine
        self.sign = 1 if lead == 3 else -1

    def sample(self, tick, original):
        low, sign = self.low, self.sign
        tau = clamp(tick/38)
        u, v = clamp(tick/18), clamp((tick-20)/18)
        progress = smooth(tau+(.36+.025*low)*tau*(1-tau)*4/3)
        p,q = blend(self.start, self.end, progress)
        shift = .028+.001*low+(.002 if sign < 0 else 0.)
        y = -sign*shift*math.sin(2*math.pi*tau)*math.sin(math.pi*tau)**.65
        p[:3] += self.frame.apply([0.,y,.002*(arc(u)+arc(v))])
        # Short steps need the full original support transfer under low reach.
        mix = 0. if self.fine else .76-.13*low
        p[:3] = (1.-mix)*original[0][:3]+mix*p[:3]
        brake = (.011+.001*low)*arc(2*v-1)+.002*low*arc(v)
        if not self.fine:
            p[:3] += self.frame.apply([0.,-sign*brake,0.])
        for foot,z,direction in ((self.lead,u,1), (7-self.lead,v,-1)):
            skew = (.55 if direction > 0 else .4) if self.fine else .5
            progress = smooth(z+direction*skew*low*z*(1.-z))
            p[foot] = self.start[0][foot]+progress*(self.end[0][foot]-self.start[0][foot])
            p[foot,2] += (.065 if self.fine else .067-.004*low)*arc(z)
        return p,q
