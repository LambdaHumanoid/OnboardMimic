"""Shared preparation checks and PD effort bounds."""
import numpy as np



class PreparationReadiness:
    """Settled upright posture; load-induced joint target errors are allowed.

    Health/fault, feedback age and overspeed checks remain in the runner.
    This is not a foot-contact detector.
    """
    def __init__(self):
        self.stable_since = None
        self.diagnostic = {}

    def update(self, state, now, elapsed):
        q, dq, quat = state['q'], state['dq'], state['quaternion']
        valid = (np.shape(q) == (29,) and np.shape(dq) == (29,) and np.shape(quat) == (4,)
                 and all(np.isfinite(v).all() for v in (q, dq, quat)))
        norm = float(np.dot(quat, quat)) if valid else 0.
        vertical = 1-2*(quat[1]**2+quat[2]**2)/norm if .9 < norm < 1.1 else -1.
        speed = float(np.max(abs(dq))) if valid else None
        settled = bool(valid and vertical > np.cos(.35) and speed < .6 and elapsed >= 3.)
        self.stable_since = (now if self.stable_since is None else self.stable_since) if settled else None
        duration = max(0., now-self.stable_since) if self.stable_since is not None else 0.
        self.diagnostic = dict(upright=bool(vertical > np.cos(.35)), max_speed_rad_s=speed,
                               stable_seconds=duration, transition_complete=elapsed >= 3., valid=bool(valid))
        return settled and duration >= .3


def bounded_target(target, state, kp, kd, effort):
    # Match the original core's PD effort bounds, including damping torque.
    q, dq = state['q'], state['dq']
    return np.clip(target, q+(-effort+kd*dq)/kp, q+(effort+kd*dq)/kp)
