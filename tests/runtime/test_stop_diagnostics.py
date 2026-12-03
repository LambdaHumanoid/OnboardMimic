import json
import tempfile
import threading
import unittest
from pathlib import Path
from tests.runtime import test_native_lifecycle as fixtures
from onboardmimic.core.stop_diagnostics import StopIncidentWriter


class StopDiagnosticsTest(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.NativeTest()
        self.f.setUp()
        self.f.activate()
        self.g = self.f.g

    def test_exact_joint_and_snapshot_survive_feedback_recovery(self):
        self.g.latest['rt/lowstate'][1]['motor_state'][4]['dq'] = -13.95
        self.g.tick()
        evidence = self.g.stop_diagnostic['evidence']
        self.assertEqual(self.f.proc.kills, 1)
        self.assertEqual(evidence['reasons'][0]['code'], 'joint_overspeed')
        self.assertEqual(evidence['reasons'][0]['name'], 'left_ankle_pitch')
        self.assertEqual(evidence['reasons'][0]['dq'], -13.95)
        self.assertEqual(evidence['speed_limit_rad_s'], 12.5)
        self.assertEqual(evidence['decision_monotonic_s'], 100.)
        self.g.latest['rt/lowstate'][1]['motor_state'][4]['dq'] = 0.
        self.assertEqual(evidence['joints'][4]['dq'], -13.95)
        self.assertIn('left_ankle_pitch', self.g.failure)
        json.dumps(evidence, allow_nan=False)

    def test_low_latency_threshold_and_fault(self):
        self.g.backend.selected_model = 'low_latency'
        self.f.refresh(dq=17.)
        self.g.tick()
        self.assertEqual(self.f.proc.kills, 0)
        self.g.latest['rt/lowstate'][1]['motor_state'][10].update(dq=18.1, motorstate=8)
        self.g.tick()
        e = self.g.stop_diagnostic['evidence']
        self.assertEqual(e['speed_limit_rad_s'], 18.)
        self.assertEqual([r['code'] for r in e['reasons']], ['joint_fault', 'joint_overspeed'])
        self.assertEqual(e['reasons'][0]['motorstate'], 8)

    def test_stale_missing_and_invalid_are_distinguished(self):
        self.f.now += .6
        self.g.tick()
        self.assertEqual(self.g.stop_diagnostic['evidence']['reasons'][0]['code'], 'feedback_stale')
        self.setUp()
        del self.g.latest['rt/secondary_imu']
        self.g.tick()
        self.assertEqual(self.g.stop_diagnostic['evidence']['reasons'][0]['code'], 'feedback_missing')
        self.setUp()
        self.f.refresh(dq=float('nan'))
        self.g.tick()
        e = self.g.stop_diagnostic['evidence']
        self.assertEqual(e['reasons'][0]['code'], 'joint_value_invalid')
        self.assertEqual(e['joints'][0]['dq'], 'nan')
        json.dumps(e, allow_nan=False)

    def test_async_persistence_and_new_prepare(self):
        with tempfile.TemporaryDirectory() as directory:
            writer = StopIncidentWriter(directory)
            self.g.stop_incident_writer = writer
            self.f.refresh(dq=13.)
            self.g.tick()
            incident = self.g.stop_diagnostic
            writer.close()
            self.assertEqual(incident['persistence']['state'], 'saved')
            saved = json.loads(Path(incident['persistence']['path']).read_text())
            self.assertEqual(saved['process_pid'], 123)
            self.assertEqual(len(saved['joints']), 29)
            self.f.refresh()
            self.f.command('prepare_pose')
            self.assertIsNone(self.g.stop_diagnostic)
            self.assertTrue(Path(incident['persistence']['path']).exists())

    def test_disk_failure_and_blocked_disk_do_not_block_stop(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'file'
            path.write_text('occupied')
            writer = StopIncidentWriter(path)
            self.g.stop_incident_writer = writer
            self.f.refresh(dq=13.)
            self.g.tick()
            writer.close()
            self.assertEqual(self.f.proc.kills, 1)
            self.assertEqual(self.g.stop_diagnostic['persistence']['state'], 'failed')
        self.setUp()
        writer = StopIncidentWriter('/unused')
        entered, release = threading.Event(), threading.Event()
        def blocked(evidence):
            entered.set()
            release.wait(3)
            return '/unused/test.json'
        writer._write = blocked
        self.g.stop_incident_writer = writer
        try:
            self.f.refresh(dq=13.)
            self.g.tick()
            self.assertEqual(self.f.proc.kills, 1)
            self.assertTrue(entered.wait(1))
            self.assertEqual(self.g.stop_diagnostic['persistence']['state'], 'queued')
        finally:
            release.set()
            writer.close()

    def test_broken_diagnostics_cannot_prevent_stop(self):
        self.g.robot.explain_feedback_failure = lambda *args: 1/0
        self.f.refresh(dq=13.)
        self.g.tick()
        self.assertEqual(self.f.proc.kills, 1)
        self.assertIn('diagnostic_error', self.g.stop_diagnostic['evidence'])

    def test_invalid_imu_and_unavailable_diagnostic_adapter(self):
        self.g.latest['rt/secondary_imu'][1]['quaternion'] = [2., 0., 0., 0.]
        self.g.tick()
        reason = self.g.stop_diagnostic['evidence']['reasons'][0]
        self.assertEqual(reason['code'], 'imu_quaternion_invalid')
        self.assertEqual(reason['norm_squared'], 4.)
        self.setUp()
        self.g.robot.explain_feedback_failure = None
        self.f.refresh(dq=13.)
        self.g.tick()
        self.assertEqual(self.f.proc.kills, 1)
        self.assertEqual(self.g.stop_diagnostic['evidence']['telemetry']['max_speed_rad_s'], 13.)
