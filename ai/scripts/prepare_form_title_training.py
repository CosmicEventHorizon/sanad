#!/usr/bin/env python3
"""Organizer-only shared form-title OBB targets; evaluation photos are forbidden.

The one class covers the printed heading and its mother/newborn subtitle. Every
view inherits its source page's original split; camera testdata is never opened.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path

import cv2
import fitz
import numpy as np
import yaml

from prepare_structure_training import FORMS, SOURCE, PDF, camera, reserve, link
from prepare_pregnancy_label_training import warped_labels, write_labels


def title_boxes():
    result = {}
    with fitz.open(PDF) as document:
        for index, form in enumerate(FORMS):
            page = document[index]
            spans = [s for b in page.get_text('dict')['blocks'] if 'lines' in b
                     for line in b['lines'] for s in line['spans']]
            main = next(s for s in spans if s['bbox'][1] < 45 and s['size'] > 10)
            box = fitz.Rect(main['bbox'])
            if index >= 4:
                # Include the printed role. Mother subtitle is blank in some
                # generated variants, which intentionally provides partial evidence.
                role = next(s for s in spans if s['text'].startswith(('MÈRE', 'NOUVEAU')))
                box |= fitz.Rect(role['bbox'])
            box += (-2.0, -2.0, 2.0, 2.0)
            result[form] = dict(text=main['text'], box=[box.x0/page.rect.width, box.y0/page.rect.height,
                                                      box.x1/page.rect.width, box.y1/page.rect.height])
    return result


def process(item):
    form, directory, row, split, index, output, title = item
    source = directory / 'images' / row['image_filename']
    assert source.resolve().is_relative_to(SOURCE / 'data/forms')
    image = cv2.imread(str(source))
    assert image is not None
    height, width = image.shape[:2]
    left, top, right, bottom = title['box']
    canonical = np.float32([[left*width, top*height], [right*width, top*height],
                            [right*width, bottom*height], [left*width, bottom*height]])
    points = cv2.perspectiveTransform(canonical[None], np.float64(row['distortions']['homography']))[0]
    seed = int(hashlib.sha256((form + source.stem + 'form-title-v1').encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    records = []

    def save(name, pixels, matrix, positive=True, original=False):
        ph, pw = pixels.shape[:2]
        targets = warped_labels([(0, points)], matrix, pw, ph) if positive else []
        destination = output / 'images' / split / (source.stem + '__' + name + '.jpg')
        if original:
            link(source, destination)
        else:
            assert cv2.imwrite(str(destination), pixels, [cv2.IMWRITE_JPEG_QUALITY, 86])
        write_labels(output / 'labels' / split / (destination.stem + '.txt'), targets)
        records.append(dict(form=form, split=split, group=source.stem, source=str(source),
                            image=str(destination.relative_to(output)), seed=seed, variant=name,
                            title_present=bool(targets), title_boxes=[p.tolist() for _, p in targets]))
        if index == 0:
            display = pixels.copy()
            for _, p in targets:
                cv2.polylines(display, [np.rint(p*[pw, ph]).astype(np.int32)], True, (30, 200, 30), 3)
            scale = min(1., 1000/max(ph, pw))
            cv2.imwrite(str(output/'previews'/(form+'_'+split+'_'+name+'.jpg')),
                        cv2.resize(display, None, fx=scale, fy=scale))

    save('original', image, np.eye(3), original=True)
    photographed, matrix = camera(image, rng, normalized=index % 4 == 0)
    if rng.random() < .35:
        gray = cv2.cvtColor(photographed, cv2.COLOR_BGR2GRAY)
        photographed = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    save('camera', photographed, matrix)
    # Both title-centered zooms and camera frames with the title partly/fully
    # missing prevent a detector that merely relies on fixed page coordinates.
    center = points.mean(axis=0)
    crop_width = int(rng.uniform(.65, 1.0) * width)
    crop_height = int(rng.uniform(.30, .80) * height)
    x0 = int(np.clip(center[0] - crop_width*rng.uniform(.25, .65), 0, width-crop_width))
    y0 = int(np.clip(center[1] - crop_height*rng.uniform(.1, .55), 0, height-crop_height))
    crop = image[y0:y0+crop_height, x0:x0+crop_width]
    close, close_matrix = camera(crop, rng, normalized=False)
    save('zoom', close, close_matrix @ np.float64([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]]))
    if index % 6 == 0:
        # Explicit negatives contain real bold section labels and table text.
        y0 = int(max(height*.24, points[:, 1].max()+height*.06))
        negative = image[min(y0, height-100):]
        negative, _ = camera(negative, rng)
        save('body_negative', negative, np.eye(3), positive=False)
    return records


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--train-per-form', type=int, default=160)
    parser.add_argument('--holdout-per-form', type=int, default=32)
    args = parser.parse_args()
    assert os.environ.get('SANAD_ARCH_ONLY') == '1'
    reserve()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    for split in ('train', 'val', 'test'):
        (out/'images'/split).mkdir(parents=True)
        (out/'labels'/split).mkdir(parents=True)
    (out/'previews').mkdir()
    titles = title_boxes()
    (out/'title_targets.json').write_text(json.dumps(titles, indent=2, ensure_ascii=False))
    items = []
    for form, directory in zip(FORMS, sorted((SOURCE/'data/forms').glob('[0-9][0-9]_*'))):
        rows = [json.loads(line) for line in (directory/'annotations.jsonl').read_text().splitlines()]
        for source_split, split in [('train', 'train'), ('validation', 'val'), ('synthetic_test', 'test')]:
            candidates = [r for r in rows if r['split'] == source_split]
            candidates.sort(key=lambda r: hashlib.sha256(r['image_filename'].encode()).hexdigest())
            count = args.train_per_form if split == 'train' else args.holdout_per_form
            for index, row in enumerate(candidates[:count]):
                items.append((form, directory, row, split, index, out, titles[form]))
    cv2.setNumThreads(1)
    records = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for index, rows in enumerate(pool.map(process, items), 1):
            records.extend(rows)
            if index % 80 == 0:
                reserve()
                print('PREPARED', index, '/', len(items), flush=True)
    groups = {s: {r['group'] for r in records if r['split'] == s} for s in ('train', 'val', 'test')}
    assert not(groups['train'] & groups['val'] or groups['train'] & groups['test'] or groups['val'] & groups['test'])
    counts = Counter(r['split'] for r in records)
    (out/'dataset.yaml').write_text(yaml.safe_dump(dict(path=str(out), train='images/train',
        val='images/val', test='images/test', names={0: 'form_title'}), sort_keys=False))
    (out/'manifest.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
    provenance = dict(drive_testdata_used=False, source_groups_disjoint=True, forms=FORMS,
                      counts=dict(counts), positive_counts=dict(Counter(r['split'] for r in records if r['title_present'])),
                      source=str(SOURCE/'data/forms'), title_annotations='Organizer PDF printed heading spans, transformed by the source and camera homographies',
                      classes=['form_title'], source_instances=len(items))
    (out/'provenance.json').write_text(json.dumps(provenance, indent=2))
    print(json.dumps(provenance, indent=2), flush=True)


if __name__ == '__main__':
    main()
