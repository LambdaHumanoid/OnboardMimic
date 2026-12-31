"""Loopback-only stress diagnostic for single-frame status messages.

Compare the production sender with a buffered sender, keeping the same
latest-only subscriber. The buffered comparison is not a control transport.
"""
import argparse
import json
import time

import zmq

from onboardmimic.backends.reference.status_delivery import latest_publisher


def receive_until(sub, target, deadline):
    last = None
    while time.monotonic() < deadline:
        if sub.poll(1):
            last = int(sub.recv())
            if last == target:
                break
    return last


def trial(ctx, buffered, size):
    with (ctx.socket(zmq.PUB) if buffered else latest_publisher(ctx)) as pub, ctx.socket(zmq.SUB) as sub:
        if buffered:
            pub.setsockopt(zmq.SNDHWM, size+16)
        for sock in (pub, sub):
            sock.setsockopt(zmq.LINGER, 0)
        sub.setsockopt(zmq.CONFLATE, 1)
        sub.setsockopt(zmq.SUBSCRIBE, b'')
        port = pub.bind_to_random_port('tcp://127.0.0.1')
        sub.connect('tcp://127.0.0.1:%d' % port)
        deadline = time.monotonic()+2
        while time.monotonic() < deadline:
            pub.send(b'0')
            if receive_until(sub, 0, time.monotonic()+.01) == 0:
                break
        else:
            raise RuntimeError('Loopback subscriber not ready')
        for sequence in range(1, size+1):
            pub.send(str(sequence).encode())
        # Separate the final burst sample from recovery on a fresh tick.
        tick = time.monotonic()+.02
        tail = receive_until(sub, size, tick)
        time.sleep(max(0, tick-time.monotonic()))
        pub.send(str(size+1).encode())
        following = receive_until(sub, size+1, time.monotonic()+.02)
        return tail == size, following == size+1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trials', type=int, default=100)
    parser.add_argument('--size', type=int, default=2000)
    args = parser.parse_args()
    if args.trials < 1 or args.size < 1:
        parser.error('Positive trials and size required')
    result = dict(pyzmq=zmq.__version__, libzmq=zmq.zmq_version(), **vars(args))
    with zmq.Context() as ctx:
        for buffered, name in ((False,'production'),(True,'buffered_comparison')):
            runs = [trial(ctx,buffered,args.size) for _ in range(args.trials)]
            result[name] = dict(tail_misses_20ms=sum(not a for a,b in runs),
                                next_tick_misses_20ms=sum(not b for a,b in runs))
    print(json.dumps(result))


if __name__ == '__main__':
    main()
