#!/usr/bin/env python3
"""Run SANAD jobs with other drive mounts hidden and a free-space reserve."""
import os
from pathlib import Path
import shutil
import sys

HOME = Path('/home/anon')
MINIMUM_FREE = 12 * 1024**3

if __name__ == '__main__':
    command = sys.argv[1:]
    if not command:
        raise SystemExit('Provide a command to run')
    if shutil.disk_usage(HOME).free < MINIMUM_FREE:
        raise SystemExit('Stopped: Arch has less than 12 GiB free. Ask the user for space.')
    args = ['bwrap', '--ro-bind', '/', '/', '--bind', str(HOME), str(HOME),
            '--dev-bind', '/dev', '/dev', '--proc', '/proc', '--bind', '/tmp', '/tmp']
    # Hide known drive locations even when no drive is mounted there today.
    hidden = {'/home/anon/Games', '/run/media', '/media', '/mnt', '/boot'}
    # Also hide any other filesystem backed by a block device, except Arch.
    root_device = os.stat('/').st_dev
    root_number = f'{os.major(root_device)}:{os.minor(root_device)}'
    for line in Path('/proc/self/mountinfo').read_text().splitlines():
        left, right = line.split(' - ', 1)
        mount = left.split()[4].replace('\\040', ' ')
        source = right.split()[1]
        if source.startswith('/dev/') and mount != '/' and left.split()[2] != root_number:
            hidden.add(mount)
    for mount in sorted(hidden, key=len):
        args += ['--tmpfs', mount]
    args += ['--setenv', 'SANAD_ARCH_ONLY', '1', '--', *command]
    os.execvp(args[0], args)
