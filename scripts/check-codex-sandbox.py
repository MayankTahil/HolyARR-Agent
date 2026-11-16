#!/usr/bin/env python3
"""Check the installed Codex sandbox locally, without a model call or credentials."""
import json
import os
from pathlib import Path
import subprocess
import tempfile


def main():
    binary = Path(os.environ.get('AGENT_REPOSITORY', '/app')) / 'node_modules/.bin/codex'
    root = Path(os.environ.get('AGENT_WORKSPACE', '/workspace'))
    with tempfile.TemporaryDirectory(prefix='.codex-sandbox-check-', dir=root) as directory:
        base = Path(directory)
        work = base / 'work'; work.mkdir()
        outside = base / 'outside'; outside.mkdir()
        (work / 'input.txt').write_text('synthetic fixture')
        for mode in (':read-only', ':workspace'):
            code = f'''
import errno, socket
from pathlib import Path
assert Path('input.txt').read_text() == 'synthetic fixture'
def denied(path):
    try: Path(path).write_text('forbidden')
    except OSError as error:
        assert error.errno in (errno.EACCES, errno.EPERM, errno.EROFS), error
    else: raise AssertionError('Sandbox allowed write: ' + str(path))
denied({str(outside / 'forbidden')!r})
if {mode!r} == ':workspace':
    Path('output.txt').write_text('allowed')
else: denied('output.txt')
try: socket.socket(socket.AF_INET, socket.SOCK_STREAM)
except OSError as error:
    assert error.errno in (errno.EACCES, errno.EPERM), error
else: raise AssertionError('Sandbox allowed network socket')
print('PASS {mode}: file and network boundaries')
'''
            subprocess.run([str(binary), 'sandbox', '-c',
                'permissions.check.extends=' + json.dumps(mode), '-P', 'check',
                '--cd', str(work), '--', 'python3', '-c', code], check=True, timeout=30)


if __name__ == '__main__':
    main()
