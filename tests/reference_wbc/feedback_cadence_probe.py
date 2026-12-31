"""Synthetic TCP cadence probe; no policy, bridge or robot output."""
import argparse
import importlib.util
import json
import multiprocessing
from pathlib import Path
import time
import msgpack
import zmq


def publish(ready, stop):
    context=zmq.Context()
    control,measured=context.socket(zmq.PUB),context.socket(zmq.PUB)
    control.setsockopt(zmq.SNDHWM,1)
    measured.setsockopt(zmq.CONFLATE,1)
    ports=[sock.bind_to_random_port('tcp://127.0.0.1') for sock in (control,measured)]
    ready.send(ports)
    sequence=0
    try:
        while not stop.is_set():
            now=time.monotonic()
            measured.send(msgpack.packb(dict(schema=1,key='probe',sequence=sequence,
                received_at=now,body={}),use_bin_type=True))
            if sequence%2==0:
                # Simulated control snapshot already carries 4 ms old state.
                control.send(msgpack.packb(dict(at=now,feedback_at=now-.004,
                    reference=b'x'*23000),use_bin_type=True))
            sequence+=1
            stop.wait(max(0,.01-(time.monotonic()-now)))
    finally:
        control.close(0);measured.close(0);context.term()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reader-file',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.reader_file:
        spec=importlib.util.spec_from_file_location('probe_reader',args.reader_file)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        LiveFeedback=module.LiveFeedback
    else:
        from onboardmimic.backends.reference.live_feedback import LiveFeedback
    ready,child=multiprocessing.Pipe()
    stop=multiprocessing.Event()
    process=multiprocessing.Process(target=publish,args=(child,stop));process.start()
    control_port,measured_port=ready.recv()
    context=zmq.Context();control=context.socket(zmq.SUB)
    control.setsockopt(zmq.SUBSCRIBE,b'');control.setsockopt(zmq.CONFLATE,1)
    control.connect('tcp://127.0.0.1:'+str(control_port))
    measured=LiveFeedback(context,measured_port,'probe')
    rows=[]
    try:
        for frame in range(160):
            if not control.poll(1000):raise RuntimeError('Control fixture timeout')
            command=msgpack.unpackb(control.recv(),raw=False)
            sample=measured.latest()
            if sample is None:continue
            began=time.monotonic()
            time.sleep(.026)
            finished=time.monotonic()
            rows.append(dict(frame=frame,control_state_age_ms=(began-command['feedback_at'])*1000,
                independent_state_age_ms=(began-sample['received_at'])*1000,
                old_output_age_ms=(finished-command['feedback_at'])*1000,
                new_output_age_ms=(finished-sample['received_at'])*1000))
    finally:
        stop.set();process.join(timeout=5)
        if process.is_alive():process.terminate();process.join()
        measured.close();control.close(0);context.term()
    report=dict(physical_output=False,simulated_processing_ms=26,frames=len(rows),
                statistics={},samples=rows)
    for key in ('control_state_age_ms','independent_state_age_ms','old_output_age_ms','new_output_age_ms'):
        values=sorted(r[key] for r in rows)
        report['statistics'][key]=dict(p50=values[len(values)//2],p99=values[int(len(values)*.99)],maximum=values[-1])
    args.output.write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!='samples'},indent=2))


if __name__=='__main__':main()
