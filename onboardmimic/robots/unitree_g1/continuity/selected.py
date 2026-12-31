"""Read-only, single-part feed of StateMux-selected measurements.

A session-scoped Linux abstract socket keeps this local and separate from
the multipart console feed. Only the mux may choose the active reader.
"""
import re


def endpoint(session):
    if not isinstance(session, str) or not re.fullmatch('[a-f0-9]{32}', session):
        raise ValueError('Invalid feedback relay session')
    return 'ipc://@om-selected-'+session


class SelectedPublisher:
    def __init__(self, context, session):
        import zmq
        self.session = session
        self.count = 0
        self.last = None
        self.socket = context.socket(zmq.PUB)
        self.socket.setsockopt(zmq.LINGER, 0)
        self.socket.setsockopt(zmq.SNDHWM, 3)
        self.socket.bind(endpoint(session))

    def publish(self, mux, frame, now):
        import zmq, msgpack
        if frame.topic != 'rt/lowstate':
            return
        # Keep bandwidth bounded; immediately publish a new selection.
        if (self.last and self.last[0] == mux.generation
                and frame.captured-self.last[1] < .004):
            return
        imu = mux.frames[frame.source, 'rt/secondary_imu']
        if imu.session != frame.session or frame.source != mux.active:
            return
        self.last = mux.generation, frame.captured
        self.count += 1
        data = dict(schema=1, session=self.session, generation=mux.generation,
                    source=frame.source, sequence=self.count, tick=frame.tick,
                    captured=frame.captured, published=now, body=frame.payload,
                    imu_captured=imu.captured, imu=imu.payload)
        self.socket.send(msgpack.packb(data, use_bin_type=True), zmq.NOBLOCK)

    def close(self):
        self.socket.close(0)
