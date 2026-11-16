"""Opt-in bounded local timing receipts. Never record prompts, content or credentials."""
import fcntl
import json
import os
import time
import uuid
from pathlib import Path


def emit(config, root, event, **fields):
    if not config.get('telemetry', False):
        return
    # Call sites supply only identifiers, durations, counts and status codes.
    record = {'event': event, 'recorded_at': time.time(), 'pid': os.getpid(), **fields}
    path = Path(root) / 'performance.jsonl'
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW
        with os.fdopen(os.open(str(path) + '.lock', flags, 0o600), 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if path.exists() and path.stat().st_size > 16 * 1024 * 1024:
                rotated=path.parent/'performance-rotated'
                if rotated.is_symlink():return
                rotated.mkdir(mode=0o700,exist_ok=True)
                path.replace(rotated/(str(time.time_ns())+'-'+uuid.uuid4().hex+'.jsonl'))
            with os.fdopen(os.open(path, flags, 0o600), 'a') as output:
                output.write(json.dumps(record, separators=(',', ':')) + '\n')
    except OSError:
        pass  # A measurement failure must not break the user's work.
