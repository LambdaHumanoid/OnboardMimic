"""Synthetic writer and feedback only. No controller launch or physical interfaces."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

import numpy as np
from onboardmimic.backends.anchor1 import recording as a


def metadata():
    return dict(schema='om.anchor1.feedback.v1',parameters=a.resources.parameters(),
                artifacts=dict.fromkeys(['native_executable','policy_executable','configuration',
                                         'encoder','decoder','model_xml'],'a'*64))


def bridge():
    return dict(schema='onboardmimic.sonic.bridge-manifest',schema_version=2,
                physical=True,protected_writer=True,artifacts={'bridge_executable':'b'*64})


def inputs(i, now, result=None):
    if result is None:
        result={k:[0.]*n for k,n in a.TENSORS.items()}
        result.update(token=[0.]*64,tick=i,q_target=[0.]*29)
        result['decoder_input'][-1]=1.
    imu=dict(quaternion=[1.,0.,0.,0.],gyroscope=[0.]*3,accelerometer=[0.,0.,9.81])
    motors=[dict(q=q,dq=0.,tau_est=0.,motorstate=0) for q in a.resources.parameters()['default_angles']]
    return (result,dict(motor_state=motors,imu_state=imu),
            dict(torso_imu=imu,secondary_feedback_at=(now-3000000)/1e9,protection_status=dict(generation=4)),
            a.MODES[i%3],(now-2000000)/1e9,now,now+1000000000,now+5000000,11,i+1,now+6000000,
            np.array(result['q_target']),np.ones(29)*30,np.ones(29)*3)


class Wire:
    def __init__(self):
        self.at=1000000000
        self.join=a.AnchorJoin(lambda:self.at+10000000)
        with patch.object(a,'manifest',side_effect=metadata):
            self.publisher=a.Publisher(Mock(),16689)
        self.join.ingest('bridge',dict(native_session='writer',kind='manifest',manifest=bridge(),
                         published_monotonic_ns=self.at,publication_sequence=1))

    def send(self,i,mutate=None,result=None):
        self.at=1000000000+i*20000000
        with patch.object(a.time,'monotonic_ns',return_value=self.at+8000000):
            self.publisher.submit(*inputs(i,self.at,result))
        socket=self.publisher.socket
        events=[self.join.decode_native(c.args[0][1]) for c in socket.send_multipart.call_args_list]
        socket.send_multipart.reset_mock()
        attempt=events[-2]
        commit=dict(kind=2,stream=11,seq=i+1,generation=4,authority=True,
                    publication_sequence=i+2,native_session='writer',at_ns=self.at+9000000,
                    published_monotonic_ns=self.at+9000000,send_ns=self.at+6000000,command=attempt['command'].copy())
        if mutate:mutate(commit)
        for event in events:assert self.join.ingest('native',event) is None
        return self.join.ingest('bridge',commit)


class RecordingTests(unittest.TestCase):
    def test_missing_sensor_does_not_break_control_or_emit_a_sample(self):
        w=Wire()
        args=inputs(0,w.at)
        del args[1]['motor_state'][0]['tau_est']
        with patch.object(a.time,'monotonic_ns',return_value=w.at):
            w.publisher.submit(*args)
        self.assertEqual(w.publisher.serialization_drops,1)
        self.assertEqual(w.publisher.socket.send_multipart.call_count,1)  # manifest only
        self.assertIsNotNone(w.send(1))

    def test_commit_authority_identity_and_freshness(self):
        for field,value in [('authority',False),('generation',5),('seq',7),('stream',5),('send_ns',1)]:
            self.assertIsNone(Wire().send(0,lambda c:c.update({field:value})))
        self.assertIsNone(Wire().send(0,lambda c:c['command'].update(q=[1.]*29)))
        w=Wire()
        self.assertIsNotNone(w.send(0))
        identity=dict(wbc_pid=7,bridge_pid=8,generation=4,native_executable='a'*64,bridge_executable='b'*64)
        protection=dict(configured=True,fresh=True,armed=True,fenced=False,estopped=False,
                        takeover_requested=False,wbc_pid=7,bridge_pid=8,generation=4,stream=11,recording_identity=identity)
        runtime=dict(active=True,physical=True,feedback_ready=True,pid=7,protection=protection)
        self.assertTrue(w.join.status(runtime)['record_ready'])
        self.assertFalse(w.join.status(dict(runtime,pid=6))['record_ready'])
        w.at+=70000000
        self.assertFalse(w.join.status(runtime)['record_ready'])

    def test_mode_switch_and_gap(self):
        w=Wire()
        rows=[w.send(i) for i in (0,1,2,4)]
        self.assertEqual([r['native_mode'] for r in rows],[0,1,2,1])
        self.assertEqual([r['consumption']['segment'] for r in rows],[0,0,0,1])


@unittest.skipUnless(os.environ.get('OM_TEST_LAB')=='1','requires separate Lab capture environment')
class RecordingExportTests(unittest.TestCase):
    def test_anchor_video_export(self):
        from onboardmimic_lab.reference_dataset import RawEpisode
        from onboardmimic_lab.video_timing import MpegTsPtsExtractor
        from onboardmimic_lab.export_jobs import finish_export
        from onboardmimic_lab.lerobot_dataset import verify,records
        from onboardmimic_lab.lerobot_replay import prepare_plan
        from onboardmimic_lab.replay_console import ReplayConsole
        from test_collection import make_video
        w=Wire()
        path=os.getenv('OM_TEST_ANCHOR_OUTPUT')
        frames=json.loads(Path(path).read_text()) if path else [None]*155
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            video=make_video(root/'input.ts',frames=len(frames))
            packets=list(MpegTsPtsExtractor().feed(video))
            rows=[w.send(i,result=frames[i]) for i in range(len(packets))]
            raw=RawEpisode(root/'episodes'/'fixture',dict(task='test',task_name='task',task_id='test',
                episode_index=0,collector_name='operator',controller_spec=w.join.spec,session_id=rows[0]['session_id']))
            raw.video(video)
            for i,(pts,s) in enumerate(zip(packets,rows)):
                with patch('time.monotonic_ns',return_value=s['published_monotonic_ns']+123456):
                    raw.controller(s,s['published_monotonic_ns'])
                raw.append('camera.jsonl',dict(sequence=i,pts_90khz=pts,monotonic_ns=s['timestamp_monotonic_ns']))
            raw.finish()
            finish_export(raw.root)
            m=verify(raw.root)
            self.assertEqual(m['frames'],len(rows))
            self.assertEqual(m['state_dim'],29)
            self.assertTrue((root/'anchor1/meta/info.json').exists())
            saved=list(records(raw.root))
            for s,t in zip(rows,saved):
                self.assertEqual(t['observation.feedback_v1.receive_age_ms'],[.123456])
                self.assertEqual(t['observation.feedback_v1.inference_time_s'],[s['inference_finished_monotonic_ns']/1e9])
                np.testing.assert_array_equal(t['action'],np.float32(s['reference']['motion_token']))
                np.testing.assert_array_equal(t['observation.feedback_v1.decoder_input'],np.float32(s['policy']['decoder_input']))
            console=ReplayConsole(root)
            self.assertTrue(console.preview('fixture').is_file())
            self.assertEqual(console.status()['episodes'][0]['backend_id'],'anchor1')
            stats=json.loads((root/'anchor1/meta/episodes.jsonl').read_text())['om']['stats']
            self.assertAlmostEqual(stats['frame_index']['std'][0],np.std(np.arange(len(rows))))
            self.assertEqual(stats['action']['count'],[len(rows)])
            plan=prepare_plan(raw.root)
            from onboardmimic.backends.anchor1.replay import validate
            accepted=validate(plan)
            np.testing.assert_array_equal(accepted['tokens'][0], saved[0]['action.motion_token'])
            self.assertEqual(len(accepted['tokens']),len(rows))

    def test_live_sockets_and_collector(self):
        import socket,time,zmq
        from onboardmimic.backends.sonic.native.process_receiver import ProcessReceiver
        from onboardmimic_lab.collection import Collector,validate_config
        from onboardmimic_lab.video_timing import MpegTsPtsExtractor
        from test_collection import make_video
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            video=make_video(root/'stream.ts',frames=120)
            groups=[];group=bytearray()
            for offset in range(0,len(video),188):
                packet=video[offset:offset+188]
                if MpegTsPtsExtractor._packet_pts(packet) is not None and group:
                    groups.append(bytes(group));group.clear()
                group.extend(packet)
            ctx=zmq.Context()
            self.addCleanup(ctx.destroy,linger=0)
            writer=ctx.socket(zmq.PUB)
            self.addCleanup(writer.close,0)
            writer_port=writer.bind_to_random_port('tcp://127.0.0.1')
            def free(kind=socket.SOCK_STREAM):
                with socket.socket(socket.AF_INET,kind) as sock:
                    sock.bind(('127.0.0.1',0))
                    return sock.getsockname()[1]
            with patch.object(a,'manifest',side_effect=metadata):
                native_port=free()
                pub=a.Publisher(ctx,native_port)
                self.addCleanup(pub.close)
            port=free();camera=free(socket.SOCK_DGRAM)
            spec=root/'spec.json'
            receiver=ProcessReceiver(native_port,writer_port,port,str(spec))
            receiver.join=a.AnchorJoin()
            with patch.dict(os.environ,OM_SONIC_AUDIT_DIR=tmp):
                receiver.thread.start()
                self.addCleanup(receiver.close)
                identity=dict(wbc_pid=7,bridge_pid=8,generation=4,native_executable='a'*64,bridge_executable='b'*64)
                protection=dict(configured=True,fresh=True,armed=True,fenced=False,estopped=False,
                    takeover_requested=False,wbc_pid=7,bridge_pid=8,generation=4,stream=11,recording_identity=identity)
                def status():
                    return dict(state='active',backend='anchor1',input_mode=a.MODES[i%3],
                        lab=receiver.status(dict(active=True,physical=True,feedback_ready=True,pid=7,protection=protection)))
                def send(**event):
                    nonlocal publication
                    publication+=1
                    event.update(publication_sequence=publication,native_session='writer',published_monotonic_ns=time.monotonic_ns())
                    writer.send_multipart([a.RAW_TOPIC,json.dumps(event).encode()])
                publication=0
                udp=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
                self.addCleanup(udp.close)
                collector=None
                for i in range(600):
                    if i%20==0:send(kind='manifest',manifest=bridge())
                    now=time.monotonic_ns()-8000000
                    pub.submit(*inputs(i,now))
                    send(kind=2,stream=11,seq=i+1,generation=4,authority=True,at_ns=now+7000000,
                         send_ns=now+6000000,command=dict(q=[0.]*29,kp=[30.]*29,kd=[3.]*29,tau=[0.]*29,dq=[0.]*29))
                    if collector is None and spec.exists() and status()['lab']['record_ready']:
                        cfg=validate_config(dict(capture_adapter='native-v2',controller_spec_file=str(spec),
                            root=str(root/'data'),same_host=True,camera_port=camera,
                            telemetry_endpoint='tcp://127.0.0.1:'+str(port)))
                        collector=Collector(cfg,status)
                        self.addCleanup(collector.close)
                        collector.command(dict(action='start',task='anchor'))
                    if collector:
                        if not groups:break
                        group=groups.pop(0)
                        for offset in range(0,len(group),1316):udp.sendto(group[offset:offset+1316],('127.0.0.1',camera))
                        if collector.state=='failed':break
                    time.sleep(.02)
                self.assertIsNotNone(collector,status())
                self.assertEqual(collector.state,'recording',collector.error)
                collector.command(dict(action='stop'))
                end=time.monotonic()+3
                while collector.state=='stopping' and time.monotonic()<end:time.sleep(.01)
                self.assertEqual(collector.state,'review',collector.error)
                rows=(collector.root/'pending'/collector.episode_id/'controller.jsonl').read_text().splitlines()
                self.assertGreater(len(rows),20)
                self.assertEqual({json.loads(r)['sample']['native_mode'] for r in rows},{0,1,2})
