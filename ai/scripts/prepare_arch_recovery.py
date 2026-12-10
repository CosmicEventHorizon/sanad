#!/usr/bin/env python3
"""Create local operational manifests without accessing the original drives."""
import json
import os
from pathlib import Path

ROOT = Path('/home/anon/sanad')
BACKUP = Path('/home/anon/windows-recovery-backup/sanad-ocr-recovery')
OUTPUT = ROOT / 'ai/runs/arch_recovery'
OLD = '/home/anon/Games/windowsdisk/sanad-ocr-recovery'
NAMES = [
    'aligned-real-camera-ocr-curriculum', 'aligned-fragment-grid-val-crops',
    'aligned-fragment-real-val-crops', 'aligned-fragment-target-val-crops',
    'camera-grid-validation-pages-guarded', 'corrected-human-form-val-pages',
    'all-target-additional-style-validation-pages',
    'real-handwriting-isolated-words-v5', 'real-handwriting-isolated-lines-v5',
]


def local_file(path):
    p = Path(path).resolve()
    if not p.is_file() or p.stat().st_dev != ROOT.stat().st_dev:
        raise ValueError('Input must exist on Arch: ' + str(p))


if __name__ == '__main__':
    OUTPUT.mkdir(parents=True, exist_ok=True)
    state = {'arch_only': True, 'other_drives_accessed': False, 'datasets': {}}
    for name in NAMES:
        source, target = BACKUP / name, OUTPUT / name
        target.mkdir(exist_ok=True)
        for child in source.iterdir():
            dest = target / child.name
            if dest.exists() or dest.is_symlink():
                continue
            if child.is_dir():
                dest.symlink_to(child)
            elif child.suffix in {'.json', '.jsonl', '.txt', '.yaml', '.yml'}:
                dest.write_text(child.read_text().replace(OLD, str(BACKUP)))
        count = 0
        manifest = target / 'manifest.jsonl'
        if manifest.exists():
            for line in manifest.read_text().splitlines():
                row = json.loads(line)
                local_file(row['path'])
                count += 1
        annotations = target / 'annotations.jsonl'
        if annotations.exists():
            for line in annotations.read_text().splitlines():
                row = json.loads(line)
                local_file(row['raw'])
                local_file(target / 'handwriting/images' / row['split'] / (row['name'] + '.jpg'))
                count += 1
        state['datasets'][name] = {'checked_input_files': count}
    source = BACKUP / 'paired-corrected-real-word-validation512.jsonl'
    target = OUTPUT / source.name
    target.write_text(source.read_text().replace(OLD, str(BACKUP)))
    for line in target.read_text().splitlines():
        local_file(json.loads(line)['path'])
    (OUTPUT / 'local_inputs.json').write_text(json.dumps(state, indent=2) + '\n')
    print(json.dumps(state, indent=2))
