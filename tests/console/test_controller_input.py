import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from onboardmimic.console.server import Console, make_server


class InputTests(unittest.TestCase):
    def test_signed_http_device_selection_without_task_or_motor_command(self):
        calls=[]
        class Lab(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_GET(self):
                data={'token':'test'} if self.path=='/api/session' else {'controllers':{'enabled':False,'configured':True}}
                self.send_response(200);self.end_headers();self.wfile.write(json.dumps(data).encode())
            def do_POST(self):
                self.server.test.assertEqual(self.headers['X-Control-Token'],'test')
                self.server.test.assertEqual(self.headers['Origin'],'http://127.0.0.1:'+str(self.server.server_port))
                value=json.loads(self.rfile.read(int(self.headers['Content-Length'])));calls.append(value)
                self.send_response(200);self.end_headers();self.wfile.write(json.dumps({'controllers':{'enabled':value['enabled']}}).encode())
        lab=ThreadingHTTPServer(('127.0.0.1',0),Lab);lab.test=self
        backend=Mock()
        console=Console(backend,Path('onboardmimic/console/static'))
        console.lab_embed={'enabled':True,'origin':'http://127.0.0.1:'+str(lab.server_port)}
        server=make_server(console)
        threads=[threading.Thread(target=s.serve_forever,daemon=True) for s in (lab,server)]
        for thread in threads:thread.start()
        try:
            url='http://127.0.0.1:'+str(server.server_port)+'/api/controller-input'
            with urlopen(url) as response:self.assertFalse(json.load(response)['enabled'])
            with self.assertRaises(HTTPError):urlopen(Request(url,data=b'{"enabled":true}'))
            with urlopen(Request(url,data=b'{"enabled":true}',headers={'X-Control-Token':console.token})) as response:
                self.assertTrue(json.load(response)['enabled'])
            self.assertEqual(calls,[dict(action='controller_input',enabled=True)])
            backend.command.assert_not_called();backend.control.assert_not_called()
        finally:
            for s in (server,lab):s.shutdown();s.server_close()
            for thread in threads:thread.join()
