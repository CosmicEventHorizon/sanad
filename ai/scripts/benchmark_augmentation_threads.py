#!/usr/bin/env python3
"""Measure DataLoader/OpenCV oversubscription; optionally pause only our own training queue."""
import argparse,atexit,concurrent.futures,json,multiprocessing,os,random,signal,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]

def work(arguments):
    threads,paths=arguments
    import cv2,numpy as np
    from robust_crop_processing import augment_crop,normalize_crop
    cv2.setNumThreads(threads);started=time.monotonic()
    for i,path in enumerate(paths):
        rng=np.random.default_rng(1000+i);image=cv2.imread(path)
        if rng.random()<.7:image=augment_crop(image,rng,float(rng.uniform(.3,1.7)))
        if rng.random()<.3:image=normalize_crop(image)
    return time.monotonic()-started

def main():
    p=argparse.ArgumentParser();p.add_argument('--pause-training',action='store_true');a=p.parse_args()
    assert os.environ.get('SANAD_ARCH_ONLY')=='1'
    run=ROOT/'ai/runs/production-completion';group=None
    def resume():
        if group is not None:
            try:os.killpg(group,signal.SIGCONT)
            except ProcessLookupError:pass
    atexit.register(resume)
    signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(SystemExit(143)))
    rows=[json.loads(l) for l in (run/'ocr_data/latin/manifest.jsonl').read_text().splitlines()]
    selected=random.Random(77).sample([r['path'] for r in rows if r['split']=='train'],320)
    if a.pause_training:
        group=int((run/'ocr-queue.pid').read_text())
        command=Path(f'/proc/{group}/cmdline').read_bytes().replace(b'\0',b' ')
        assert b'run_ocr_longs.py' in command and group!=os.getpgrp()
        os.killpg(group,signal.SIGSTOP)
    reports=[];began=time.monotonic()
    try:
        for threads in [28,1]:
            tick=time.monotonic()
            with concurrent.futures.ProcessPoolExecutor(max_workers=4,mp_context=multiprocessing.get_context('spawn')) as pool:
                times=list(pool.map(work,[(threads,selected[i::4]) for i in range(4)]))
            row=dict(opencv_threads_per_worker=threads,workers=4,images=len(selected),seconds=time.monotonic()-tick,worker_seconds=times)
            reports.append(row);print(json.dumps(row),flush=True)
    finally:resume()
    (run/'augmentation-thread-benchmark.json').write_text(json.dumps(dict(reports=reports,paused_training_seconds=time.monotonic()-began if a.pause_training else 0),indent=2))

if __name__=='__main__':main()
