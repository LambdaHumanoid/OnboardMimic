import gc
import unittest
import weakref
from onboardmimic.backends.reference.control_gc import ControlGC
from onboardmimic.backends.reference.timing import RunnerTiming


class ControlGCTest(unittest.TestCase):
    def setUp(self):
        self.enabled = gc.isenabled()

    def tearDown(self):
        if self.enabled: gc.enable()
        else: gc.disable()

    def test_reference_counting_still_releases_objects(self):
        class Object: pass
        guard = ControlGC()
        guard.start()
        try:
            self.assertFalse(gc.isenabled())
            obj = Object()
            ref = weakref.ref(obj)
            del obj
            self.assertIsNone(ref())
        finally:
            guard.close()
        self.assertEqual(gc.isenabled(), self.enabled)
        self.assertNotIn(guard.callback, gc.callbacks)

    def test_explicit_collection_is_attributed_to_current_stage(self):
        guard = ControlGC()
        guard.start()
        timing = RunnerTiming(gc_monitor=guard)
        try:
            timing.begin(1)
            cycle = []
            cycle.append(cycle)
            del cycle
            gc.collect(2)
            timing.mark('command_received')
            self.assertEqual(timing.current['stages']['command_received']['gc_collections'], 1)
            self.assertGreater(timing.current['stages']['command_received']['gc_pause_ms'], 0)
            report = timing.failure('test')
            self.assertFalse(report['gc']['automatic_enabled'])
            self.assertEqual(report['gc']['events'][-1]['generation'], 2)
            self.assertGreaterEqual(report['gc']['events'][-1]['collected'], 1)
        finally:
            timing.close()
            guard.close()

    def test_preserves_previously_disabled_gc(self):
        gc.disable()
        guard = ControlGC()
        guard.start()
        guard.close()
        guard.close()
        self.assertFalse(gc.isenabled())
