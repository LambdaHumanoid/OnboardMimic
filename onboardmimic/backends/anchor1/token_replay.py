"""Anchor feedback_v1 decoder input for token replay, independent of motor I/O."""
import numpy as np


def reconstructed_input(motion_token, *, live_proprio):
    """Pack one frame with the native controller's term-major ten-tick history.

    The capture may use reference feedback. Replay selects reconstructed
    feedback explicitly. The fixed-width sparse block is only padding.
    """
    decoder = np.zeros(1319, dtype=np.float32)
    for name, value, target in (('motion token', motion_token, decoder[:64]),
                                ('live history', live_proprio, decoder[388:1318])):
        data = np.asarray(value)
        if data.shape != target.shape or data.dtype.kind not in 'fiu':
            raise ValueError('Invalid Anchor '+name)
        with np.errstate(over='ignore'):
            target[:] = data
        if not np.isfinite(target).all():
            raise ValueError('Non-finite Anchor '+name)
    # feedback_v1 source bit at index 1318 stays zero (reconstructed).
    return decoder


# The Anchor contract fixes the policy period at 20 ms.
ENTRY_TICKS = 50
RETURN_TICKS = 150


def _smooth(x):
    return x*x*(3-2*x)


class Cursor:
    """Runner-owned cursor advances once per policy tick, never per HTTP request."""
    def __init__(self, run):
        self.run = run
        self.frame = 0
        self.ramp = 0
        self.last = None
        self.return_tick = 0

    def tick(self, window, now):
        if window['run'] != self.run or not 0 <= now-window['heartbeat'] < .15:
            raise RuntimeError('Anchor replay authorization expired')
        scheduled = False
        if self.return_tick or window['stop'] or self.frame == window['total']:
            # Freeze the entry weight even on an early stop. Repeated stop
            # requests cannot restart the return or advance the recording.
            self.return_tick = min(RETURN_TICKS, self.return_tick + 1)
            weight = _smooth(self.ramp / ENTRY_TICKS) * _smooth(1 - self.return_tick / RETURN_TICKS)
            phase = 'returning' if weight else 'planner'
        else:
            self.ramp = min(ENTRY_TICKS, self.ramp+1)
            weight = _smooth(self.ramp / ENTRY_TICKS)
            index = self.frame-window['base']
            if not 0 <= index < len(window['tokens']):
                raise RuntimeError('Anchor replay window exhausted')
            self.last = window['tokens'][index]
            scheduled = self.ramp == ENTRY_TICKS
            phase = 'playing' if scheduled else 'entering'
        playback = dict(token=self.last,weight=weight) if weight else None
        evidence = dict(run=self.run,frame=min(self.frame,window['total']-1),
                        phase=phase,scheduled_frame=scheduled)
        self.frame += int(scheduled)
        return playback, evidence
