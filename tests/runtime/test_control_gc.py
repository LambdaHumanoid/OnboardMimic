import gc
import unittest
from unittest.mock import Mock, patch

from onboardmimic.core.control_gc import RuntimeGC
from tests.runtime import test_native_lifecycle as native


class RuntimeGCTests(unittest.TestCase):
    def setUp(self):
        enabled = gc.isenabled()
        self.addCleanup(gc.enable if enabled else gc.disable)
        gc.enable()
        self.fixture = native.NativeTest()
        self.fixture.setUp()
        self.g = self.fixture.g
        self.event = Mock()
        self.gc = self.g.runtime_gc = RuntimeGC(self.event)

    def test_prepare_to_estop(self):
        self.g.guard = lambda: self.assertFalse(gc.isenabled())
        self.fixture.activate()
        self.gc.last_sample -= 61
        self.gc.poll(self.g)
        self.assertFalse(gc.isenabled())
        self.assertEqual(self.event.call_args.kwargs['stage'], 'monitor')
        self.assertGreater(self.event.call_args.kwargs['rss_bytes'], 0)
        self.fixture.command('estop')
        self.assertFalse(gc.isenabled())
        self.gc.poll(self.g)
        self.gc.poll(self.g)
        self.assertTrue(gc.isenabled())
        self.assertEqual([c.kwargs['stage'] for c in self.event.call_args_list],
                         ['prepare','monitor','idle'])
        self.assertGreaterEqual(self.event.call_args.kwargs['duration_ms'], 0)

    def test_failed_launch_and_retry(self):
        launch = self.g.launch
        self.g.launch = Mock(side_effect=RuntimeError('launch failed'))
        with self.assertRaisesRegex(RuntimeError, 'launch failed'):
            self.fixture.command('prepare_pose')
        self.gc.poll(self.g)
        self.assertTrue(gc.isenabled())
        self.g.launch = launch
        self.fixture.command('prepare_pose')
        self.assertFalse(gc.isenabled())
        self.g.halt()
        self.gc.poll(self.g)
        self.assertTrue(gc.isenabled())

    def test_cycles_reclaimed_only_after_idle(self):
        import weakref
        class Node:
            pass
        self.fixture.activate()
        node = Node()
        node.cycle = node
        ref = weakref.ref(node)
        del node
        self.gc.poll(self.g)
        self.assertIsNotNone(ref())
        self.g.halt()
        self.gc.poll(self.g)
        self.assertIsNone(ref())

    def test_collection_error_restores_original_setting(self):
        with patch.object(gc, 'collect', side_effect=RuntimeError('failed')):
            with self.assertRaisesRegex(RuntimeError, 'failed'):
                self.fixture.command('prepare_pose')
        self.assertTrue(gc.isenabled())
        self.assertEqual(self.fixture.launches, 0)

    def test_guard_rejection_and_prior_disabled(self):
        gc.disable()
        self.g.guard = Mock(side_effect=ValueError('conflict'))
        with self.assertRaisesRegex(ValueError, 'conflict'):
            self.fixture.command('prepare_pose')
        self.gc.poll(self.g)
        self.assertFalse(self.gc.active)
        self.assertFalse(gc.isenabled())
        self.assertEqual(self.fixture.launches, 0)

    def test_stop_waits_for_child_and_bridge(self):
        self.fixture.activate()
        self.g.phase = 'error'
        self.gc.poll(self.g)
        self.assertFalse(gc.isenabled())
        self.fixture.proc.code = 1
        self.g.protection_executor = bridge = Mock()
        for overrides in (dict(fresh=False),dict(error='lost'),dict(phase=1),
                          dict(armed=True),dict(watching=True)):
            bridge.snapshot.return_value = dict(dict(fresh=True, phase=0), **overrides)
            self.gc.poll(self.g)
            self.assertFalse(gc.isenabled())
        bridge.snapshot.return_value = dict(fresh=True, phase=2)
        self.gc.poll(self.g)
        self.assertTrue(gc.isenabled())

    def test_fast_restart_does_not_collect_during_takeover(self):
        self.fixture.activate()
        self.g.halt()
        with patch.object(gc, 'collect', side_effect=AssertionError('unexpected GC')):
            self.fixture.command('prepare_pose')
            self.gc.poll(self.g)
        self.assertFalse(gc.isenabled())

    def test_slow_collection_does_not_bypass_freshness(self):
        def slow():
            self.fixture.now += .3
            return 0
        with patch.object(gc, 'collect', side_effect=slow), self.assertRaises(ValueError):
            self.fixture.command('prepare_pose')
        self.assertEqual(self.fixture.launches, 0)
        self.gc.poll(self.g)
        self.assertTrue(gc.isenabled())
