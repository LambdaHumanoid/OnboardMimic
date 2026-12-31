"""Anchor always maps Pose from the bundled skeleton."""
import json
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from onboardmimic.backends.anchor1 import skeleton
from onboardmimic.backends.anchor1.adapter import AnchorBackend
from onboardmimic.backends.anchor1.reference import Reference


class SkeletonTests(unittest.TestCase):
    def test_fixed_profile_and_invalid_skeleton(self):
        cfg = json.loads(skeleton.PRESET.read_text())
        self.assertTrue(cfg['source_skeleton']['smpl_fk'])
        mapper = Mock(config=cfg)
        factory = Mock()
        factory.from_json.return_value = mapper
        validate = Mock(return_value={'smpl_fk': True})
        modules = {
            'deploy.utils.teleop.pico_body': SimpleNamespace(validate_pico_operator_calibration=validate),
            'deploy.utils.teleop.sparse_human': SimpleNamespace(HumanToHPrimeMapper=factory),
        }
        with patch.dict(sys.modules, modules):
            self.assertIs(skeleton.load_profile()[0], mapper)
            factory.from_json.assert_called_once_with(str(skeleton.PRESET))
            validate.assert_called_once_with(cfg)
            validate.return_value = {'smpl_fk': False}
            with self.assertRaises(ValueError):
                skeleton.load_profile()

    def test_old_client_cannot_start_capture(self):
        gateway = Mock()
        backend = AnchorBackend()
        self.assertFalse(backend.supports_input_calibration)
        with self.assertRaisesRegex(ValueError, 'does not support'):
            backend.calibrate_input(gateway)
        gateway.pose_reader.calibrate.assert_not_called()

    def test_pose_still_requires_valid_skeleton_and_fresh_window(self):
        reader = Reference('unused')
        reader.at = time.monotonic()
        reader.packet = dict(schema='om.anchor.sparse.v1', calibrated=False,
                             source_age_ms=0, positions=[[]]*5)
        self.assertFalse(reader.snapshot()['ready'])
        reader.packet['calibrated'] = True
        self.assertTrue(reader.snapshot()['ready'])
        reader.packet['source_age_ms'] = 201
        self.assertFalse(reader.snapshot()['ready'])
