import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from onboardmimic.core.backend_selection import BackendSelection, selected, save


class SelectionTest(unittest.TestCase):
    def test_unstarted_requires_both_idle_units(self):
        from onboardmimic.robots.unitree_g1.connection import G1Connection
        c = G1Connection()
        unit = ('MainPID=0\nResult=success\nExecMainStartTimestampMonotonic=0\n'
                'Id={}\nLoadState=loaded\nActiveState=inactive\nSubState=dead\nJob=\n')
        output = unit.format(c.connect_unit)+'\n'+unit.format(c.bridge_unit)
        with patch.object(c,'systemctl') as show:
            show.return_value = SimpleNamespace(stdout=output,returncode=0)
            self.assertTrue(c.unstarted())
            for bad in (unit.format(c.bridge_unit), '', output.replace('Job=', 'Job=43'),
                        output.replace('inactive','activating'),output.replace('success','failed'),
                        output.replace('Monotonic=0','Monotonic=720'),output.replace('MainPID=0','MainPID=7')):
                show.return_value.stdout = bad
                self.assertFalse(c.unstarted())
            show.side_effect = OSError()
            self.assertFalse(c.unstarted())

    def test_first_connection_and_lost_bridge_are_distinct(self):
        import errno
        from onboardmimic.core.protection.client import ProtectionClient
        p = ProtectionClient.__new__(ProtectionClient)
        p._init_diagnostics()
        p.generation = p.received = 0
        self.assertFalse(p.awaiting_first_connection())
        for code in (errno.ENOENT,errno.ECONNREFUSED,errno.EACCES,errno.ETIMEDOUT):
            p.query_history.append(dict(action='status',phase='connect',errno=code))
            self.assertEqual(p.awaiting_first_connection(),code in (errno.ENOENT,errno.ECONNREFUSED))
        p.ever_connected = True
        p.query_history.append(dict(action='status',phase='connect',errno=errno.ENOENT))
        self.assertFalse(p.awaiting_first_connection())

    def test_cold_switch_rechecks_connection_and_never_claims_control(self):
        g=self.gateway()
        g.robot.connection=Mock()
        unused=g.robot.connection.return_value.unstarted
        unused.return_value=True
        g.protection_executor=Mock()
        g.protection_executor.snapshot.return_value=dict(fresh=False)
        g.protection_executor.awaiting_first_connection.return_value=True
        s=BackendSelection(g,Mock())
        with patch('onboardmimic.core.backend_selection.threading.Thread') as thread:
            s.request('anchor1',g.robot.id)
            unused.return_value=False
            with patch('onboardmimic.backends.anchor1.resources.require_physical'):
                s.prepare(*thread.call_args.kwargs['args'])
            self.assertIn('保护桥状态过期',s.error)
            s.restart.assert_not_called()
            self.assertFalse(s.offline_replacement())
            unused.return_value=True
            s.request('anchor1',g.robot.id)
            with patch('onboardmimic.backends.anchor1.resources.require_physical'):
                s.prepare(*thread.call_args.kwargs['args'])
            s.restart.assert_called_once_with('anchor1')
            self.assertTrue(s.offline_replacement())
            s.cancel()
            self.assertFalse(s.offline_replacement())
        g.protection_executor.cancel.assert_not_called()

    def gateway(self):
        return SimpleNamespace(lock=threading.RLock(),phase='stopped',alive=lambda:False,
            robot=SimpleNamespace(id='unitree_g1'),backend=SimpleNamespace(id='sonic'),
            protection_executor=SimpleNamespace(snapshot=lambda:dict(fresh=True,estopped=True)))

    def test_live_stale_and_unconfirmed_bridge_refused(self):
        g=self.gateway();s=BackendSelection(g,Mock())
        for state in ('active','prepared','preparing','error'):
            g.phase=state
            with self.assertRaises(ValueError):s.request('anchor1','unitree_g1')
        g.phase='stopped'
        for status in ({},dict(fresh=True),dict(fresh=True,estopped=True,armed=True),dict(fresh=True,estopped=True,watching=True)):
            g.protection_executor.snapshot=lambda:status
            with self.assertRaises(ValueError):s.request('anchor1','unitree_g1')
        s.restart.assert_not_called()

    def test_preflight_reservation_cancel_and_failure(self):
        g=self.gateway();restart=Mock();s=BackendSelection(g,restart)
        backend=Mock(id='anchor1')
        with patch('onboardmimic.core.backend_selection.threading.Thread'):
            s.request('anchor1','unitree_g1')
        self.assertEqual(s.pending,'anchor1')
        with self.assertRaises(ValueError):s.request('removed-controller','unitree_g1')
        generation=s.generation;s.cancel();s.prepare(backend,generation)
        restart.assert_not_called()
        s.pending='anchor1';backend.validate_switch.side_effect=ValueError('missing model')
        s.prepare(backend,s.generation)
        self.assertIsNone(s.pending);self.assertEqual(s.error,'missing model')
        restart.assert_not_called()

    def test_recheck_idle_after_preflight_and_restart(self):
        g=self.gateway();s=BackendSelection(g,Mock());s.pending='anchor1'
        backend=Mock(id='anchor1');backend.validate_switch.side_effect=lambda:setattr(g,'phase','active')
        s.prepare(backend,0);s.restart.assert_not_called()
        g.phase='stopped';backend.validate_switch.side_effect=None;s.pending='anchor1'
        s.prepare(backend,0);s.restart.assert_called_once_with('anchor1')

    def test_cached_http_status_includes_live_switch_state(self):
        from tests.runtime.test_wbc_boundary import WBCBoundaryTest
        g, _, _ = WBCBoundaryTest().make_runtime()
        selection = BackendSelection(g, Mock())
        g.backend_selection = selection
        self.assertTrue(g.query_status()['backend_switch']['supported'])
        selection.pending = 'anchor1'
        self.assertEqual(g.query_status()['backend_switch']['pending'], 'anchor1')
        self.assertFalse(g.query_status()['prepare_available'])
        selection.pending = None
        selection.error = 'missing model'
        self.assertEqual(g.query_status()['backend_switch']['error'], 'missing model')

    def test_persisted_selection_is_validated(self):
        with tempfile.TemporaryDirectory() as d,patch('onboardmimic.core.backend_selection.selection_path',return_value=Path(d)/'selection.json'):
            self.assertEqual(selected('sonic','unitree_g1'),'sonic')
            save('unitree_g1','anchor1')
            self.assertEqual(selected('sonic','unitree_g1'),'anchor1')
            with self.assertRaises(ValueError):selected('sonic','other')
            save('unitree_g1','invalid')
            with self.assertRaises(ValueError):selected('sonic','unitree_g1')

    def test_round_trip_runs_target_validation_before_restart(self):
        from onboardmimic.core.registry import select
        g=self.gateway()
        def restart(name):
            g.backend=select(g.robot.id,name)[1]
            save(g.robot.id,name)
        with tempfile.TemporaryDirectory() as d, patch('onboardmimic.core.backend_selection.selection_path',return_value=Path(d)/'selected'), \
             patch('onboardmimic.core.backend_selection.threading.Thread') as thread, \
             patch('onboardmimic.backends.anchor1.resources.require_physical') as anchor, \
             patch('onboardmimic.backends.sonic.adapter.SonicBackend.initialize_model_selection'), \
             patch('onboardmimic.backends.sonic.adapter.SonicBackend.validate_runtime_assets') as sonic:
            for name in ('anchor1','sonic'):
                switch=BackendSelection(g,restart,'pico')
                switch.request(name,g.robot.id)
                self.assertNotEqual(g.backend.id,name)
                switch.prepare(*thread.call_args.kwargs['args'])
                self.assertFalse(switch.error)
                self.assertEqual(selected('sonic',g.robot.id),name)
                self.assertEqual(g.backend.id,name)
            anchor.assert_called_once()
            sonic.assert_called_once()
            anchor.side_effect=ValueError('invalid report')
            switch=BackendSelection(g,restart)
            switch.request('anchor1',g.robot.id)
            switch.prepare(*thread.call_args.kwargs['args'])
            self.assertIn('安装自检',switch.error)
            self.assertIsNone(switch.pending)
            self.assertEqual(selected('sonic',g.robot.id),'sonic')

    def test_profile_and_inflight_operations(self):
        g=self.gateway()
        switch=BackendSelection(g,Mock())
        for key,value in [('mode_pending',True),('reference_replay',SimpleNamespace(busy=True)),('lease',SimpleNamespace(owner='other'))]:
            setattr(g,key,value)
            with self.assertRaises(ValueError):switch.request('anchor1',g.robot.id)
            delattr(g,key)
        with patch.dict('os.environ',OM_WBC_PROFILE='sonic'):
            self.assertEqual(selected('anchor1',g.robot.id),'sonic')
            with self.assertRaisesRegex(ValueError,'not installed'):switch.request('anchor1',g.robot.id)
        with patch.dict('os.environ',OM_WBC_PROFILE='anchor1'):
            self.assertEqual(selected('sonic',g.robot.id),'anchor1')
        switch.restart.assert_not_called()
