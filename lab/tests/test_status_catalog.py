import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from onboardmimic_lab.collection import Collector
from onboardmimic_lab.dataset_io import write_json
from onboardmimic_lab.tasks import lerobot_entries
from test_collection import fixture_config, active


class StatusCatalogTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.c = Collector(fixture_config(self.root), active, worker=lambda raw: None)
        self.addCleanup(self.c.close)

    def test_cached_until_atomic_replacement_and_isolated_from_callers(self):
        path = self.root/'anchor1/meta/episodes.jsonl'
        path.parent.mkdir(parents=True)
        self.c.episode_id = 'abc'
        def publish(index):
            entry = dict(om=dict(id='abc', source_manifest=dict(task_id='t',
                         task_name='walk', episode_index=index)))
            temp = path.with_suffix('.tmp')
            temp.write_text(json.dumps(entry)+'\n')
            temp.replace(path)
        with patch('onboardmimic_lab.tasks.lerobot_entries', wraps=lerobot_entries) as read:
            publish(2)
            first = self.c.status()
            first['tasks'][0]['name'] = 'mutated'
            self.assertEqual(self.c.status()['tasks'][0]['name'], 'walk')
            self.assertEqual(self.c.status()['episode_index'], 2)
            write_json(self.root/'tasks/t.json', dict(id='t', name='updated'))
            self.assertEqual(self.c.status()['tasks'][0]['name'], 'updated')
            self.assertEqual(read.call_count, 1)
            publish(3)
            self.assertEqual(self.c.status()['episode_index'], 3)
            self.assertEqual(read.call_count, 2)

    def test_pending_transitions_and_start_guard_use_current_files(self):
        self.assertFalse(self.c.status()['pending'])
        path = self.root/'pending'/('a'*32)/'manifest.json'
        path.parent.mkdir()
        write_json(path, dict(task='walk', status='failed', episode_index=4))
        with self.assertRaisesRegex(ValueError, 'pending episode'):
            self.c.command(dict(action='start'))
        self.assertEqual(self.c.status()['pending'][0]['episode_index'], 4)
        write_json(path, dict(task='walk', status='review'))
        self.assertEqual(self.c.status()['pending'][0]['status'], 'review')
        path.parent.rename(self.root/'discarded'/path.parent.name)
        self.assertFalse(self.c.status()['pending'])

    def test_slow_catalog_read_does_not_hold_lifecycle_lock(self):
        entered, release = threading.Event(), threading.Event()
        def delayed(root):
            entered.set()
            release.wait(3)
            return []
        with patch('onboardmimic_lab.tasks.lerobot_entries', side_effect=delayed):
            self.c.state = 'recording'
            query = threading.Thread(target=self.c.status)
            query.start()
            try:
                self.assertTrue(entered.wait(1))
                self.assertTrue(self.c.lock.acquire(timeout=.2))
                try:
                    self.c.command(dict(action='stop'), reply=False)
                    self.assertTrue(self.c.stop_event.is_set())
                finally:
                    self.c.lock.release()
            finally:
                release.set()
                query.join(2)
            self.assertFalse(query.is_alive())
