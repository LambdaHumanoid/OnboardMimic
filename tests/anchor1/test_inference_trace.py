"""Real pipes and an inherited trace page; no CUDA or motor interfaces."""
import json
import os
from pathlib import Path
import selectors
import shutil
import subprocess
import tempfile
import time
import unittest

from onboardmimic.backends.anchor1.inference_trace import InferenceTrace
from onboardmimic.backends.anchor1.policy import Policy
from onboardmimic.backends.reference.timing import RunnerTiming


@unittest.skipUnless(shutil.which('g++') and hasattr(os, 'memfd_create'), 'Linux C++ trace probe')
class TraceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.worker = Path(cls.folder.name)/'probe'
        src = Path(__file__).resolve().parents[2]/'scripts'
        subprocess.run(['g++', '-O2', '-std=c++17', '-I'+str(src), '-x', 'c++', '-',
                        '-o', str(cls.worker)], input=r"""
#include "anchor_tick_trace.hpp"
#include <iostream>
#include <unistd.h>
int main() {
    std::cout<<"{}"<<std::endl;
    unsigned stage;
    unsigned tick=0;
    while (std::cin>>stage) {
        if (stage) {
            om_tick::trace.begin(tick++);
            om_tick::trace.mark(2);
            om_tick::trace.mark(stage);
        }
        if (stage!=5) usleep(300000);
        std::cout<<"{}"<<std::endl;
    }
}
""", text=True, check=True)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def probe(self, stage):
        p = Policy.__new__(Policy)
        p.shared_worker = p.channel = None
        p.selector = selectors.DefaultSelector()
        p.trace = InferenceTrace()
        self.addCleanup(p.close)
        p.process = subprocess.Popen([str(self.worker)], env=dict(os.environ,
            OM_ANCHOR_TRACE_FD=str(p.trace.fd)), pass_fds=(p.trace.fd,),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
        p.trace.bind(p.process.pid)
        p.selector.register(p.process.stdout, selectors.EVENT_READ)
        p.pending = b''
        self.assertEqual(p.read(2.), {})
        timing = RunnerTiming()
        self.addCleanup(timing.close)
        timing.begin(1)
        for tick, code in enumerate((5,stage)):
            p.tick = tick
            p.trace.begin()
            p.process.stdin.write(('%d\n'%code).encode())
            p.trace.sent = time.monotonic_ns()
            if not tick:
                self.assertEqual(p.read(1.), {})
        with self.assertRaisesRegex(TimeoutError, 'tick=1 limit_ms=40.0') as exc:
            p.read(.04)
        report = json.loads(json.dumps(timing.failure(exc.exception)))
        trace = report['current']['inference_trace']
        self.assertEqual(trace['tick'],1)
        self.assertGreaterEqual(trace['elapsed_ms'],39)
        return trace

    def test_successful_response_but_expired_feedback(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        timing=RunnerTiming()
        self.addCleanup(timing.close)
        timing.begin(123)
        trace=Mock()
        trace.snapshot.return_value={'last_stage':'response_flushed'}
        pipeline=SimpleNamespace(policy=SimpleNamespace(tick=42,trace=trace))
        with patch('time.monotonic',return_value=1.):
            timing.check_output_age(.951,pipeline,inferred=True)
            trace.snapshot.assert_not_called()
            with self.assertRaisesRegex(RuntimeError,'feedback deadline') as exc:
                timing.check_output_age(.949,pipeline,inferred=True)
        trace.snapshot.assert_called_once_with(41)
        report=timing.failure(exc.exception)['current']
        self.assertAlmostEqual(report['feedback_age_at_output_ms'],51.)
        self.assertEqual(report['inference_trace']['last_stage'],'response_flushed')

    def test_system_buffer_bounded_and_exited_process_optional(self):
        from types import SimpleNamespace as NS
        from onboardmimic.core.runtime_diagnostics import RuntimeDiagnostics
        diagnostics=RuntimeDiagnostics()
        self.addCleanup(diagnostics.close)
        gateway=NS(process=NS(pid=os.getpid()),native_consumption=NS(
            diagnostics=dict(worker_pids=dict(audit=os.getpid(),receiver=99999999))))
        for _ in range(12): diagnostics.sample_system(gateway)
        rows=diagnostics.snapshot()['system_samples']
        self.assertEqual(len(rows),10)
        self.assertIn('runqueue_ns',rows[-1]['tasks']['runner'])
        self.assertIn('write_bytes',rows[-1]['tasks']['audit'])
        self.assertNotIn('receiver',rows[-1]['tasks'])

    def test_timeout_in_decoder_sync(self):
        trace = self.probe(23)
        self.assertEqual(trace['last_stage'],'decoder_stream_sync')
        self.assertIsNone(trace['stages'][-1]['cpu_ms'])
        self.assertEqual(trace['stages'][0]['stage'],'parse_request')

    def test_timeout_in_response(self):
        self.assertEqual(self.probe(4)['last_stage'],'write_stdout')

    def test_previous_tick_never_reused(self):
        self.assertEqual(self.probe(0)['stages'],[])
