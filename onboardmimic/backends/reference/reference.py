"""Read-only reference subprocess facade; OM's runtime needs no IK dependencies."""
import json
import logging
import os
import queue
import selectors
import subprocess
import threading
import time
import tempfile
from pathlib import Path


class Reference:
    def __init__(self, path):
        self.path = str(path)
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, name='wbc-reference', daemon=True)
        self.commands = queue.Queue(maxsize=1)
        self.lock = threading.Lock()
        self.packet = None
        self.at = 0.
        self.error = ''
        self.runtime_diagnostics = None
        self.calibration_report_id = None

    def calibrate(self):
        try: self.commands.put_nowait('calibrate')
        except queue.Full: raise ValueError('Reference calibration already pending')

    def run(self):
        process = None
        errors = tempfile.TemporaryFile()
        selector = selectors.DefaultSelector()
        try:
            process = subprocess.Popen([self.worker_interpreter(), '-m', self.worker_module, self.path],
                cwd=Path(__file__).resolve().parents[3], env=dict(os.environ, OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1'),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, bufsize=0)
            selector.register(process.stdout, selectors.EVENT_READ)
            mapping_requested = getattr(self, 'mapping_requested', None)
            sent_mode = None
            pending = b''
            while not self.stop.is_set():
                if process.poll() is not None:
                    errors.seek(0, 2); errors.seek(max(0, errors.tell()-4096))
                    raise RuntimeError('reference worker exited: '+str(process.returncode)+' '+errors.read().decode(errors='replace'))
                try: command = self.commands.get_nowait()
                except queue.Empty: command = None
                if command: process.stdin.write((command+'\n').encode())
                if mapping_requested:
                    enabled = mapping_requested()
                    if enabled != sent_mode:
                        process.stdin.write(b'map\n' if enabled else b'standby\n')
                        sent_mode = enabled
                if not selector.select(.1): continue
                pending += os.read(process.stdout.fileno(), 65536)
                if len(pending) > 500000: raise RuntimeError('reference packet limit exceeded')
                while b'\n' in pending:
                    line, pending = pending.split(b'\n', 1)
                    packet = json.loads(line)
                    for event in packet.pop('reference_events', []):
                        logging.getLogger('runtime_audit').info(json.dumps(event, ensure_ascii=False))
                    report = packet.get('calibration_timing')
                    if report and report.get('id') != self.calibration_report_id:
                        self.calibration_report_id = report['id']
                        logging.getLogger('runtime_audit').info(json.dumps(dict(
                            event='reference_calibration_timing', calibration=report,
                            initialization=packet.get('initialization_timing'))))
                    with self.lock:
                        self.packet, self.at = packet, packet['om_reference_published_monotonic']
        except Exception as exc:
            with self.lock: self.error = str(exc)
        finally:
            selector.close()
            errors.close()
            if process:
                if process.poll() is None: process.terminate()
                try: process.wait(timeout=2)
                except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=2)
                process.stdin.close(); process.stdout.close()

    def skeleton(self, **kwargs): return None
    def release_reference(self): pass
