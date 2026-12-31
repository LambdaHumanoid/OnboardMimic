"""Left PICO X edge for Anchor 1, adapted from main's Lab controller_input."""
import math


def controller_sample(data, now_ns, side):
    """Consume the existing body snapshot. Controller and body clocks are independent."""
    updated = data.get('updated_monotonic_ns')
    session = data.get('receiver_session')
    if (data.get('data_source') != 'sdk' or data.get('receiver_running') is not True
            or not isinstance(session, str) or not session
            or type(updated) is not int or not 0 <= now_ns-updated <= 200_000_000):
        return None
    streams = data.get('streams')
    stream = streams.get(side+'_controller') if isinstance(streams, dict) else None
    if not isinstance(stream, dict) or stream.get('fresh') is not True:
        return None
    payload = stream.get('payload')
    stamp, age = stream.get('source_timestamp_ns'), stream.get('age_ms')
    if (not isinstance(payload, dict) or type(payload.get('primary')) is not bool
            or type(stamp) is not int or stamp <= 0 or type(age) not in (int, float)
            or not math.isfinite(age) or not 0 <= age <= 200):
        return None
    deadline = updated/1e9 + .2 - age/1000
    if now_ns/1e9 > deadline:
        return None
    return dict(primary=payload['primary'], stamp=stamp, session=session, valid_until=deadline, trigger=payload.get('trigger'))


class ButtonEdge:
    def __init__(self):
        self.last_fire = -math.inf
        self.reset()

    def reset(self):
        self.context = self.stamp = None
        self.seen = 0.
        self.armed = False

    def update(self, sample, epoch, now):
        if not sample or now > sample['valid_until']:
            self.reset()
            return False
        stamp = sample['stamp']
        context = (epoch, sample['session'])
        if context != self.context or now-self.seen > .2 or (self.stamp and stamp < self.stamp):
            self.reset()
        self.context = context
        if stamp == self.stamp:
            return False
        self.stamp, self.seen = stamp, now
        if not sample['primary']:
            self.armed = True
            return False
        fire = self.armed and now-self.last_fire >= .4
        self.armed = False
        if fire:
            self.last_fire = now
        return fire


def mode_button(data, now_ns):
    sample = controller_sample(data, now_ns, 'left')
    if sample:
        sample.pop('trigger')
    return sample


def triggers(data, now_ns):
    result = {}
    for side in ('left', 'right'):
        sample = controller_sample(data, now_ns, side)
        if sample and type(sample['trigger']) in (int, float) and 0 <= sample['trigger'] <= 1:
            result[side] = sample
    return result
