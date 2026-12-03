"""One-shot stop evidence; disk work never runs on the control thread."""
import json
import math
import queue
import threading
from pathlib import Path


def json_safe(value):
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    return value


class StopIncidentWriter:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.queue = queue.Queue(maxsize=32)
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, name='stop-evidence', daemon=True)
        self.thread.start()

    def submit(self, evidence):
        receipt = {'state': 'queued'}
        try:
            self.queue.put_nowait((evidence, receipt))
        except queue.Full:
            receipt.update(state='failed', error='stop evidence queue full')
        return receipt

    def _write(self, evidence):
        import os
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / (evidence['id'] + '.json')
        temporary = path.with_suffix('.tmp')
        with temporary.open('w', encoding='utf-8') as output:
            json.dump(json_safe(evidence), output, ensure_ascii=False, allow_nan=False)
            output.flush()
            os.fsync(output.fileno())
        temporary.replace(path)
        return str(path)

    def _run(self):
        while not self.stop.is_set() or not self.queue.empty():
            try:
                evidence, receipt = self.queue.get(timeout=1)
            except queue.Empty:
                continue
            try:
                receipt.update(path=self._write(evidence), state='saved')
            except Exception as exc:
                receipt.update(error=str(exc), state='failed')
            finally:
                self.queue.task_done()

    def close(self):
        self.stop.set()
        self.thread.join(timeout=2)
