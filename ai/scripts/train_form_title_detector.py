#!/usr/bin/env python3
"""Pilot-gated long shared title YOLO training, evaluation, and ONNX export."""
import argparse
import gc
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import time

import cv2
import numpy as np
import torch
from ultralytics import YOLO
import yaml

from prepare_structure_training import ROOT, SOURCE, reserve, link


def atomic(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2))
    temporary.replace(path)


def evaluate(model, dataset, split, output):
    metrics = model.val(data=str(dataset/'dataset.yaml'), split=split, imgsz=1024,
                        batch=12, device=0, workers=2, conf=.25, iou=.45,
                        max_det=12, plots=False, project=str(output.parent), name=output.stem+'_plots')
    report = dict(precision=float(metrics.box.mp), recall=float(metrics.box.mr),
                  map50=float(metrics.box.map50), map50_95=float(metrics.box.map),
                  scope='Independent generated source-page split; Drive testdata excluded',
                  split=split, confidence=.25)
    atomic(output, report)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--epochs', type=int, default=100)
    args = parser.parse_args()
    assert os.environ.get('SANAD_ARCH_ONLY') == '1'
    cv2.setNumThreads(1)
    torch.set_num_threads(4)
    reserve()
    data, out = args.data.resolve(), args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    provenance = json.loads((data/'provenance.json').read_text())
    assert provenance['drive_testdata_used'] is False and provenance['source_groups_disjoint']
    state = dict(status='preparing_pilot', pid=os.getpid(), started_at=time.time(),
                 drive_testdata_used=False, automatic_publication=False, epochs=args.epochs)
    def save():
        state['updated_at'] = time.time()
        atomic(out/'state.json', state)
    save()
    pilot = out/'pilot_data'
    for split, count in [('train', 512), ('val', 128), ('test', 128)]:
        groups = {}
        for p in (data/'images'/split).glob('*.jpg'):
            groups.setdefault(p.name[:2], []).append(p)
        for paths in groups.values():
            paths.sort(key=lambda p: hashlib.sha256(p.name.encode()).hexdigest())
            for p in paths[:count//8]:
                link(p, pilot/'images'/split/p.name)
                link(data/'labels'/split/(p.stem+'.txt'), pilot/'labels'/split/(p.stem+'.txt'))
    config = yaml.safe_load((data/'dataset.yaml').read_text())
    config['path'] = str(pilot)
    (pilot/'dataset.yaml').write_text(yaml.safe_dump(config, sort_keys=False))
    initial = SOURCE/'vision_pipeline/models/yolo11n-obb.pt'
    def train(model, dataset, phase, epochs, lr):
        ticks = [0]
        window = [0.]
        def begin(trainer):
            state.update(status='training', phase=phase, epoch=0,
                         batches_per_epoch=len(trainer.train_loader), confirmed_batches=0)
            save()
        def batch(trainer):
            ticks[0] += 1
            loss = float(trainer.loss.detach().cpu())
            assert math.isfinite(loss), 'Non-finite training loss'
            if ticks[0] == 10:
                torch.cuda.synchronize()
                window[0] = time.time()
            if ticks[0] == 30:
                torch.cuda.synchronize()
                seconds = (time.time()-window[0])/20
                remaining = seconds * state['batches_per_epoch'] * epochs * 1.25 + 180
                state.update(confirmed_batches=30, finite_loss=loss, seconds_per_batch=seconds,
                             estimated_remaining_seconds=remaining, estimated_finish_at=time.time()+remaining)
                save()
                print('TRAINING_CONFIRMED', json.dumps(state), flush=True)
            if ticks[0] % 40 == 0:
                reserve()
        def epoch(trainer):
            state.update(epoch=trainer.epoch+1, confirmed_batches=ticks[0])
            save()
        model.add_callback('on_train_start', begin)
        model.add_callback('on_train_batch_end', batch)
        model.add_callback('on_train_epoch_end', epoch)
        model.train(data=str(dataset/'dataset.yaml'), epochs=epochs, imgsz=1024,
                    batch=12, device=0, workers=4, amp=True, cache=False,
                    project=str(out), name=phase, exist_ok=False, optimizer='AdamW',
                    lr0=lr, lrf=.05, cos_lr=True, warmup_epochs=1 if phase=='pilot' else 2,
                    warmup_bias_lr=lr, patience=25, mosaic=0., close_mosaic=0,
                    mixup=0., degrees=8., translate=.09, scale=.20, shear=1.5,
                    perspective=.00012, fliplr=0., flipud=0., hsv_h=.015,
                    hsv_s=.25, hsv_v=.30, erasing=0., max_det=12,
                    plots=False, save_period=-1, seed=20261225, deterministic=True)
        return out/phase/'weights/best.pt'
    try:
        pilot_model = YOLO(str(initial))
        pilot_best = train(pilot_model, pilot, 'pilot', 8, .001)
        del pilot_model
        gc.collect()
        torch.cuda.empty_cache()
        pilot_model = YOLO(str(pilot_best))
        pilot_scores = evaluate(pilot_model, pilot, 'val', out/'pilot_validation.json')
        assert pilot_scores['recall'] >= .85 and pilot_scores['precision'] >= .9, 'Pilot quality gate failed'
        del pilot_model
        gc.collect()
        torch.cuda.empty_cache()
        best_path = train(YOLO(str(pilot_best)), data, 'long', args.epochs, .0004)
        gc.collect()
        torch.cuda.empty_cache()
        best = YOLO(str(best_path))
        state['status'] = 'heldout_evaluation'
        save()
        validation = evaluate(best, data, 'val', out/'validation.json')
        test = evaluate(best, data, 'test', out/'test.json')
        exported = Path(best.export(format='onnx', imgsz=1024, opset=17,
                                    simplify=True, dynamic=False, batch=1, device=0))
        import onnxruntime as ort
        options=ort.SessionOptions(); options.intra_op_num_threads=2; options.inter_op_num_threads=1
        session = ort.InferenceSession(str(exported), options, providers=['CPUExecutionProvider'])
        shape = session.get_inputs()[0].shape
        tensor = np.zeros(shape, np.float32)
        result = session.run(None, {session.get_inputs()[0].name: tensor})[0]
        assert np.isfinite(result).all() and result.shape[1] == 6
        gate = validation['precision'] >= .95 and validation['recall'] >= .95
        state.update(status='complete', quality_gate_passed=gate, validation=validation,
                     test=test, model=str(exported), bytes=exported.stat().st_size,
                     sha256=hashlib.sha256(exported.read_bytes()).hexdigest(),
                     actual_epochs=state['epoch'], completed_at=time.time())
        save()
        print('COMPLETE', json.dumps(state), flush=True)
    except BaseException as error:
        state.update(status='failed', error=repr(error))
        save()
        raise


if __name__ == '__main__':
    main()
