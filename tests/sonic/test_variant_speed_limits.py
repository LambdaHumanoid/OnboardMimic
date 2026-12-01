import math
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from tests.runtime import test_native_lifecycle as fixture_module
from onboardmimic.backends.sonic.adapter import controller_args
from onboardmimic.backends.sonic import variants
from onboardmimic.robots.unitree_g1.telemetry import safe


class VariantSpeedLimitsTest(unittest.TestCase):
    def fixture(self, model):
        f=fixture_module.NativeTest();f.setUp();f.g.backend.selected_model=model
        f.activate()
        return f

    def test_native_arguments_and_runtime_boundaries_agree(self):
        for model,limit in [('release',12.5),('sonic_v1_1',12.5),('low_latency',18.)]:
            args=controller_args(Path('/deploy/onboard'),'eth0',model=model)
            self.assertEqual(float(args[args.index('--joint-measured-speed-limit')+1]),limit)
            for speed,accepted in [(limit,True),(-limit,True),(limit+.01,False),(-limit-.01,False),(math.nan,False)]:
                with self.subTest(model=model,speed=speed):
                    f=self.fixture(model);f.refresh(dq=speed);f.g.tick()
                    self.assertEqual(f.g.phase=='active',accepted)
            f=self.fixture(model);f.refresh(fault=1);f.g.tick()
            self.assertEqual(f.g.phase,'error')

    def test_recording_gate_reports_selected_limit(self):
        for model,limit in [('release',12.5),('sonic_v1_1',12.5),('low_latency',18.)]:
            f=self.fixture(model)
            f.g.native_consumption=Mock(status=Mock(return_value=dict(record_ready=True,native_consumption_fresh=True)))
            view=f.g._capture_status();value=view._render_status()
            f.refresh(dq=14.)
            result=f.g._validate_status(view,value)['lab']
            gate=result['recording_validation']
            self.assertEqual(gate['joint_speed_limit_rad_s'],limit)
            self.assertEqual('recording_joint_overspeed' in gate['failures'],model!='low_latency')
            self.assertEqual(result['record_ready'],model=='low_latency')

    def test_switching_back_restores_limit_without_mutating_robot_defaults(self):
        f=fixture_module.NativeTest();f.setUp()
        with patch.object(variants,'installed',return_value=True),patch.object(variants,'save_selection'):
            for model,limit in [('low_latency',18.),('release',12.5),('sonic_v1_1',12.5)]:
                f.g.backend.select_model(model)
                self.assertEqual(f.g.joint_speed_limit_rad_s,limit)
                f.refresh(dq=14.)
                self.assertEqual(f.g.feedback_safe(f.g.telemetry()),model=='low_latency')
                self.assertFalse(f.g.robot.safe(f.g.telemetry()))

    def test_invalid_limit_cannot_bypass_feedback_guard(self):
        t=dict(fresh=True,valid=True,faults=[],max_speed_rad_s=1.)
        for limit in (float('inf'),float('nan'),0,-1,True,'18'):
            self.assertFalse(safe(t,speed_limit_rad_s=limit))
