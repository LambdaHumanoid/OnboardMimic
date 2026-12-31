import unittest
import numpy as np
from onboardmimic.backends.reference.preparation import PreparationReadiness


class PreparationTest(unittest.TestCase):
    def state(self):
        return dict(q=np.full(29,.25), dq=np.zeros(29), quaternion=np.array([1.,0.,0.,0.]))

    def test_loaded_stance_settles_without_target_angle_gate(self):
        p=PreparationReadiness();s=self.state()
        s['q'][10]=-.153042
        self.assertFalse(p.update(s,2.,2.))
        self.assertFalse(p.update(s,3.,3.))
        self.assertFalse(p.update(s,3.2,3.2))
        self.assertTrue(p.update(s,3.31,3.31))

    def test_motion_tilt_invalid_state_reset_settling(self):
        for bad in ('speed','tilt','nan','quaternion'):
            with self.subTest(bad=bad):
                p=PreparationReadiness();s=self.state()
                p.update(s,3.,3.)
                changed=self.state()
                if bad=='speed': changed['dq'][0]=.6
                if bad=='tilt': changed['quaternion']=np.array([np.cos(.3),np.sin(.3),0,0])
                if bad=='nan': changed['q'][0]=np.nan
                if bad=='quaternion': changed['quaternion']*=0
                self.assertFalse(p.update(changed,3.4,3.4))
                self.assertFalse(p.update(s,3.5,3.5))
                self.assertTrue(p.update(s,3.81,3.81))
