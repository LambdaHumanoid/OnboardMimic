import threading
import unittest
from unittest.mock import Mock, patch
import msgpack
from onboardmimic.backends.reference.transport import Transport, inference_body, inference_reference


class TransportTest(unittest.TestCase):
    def test_fast_feedback_preserves_receive_timestamp_and_full_gateway_feedback(self):
        import zmq
        gateway=Mock()
        gateway.clock.return_value=123.456
        transport=Transport(gateway,Mock(state_port=1),16786)
        body=dict(mode_machine=5,motor_state=[dict(q=0.,dq=0.,motorstate=7,temperature=[40,40])]*29,
                  imu_state=dict(quaternion=[1,0,0,0],gyroscope=[0,0,0]))
        sub,measured=Mock(),Mock()
        context=Mock();context.socket.side_effect=[sub,measured]
        older=dict(body,mode_machine=4)
        sub.recv_multipart.side_effect=[(b'rt/lowstate',msgpack.packb(older,use_bin_type=True)),
            (b'rt/lowstate',msgpack.packb(body,use_bin_type=True)),zmq.Again()]
        measured.send.side_effect=lambda packet:transport.stop.set()
        transport.receive(context)
        packet=msgpack.unpackb(measured.send.call_args.args[0],raw=False)
        self.assertEqual(packet['received_at'],123.456)
        self.assertEqual(packet['published_at'],123.456)
        self.assertEqual(transport.measured_publication['sequence'],packet['sequence'])
        self.assertEqual(packet['key'],gateway.backend.channel_key)
        self.assertEqual(packet['body']['motor_state'][0]['motorstate'],7)
        self.assertEqual(packet['body']['mode_machine'],5)
        self.assertNotIn('authorized',packet)
        self.assertEqual(gateway.feedback_inbox.put.call_args.args[1],body)

    def test_compact_packet_preserves_policy_inputs_and_faults(self):
        body = dict(mode_machine=5, motor_state=[dict(q=i/100, dq=.2, motorstate=7,
            temperature=[40,40], tau_est=2) for i in range(35)],
            imu_state=dict(quaternion=[1,0,0,0], gyroscope=[.1,.2,.3], accelerometer=[1,2,3]))
        compact = inference_body(body)
        self.assertEqual(compact['mode_machine'], 5)
        self.assertEqual(len(compact['motor_state']), 29)
        for a,b in zip(compact['motor_state'], body['motor_state']):
            self.assertEqual(a, {k:b[k] for k in ('q','dq','motorstate')})
        from onboardmimic.backends.reference.feedback import policy_imu
        self.assertEqual(policy_imu(compact)['quaternion'], policy_imu(body)['quaternion'])
        self.assertEqual(policy_imu(compact)['gyroscope'], policy_imu(body)['gyroscope'])
        self.assertNotIn('temperature',compact['motor_state'][0])
        self.assertEqual(len(body['motor_state']),35)
        self.assertNotIn('imu_state',inference_body({}))
        packet=dict(rows=[[1,[0]*36]], error='stale', calibrated=False,
                    source_age_ms=500, reference_age_ms=500, trace_rows=[1], wrist_filter={})
        reference=inference_reference(packet)
        self.assertEqual(reference['rows'],packet['rows'])
        self.assertEqual(reference['error'],'stale')
        self.assertEqual(reference['source_age_ms'],500)
        self.assertFalse(reference['calibrated'])
        self.assertNotIn('trace_rows',reference)

    def test_inference_age_uses_its_lowstate_packet_not_secondary_imu(self):
        gateway=Mock(lock=threading.RLock(),latest={
            'rt/lowstate':(100.,dict(motor_state=[])),
            'rt/secondary_imu':(99.8,dict(quaternion=[1,0,0,0]))},
            process=Mock(pid=123),pose_reader=None,phase='active',input_mode='planner',epoch='test')
        gateway.clock.return_value=100.01
        gateway.robot.state_topics=('rt/lowstate','rt/secondary_imu')
        gateway.protection.session='test-session'
        gateway.protection_executor.snapshot.return_value=dict(fresh=True,wbc_pid=123,
            armed=True,watching=True,estopped=False,fenced=False)
        command,status=Mock(),Mock();status.poll.return_value=False
        context=Mock();context.socket.side_effect=[command,status]
        with patch('threading.Thread'),patch('zmq.Context',return_value=context):
            transport=Transport(gateway,Mock(state_port=1),2)
            command.send.side_effect=lambda packet,**kwargs:transport.stop.set()
            transport.run()
        self.assertIsNone(transport.error)
        packet=msgpack.unpackb(command.send.call_args.args[0],raw=False)
        self.assertEqual(packet['feedback_at'],100.)
        self.assertEqual(packet['body'],dict(motor_state=[]))
        self.assertEqual(packet['secondary_feedback_at'],99.8)
        self.assertTrue(packet['authorized'])
        self.assertEqual(packet['protection_status']['wbc_pid'],123)
        diagnostic=packet['transport_timing']
        self.assertEqual(diagnostic['boundary'],'OM_socket_receive_not_sensor_capture')
        self.assertIsNone(diagnostic['lowstate_delivery'])
        self.assertGreaterEqual(diagnostic['lock_wait_ms'],0)
        self.assertGreaterEqual(diagnostic['reference_snapshot_ms'],0)
        self.assertIn('pack_started_at',diagnostic)
