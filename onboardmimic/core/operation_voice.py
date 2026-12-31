"""Best-effort operation announcements, isolated from control and protection state."""
from collections import deque
import json
import logging
import math
import os
import queue
import socket
import struct
import threading
import time
from pathlib import Path


class OperationVoice:
    def __init__(self, path, clock=time.monotonic, settings_path=None, history=None):
        self.history = history
        self.path, self.clock = str(path), clock
        self.settings_path = Path(settings_path) if settings_path else None
        self.enabled = True
        if self.settings_path and self.settings_path.exists():
            try:
                value = json.loads(self.settings_path.read_text()).get('enabled')
                if type(value) is bool: self.enabled = value
            except (OSError, ValueError):
                logging.getLogger(__name__).warning('Unable to read operation voice preference')
        self.pending = queue.Queue(maxsize=8)
        self.lock = threading.Lock()
        self.settings_lock = threading.Lock()
        self.seen = deque(maxlen=128)
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name='operation-voice')
        self.thread.start()

    def settings(self, request=None):
        if request is None:
            return dict(enabled=self.enabled)
        if set(request) != {'enabled'} or type(request['enabled']) is not bool:
            raise ValueError('Invalid voice setting')
        # A mode confirmation must never wait for preference file I/O.
        with self.settings_lock:
            if self.settings_path:
                self.settings_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.settings_path.with_suffix('.tmp')
                tmp.write_text(json.dumps(request))
                os.replace(tmp, self.settings_path)
            with self.lock:
                self.enabled = request['enabled']
                if not self.enabled:
                    while True:
                        try: self.pending.get_nowait()
                        except queue.Empty: break
            return dict(enabled=self.enabled)

    def notify(self, clip, event_id, at=None):
        if clip not in ('planner', 'pose', 'start', 'stop'):
            raise ValueError('Invalid operation voice')
        if not isinstance(event_id, str) or not 1 <= len(event_id) <= 128:
            raise ValueError('Invalid operation event identity')
        at = self.clock() if at is None else at
        if type(at) not in (float, int) or not math.isfinite(at) or not 0 <= self.clock()-at <= 3:
            return False
        with self.lock:
            if not self.enabled or self.closed.is_set() or event_id in self.seen:
                return False
            self.seen.append(event_id)
            try: self.pending.put_nowait((clip, at))
            except queue.Full: return False
            if self.history is not None:
                self.history.append(dict(clip=clip, stage='queued', at_ns=time.monotonic_ns()))
        return True

    def recording(self, request):
        if request.get('clip') not in ('start', 'stop'):
            raise ValueError('Invalid recording announcement')
        return dict(queued=self.notify(request['clip'], request['event_id'], request['at']))

    def _send(self, clip):
        # A separate socket: advisory audio must never update protection caches
        # or turn a failed playback into a controller admission failure.
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as sock:
            sock.settimeout(.1)
            sock.connect(self.path)
            _, uid, _ = struct.unpack('3i', sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if uid != os.getuid(): raise RuntimeError('Voice peer UID mismatch')
            sock.sendall(json.dumps(dict(protocol=1, action='operation_voice', clip=clip)).encode())
            result = json.loads(sock.recv(8192))
            if not result.get('ok') or result.get('protocol') != 1:
                raise RuntimeError('Operation voice unavailable')
            return result.get('queued')

    def _run(self):
        while not self.closed.is_set():
            try: clip, at = self.pending.get(timeout=.1)
            except queue.Empty: continue
            if not self.enabled or self.clock()-at > 3: continue
            start = time.monotonic_ns()
            accepted = None
            try: accepted = self._send(clip)
            except Exception as exc:
                logging.getLogger('runtime_audit').warning('operation_voice_unavailable: %s', exc)
            finally:
                if self.history is not None:
                    self.history.append(dict(clip=clip, stage='bridge', start_ns=start,
                                             end_ns=time.monotonic_ns(), accepted=accepted))

    def close(self):
        self.closed.set()
        self.thread.join(timeout=.3)
