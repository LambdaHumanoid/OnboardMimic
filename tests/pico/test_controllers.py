import unittest
from pathlib import Path
from onboardmimic.inputs.pico.receiver import Monitor, ROLES
from onboardmimic.inputs.pico.patch_sdk import patch

class ControllerReceiverTests(unittest.TestCase):
    def test_source_clocks_are_independent(self):
        m=Monitor({'roles':dict.fromkeys(ROLES,'')})
        x={'left_controller':dict(timestamp_ns=1,trigger=1.,primary=True),
           'right_controller':dict(timestamp_ns=1,trigger=0.,primary=False)}
        m.ingest(x,0)
        x['right_controller']['timestamp_ns']=2
        status=m.ingest(x,.3)['streams']
        self.assertFalse(status['left_controller']['fresh'])
        self.assertTrue(status['right_controller']['fresh'])
        x['right_controller']['trigger']=float('nan')
        self.assertFalse(m.ingest(x,.31)['streams']['right_controller']['fresh'])

    def test_sdk_patch_idempotent_and_complete_packet_clocks(self):
        source=Path('onboardmimic/inputs/pico/reference/xrt_py_bindings.cpp').read_text()
        result=patch(source)
        self.assertEqual(patch(result),result)
        for side in ('Left','Right'):
            self.assertIn('get_'+side.lower()+'_controller_timestamp_ns',result)
            self.assertIn(side+'ControllerTimeStampNs = 0;',result)
            self.assertIn(side+'ControllerTimeStampNs = value.value("timeStampNs", int64_t{0});',result)
