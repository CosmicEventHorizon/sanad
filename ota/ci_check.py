#!/usr/bin/env python3
"""Run CI checks and expose actionable failures in public GitHub annotations."""
from collections import deque
import subprocess
import sys

commands = [
    [sys.executable, "tools/check_schema.py"],
    ["./gradlew", ":runtime:testDebugUnitTest", ":app:testDebugUnitTest", ":launcher:assembleRelease", ":app:assembleRelease", "--console=plain", "--stacktrace"],
    [sys.executable, "-m", "unittest", "discover", "-s", "ota", "-p", "test_*.py"],
]
for command in commands:
    tail = deque(maxlen=200)
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for line in process.stdout:
        print(line, end="", flush=True)
        tail.append(line)
    code = process.wait()
    if code:
        message = "".join(tail)[-18000:].replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print("::error title=Android OTA check failure::" + message, flush=True)
        raise SystemExit(code)
