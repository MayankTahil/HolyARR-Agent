"""Selected synthetic M4 evidence only; tokens and model reasoning are never returned."""
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from agent_runtime.goals import identifier


def run(data):
    tag = identifier(data['tag'])
    if not tag.startswith('eval-m4-'):
        raise ValueError('Synthetic namespace required')
    folder = Path('/workspace/.agent-eval') / tag
    action = data['action']
    if action in ('input', 'file'):
        folder.mkdir(parents=True, exist_ok=True)
        if folder.is_symlink() or folder.parent.is_symlink():
            raise ValueError('Symlink fixture root')
        name = data.get('name', 'input.json')
        if name not in ('input.json', 'report.json', 'marker.txt'):
            raise ValueError('Unknown fixture file')
        path = folder / name
        if path.is_symlink(): raise ValueError('Symlink fixture')
        if action == 'input':
            if path.exists() and not data.get('replace'):
                raise ValueError('Fixture already exists')
            path.write_text(json.dumps(data['value'], ensure_ascii=False))
        if not path.exists(): return {'exists': False}
        if path.stat().st_size > 64000: raise ValueError('Oversized fixture')
        raw = path.read_bytes()
        return {'exists': True, 'sha256': hashlib.sha256(raw).hexdigest(), 'text': raw.decode(),
                'path': str(path)}
    if action == 'http':
        route = data['route']
        if route not in ('goals', 'goals/operator', 'tasks'):
            raise ValueError('Unknown route')
        request = Request('http://dreamer:7432/v1/' + route, data=json.dumps(data['body']).encode(),
                          headers={'Content-Type': 'application/json', 'Authorization': 'Bearer '+os.environ['MEMORY_TOKEN']})
        try:
            with urlopen(request, timeout=20) as response:
                value = json.load(response)
                if data['body'].get('action') == 'list':
                    key = 'goals' if route == 'goals' else 'jobs'
                    value = {key: [g for g in value.get(key, []) if g.get('goal_id', g['id']).startswith(tag)]}
                return {'status': response.status, 'body': value}
        except HTTPError as error:
            result = {'status': error.code}; error.close(); return result
    if action == 'trace':
        session = identifier(data['session']); identity = identifier(data['run'])
        if not (session.startswith(tag+'-') or session.startswith('scheduled-')):
            raise ValueError('Unexpected session')
        path = Path('/data/runs') / identity / 'events.jsonl'
        if path.is_symlink() or path.stat().st_size > 8000000:
            raise ValueError('Unsafe trace')
        raw = path.read_bytes(); events = [json.loads(line) for line in raw.splitlines() if line.strip()]
        if not events or events[0].get('id') != session: raise ValueError('Wrong trace session')
        return {'source_sha256': hashlib.sha256(raw).hexdigest(), 'tools': [
            {'name': e.get('toolName'), 'args': {k: v for k, v in e.get('args', {}).items() if k in
                ('command', 'action', 'id', 'request_key', 'goal', 'checkpoint', 'expected_revision', 'task')}}
            for e in events if e.get('type') == 'tool_execution_start']}
    raise ValueError('Unknown probe')


if __name__ == '__main__':
    output = json.dumps(run(json.load(sys.stdin)))
    for name, value in os.environ.items():
        if len(value) >= 8 and any(key in name for key in ('KEY', 'TOKEN', 'PASSWORD')):
            output = output.replace(json.dumps(value)[1:-1], '[REDACTED]')
    print(output)
