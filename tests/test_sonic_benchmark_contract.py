import unittest
from scripts.qualify_sonic_variant import check_native_timing

class BenchmarkContractTests(unittest.TestCase):
    def report(self):
        return dict(priority_streams=True,cuda_stream_flags='nonblocking',duration_s=120,motor_output=False,
                    policy=dict(completion=dict(n=6000,max_ms=6.2,over_budget=0)),
                    planner=dict(completion=dict(n=1200,max_ms=31.,over_budget=0)))

    def test_production_contract_passes(self):
        check_native_timing(self.report())

    def test_legacy_or_partial_stream_configuration_is_rejected(self):
        for priority,flags in ((False,'default'),(True,'default'),(False,'nonblocking')):
            report=self.report();report.update(priority_streams=priority,cuda_stream_flags=flags)
            with self.assertRaisesRegex(ValueError,'production stream'):check_native_timing(report)

    def test_matching_configuration_does_not_waive_timing_or_no_motion_requirements(self):
        for field,value in [('duration_s',119),('motor_output',True)]:
            report=self.report();report[field]=value
            with self.assertRaises(ValueError):check_native_timing(report)
        for model,limit in [('policy',20),('planner',100)]:
            for stats in [dict(n=6000,max_ms=limit+0.1,over_budget=1),dict(n=6000,max_ms=6.,over_budget=1)]:
                report=self.report();report[model]['completion']=stats
                with self.assertRaisesRegex(RuntimeError,'cycle budget'):check_native_timing(report)
