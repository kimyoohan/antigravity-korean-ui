"""Run the reproducible public regression suite, without a live App account."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
node = shutil.which('node')
if not node:
    raise SystemExit('Node.js is required for the full development test suite.')
environment = dict(os.environ, PYTHONIOENCODING='utf-8')
commands = [
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_patch.py', '-v'],
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_patch_2390.py', '-v'],
    [sys.executable, 'tests/export_native_fixture.py'],
    [node, 'tests/test_ui.cjs'],
    [node, 'tests/test_native_ui.cjs'],
]
for command in commands:
    result = subprocess.run(command, cwd=ROOT, env=environment)
    if result.returncode:
        raise SystemExit(result.returncode)
print('All public regression checks passed.')
