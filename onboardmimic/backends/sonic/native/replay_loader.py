"""Isolated parsing/validation for large recorded plans; no robot interfaces."""
import json
import struct
import subprocess
import sys
import threading

from .replay_plan import validate


_HEADER = struct.Struct('<4sQQ')
_TOKEN = struct.Struct('<64f')


class _Tokens:
    """Decode only the sliding window, never the whole episode on the gateway."""
    def __init__(self, data):
        self.data = data

    def __len__(self):
        return len(self.data) // _TOKEN.size

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self)))]
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError(index)
        return list(_TOKEN.unpack_from(self.data, index * _TOKEN.size))


class _SourceIDs:
    def __init__(self, prefix, indices):
        self.prefix, self.indices = prefix, indices

    def __getitem__(self, index):
        return self.prefix + str(self.indices[index])


def _encode_anchor(plan):
    # compact_replay.validate guarantees consecutive indices and one parquet file.
    meta = dict(plan)
    frames = meta.pop('tokens')
    indices = meta.pop('source_indices')
    refs = meta.pop('source_reference_ids')
    meta['first_index'] = indices[0]
    meta['prefix'] = refs[0].rsplit(':', 1)[0] + ':'
    header = json.dumps(meta, allow_nan=False, separators=(',', ':')).encode()
    return (_HEADER.pack(b'OMT1', len(header), len(frames)) + header +
            b''.join(_TOKEN.pack(*frame) for frame in frames))


def _decode_anchor(raw):
    if len(raw) < _HEADER.size:
        raise ValueError('Truncated Anchor plan')
    magic, size, count = _HEADER.unpack_from(raw)
    start = _HEADER.size + size
    if magic != b'OMT1' or count < 2 or start + count * _TOKEN.size != len(raw):
        raise ValueError('Invalid Anchor plan framing')
    plan = json.loads(raw[_HEADER.size:start])
    first = plan.pop('first_index')
    indices = range(first, first + count)
    plan.update(tokens=_Tokens(memoryview(raw)[start:]), source_indices=indices,
                source_reference_ids=_SourceIDs(plan.pop('prefix'), indices))
    return plan


class PlanLoader:
    def __init__(self):
        self.lock = threading.Lock()

    def decode(self, payload, *, anchor=False):
        if not isinstance(payload, bytes) or not payload:
            raise ValueError('Invalid replay request size')
        if not self.lock.acquire(blocking=False):
            raise ValueError('Another replay plan is being validated')
        try:
            # Parsing and canonical JSON hashing hold the GIL for long periods.
            # A thread is insufficient: use a separate interpreter and return
            # only validated tokens, start pose and contract metadata.
            try:
                result = subprocess.run(
                    [sys.executable, '-m', __name__]+(['--anchor'] if anchor else []), input=payload,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
            except subprocess.TimeoutExpired as exc:
                raise ValueError('Replay plan validation timed out') from exc
            if result.returncode or not result.stdout:
                raise ValueError('Replay plan validation worker failed')
            if anchor and result.stdout.startswith(b'OMT1'):
                return _decode_anchor(result.stdout)
            value = json.loads(result.stdout)
            if not value.get('ok'):
                raise ValueError(value.get('error', 'Invalid replay plan'))
            if anchor:
                raise ValueError('Expected packed Anchor plan')
            return value['plan']
        finally:
            self.lock.release()


def main():
    try:
        raw = sys.stdin.buffer.read()
        request = json.loads(raw)
        if not isinstance(request, dict): raise ValueError('Request must be an object')
        if sys.argv[1:]==['--anchor']:
            from onboardmimic.backends.anchor1.replay import validate as check
        else:
            check=validate
        plan = check(request['plan'])
        if sys.argv[1:]==['--anchor']:
            sys.stdout.buffer.write(_encode_anchor(plan))
            return
        result = dict(ok=True, plan=plan)
    except (ValueError, TypeError, KeyError, IndexError, StopIteration, OverflowError) as exc:
        result = dict(ok=False, error=str(exc)[:2000])
    sys.stdout.write(json.dumps(result, allow_nan=False, separators=(',', ':')))


if __name__ == '__main__':
    main()
