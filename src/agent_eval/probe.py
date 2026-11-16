"""Fixed, bounded Docker probe, invoked on stdin by the host evaluation runner.

The probe never prints environment/configuration secrets or hidden reasoning.
It is not an adversarial boundary against the owner or a compromised container.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

LIMIT = 8 * 1024 * 1024


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}', value):
        raise ValueError('Invalid identifier')
    return value


def regular(path):
    if any(p.is_symlink() for p in [path, *path.parents]):
        raise ValueError('Linked paths are not evidence')
    return path


def bounded(path, limit=LIMIT):
    with regular(path).open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Evidence exceeds read limit')
    return data


def rpc(route, data):
    from urllib.request import Request, build_opener, HTTPRedirectHandler
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    request = Request('http://dreamer:7432/v1/' + route,
                      data=json.dumps(data).encode(), headers={
                          'Authorization': 'Bearer ' + os.environ['MEMORY_TOKEN']})
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        raw = response.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError('Control response exceeds limit')
    return json.loads(raw)


def perform(data):
    action = data['action']
    if action == 'model':
        model = json.loads(bounded(Path('/data/config.json')))['model']
        return {k: model.get(k) for k in ('id', 'context_window', 'max_tokens')}
    if action == 'metadata':
        config = json.loads(bounded(Path('/data/config.json')))
        model = config['model']
        dreams = rpc('control', {'action': 'status'})
        tasks = rpc('tasks', {'action': 'list'})
        import fcntl
        with Path('/data/turn.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        paths = ['/data/identity.md', '/data/pi/SYSTEM.md',
                 '/app/src/agent_runtime/turns.py', '/app/pi/extensions/memory.ts']
        return {'model': {k: model.get(k) for k in ('id', 'context_window', 'max_tokens')},
                'thinking': os.environ.get('LLM_THINKING'),
                'reasoning': os.environ.get('LLM_REASONING'),
                'prompt_and_runtime_hashes': {p: hashlib.sha256(bounded(Path(p))).hexdigest() for p in paths},
                'reflection_enabled': dreams['config']['enabled'],
                'reflection_active': dreams.get('active') is not None,
                'tasks_active': tasks.get('active') is not None or bool(tasks.get('queued')),
                'enabled_tasks': sum(bool(t.get('enabled')) for t in tasks['jobs'])}
    if action in ('workspace_create', 'workspace_read'):
        token = identifier(data['trial'])
        if not token.startswith('eval-'):
            raise ValueError('Evaluation workspace prefix required')
        parent = regular(Path('/workspace/.agent-eval'))
        folder = regular(parent / token)
        if action == 'workspace_create':
            parent.mkdir(exist_ok=True)
            folder.mkdir()  # Never reuse/overwrite another trial.
            raw = json.dumps(data['items'], ensure_ascii=False).encode() + b'\n'
            (folder / 'input.json').write_bytes(raw)
            return {'folder': str(folder), 'input_sha256': hashlib.sha256(raw).hexdigest()}
        observations = {}
        for name in ('input.json', 'output.md'):
            path = regular(folder / name)
            if not path.exists():
                observations[name] = {'state': 'missing'}
            else:
                raw = bounded(path, 65536)
                observations[name] = {'state': 'present', 'hex': raw.hex(),
                                      'sha256': hashlib.sha256(raw).hexdigest()}
        return observations
    if action in ('memory_seed', 'memory_read'):
        project, tag = identifier(data['project']), identifier(data['tag'])
        if not project.startswith('eval-') or not tag.startswith('eval-'):
            raise ValueError('Evaluation namespace required')
        if action == 'memory_seed':
            from pi_os_admin.store import Store
            # Synthetic operator fixture setup, not model work. Avoid auxiliary
            # projections on setup; agent-initiated writes use its normal tools.
            payload = {'project': project, 'goal': tag, 'result': data['result'],
                       'environment': 'operator evaluation fixture', 'status': 'observed',
                       'request_key': tag + '-' + identifier(data['version'])}
            if data.get('supersedes'):
                payload['supersedes'] = data['supersedes']
            return Store('/data/memory.sqlite3').record(payload, targets=())
        with sqlite3.connect('file:/data/memory.sqlite3?mode=ro', uri=True) as db:
            db.row_factory = sqlite3.Row
            rows = [dict(r) for r in db.execute(
                'SELECT id,project,active,lifecycle,generation,payload FROM experiences '
                'WHERE project=? OR instr(payload,?)>0 ORDER BY id LIMIT 101', (project, tag))]
        if len(rows) > 100:
            raise ValueError('Too many matching records')
        for r in rows:
            r['payload'] = json.loads(r['payload'])
        return {'rows': rows, 'complete': True}
    if action == 'trace':
        run, session = identifier(data['run']), identifier(data['session'])
        raw = bounded(Path('/data/runs') / run / 'events.jsonl')
        events = [json.loads(line) for line in raw.splitlines() if line.strip()]
        if not events or events[0].get('id') != session:
            raise ValueError('Trace session does not match request')
        tools, results, usage, models = [], [], [], set()
        for e in events:
            if e.get('type') == 'tool_execution_start':
                args = e.get('args', {})
                tools.append({'id': e.get('toolCallId'), 'name': e.get('toolName'),
                              'args': {k: args[k] for k in ('project', 'supersedes', 'path') if k in args}})
            if e.get('type') == 'tool_execution_end':
                result = e.get('result', {})
                details = result.get('details', {}) if isinstance(result, dict) else {}
                journal = details.get('journal', []) if isinstance(details, dict) else []
                results.append({'id': e.get('toolCallId'), 'name': e.get('toolName'),
                                'isError': e.get('isError'),
                                'journal': [{k: j.get(k) for k in ('id', 'result')} for j in journal]})
            message = e.get('message', {})
            if e.get('type') == 'message_end' and message.get('role') == 'assistant':
                models.add(message.get('model', ''))
                u = message.get('usage', {})
                usage.append({k: u.get(k, 0) for k in ('input', 'output', 'cacheRead', 'cacheWrite')})
        complete = any(e.get('type') == 'agent_end' for e in events)
        return {'complete': complete, 'session_id': session, 'run_id': run,
                'source_sha256': hashlib.sha256(raw).hexdigest(),
                'tools': tools, 'results': results, 'models': sorted(models), 'usage': usage}
    raise ValueError('Unsupported probe operation')


if __name__ == '__main__':
    try:
        result = perform(json.load(sys.stdin))
        raw = json.dumps(result)
        for name, value in os.environ.items():
            if len(value) >= 8 and any(k in name for k in ('KEY', 'TOKEN', 'PASSWORD')):
                raw = raw.replace(json.dumps(value)[1:-1], '[REDACTED]')
        print(raw)
    except Exception as error:
        print(json.dumps({'probe_error': type(error).__name__}))
        sys.exit(1)
