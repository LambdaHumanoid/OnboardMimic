"""Latest measured state, independent of mode/authority publication cadence."""
import time

FEEDBACK_PORT_OFFSET = 100


class LiveFeedback:
    def __init__(self, context, port, key):
        import zmq
        self.key = key
        self.packet = None
        self.diagnostic = {}
        self.socket = context.socket(zmq.SUB)
        self.socket.setsockopt(zmq.SUBSCRIBE, b'')
        self.socket.setsockopt(zmq.CONFLATE, 1)
        self.socket.connect('tcp://127.0.0.1:%d' % port)

    def latest(self, fallback=None):
        """Fallback is measured LowState from an already-authorized command.

        Neither channel may refresh a timestamp or substitute a target state.
        """
        import msgpack
        if self.socket.poll(0):
            packet = msgpack.unpackb(self.socket.recv(), raw=False)
            if packet.get('key') != self.key or packet.get('schema') != 1:
                raise ValueError('Measured feedback channel identity mismatch')
            self.packet = packet
        now = time.monotonic()
        self.diagnostic = dict(selected=None, independent_sequence=(self.packet or {}).get('sequence'),
                               independent_published_at=(self.packet or {}).get('published_at'))
        candidates = []
        for source, packet in (('independent', self.packet), ('control', fallback)):
            if packet is None: continue
            at = packet.get('received_at')
            if type(at) not in (int, float) or not 0 <= now-at:
                raise ValueError('Measured feedback timestamp invalid')
            self.diagnostic[source+'_age_ms'] = (now-at)*1000
            candidates.append((at, source, packet))
        if not candidates: return None
        at, source, packet = max(candidates, key=lambda item: item[0])
        self.diagnostic['selected'] = source
        if not now-at < .05:
            raise ValueError('Measured feedback channel stale')
        return packet

    def close(self):
        self.socket.close(0)


class SelectedFeedback:
    """Latest selected LowState, consumed in the policy process without OM's GIL."""
    def __init__(self, context, session):
        import zmq
        from onboardmimic.robots.unitree_g1.continuity.selected import endpoint
        address = endpoint(session)
        self.session = session
        self.socket = context.socket(zmq.SUB)
        self.socket.setsockopt(zmq.SUBSCRIBE, b'')
        self.socket.setsockopt(zmq.CONFLATE, 1)
        self.socket.setsockopt(zmq.MAXMSGSIZE, 150000)
        self.socket.connect(address)
        self.packet = None
        self.diagnostic = {}

    def latest(self, selection):
        import msgpack
        self.diagnostic = dict(selected='state_mux')
        if (selection.get('session') != self.session or selection.get('source') not in ('primary','standby')
                or type(selection.get('generation')) is not int):
            raise ValueError('Feedback relay selection unavailable')
        if self.socket.poll(0):
            data = msgpack.unpackb(self.socket.recv(), raw=False)
            if (data.get('schema') != 1 or data.get('session') != self.session
                    or type(data.get('sequence')) is not int or data['sequence'] <= 0
                    or type(data.get('tick')) is not int or not 0 <= data['tick'] < 2**32):
                raise ValueError('Invalid selected feedback identity')
            old = self.packet
            if old and (data['sequence'] <= old['sequence'] or data['captured'] <= old['captured']
                        or not 0 < (data['tick']-old['tick']) % 2**32 < 2**31):
                raise ValueError('Selected feedback regressed')
            self.packet = data
        data = self.packet
        if data is None:
            return None
        now = time.monotonic()
        if any(type(data.get(k)) not in (int,float) or not 0 < data[k] <= now
               for k in ('published','captured','imu_captured')):
            raise ValueError('Invalid native feedback timestamp')
        at, imu_at = data['captured'], data['imu_captured']
        self.diagnostic.update(source=data['source'],generation=data['generation'],
            sequence=data['sequence'], tick=data['tick'], captured=at,
            native_age_ms=(now-at)*1000, imu_age_ms=(now-imu_at)*1000,
            relay_age_ms=(now-data['published'])*1000)
        if (data['source'] != selection['source'] or data['generation'] != selection['generation']
                or type(data['generation']) is not int):
            raise ValueError('Selected feedback source changed')
        if not max(at,imu_at) <= data['published'] or not now-min(at,imu_at) < .05:
            raise ValueError('Measured feedback channel stale')
        body = msgpack.unpackb(data['body'],raw=False)
        if body['tick'] != data['tick']:
            raise ValueError('Selected feedback tick mismatch')
        return dict(received_at=at, sequence=data['sequence'], body=body,
                    torso_imu=msgpack.unpackb(data['imu'],raw=False), secondary_feedback_at=imu_at)

    def close(self):
        self.socket.close(0)
