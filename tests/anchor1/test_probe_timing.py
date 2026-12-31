import unittest
from unittest.mock import Mock, patch

from tests.anchor1.probe_timing import ProbeTiming, delta


class TimingTest(unittest.TestCase):
    def test_protected_probe_preserves_timeout_and_forwards_arguments(self):
        timing = ProbeTiming(123)
        target = Mock(side_effect=TimeoutError('deadline'))
        with patch('tests.anchor1.probe_timing.sample',return_value=None):
            with self.assertRaisesRegex(TimeoutError, 'deadline.*wall_ms.*policy'):
                timing.protected_step(target, 1, mark=2)
        target.assert_called_once_with(1,mark=2)

    def test_deadline_is_inclusive_and_cycle_budget_is_separate(self):
        timing = ProbeTiming(123)
        with patch('tests.anchor1.probe_timing.sample', return_value=None), \
             patch('tests.anchor1.probe_timing.time.monotonic_ns',
                   side_effect=[0,20000000,30000000,51000000,60000000,100000000]):
            for action in ('planner','pose','home'):
                timing.step(Mock(),{},0,action)
        result = timing.report()
        self.assertEqual(result['ticks'],3)
        self.assertEqual(result['cycle_overruns'],2)
        self.assertEqual(result['deadline_exceedances'],1)
        self.assertFalse(result['passed'])
        self.assertEqual(result['slowest']['action'],'home')
        self.assertIsNone(result['slowest']['policy'])

    def test_time_attribution_and_missing_counters(self):
        self.assertEqual(delta((100,200),(5000100,7000200)),dict(cpu_ms=5,runqueue_ms=7))
        self.assertIsNone(delta((100,200),(110,199)))
        self.assertIsNone(delta(None,(0,0)))

    def test_decoder_profile_accounts_for_wait_after_submission(self):
        timing = ProbeTiming(123, profile_decoder=True)
        pipeline = Mock()
        pipeline.policy.tick = 12
        snapshot = pipeline.policy.trace.snapshot
        snapshot.return_value = dict(stages=[
            dict(stage='decoder_'+name, wall_ms=t)
            for name,t in [('input_copy',1),('enqueue',2),('output_copy',3),('stream_sync',4),
                           ('postprocess',20)]])
        timing.step(pipeline,{},0,'pose')
        snapshot.assert_called_once_with(11)
        profile = timing.report()['decoder_ms']
        self.assertEqual(profile['enqueue']['maximum'],2)
        self.assertEqual(profile['sync']['maximum'],4)
        self.assertEqual(profile['total']['maximum'],10)
        snapshot.return_value = None
        with self.assertRaisesRegex(RuntimeError,'Missing decoder trace'):
            timing.step(pipeline,{},0,'pose')
