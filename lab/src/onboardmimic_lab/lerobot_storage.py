"""LeRobot v2.1 layout and atomic episode publication; only numeric/video data."""
from contextlib import ExitStack
import json
from pathlib import Path
import os
from .dataset_io import write_json, digest

VIDEO_KEY='observation.images.ego_view'
DATA_PATH='data/chunk-{episode_chunk:03d}/episode_{episode_index:06d}.parquet'
VIDEO_PATH='videos/chunk-{episode_chunk:03d}/{video_key}/episode_{episode_index:06d}.mp4'


def entries(root):
    path=Path(root)/'meta/episodes.jsonl'
    if not path.exists():return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def catalog(root):
    return entries(root)+entries(Path(root)/'anchor1')


def find(path):
    path=Path(path)
    if path.parent.name!='episodes':return None
    for root in (path.parent.parent, path.parent.parent/'anchor1'):
        for entry in entries(root):
            if entry.get('om',{}).get('id')==path.name:return root,entry
    return None


def jsonlines(path, data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix(path.suffix+'.tmp')
    with temporary.open('w') as stream:
        for row in data:stream.write(json.dumps(row,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')
        stream.flush();os.fsync(stream.fileno())
    temporary.replace(path)


def features(table, names):
    import pyarrow as pa
    result={}
    for field in table.schema:
        kind=field.type
        shape=[1]
        if pa.types.is_list(kind) or pa.types.is_fixed_size_list(kind):
            shape=[len(table[field.name][0].as_py())];kind=kind.value_type
        dtype='bool' if pa.types.is_boolean(kind) else 'int64' if pa.types.is_integer(kind) else 'float32'
        if field.name in ('observation.feedback_v1.receive_age_ms','observation.feedback_v1.inference_time_s'):
            dtype='float64'
        result[field.name]=dict(dtype=dtype,shape=shape,names=None)
    result['observation.state']['names']=names if result['observation.state']['shape']==[29] else names+['gravity_x','gravity_y','gravity_z']
    result['action']['names']=['motion_token_'+str(i) for i in range(64)]
    result[VIDEO_KEY]=dict(dtype='video',shape=[480,640,3],names=['height','width','channels'],
        info={'video.fps':50.0,'video.codec':'h264','video.pix_fmt':'yuv420p',
              'video.is_depth_map':False,'has_audio':False})
    return result


def publish(root, staging, metadata, image_stats):
    """Commit episodes.jsonl last. Existing immutable episode files are never replaced."""
    import numpy as np
    import pyarrow as pa
    import pyarrow.parquet as pq
    root=Path(root);staging=Path(staging);previous=entries(root)
    index=len(previous);offset=sum(e['length'] for e in previous)
    tasks=[]
    for e in previous:
        for task in e['tasks']:
            if task not in tasks:tasks.append(task)
    task=metadata['task']
    if task not in tasks:tasks.append(task)
    task_index=tasks.index(task)
    # Keep large decoder histories in Arrow. Only one batch is expanded for statistics.
    source=staging/'data.parquet'
    converted=staging/'indexed.parquet'
    count=0
    moments={}
    with pq.ParquetFile(source) as reader, ExitStack() as stack:
        for batch in reader.iter_batches(batch_size=128):
            columns={name:batch.column(name) for name in batch.schema.names if name!='task'}
            frames=np.arange(count,count+len(batch),dtype=np.int64)
            columns.update(timestamp=pa.array((frames/50).astype(np.float32)),frame_index=pa.array(frames),
                episode_index=pa.array(np.full_like(frames,index)),index=pa.array(frames+offset),
                task_index=pa.array(np.full_like(frames,task_index)))
            if not count:
                spec=features(pa.table(columns),metadata['body_joint_order'])
            for name,col in columns.items():
                ft=spec[name]
                typ={'float64':pa.float64(),'float32':pa.float32(),'int64':pa.int64(),'bool':pa.bool_()}[ft['dtype']]
                if pa.types.is_list(col.type) or pa.types.is_fixed_size_list(col.type):
                    col=col.cast(pa.list_(typ))
                    if not np.all(col.value_lengths().to_numpy()==ft['shape'][0]):
                        raise ValueError('Inconsistent vector width: '+name)
                    flat=col.flatten()
                else:
                    flat=col=col.cast(typ)
                columns[name]=col
                values=flat.to_numpy(zero_copy_only=False).astype(np.float64).reshape(len(batch),-1)
                mean=values.mean(axis=0)
                m2=((values-mean)**2).sum(axis=0)
                lo,hi=values.min(axis=0),values.max(axis=0)
                if count:
                    prev,acc,minimum,maximum=moments[name]
                    delta=mean-prev
                    m2+=acc+delta**2*(count*len(batch)/(count+len(batch)))
                    mean=prev+delta*(len(batch)/(count+len(batch)))
                    lo,hi=np.minimum(lo,minimum),np.maximum(hi,maximum)
                moments[name]=(mean,m2,lo,hi)
            table=pa.table(columns)
            if not count:
                writer=stack.enter_context(pq.ParquetWriter(converted,table.schema,compression='zstd'))
            writer.write_table(table)
            count+=len(batch)
    if not count:raise ValueError('Empty episode')
    converted.replace(source)
    episode_stats={name:dict(min=lo.tolist(),max=hi.tolist(),mean=mean.tolist(),
                   std=np.sqrt(m2/count).tolist(),count=[count]) for name,(mean,m2,lo,hi) in moments.items()}
    episode_stats[VIDEO_KEY]=image_stats
    if previous and previous[0]['om']['features']!=spec:raise ValueError('LeRobot dataset feature layout changed; use a new dataset root')
    paths={'data.parquet':DATA_PATH.format(episode_chunk=index//1000,episode_index=index),
           'ego_view.mp4':VIDEO_PATH.format(episode_chunk=index//1000,episode_index=index,video_key=VIDEO_KEY)}
    metadata=dict(metadata,paths=paths,features=spec,stats=episode_stats,
        files={name:digest(staging/name) for name in paths})
    row=dict(episode_index=index,tasks=[task],length=count,om=metadata)
    for name,relative in paths.items():
        target=root/relative;target.parent.mkdir(parents=True,exist_ok=True)
        # An uncommitted file from an interrupted save may exist at this next index.
        with (staging/name).open('rb') as stream:os.fsync(stream.fileno())
        (staging/name).replace(target)
        fd=os.open(target.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    all_entries=previous+[row]
    try:
        write_metadata(root,all_entries)
    except BaseException:
        # A commit-record rename may have succeeded even if its fsync failed.
        if not any(e.get('om',{}).get('id')==metadata['id'] for e in entries(root)):
            for relative in paths.values():(root/relative).unlink(missing_ok=True)
            write_metadata(root,previous)
        raise
    return metadata


def write_metadata(root, all_entries):
    root=Path(root);(root/'meta').mkdir(exist_ok=True)
    tasks=[]
    for entry in all_entries:
        for task in entry['tasks']:
            if task not in tasks:tasks.append(task)
    if not all_entries:
        # No committed episodes: remove only uncommitted generated metadata.
        for name in ('info.json','tasks.jsonl','episodes_stats.jsonl'):
            (root/'meta'/name).unlink(missing_ok=True)
        return
    spec=all_entries[0]['om']['features']
    info=dict(codebase_version='v2.1',robot_type='unitree_g1',total_episodes=len(all_entries),
        total_frames=sum(e['length'] for e in all_entries),total_tasks=len(tasks),total_videos=len(all_entries),
        total_chunks=(len(all_entries)+999)//1000,chunks_size=1000,fps=50,
        splits={'train':'0:'+str(len(all_entries))},data_path=DATA_PATH,video_path=VIDEO_PATH,features=spec)
    write_json(root/'meta/info.json',info)
    jsonlines(root/'meta/tasks.jsonl',[dict(task_index=i,task=t) for i,t in enumerate(tasks)])
    jsonlines(root/'meta/episodes_stats.jsonl',[dict(episode_index=e['episode_index'],stats=e['om']['stats']) for e in all_entries])
    # This is the commit record, published after data/video and all derived metadata.
    jsonlines(root/'meta/episodes.jsonl',all_entries)
    for directory in (root/'meta',root):
        fd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)


def recover(root, *, lock_root=None):
    import fcntl
    root=Path(root)
    if not (root/'meta').exists():return
    with (Path(lock_root or root)/'.export.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        committed=entries(root)
        expected={relative for entry in committed for relative in entry['om']['paths'].values()}
        # Interrupted publication can leave one next-index file before metadata.
        for pattern in ('data/chunk-*/episode_*.parquet','videos/chunk-*/observation.images.ego_view/episode_*.mp4'):
            for path in root.glob(pattern):
                if str(path.relative_to(root)) not in expected and not path.is_symlink():
                    path.unlink()
        write_metadata(root,committed)
