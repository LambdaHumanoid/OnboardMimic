"""Check batched transitions against the original link-by-link transforms."""
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial.transform import Rotation

from onboardmimic.backends.anchor1 import kinematics as fk
from onboardmimic.backends.anchor1.page_motion import PageMotion


class TransitionTest(unittest.TestCase):
    def test_branched_tree_and_quaternion_signs(self):
        rng = np.random.default_rng(305)
        root = ET.fromstring('<mujoco><worldbody/></mujoco>')
        pelvis = ET.SubElement(root.find('worldbody'), 'body', name='pelvis')
        ET.SubElement(pelvis, 'joint')
        vector = lambda values: ' '.join(map(str, values))
        for point, length in zip(fk.POINTS[1:], (8, 8, 7, 6)):
            parent = pelvis
            for i in range(length):
                parent = ET.SubElement(parent, 'body', name=point if i == length-1 else str(i),
                    pos=vector(rng.normal(size=3)), quat=vector(rng.normal(size=4)))
                ET.SubElement(parent, 'joint', axis=vector(np.eye(3)[i%3]))
        with patch.object(fk, 'config', return_value={'root':'.'}), \
             patch.object(fk.ET, 'parse', return_value=ET.ElementTree(root)):
            model = fk.Kinematics()
        for _ in range(32):
            state = dict(q=rng.uniform(-3., 3., 29), quaternion=rng.normal(size=4))
            positions = [np.zeros(3)]
            rotations = [fk.rotation(state['quaternion'])]
            for angle, (_, parent, offset, rest, axis) in zip(state['q'], model.nodes[1:]):
                positions.append(positions[parent]+rotations[parent].apply(offset))
                rotations.append(rotations[parent]*rest*Rotation.from_rotvec(axis*angle))
            p, q = model(state)
            np.testing.assert_allclose(p, np.array(positions)[model.indices], atol=1e-12, rtol=0)
            np.testing.assert_allclose(q, [fk.wxyz(rotations[i]) for i in model.indices],
                                       atol=1e-12, rtol=0)
            page = PageMotion(state, model)
            page.turn = .38
            page.translation[:] = [.1, -.2, 0.]
            page.wrist_adjustment = [.1, .1]
            target, orientation = page.target([0.]*12)
            turn = Rotation.from_rotvec([0., 0., page.turn])
            np.testing.assert_allclose(target, turn.apply(p)+page.translation, atol=1e-12)
            np.testing.assert_allclose(orientation, [fk.wxyz(turn*fk.rotation(a)) for a in q], atol=1e-12)
            self.assertEqual(page.wrist_adjustment, [0., 0.])
