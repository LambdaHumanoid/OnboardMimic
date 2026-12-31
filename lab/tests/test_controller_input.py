import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from onboardmimic_lab.controller_input import ButtonEdge, ControllerInput, read_controllers
from onboardmimic_lab.collection import Collector
from onboardmimic_lab.runtime_status import RuntimeStatus
from test_collection import fixture_config, active, make_video, fill


class ControllerTests(unittest.TestCase):
    def test_draft_does_not_create_tasks_and_replaces_old_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=Collector(fixture_config(Path(tmp)),Mock(return_value=active()),worker=lambda raw:None)
            try:
                task=c.tasks.resolve(dict(task_name='Existing'))
                c.command(dict(action='controller_draft',task_id=task['id'],collector_name='One'))
                self.assertEqual(c.controllers.target,dict(task_id=task['id'],collector_name='One'))
                c.command(dict(action='controller_draft',task_name='Draft',task_description='Move',collector_name='Two'))
                self.assertEqual(len(c.tasks.list()),1)
                self.assertNotIn('task_id',c.controllers.target)
                self.assertEqual(c.controllers.target['collector_name'],'Two')
                self.assertIsNone(c.task_id)
                c.state='recording'
                with self.assertRaisesRegex(ValueError,'Finish the current capture'):
                    c.command(dict(action='controller_draft',task_name='Other'))
                self.assertEqual(c.controllers.target['task_name'],'Draft')
            finally:c.close()

    def test_edge_requires_release_and_new_packet_after_reconnect(self):
        edge = ButtonEdge()
        def step(stamp, pressed, now):
            return edge.update(dict(stamp=stamp, primary=pressed), now)
        self.assertFalse(step(1, True, 0))
        self.assertFalse(step(2, False, .01))
        self.assertTrue(step(3, True, .02))
        self.assertFalse(step(4, True, .03))
        self.assertFalse(step(4, False, .04))
        self.assertFalse(edge.update(None, .05))
        self.assertFalse(step(5, True, .06))
        self.assertFalse(step(6, False, .07))
        self.assertTrue(step(7, True, .08))
        self.assertFalse(step(1, True, .09))
        self.assertFalse(step(2, False, .1))
        self.assertFalse(step(3, True, .5))
        self.assertFalse(edge.update(dict(stamp=10, primary=False, session='one'), .51))
        self.assertFalse(edge.update(dict(stamp=11, primary=True, session='two'), .52))

    def test_independent_clocks_and_status_file_age(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'pico.json'
            data = dict(data_source='sdk', receiver_running=True, updated_monotonic_ns=1_000_000_000,
                        streams={'right_controller':dict(fresh=True, age_ms=150,
                          source_timestamp_ns=20, payload=dict(trigger=.9, primary=False))})
            path.write_text(json.dumps(data))
            self.assertEqual(set(read_controllers(path, 1_000_000_000)), {'right'})
            self.assertEqual(read_controllers(path, 1_060_000_000), {})
            with self.assertRaises(ValueError): read_controllers(path, 1_300_000_000)
            with self.assertRaises(ValueError): read_controllers(path, 900_000_000)

    def test_mode_client_uses_signed_native_request_without_retry(self):
        runtime = RuntimeStatus.__new__(RuntimeStatus)
        runtime.client, runtime.seq = 'fixture', 0
        runtime.call = Mock(side_effect=[dict(epoch='e', ticket='t'), OSError('lost response')])
        with self.assertRaises(OSError): runtime.select_mode('pose')
        self.assertEqual(runtime.call.call_count, 2)
        self.assertEqual(runtime.call.call_args.args, ('/api/controller',
            dict(action='select_pose', client='fixture', seq=1, epoch='e', ticket='t')))

    def test_native_capture_stop_save_and_mode_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = make_video(root/'source.ts')
            runtime = Mock(return_value=active())
            running = dict(state='active', backend='sonic', input_mode='pose', input_mode_switch_available=True)
            runtime.controller.return_value = running
            def worker(raw):
                fill(raw, video)
                collector.stop_event.wait(5)
            collector = Collector(fixture_config(root), runtime, worker=worker)
            collector.camera = Mock()
            collector.camera.status.return_value = dict(ready=True)
            try:
                ctrl = collector.controllers
                ctrl.path = 'fixture'
                collector.command(dict(action='controller_input', enabled=True))
                collector.command(dict(action='controller_draft', task_name='controller task', collector_name='operator'))
                self.assertEqual(collector.tasks.list(),[])
                def press(side, stamp, now):
                    ctrl.tick({side:dict(stamp=stamp, primary=False)}, now)
                    ctrl.tick({side:dict(stamp=stamp+1, primary=True)}, now+.01)
                press('left', 1, 0)
                runtime.select_mode.assert_called_once_with('planner')
                runtime.select_mode.reset_mock()
                running['control_owner'] = 'replay'
                press('left', 3, .5)
                runtime.select_mode.assert_not_called()
                running.pop('control_owner')
                press('right', 5, 1)
                self.assertEqual(collector.state, 'arming')
                tid=collector.task_id
                self.assertTrue(tid)
                self.assertEqual(ctrl.target,dict(task_id=tid,collector_name='operator'))
                collector.command(dict(action='controller_input', enabled=False))
                self.assertEqual(collector.state, 'arming')
                collector.command(dict(action='controller_input', enabled=True))
                # Stop must work even if runtime status has become unavailable.
                runtime.controller.side_effect = OSError('offline')
                press('right', 7, 1.5)
                self.assertEqual(collector.state, 'stopping')
                deadline = time.monotonic()+5
                while collector.state not in ('saved', 'failed') and time.monotonic()<deadline:
                    ctrl.tick({}, 2)  # Saving does not require headset or browser.
                    time.sleep(.02)
                self.assertEqual(collector.state, 'saved', collector.error)
                manifest = json.loads((root/'episodes'/collector.episode_id/'manifest.json').read_text())
                self.assertEqual(manifest['collector_name'], 'operator')
                self.assertEqual(manifest['task_id'], tid)
                self.assertEqual(manifest['episode_index'], 0)
                self.assertNotIn('max_duration_s', collector.config)
            finally:
                collector.close()

    def test_replay_and_inactive_runtime_rejected(self):
        for status in (dict(state='stopped'), dict(state='active',backend='sonic',input_mode='replay'),
                       dict(state='active',backend='sonic',input_mode='planner',execution={'state':'running'})):
            with self.assertRaises(ValueError): ControllerInput.check_runtime(status)

    def test_background_buttons_without_web_and_expired_sample_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = Mock(return_value=active())
            runtime.controller.return_value = dict(state='active', backend='sonic', input_mode='planner', input_mode_switch_available=True)
            collector = Collector(fixture_config(root), runtime, worker=lambda raw: None)
            ctrl = collector.controllers
            ctrl.path = root/'pico.json'
            def packet(stamp, pressed):
                ctrl.path.write_text(json.dumps(dict(data_source='sdk', receiver_running=True,
                    receiver_session='fixture', updated_monotonic_ns=time.monotonic_ns(),
                    streams={'left_controller':dict(fresh=True, age_ms=0, source_timestamp_ns=stamp,
                        payload=dict(primary=pressed, trigger=0.))})))
            def wait(predicate):
                deadline = time.monotonic()+2
                while not predicate() and time.monotonic()<deadline: time.sleep(.01)
                self.assertTrue(predicate(), ctrl.status())
            try:
                self.assertFalse(ctrl.enabled)
                collector.command(dict(action='controller_input', enabled=True, task_name='background'))
                ctrl.tick({'left':dict(stamp=1,primary=False,valid_until=0)},1)
                ctrl.tick({'left':dict(stamp=2,primary=True,valid_until=0)},1.01)
                runtime.select_mode.assert_not_called()
                packet(10, False)
                ctrl.start()
                wait(lambda: ctrl.edges['left'].armed)
                packet(11, True)
                wait(lambda: runtime.select_mode.called)
                runtime.select_mode.assert_called_once_with('pose')
                time.sleep(.1)
                runtime.select_mode.assert_called_once()
                # Failure evidence is retained instead of automatically discarding.
                collector.state,collector.episode_id='failed','fixture'
                ctrl.save_episode='fixture'
                ctrl.tick({},time.monotonic())
                self.assertEqual(collector.state,'failed')
                self.assertIsNone(ctrl.save_episode)
            finally:
                collector.close()

    def test_anchor_leaves_x_to_om_and_records_with_a(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime=Mock(return_value=active())
            runtime.controller.return_value=dict(state='active',backend='anchor1',input_mode='pose')
            collector=Collector(fixture_config(Path(tmp)),runtime,worker=lambda raw:None)
            self.addCleanup(collector.close)
            ctrl=collector.controllers
            ctrl.path='fixture'
            ctrl.set_backend('anchor1')
            self.assertTrue(ctrl.status()['enabled'])
            ctrl.target=dict(task_name='test')
            collector.camera=Mock()
            collector.camera.status.return_value=dict(ready=True)
            collector.command=Mock()
            for side in ('left','right'):
                ctrl.tick({side:dict(stamp=1,primary=False)},0)
                ctrl.tick({side:dict(stamp=2,primary=True)},.01)
            runtime.select_mode.assert_not_called()
            collector.command.assert_called_once_with(dict(action='start',task_name='test'), reply=False)
            collector.state='recording'
            ctrl.tick({'right':dict(stamp=3,primary=False)},1)
            ctrl.tick({'right':dict(stamp=4,primary=True)},1.01)
            collector.command.assert_called_with(dict(action='stop'), reply=False)

    def test_anchor_background_default_and_sonic_preference(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = Mock(return_value=active())
            runtime.shortcut_backend.return_value = 'anchor1'
            runtime.controller.return_value = dict(state='active', backend='anchor1', input_mode='planner')
            c = Collector(fixture_config(root), runtime, worker=lambda raw: None)
            self.addCleanup(c.close)
            ctrl = c.controllers
            ctrl.path = root/'pico.json'
            c.camera = Mock()
            c.camera.status.return_value = dict(ready=True)
            c.command(dict(action='controller_draft', task_name='selected', collector_name='test'))
            c.command = Mock()
            def wait_for(predicate):
                deadline = time.monotonic()+3
                while not predicate() and time.monotonic()<deadline:
                    time.sleep(.01)
                self.assertTrue(predicate(), ctrl.status())
            sample = {'right': dict(stamp=1, primary=True)}
            with patch('onboardmimic_lab.controller_input.read_controllers', side_effect=lambda _: sample):
                ctrl.start()
                wait_for(lambda: ctrl.edges['right'].stamp == 1)
                c.command.assert_not_called()
                sample = {'right': dict(stamp=2, primary=False)}
                wait_for(lambda: ctrl.edges['right'].armed)
                sample = {'right': dict(stamp=3, primary=True)}
                wait_for(lambda: c.command.called)
                c.command.assert_called_once_with(dict(action='start', task_name='selected', task_description='', collector_name='test'), reply=False)
                runtime.shortcut_backend.return_value = 'sonic'
                wait_for(lambda: not ctrl.enabled)
                ctrl.close()
            ctrl.configure(dict(enabled=True))
            ctrl.set_backend('anchor1')
            ctrl.set_backend('sonic')
            self.assertTrue(ctrl.enabled)
            self.assertFalse(ctrl.edges['right'].armed)

    def test_mode_selection_without_recording_task_or_camera(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Mock(return_value=active())
            runtime.controller.return_value = dict(state='active', backend='sonic', input_mode='planner', input_mode_switch_available=True)
            collector = Collector(fixture_config(Path(tmp)), runtime, worker=lambda raw: None)
            try:
                ctrl = collector.controllers
                ctrl.path = 'fixture'
                collector.command(dict(action='controller_input', enabled=True))
                self.assertEqual(ctrl.target, {})
                for side in ('left', 'right'):
                    ctrl.tick({side:dict(stamp=1, primary=False)}, 0)
                    ctrl.tick({side:dict(stamp=2, primary=True)}, .01)
                runtime.select_mode.assert_called_once_with('pose')
                self.assertEqual(collector.state, 'idle')
                self.assertIn('Select or enter a task', ctrl.error)
                collector.command(dict(action='controller_input', enabled=False))
                ctrl.tick({'left':dict(stamp=3, primary=False)}, 1)
                ctrl.tick({'left':dict(stamp=4, primary=True)}, 1.01)
                runtime.select_mode.assert_called_once()
                collector.command(dict(action='controller_target', task_name='selected', collector_name='operator'))
                self.assertEqual(ctrl.target['collector_name'], 'operator')
                self.assertFalse(ctrl.enabled)
            finally:
                collector.close()
