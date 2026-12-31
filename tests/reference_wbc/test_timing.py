import unittest
from unittest.mock import Mock, patch
from onboardmimic.backends.reference.timing import RunnerTiming, EvidenceWriter


class TimingTest(unittest.TestCase):
    def test_slow_log_sink_drops_reports_instead_of_blocking_control(self):
        with patch('threading.Thread'):
            writer = EvidenceWriter()
        for i in range(100):
            writer.submit(dict(sequence=i))
        self.assertEqual(writer.pending.qsize(), 2)
        self.assertEqual(writer.dropped, 98)

    def test_bounded_history_and_failure_stage(self):
        timing = RunnerTiming()
        self.addCleanup(timing.close)
        for i in range(40):
            timing.begin(i)
            timing.mark('command_received')
            timing.mark('output_sent')
            timing.finish()
        timing.begin(40)
        timing.current['protection'] = dict(fenced=True)
        report = timing.failure(RuntimeError('OM protection admission lost'))
        self.assertEqual(len(report['recent']), 32)
        self.assertEqual(report['recent'][0]['next_sequence'], 8)
        self.assertTrue(report['current']['protection']['fenced'])
        self.assertIn('failure', report['current']['stages'])
        self.assertGreaterEqual(report['current']['stages']['failure']['wall_ms'], 0)

    def test_scheduler_deltas_distinguish_cpu_queue_from_wall_time(self):
        timing = RunnerTiming()
        self.addCleanup(timing.close)
        timing.scheduler = Mock(side_effect=[(1000000, 3, 2, 1), (8000000, 6, 3, 3)])
        timing.begin(1)
        timing.mark('policy_step')
        stage = timing.current['stages']['policy_step']
        self.assertEqual(stage['runqueue_ms'], 7)
        self.assertEqual(stage['scheduled_slices'], 3)
        self.assertEqual(stage['voluntary_switches'], 1)
        self.assertEqual(stage['involuntary_switches'], 2)

    def test_spikes_retained_but_reports_throttled_and_bounded(self):
        reporter = Mock()
        timing = RunnerTiming(reporter=reporter)
        self.addCleanup(timing.close)
        for i in range(50):
            timing.begin(i)
            timing.wall = i*.2
            timing.current.update(feedback_age_at_receive_ms=18)
            timing.current['stages'] = dict(command_received=dict(wall_ms=2), output_sent=dict(wall_ms=27))
            timing.finish()
        self.assertEqual(reporter.call_count, 2)
        self.assertEqual(len(timing.spikes), 16)
        self.assertEqual(timing.current['feedback_age_at_output_ms'], 43)
        self.assertLessEqual(len(reporter.call_args.args[0]['recent']), 8)
        self.assertEqual(len(timing.failure('fault')['spikes']), 16)

    def test_missing_schedstat_does_not_stop_timing(self):
        with patch('os.open', side_effect=OSError('unavailable')):
            timing = RunnerTiming()
        timing.begin(1)
        timing.mark('command_received')
        self.assertNotIn('runqueue_ms', timing.current['stages']['command_received'])
        self.assertIn('wall_ms', timing.current['stages']['command_received'])
        timing.close()

    def test_gap_includes_wait_even_after_a_reported_slow_step(self):
        reporter = Mock()
        timing = RunnerTiming(reporter=reporter)
        self.addCleanup(timing.close)
        for i, stamp, wall, pack, output in (
                (35664, 1001000000, 1., 1., 37),
                (35665, 1042707787, 1.025, 1.041, 25),
                (35666, 1082707787, 1.065, 1.081, 25)):
            timing.begin(i+100)
            timing.wall = wall
            timing.current.update(inference_started_ns=stamp, inference_index=i,
                previous_sleep_ms=2, wake_late_ms=3, wake_runqueue_ms=2,
                transport_timing=dict(pack_started_at=pack),
                stages=dict(command_available=dict(wall_ms=15, runqueue_ms=2),
                            mode_transition=dict(runqueue_ms=3),
                            command_received=dict(wall_ms=16), output_sent=dict(wall_ms=output)))
            timing.finish()
        self.assertEqual(reporter.call_count, 2)
        report = reporter.call_args.args[0]
        self.assertEqual(report['event'], 'reference_inference_gap')
        self.assertEqual(report['previous']['inference_index'], 35664)
        self.assertEqual(report['current']['inference_gap_ms'], 41.707787)
        detail = report['current']['pre_inference']
        self.assertAlmostEqual(detail['dispatch_gap_ms'], 41)
        self.assertAlmostEqual(detail['loop_to_inference_ms'], 17.707787)
        self.assertEqual(detail['pre_inference_runqueue_ms'], 3)
        self.assertNotIn('pre_inference', timing.current)
        self.assertEqual(len(timing.spikes), 2)
