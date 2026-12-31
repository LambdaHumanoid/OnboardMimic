"""Loopback console and runtime. No service manager, motor socket or policy process."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from onboardmimic.console.client import OnboardBackend
from onboardmimic.console.server import Console, make_server
from onboardmimic.core.backend_selection import BackendSelection, save
from onboardmimic.core.client import OnboardClient
from onboardmimic.core.gateway import make_server as runtime_server
from onboardmimic.core.lifecycle import Lifecycle
from onboardmimic.core.registry import select


class RuntimeSlot:
    """Replace only the process restart boundary."""
    def __getattr__(self, name):
        return getattr(self.current, name)


class SwitchHTTPTest(unittest.TestCase):
    def serve(self, server):
        worker = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return 'http://127.0.0.1:%d' % server.server_port

    @patch('onboardmimic.backends.sonic.adapter.SonicBackend.validate_runtime_assets')
    @patch('onboardmimic.backends.anchor1.resources.require_physical')
    def test_switch_through_both_authenticated_http_servers(self, anchor, sonic):
        with tempfile.TemporaryDirectory() as home, patch.dict('os.environ', HOME=home, OM_WBC_PROFILE='both'):
            slot = RuntimeSlot()
            bridge = Mock()
            bridge.snapshot.return_value = dict(fresh=True, estopped=False)
            launch = Mock(side_effect=AssertionError('unexpected launch'))
            changed = threading.Event()
            def restart(name):
                robot, backend = select('unitree_g1', name)
                runtime = Lifecycle(backend.baseline(robot), launch, lambda:'', robot.guard,
                                    physical=True, robot=robot, backend=backend)
                runtime.protection_executor = bridge
                runtime.backend_selection = BackendSelection(runtime, restart, 'pico')
                slot.current = runtime
                save(robot.id, name)
                changed.set()
            restart('sonic')
            token = 't'*32
            url = self.serve(runtime_server(slot, token))
            backend = OnboardBackend(OnboardClient(url, token), 'unitree_g1','sonic',follow_selection=True)
            connection = Mock()
            connection.status.side_effect = lambda status,runner:status
            tracking = Mock(id='pico',label='PICO')
            tracking.status.return_value = {}
            console = Console(backend, Path(home), connection=connection, tracking=tracking)
            ui = self.serve(make_server(console))
            def switch(target, key):
                data = json.dumps(dict(action='select_backend',robot_id='unitree_g1',backend_id=target)).encode()
                with urlopen(Request(ui+'/api/controller', data, headers={
                        'Content-Type':'application/json','X-Control-Token':key}), timeout=3) as r:
                    return json.load(r)
            with self.assertRaises(HTTPError) as denied:
                switch('anchor1','invalid')
            self.assertEqual(denied.exception.code,403)
            with self.assertRaises(HTTPError) as stopped:
                switch('anchor1',console.token)
            self.assertIn('保护桥',json.load(stopped.exception)['error'])
            self.assertEqual(slot.current.backend.id,'sonic')
            bridge.snapshot.return_value = dict(fresh=True, estopped=True)
            for target in ('anchor1','sonic'):
                changed.clear()
                switch(target, console.token)
                self.assertTrue(changed.wait(3),slot.current.backend_selection.error)
                with urlopen(ui+'/api/platform', timeout=3) as r:
                    self.assertEqual(json.load(r)['selected']['backend_id'], target)
                with urlopen(ui+'/api/controller', timeout=3) as r:
                    state = json.load(r)
                self.assertEqual((state['backend'],state['state']),(target,'stopped'))
                self.assertFalse(state['backend_switch']['pending'])
                self.assertEqual('skydive' in state,target=='anchor1')
            launch.assert_not_called()
            sonic.assert_called_once()
            anchor.assert_called()
            bridge.snapshot.return_value = dict(fresh=False)
            bridge.awaiting_first_connection.return_value = True
            with patch('onboardmimic.core.connection.ServiceConnection.unstarted',return_value=True):
                for target in ('anchor1','sonic'):
                    changed.clear()
                    switch(target, console.token)
                    self.assertTrue(changed.wait(3),slot.current.backend_selection.error)
                    self.assertEqual(slot.current.backend.id,target)
            launch.assert_not_called()
            connection.connect.assert_not_called()
            bridge.cancel.assert_not_called()
