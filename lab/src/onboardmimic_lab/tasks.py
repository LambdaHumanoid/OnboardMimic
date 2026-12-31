"""Task metadata shared by capture and replay; episode files stay immutable."""
import hashlib
import json
import threading
import time
import uuid
from pathlib import Path
from .dataset_io import write_json, episode_metadata_paths, read_episode_metadata
from .lerobot_storage import catalog as lerobot_entries


def identity(metadata):
    description = metadata.get('task_description', metadata.get('task', ''))
    task_id = metadata.get('task_id')
    if not task_id:
        task_id = 'legacy-' + hashlib.sha256(json.dumps(description, ensure_ascii=False).encode()).hexdigest()[:24]
    return dict(id=task_id, name=metadata.get('task_name', description), description=description)


class Tasks:
    def __init__(self, root):
        self.root = Path(root)
        (self.root/'tasks').mkdir(exist_ok=True)

    def list(self, *, records=None):
        if records is None:
            records = _records(self.root)
        tasks = {}
        for _, _, metadata in records:
            row = identity(metadata)
            tasks[row['id']] = row
        for path in sorted((self.root/'tasks').glob('*.json')):
            row = json.loads(path.read_text());row.setdefault('name',row.get('description',''));tasks[row['id']] = row
        return list(tasks.values())

    def resolve(self, request):
        task_id = request.get('task_id')
        if task_id:
            for row in self.list():
                if row['id'] == task_id:
                    return row
            raise ValueError('unknown task id')
        description = request.get('task_description', request.get('task', ''))
        name = request.get('task_name', '')
        if not isinstance(name, str) or len(name) > 100:
            raise ValueError('invalid task name')
        if not isinstance(description, str) or len(description) > 500:
            raise ValueError('invalid task metadata')
        row = dict(id=uuid.uuid4().hex, name=name.strip(), description=description.strip(), created_realtime_ns=time.time_ns())
        write_json(self.root/'tasks'/(row['id']+'.json'), row)
        return row


def _saved_records(root, saved_entries=None):
    if saved_entries is None: saved_entries = lerobot_entries(root)
    for entry in saved_entries:
        meta = entry['om']['source_manifest']
        yield meta.get('created_realtime_ns', 0), entry['om']['id'], meta


def _records(root, saved_entries=None, *, saved_records=None):
    records = list(_saved_records(root, saved_entries) if saved_records is None else saved_records)
    for folder in ('episodes', 'pending', 'discarded'):
        for manifest in episode_metadata_paths(root/folder):
            try:
                metadata = read_episode_metadata(manifest)
                records.append((metadata.get('created_realtime_ns', 0), manifest.parent.name, metadata))
            except (ValueError, OSError):
                continue
    return records


def episode_numbers(root, *, saved_entries=None, records=None):
    """Stable task-local numbers, including discarded and pending captures."""
    root = Path(root); path = root/'episode-numbers.json'
    numbers = json.loads(path.read_text()) if path.exists() else {}
    if records is None:
        records = _records(root, saved_entries)
    for _, eid, metadata in records:
        index = metadata.get('episode_index')
        if type(index) is int and index >= 0:
            numbers[eid] = dict(task_id=identity(metadata)['id'], index=index)
    next_index = {}
    for row in numbers.values():
        next_index[row['task_id']] = max(next_index.get(row['task_id'], 0), row['index']+1)
    for _, eid, metadata in sorted(records, key=lambda r:(r[0],r[1])):
        if eid in numbers:continue
        tid = identity(metadata)['id'];index = next_index.get(tid, 0)
        numbers[eid] = dict(task_id=tid, index=index);next_index[tid] = index+1
    return numbers


def reserve_episode(root, task_id, episode_id):
    numbers = episode_numbers(root)
    index = max((r['index'] for r in numbers.values() if r['task_id']==task_id), default=-1)+1
    numbers[episode_id] = dict(task_id=task_id, index=index)
    write_json(Path(root)/'episode-numbers.json', numbers)
    return index


class StatusCatalog:
    """Collector UI snapshot. Authoritative commands always read live metadata."""
    def __init__(self, tasks):
        self.tasks = tasks
        self.root = tasks.root
        self.lock = threading.Lock()
        self.signature = None
        self.saved_signature = None

    @staticmethod
    def _stamp(path):
        try:
            stat = path.stat()
        except FileNotFoundError:
            return None
        return (stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)

    def snapshot(self, episode_id):
        # No collector lock here. The exporter can atomically replace files
        # independently. A change during a read invalidates the next snapshot.
        with self.lock:
            root = self.root
            saved = tuple(self._stamp(p/'meta/episodes.jsonl') for p in (root, root/'anchor1'))
            paths = [root/'episode-numbers.json', *(root/'tasks').glob('*.json')]
            for folder in ('pending', 'episodes', 'discarded'):
                paths.extend(episode_metadata_paths(root/folder))
            signature = (saved, {p:self._stamp(p) for p in paths})
            if signature != self.signature:
                if saved != self.saved_signature:
                    # Keep only fields used for task identity and numbering.
                    fields = ('task_id','task_name','task_description','task',
                              'created_realtime_ns','episode_index')
                    self.saved = [(at, eid, {k:meta[k] for k in fields if k in meta})
                                  for at, eid, meta in _saved_records(root)]
                    self.saved_signature = saved
                records = _records(root, saved_records=self.saved)
                numbers = episode_numbers(root, records=records)
                tasks = self.tasks.list(records=records)
                pending = []
                for path in sorted(paths):
                    if path.parent.parent != root/'pending' or path.name != 'manifest.json':
                        continue
                    try:
                        m = json.loads(path.read_text())
                    except FileNotFoundError:
                        continue  # Concurrent save or discard.
                    eid = path.parent.name
                    pending.append(dict(id=eid, status=m['status'], task=m.get('task',''),
                                        episode_index=numbers.get(eid,{}).get('index')))
                self.numbers, self.rows, self.pending = numbers, tasks, pending
                self.signature = signature
            return dict(tasks=[dict(t) for t in self.rows], pending=[dict(p) for p in self.pending],
                        episode_index=self.numbers.get(episode_id,{}).get('index'))
