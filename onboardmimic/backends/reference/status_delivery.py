"""Bounded latest-state delivery and end-to-end receipt diagnostics."""
from collections import deque


def latest_publisher(ctx):
    import zmq
    sock = ctx.socket(zmq.PUB)
    # SNDHWM=1 drops new messages when the old slot is occupied. State streams
    # must replace that old slot instead. Every message here is a single frame.
    sock.setsockopt(zmq.CONFLATE, 1)
    return sock


class StatusDelivery:
    def __init__(self):
        self.accepted = None
        self.last_received = None
        self.rejected = 0
        self.recent = deque(maxlen=16)

    def accept(self, value, now, key, pid, session, *, received_at=None):
        if received_at is None: received_at = now
        reason = None
        at = value.get('at')
        sequence = value.get('attempted_output_sequence')
        if value.get('key') != key: reason = 'key_mismatch'
        elif pid is None or value.get('pid') != pid: reason = 'pid_mismatch'
        elif value.get('session') != session: reason = 'session_mismatch'
        elif type(at) not in (float, int) or not at <= received_at <= now or not now-at < .1: reason = 'status_timestamp_expired_or_invalid'
        elif type(sequence) is not int or sequence < 1: reason = 'invalid_sequence'
        elif (self.accepted and self.accepted['pid'] == pid and self.accepted['session'] == session
              and (sequence <= self.accepted['sequence'] or at <= self.accepted['sent_at'])):
            reason = 'status_regression'
        event = dict(received_at=received_at, sent_at=at, sequence=sequence,
                     pid=value.get('pid'), session=value.get('session'), rejection=reason)
        self.last_received = event
        self.recent.append(event)
        if reason:
            self.rejected += 1
            return False
        self.accepted = event
        return True

    def snapshot(self):
        return dict(accepted=self.accepted, last_received=self.last_received,
                    rejected=self.rejected, recent=list(self.recent))
